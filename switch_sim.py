"""Slotted switch reference model. Time in ns, rates in bits/ns."""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, asdict
import argparse
import json
import random

PATTERNS = 'uniform agentic incast remote_incast permutation parity remote local hotspot memory moe ring kv gather'.split()


@dataclass
class Config:
    cycles: int = 1000
    load: float = .5
    traffic: str = 'uniform'
    seed: int = 42
    ports: int = 72  # per IO
    credits: int = 256
    port_credits: int = 64
    route: str = 'adaptive'
    scheduler: str = 'islip'
    width: int = 16
    banks: int = 32
    link: int = 16384
    cell: int = 128
    header: int = 0
    hop: int = 40
    local_delay: int = 80
    credit_delay: int = 40
    phy: int = 0
    depth: int = 256
    pool: int = 33554432
    fan: int = 72
    drain: int = 0
    warmup: int = 0
    iterations: int = 2
    replay_every: int = 0
    replay_delay: int = 80


class Rate:
    """Fractional service. Idle time cannot accumulate a burst."""
    def __init__(self, rate, bits):
        self.rate, self.bits, self.phase = rate, bits, 0

    def step(self):
        n, self.phase = divmod(self.phase + self.rate, self.bits)
        return n


class Matcher:
    """Parallel cell lanes. Each lane performs independent iSLIP matching."""
    def __init__(self, lanes):
        self.grant = [[0]*4 for _ in range(lanes)]
        self.accept = [[0]*4 for _ in range(lanes)]

    def match(self, requests, lanes, iterations):
        for lane in range(lanes):
            used_i, used_o = set(), set()
            g, a = self.grant[lane], self.accept[lane]
            for step in range(iterations):
                offers = {}
                for o in range(4):
                    if o in used_o:
                        continue
                    for k in range(4):
                        i = (g[o]+k) % 4
                        if i not in used_i and requests.get((i, o)):
                            offers[o] = i
                            break
                if not offers:
                    break
                for i in set(offers.values()):
                    for k in range(4):
                        o = (a[i]+k) % 4
                        if offers.get(o) == i:
                            used_i.add(i)
                            used_o.add(o)
                            if step == 0:
                                g[o], a[i] = (i+1)%4, (o+1)%4
                            yield i, o
                            break


def percentile(values, p):
    return sorted(values)[int((len(values)-1)*p)] if values else None


def audit(live, voq, binq, bout, events, pending, l1, l2, reserved, ports):
    cells = list(pending.values())
    for b in voq:
        for q in b.values():
            cells.extend(q)
    for b in bout:
        for q in b:
            cells.extend(q)
    fabric, ports_due = Counter(), Counter()
    for k,b in enumerate(binq):
        for (i,o),q in b.items():
            cells.extend(q)
            fabric.update((i,k,o,x[2]) for x in q)
    for batch in events.values():
        for kind, item in batch:
            if kind == 'credit':
                fabric[item] += 1
            elif kind == 'port':
                ports_due[item] += 1
            elif kind == 'bin':
                k,x = item
                cells.append(x)
                fabric[x[0]//ports,k,x[1]//ports,x[2]] += 1
            else:
                cells.append(item)
    assert len(cells)==len(live) and {x[:4] for x in cells}==live
    assert fabric==l1 and Counter(x[1] for x in cells)==reserved
    assert reserved+ports_due==l2


def simulate(c):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert c.traffic in PATTERNS and c.route in ('adaptive','hash','parity')
    assert c.scheduler in ('ideal','islip','banked')
    assert c.cell in (64,128) and 0 <= c.load <= 1 and 0 <= c.warmup < c.cycles
    assert min(c.ports,c.credits,c.width,c.banks,c.link,c.hop,c.local_delay,
               c.credit_delay,c.depth,c.fan,c.iterations) > 0
    assert min(c.header,c.port_credits,c.phy,c.replay_every,c.replay_delay,c.drain)>=0
    assert c.pool>=c.cell
    if c.replay_every and not c.replay_delay:
        raise ValueError("Replay requires a positive delay")
    if c.traffic == 'remote_incast' and c.fan > 3*c.ports:
        raise ValueError("Remote fan-in exceeds the number of remote ports")
    p, size = c.ports, c.cell
    n, bits = 4*p, size*8
    rng = random.Random(c.seed)
    source = [deque() for _ in range(n)]
    voq = [defaultdict(deque) for _ in range(4)]
    active = [deque() for _ in range(4)]
    binq = [defaultdict(deque) for _ in range(2)]
    bout = [[deque() for _ in range(4)] for _ in range(2)]
    matchers = [Matcher(c.width*128//size) for _ in range(2)]
    links = [[Rate(c.link,bits+8*c.header) for _ in range(8)] for _ in range(2)]
    local = [Rate(400*p,bits) for _ in range(4)]
    # A cell is (source, destination, VC, flow sequence, creation, payload, last).
    seq, expected, pending = Counter(), Counter(), {}
    ready = [deque() for _ in range(n)]
    events = defaultdict(list)
    l1, l2, reserved, used = Counter(), Counter(), Counter(), Counter()
    stats, peaks = Counter(), Counter()
    ingress = [Rate(400,bits) for _ in range(n)]
    egress = [Rate(400,bits) for _ in range(n)]
    delivered = Counter()
    lat, app, small, fabric, switch = [], [], [], [], []
    admitted_at, launched = {}, {}
    blocked_until = Counter()
    live = set()
    bank_stalls = 0
    fan = min(n-1,c.fan)
    burst = {'agentic':3.7,'memory':.5+.5*8,'kv':32,'moe':8,'gather':1}
    prob = c.load*400/bits/burst.get(c.traffic,1)
    # Round-robin across remote IOs, then advance the port within each IO.
    remote_sources = {(1+j%3)*p+j//3 for j in range(fan)} if c.traffic=='remote_incast' else set()
    port_limit = c.port_credits or float('inf')
    time = 0
    flight = Counter()
    for time in range(1,c.cycles+c.drain+1):
        measuring = c.warmup < time <= c.cycles
        for kind, item in events.pop(time,()):
            flight[kind] -= 1
            if kind == 'credit':
                l1[item] -= 1
                assert l1[item]>=0
            elif kind == 'port':
                l2[item] -= 1
                assert l2[item]>=0
            elif kind == 'bin':
                core,x = item
                i,o = x[0]//p,x[1]//p
                binq[core][i,o].append(x)
            else:
                x = item
                flow = x[:3]
                assert x[:4] not in pending
                pending[x[:4]] = x
                if expected[flow] == x[3]:
                    ready[x[1]].append(flow)
        for d in range(n):
            if not egress[d].step() or not ready[d]:
                continue
            flow = ready[d].popleft()
            key = (*flow,expected[flow])
            x = pending.pop(key)
            expected[flow] += 1
            if (*flow,expected[flow]) in pending:
                ready[d].append(flow)
            live.remove(key)
            reserved[d] -= 1
            events[time+c.credit_delay].append(('port',d))
            flight['port'] += 1
            stats['delivered'] += 1
            age = time-x[4]
            if c.warmup < x[4] <= c.cycles:
                lat.append(age)
                switch.append(time-admitted_at[key])
                fabric.append(time-launched[key])
                if x[6]:
                    app.append(age)
                    if c.traffic in ('agentic','memory','gather') and x[2]==3:
                        small.append(age)
            del launched[key], admitted_at[key]
            if measuring:
                delivered[d] += 1
                stats['payload'] += x[5]
                stats['wire'] += 1
        budgets = [[link.step() for link in row] for row in links]
        for k in range(2):
            for o,q in enumerate(bout[k]):
                for _ in range(min(len(q),budgets[k][4+o])):
                    x = q.popleft()
                    events[time+c.hop+c.phy].append(('out',x))
                    flight['out'] += 1
            req = {pair:q for pair,q in binq[k].items() if q and len(bout[k][pair[1]])<20480*128//size}
            lanes = c.width*128//size
            if not req:
                continue
            if c.scheduler=='ideal':
                def ideal():
                    for o in range(4):
                        for _ in range(lanes):
                            choices = [i for i in range(4) if req.get((i,o))]
                            if not choices:
                                break
                            yield choices[time%len(choices)],o
                pairs = ideal()
            else:
                pairs = matchers[k].match(req,lanes,c.iterations)
            busy = set()
            for i,o in pairs:
                q = req[i,o]
                x = q[0]
                bank = (i,(x[0]+x[3]+x[1])%c.banks)
                if c.scheduler=='banked' and bank in busy:
                    bank_stalls += 1
                    continue
                busy.add(bank)
                bout[k][o].append(q.popleft())
                events[time+c.credit_delay].append(('credit',(i,k,o,x[2])))
                flight['credit'] += 1
                if len(bout[k][o])>=20480*128//size:
                    for j in range(4):
                        req.pop((j,o),None)
        for i in range(4):
            remaining = local[i].step()
            ring = active[i]
            stalled = 0
            while ring and stalled<len(ring):
                d,v = ring.popleft()
                q = voq[i][d,v]
                x = q[0]
                o = d//p
                sent = False
                if o==i:
                    if remaining:
                        events[time+c.local_delay+c.phy].append(('out',x))
                        flight['out'] += 1
                        remaining -= 1
                        sent = True
                else:
                    choices = [d%2] if c.route=='parity' else [(x[0]^d^v)%2]
                    if c.route=='adaptive':
                        first = int(budgets[1][i]>budgets[0][i] or
                                    (budgets[1][i]==budgets[0][i] and (time+i)%2))
                        choices = [first,1-first]
                    for k in choices:
                        key = (i,k,o,v)
                        if budgets[k][i] and l1[key]<min(c.credits,1280*128//size):
                            l1[key] += 1
                            budgets[k][i] -= 1
                            events[time+c.hop].append(('bin',(k,x)))
                            flight['bin'] += 1
                            stats[f'core{k}'] += 1
                            sent = True
                            break
                if sent:
                    if o==i:
                        stats['local_cells'] += 1
                    q.popleft()
                    launched[x[:4]] = time
                    used[i] -= size
                    stalled = 0
                else:
                    stalled += 1
                if q:
                    ring.append((d,v))
        for s in range(n):
            q = source[s]
            t = c.traffic
            allowed = (t!='incast' or 0<s<=fan) and (t!='parity' or s<p)
            if t=='remote_incast':
                allowed = s in remote_sources
            if time<=c.cycles and allowed and rng.random()<prob:
                d = (s+rng.randrange(1,n))%n
                v,count,payload = rng.randrange(6),1,size
                if t in ('incast','remote_incast'):
                    d = 0
                elif t=='parity':
                    d = p+(p%2)+2*s
                elif t=='local':
                    d = s//p*p+(s+1)%p
                elif t=='remote':
                    d = (s//p+rng.randrange(1,4))%4*p+rng.randrange(p)
                elif t in ('ring','permutation'):
                    d = (s+(1 if t=='ring' else p))%n
                elif t=='hotspot' and rng.random()<.2:
                    d = 0
                elif t in ('agentic','memory'):
                    if rng.random()<(.7 if t=='agentic' else .5):
                        v,payload = 3,64
                    else:
                        v,count = 2,rng.randint(4,16) if t=='agentic' else 8
                elif t in ('kv','moe'):
                    count = burst[t]
                    if t=='moe' and rng.random()<.25:
                        d = rng.randrange(p)
                elif t=='gather':
                    v,payload = 3,64
                flow = s,d,v
                for j in range(count):
                    q.append((*flow,seq[flow],time,payload,j==count-1))
                    seq[flow] += 1
                stats['offered'] += count
                if measuring:
                    stats['generated'] += count
                    stats['transactions_generated'] += 1
            if not ingress[s].step() or not q or time<blocked_until[s]:
                continue
            x = q[0]
            d,v = x[1:3]
            i = s//p
            if l2[d]>=port_limit or reserved[d]>=c.depth or used[i]+size>c.pool:
                stats['blocked_slots'] += 1
                continue
            if not blocked_until[s]:
                stats['first_attempts'] += 1
            if c.replay_every and stats['first_attempts']%c.replay_every==0 and not blocked_until[s]:
                blocked_until[s] = time+c.replay_delay
                stats['replays'] += 1
                continue
            blocked_until[s] = 0
            l2[d] += 1
            reserved[d] += 1
            used[i] += size
            if not voq[i][d,v]:
                active[i].append((d,v))
            voq[i][d,v].append(q.popleft())
            live.add(x[:4])
            admitted_at[x[:4]] = time
            stats['admitted'] += 1
        backlog = sum(map(len,source))
        # Count data separately from returning credit messages.
        data_events = flight['out']+flight['bin']
        resident = (sum(used.values())//size + sum(len(q) for b in binq for q in b.values())
                    + sum(len(q) for b in bout for q in b) + len(pending) + data_events)
        assert stats['offered']==backlog+stats['admitted']
        assert stats['admitted']==stats['delivered']+len(live)
        assert resident==len(live)==sum(reserved.values())
        peaks['io_bytes'] = max(peaks['io_bytes'],max(used.values(),default=0))
        peaks['source_cells'] = max(peaks['source_cells'],backlog)
        if time==c.cycles:
            stats['source_end'],stats['fabric_end'] = backlog,len(live)
        returning = flight['port']
        assert sum(l2.values())==resident+returning
        assert sum(l1.values())==sum(len(q) for b in binq for q in b.values())+flight['bin']+flight['credit']
        if time%64==0 or time==c.cycles+c.drain:
            assert flight==Counter(kind for q in events.values() for kind,_ in q)
            # Reconstruct locations and per-pool credit ownership independently.
            audit(live, voq, binq, bout, events, pending, l1, l2, reserved, p)
            assert sum(len(q) for b in voq for q in b.values())*size==sum(used.values())
        if time>=c.cycles and not backlog and not live and not events:
            break
    audit(live, voq, binq, bout, events, pending, l1, l2, reserved, p)
    assert stats['local_cells']+stats['core0']+stats['core1']+sum(used.values())//size==stats['admitted']
    if not backlog and not live:
        assert seq==expected and len(app)==stats['transactions_generated']
    for name in ('generated','transactions_generated','payload','wire','first_attempts','local_cells','delivered','offered','admitted','blocked_slots','core0','core1','replays'):
        stats.setdefault(name,0)
    window = c.cycles-c.warmup
    cap = n*400*window
    drained = not (backlog or live or events)
    def tail(samples):
        return percentile(samples,.99) if drained else None

    # Whole slots allow a fractional-slot excess over 400 Gb/s on short windows.
    port_slots = (c.cycles*400)//bits - (c.warmup*400)//bits
    assert max(delivered.values(),default=0) <= port_slots
    return dict(config=asdict(c),**stats,peaks=dict(peaks),elapsed=time,
                backlog=backlog,resident=len(live),bank_stalls=bank_stalls,
                drained=drained,transactions_completed=len(app),
                credit_returns_pending=flight['port']+flight['credit'],
                offered_pct=round(stats['generated']*bits*100/cap,3),
                wire_pct=round(stats['wire']*bits*100/cap,3),
                payload_pct=round(stats['payload']*800/cap,3),
                max_port_gbps=round(max(delivered.values(),default=0)*bits/window,3),
                switch_p99=tail(switch),cell_p99=tail(lat),fabric_p99=tail(fabric),
                transaction_p99=tail(app),small_p99=tail(small))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key,val in asdict(Config()).items():
        parser.add_argument('--'+key.replace('_','-'),type=type(val),default=val)
    print(json.dumps(simulate(Config(**vars(parser.parse_args()))),indent=2))
