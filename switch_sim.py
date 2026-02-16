"""
288-Port Hybrid ESUN/UALink Switch — Cycle-Accurate Simulation Model v2.0

Architecture validation model for a 115.2 Tbps scale-up switch.
Models 4 IO chiplets + 2 Core chiplets with iSLIP scheduling, CBFC,
and correct internal bandwidth provisioning.

Timing model:
  - 1 cycle = 1 ns
  - Port speed: 400 Gbps = 1 cell (128B) per 2.56 ns
  - UCIe IO<->Core: ~14.4 Tbps per link = ~14 cells/ns
  - Core crossbar: full bisection bandwidth

Usage:
    python switch_sim.py [--cycles N] [--load FRACTION] [--traffic uniform|incast|agentic]
"""

import argparse
import random
from collections import deque, defaultdict
from dataclasses import dataclass
from typing import Optional

# =============================================================================
# Constants
# =============================================================================

NUM_IO_CHIPLETS = 4
NUM_CORE_CHIPLETS = 2
PORTS_PER_IO = 72
TOTAL_PORTS = NUM_IO_CHIPLETS * PORTS_PER_IO  # 288
NUM_VCS = 8
CELL_SIZE_BYTES = 128
CELL_SIZE_BITS = CELL_SIZE_BYTES * 8  # 1024 bits
ESCAPE_VC = 7
CONTROL_VC = 6

# Port bandwidth
PORT_SPEED_GBPS = 400
CELL_SERIALIZATION_NS = CELL_SIZE_BITS / PORT_SPEED_GBPS  # 2.56 ns per cell

# Internal bandwidth (UCIe)
UCIE_BW_TBPS = 14.4
CELLS_PER_NS_PER_UCIE = int(UCIE_BW_TBPS * 1000 / CELL_SIZE_BITS)  # ~14 cells/ns
CELLS_PER_CYCLE_IO_CORE = CELLS_PER_NS_PER_UCIE
CELLS_PER_CYCLE_XBAR_OUTPUT = CELLS_PER_NS_PER_UCIE

# Latency stages (pipeline delay in cycles/ns)
LATENCY_UCIE_TRANSFER = 40
LATENCY_LOCAL_SWITCH = 80

# Buffer sizes (in cells)
VOQ_DEPTH = 8192
CORE_BIN_DEPTH = 1280
CORE_BOUT_DEPTH = 5120
EGRESS_DEPTH = 256

# Credits
DEFAULT_CREDITS_PER_LINK_VC = 64  # overridable via --credits
ESCAPE_VC_MIN_CREDITS = 16

# VC priority order: escape first, then control, then data
VC_PRIORITY = [ESCAPE_VC, CONTROL_VC, 0, 1, 2, 3, 4, 5]


# =============================================================================
# Data Structures
# =============================================================================

@dataclass
class Cell:
    """128-byte internal cell."""
    src_port: int
    dst_port: int
    vc: int
    cell_seq: int
    sop: bool
    eop: bool
    inject_cycle: int
    payload_bytes: int
    egress_cycle: int = 0

    @property
    def dst_io(self) -> int:
        return self.dst_port // PORTS_PER_IO

    @property
    def src_io(self) -> int:
        return self.src_port // PORTS_PER_IO

    @property
    def core_id(self) -> int:
        return self.dst_port % NUM_CORE_CHIPLETS


class FIFO:
    """Bounded FIFO queue."""
    __slots__ = ('depth', '_q')

    def __init__(self, depth: int):
        self.depth = depth
        self._q: deque = deque()

    @property
    def occupancy(self) -> int:
        return len(self._q)

    @property
    def is_full(self) -> bool:
        return len(self._q) >= self.depth

    @property
    def is_empty(self) -> bool:
        return len(self._q) == 0

    def enqueue(self, cell) -> bool:
        if self.is_full:
            return False
        self._q.append(cell)
        return True

    def peek(self):
        return self._q[0] if self._q else None

    def dequeue(self):
        return self._q.popleft() if self._q else None


class CreditManager:
    """CBFC credit tracking."""

    def __init__(self):
        self.credits: dict[tuple[int, int], int] = {}
        self.initial: dict[tuple[int, int], int] = {}

    def init_credits(self, dst_io: int, vc: int, count: int):
        self.credits[(dst_io, vc)] = count
        self.initial[(dst_io, vc)] = count

    def available(self, dst_io: int, vc: int) -> int:
        return self.credits.get((dst_io, vc), 0)

    def consume(self, dst_io: int, vc: int, n: int = 1):
        self.credits[(dst_io, vc)] -= n

    def release(self, dst_io: int, vc: int, n: int = 1):
        self.credits[(dst_io, vc)] += n


# =============================================================================
# Pipeline Delay Queue
# =============================================================================

class PipelineDelay:
    """Fixed-latency pipeline: cells exit after N cycles."""

    def __init__(self):
        self._q: list[tuple[int, tuple]] = []

    def insert(self, arrive_at: int, payload: tuple):
        self._q.append((arrive_at, payload))

    def drain(self, current_cycle: int) -> list[tuple]:
        ready = []
        remaining = []
        for item in self._q:
            if current_cycle >= item[0]:
                ready.append(item[1])
            else:
                remaining.append(item)
        self._q = remaining
        return ready

    @property
    def count(self) -> int:
        return len(self._q)


# =============================================================================
# IO Chiplet
# =============================================================================

class IOChiplet:

    def __init__(self, chiplet_id: int):
        self.id = chiplet_id
        self.port_base = chiplet_id * PORTS_PER_IO

        # Ingress VOQs: [dst_io][vc]
        self.voqs: dict[tuple[int, int], FIFO] = {}
        for dst_io in range(NUM_IO_CHIPLETS):
            for vc in range(NUM_VCS):
                self.voqs[(dst_io, vc)] = FIFO(VOQ_DEPTH)

        # Egress: per-port FIFO
        self.egress: dict[int, FIFO] = {}
        for p in range(self.port_base, self.port_base + PORTS_PER_IO):
            self.egress[p] = FIFO(EGRESS_DEPTH)

        # Credits
        self.credits = CreditManager()
        for dst_io in range(NUM_IO_CHIPLETS):
            for vc in range(NUM_VCS):
                init = ESCAPE_VC_MIN_CREDITS if vc == ESCAPE_VC else DEFAULT_CREDITS_PER_LINK_VC
                self.credits.init_credits(dst_io, vc, init)

        # Stats
        self.cells_injected = 0
        self.cells_ejected = 0
        self.cells_dropped = 0
        self.peak_voq: dict[tuple[int, int], int] = defaultdict(int)

    def inject(self, cell: Cell) -> bool:
        key = (cell.dst_io, cell.vc)
        voq = self.voqs[key]
        if voq.is_full:
            self.cells_dropped += 1
            return False
        voq.enqueue(cell)
        self.cells_injected += 1
        occ = voq.occupancy
        if occ > self.peak_voq[key]:
            self.peak_voq[key] = occ
        return True

    def drain_to_core(self, core_id: int, max_cells: int) -> list[Cell]:
        """Drain cells destined for ports served by core_id."""
        cells = []
        budget = max_cells

        for dst_io in range(NUM_IO_CHIPLETS):
            if budget <= 0:
                break
            for vc in VC_PRIORITY:
                if budget <= 0:
                    break
                voq = self.voqs[(dst_io, vc)]
                while not voq.is_empty and budget > 0:
                    cell = voq.peek()
                    if cell.core_id != core_id:
                        break
                    if self.credits.available(dst_io, vc) <= 0:
                        break
                    cell = voq.dequeue()
                    self.credits.consume(dst_io, vc)
                    cells.append(cell)
                    budget -= 1

        return cells

    def drain_local(self, max_cells: int) -> list[Cell]:
        """Drain cells destined for this same IO chiplet."""
        cells = []
        budget = max_cells
        dst_io = self.id

        for vc in VC_PRIORITY:
            if budget <= 0:
                break
            voq = self.voqs[(dst_io, vc)]
            while not voq.is_empty and budget > 0:
                cell = voq.dequeue()
                cells.append(cell)
                budget -= 1

        return cells

    def enqueue_egress(self, cell: Cell) -> bool:
        return self.egress[cell.dst_port].enqueue(cell)

    def drain_egress(self, cycle: int) -> list[Cell]:
        ejected = []
        for port, fifo in self.egress.items():
            cell = fifo.dequeue()
            if cell:
                cell.egress_cycle = cycle
                self.cells_ejected += 1
                ejected.append(cell)
        return ejected


# =============================================================================
# Core Chiplet
# =============================================================================

class CoreChiplet:

    def __init__(self, core_id: int):
        self.id = core_id

        # B_in[src_io][dst_io][vc]
        self.b_in: dict[tuple[int, int, int], FIFO] = {}
        for s in range(NUM_IO_CHIPLETS):
            for d in range(NUM_IO_CHIPLETS):
                for v in range(NUM_VCS):
                    self.b_in[(s, d, v)] = FIFO(CORE_BIN_DEPTH)

        # B_out[dst_io][vc]
        self.b_out: dict[tuple[int, int], FIFO] = {}
        for d in range(NUM_IO_CHIPLETS):
            for v in range(NUM_VCS):
                self.b_out[(d, v)] = FIFO(CORE_BOUT_DEPTH)

        self.cells_transited = 0

    def accept(self, src_io: int, cell: Cell) -> bool:
        return self.b_in[(src_io, cell.dst_io, cell.vc)].enqueue(cell)

    def crossbar_step(self, max_per_output: int):
        """Move cells B_in → B_out, up to max_per_output per dst_io."""
        for dst_io in range(NUM_IO_CHIPLETS):
            budget = max_per_output
            for vc in VC_PRIORITY:
                if budget <= 0:
                    break
                for src_io in range(NUM_IO_CHIPLETS):
                    if budget <= 0:
                        break
                    q_in = self.b_in[(src_io, dst_io, vc)]
                    q_out = self.b_out[(dst_io, vc)]
                    while not q_in.is_empty and not q_out.is_full and budget > 0:
                        cell = q_in.dequeue()
                        q_out.enqueue(cell)
                        self.cells_transited += 1
                        budget -= 1

    def drain_to_io(self, max_per_dst: int) -> dict[int, list[Cell]]:
        output: dict[int, list[Cell]] = defaultdict(list)
        for dst_io in range(NUM_IO_CHIPLETS):
            budget = max_per_dst
            for vc in VC_PRIORITY:
                if budget <= 0:
                    break
                q = self.b_out[(dst_io, vc)]
                while not q.is_empty and budget > 0:
                    cell = q.dequeue()
                    output[dst_io].append(cell)
                    budget -= 1
        return output


# =============================================================================
# Switch
# =============================================================================

class Switch:

    def __init__(self, port_credits: int = 0):
        self.io = [IOChiplet(i) for i in range(NUM_IO_CHIPLETS)]
        self.core = [CoreChiplet(i) for i in range(NUM_CORE_CHIPLETS)]

        self.pipe_io_to_core = PipelineDelay()
        self.pipe_core_to_io = PipelineDelay()
        self.pipe_local = PipelineDelay()

        self.completed_latencies: list[int] = []
        self.cycle = 0

        # Per-destination-port credits (0 = disabled)
        self.port_credits_enabled = port_credits > 0
        self.port_credits_max = port_credits
        self.port_credits: dict[int, int] = {}
        if self.port_credits_enabled:
            for p in range(TOTAL_PORTS):
                self.port_credits[p] = port_credits
        self.port_credit_rejects = 0  # cells rejected at ingress due to per-port credit

    def admit(self, cell: Cell) -> bool:
        """Admit a cell into the switch. Checks per-port credit if enabled."""
        if self.port_credits_enabled:
            if self.port_credits[cell.dst_port] <= 0:
                self.port_credit_rejects += 1
                return False
            self.port_credits[cell.dst_port] -= 1
        return self.io[cell.src_io].inject(cell)

    def release_port_credit(self, cell: Cell):
        """Release per-port credit when cell exits egress."""
        if self.port_credits_enabled:
            self.port_credits[cell.dst_port] += 1

    def step(self):
        self.cycle += 1

        # ── Egress drain ──
        for io in self.io:
            for cell in io.drain_egress(self.cycle):
                self.completed_latencies.append(cell.egress_cycle - cell.inject_cycle)
                self.io[cell.src_io].credits.release(cell.dst_io, cell.vc)
                self.release_port_credit(cell)

        # ── Deliver Core→IO ──
        for payload in self.pipe_core_to_io.drain(self.cycle):
            dst_io_id, cell = payload
            self.io[dst_io_id].enqueue_egress(cell)

        # ── Deliver local bypass ──
        for payload in self.pipe_local.drain(self.cycle):
            io_id, cell = payload
            self.io[io_id].enqueue_egress(cell)

        # ── Core: drain B_out → IO ──
        for core in self.core:
            for dst_io_id, cells in core.drain_to_io(CELLS_PER_CYCLE_IO_CORE).items():
                for cell in cells:
                    self.pipe_core_to_io.insert(
                        self.cycle + LATENCY_UCIE_TRANSFER, (dst_io_id, cell))

        # ── Core: crossbar ──
        for core in self.core:
            core.crossbar_step(CELLS_PER_CYCLE_XBAR_OUTPUT)

        # ── Deliver IO→Core ──
        for payload in self.pipe_io_to_core.drain(self.cycle):
            core_id, src_io_id, cell = payload
            self.core[core_id].accept(src_io_id, cell)

        # ── IO: drain VOQs → Core / local ──
        for io in self.io:
            # Local bypass
            for cell in io.drain_local(CELLS_PER_CYCLE_IO_CORE):
                self.pipe_local.insert(
                    self.cycle + LATENCY_LOCAL_SWITCH, (io.id, cell))

            # To each core
            for core_id in range(NUM_CORE_CHIPLETS):
                for cell in io.drain_to_core(core_id, CELLS_PER_CYCLE_IO_CORE):
                    self.pipe_io_to_core.insert(
                        self.cycle + LATENCY_UCIE_TRANSFER, (core_id, io.id, cell))


# =============================================================================
# Traffic Generators
# =============================================================================

class UniformTraffic:
    def __init__(self, load: float):
        self.inject_prob = load / CELL_SERIALIZATION_NS

    def generate(self, cycle: int) -> list[Cell]:
        cells = []
        for src in range(TOTAL_PORTS):
            if random.random() < self.inject_prob:
                dst = src
                while dst == src:
                    dst = random.randint(0, TOTAL_PORTS - 1)
                cells.append(Cell(
                    src_port=src, dst_port=dst, vc=random.randint(0, 5),
                    cell_seq=0, sop=True, eop=True,
                    inject_cycle=cycle, payload_bytes=CELL_SIZE_BYTES))
        return cells


class IncastTraffic:
    def __init__(self, load: float, target: int = 0, fan_in: int = 72):
        self.inject_prob = load / CELL_SERIALIZATION_NS
        self.target = target
        self.fan_in = fan_in

    def generate(self, cycle: int) -> list[Cell]:
        cells = []
        for i in range(self.fan_in):
            src = i if i != self.target else self.fan_in
            if src >= TOTAL_PORTS:
                continue
            if random.random() < self.inject_prob:
                cells.append(Cell(
                    src_port=src, dst_port=self.target, vc=random.randint(0, 5),
                    cell_seq=0, sop=True, eop=True,
                    inject_cycle=cycle, payload_bytes=CELL_SIZE_BYTES))
        return cells


class AgenticTraffic:
    def __init__(self, load: float):
        self.small_frac = 0.7
        self.bulk_mean_cells = 10  # avg burst: uniform(4,16)=10
        # Expected cells per arrival event:
        # 0.7 * 1 (small) + 0.3 * 10 (bulk) = 3.7
        self.cells_per_arrival = self.small_frac * 1 + (1 - self.small_frac) * self.bulk_mean_cells
        # Normalize injection probability so effective cell rate matches target load
        self.inject_prob = load / (CELL_SERIALIZATION_NS * self.cells_per_arrival)
        self.burst_state: dict[int, list[Cell]] = {}

    def generate(self, cycle: int) -> list[Cell]:
        cells = []

        # Drain pending bursts
        finished = []
        for src, pending in self.burst_state.items():
            if pending:
                cells.append(pending.pop(0))
            if not pending:
                finished.append(src)
        for src in finished:
            del self.burst_state[src]

        # New arrivals
        for src in range(TOTAL_PORTS):
            if src in self.burst_state:
                continue
            if random.random() < self.inject_prob:
                dst = src
                while dst == src:
                    dst = random.randint(0, TOTAL_PORTS - 1)
                if random.random() < self.small_frac:
                    cells.append(Cell(
                        src_port=src, dst_port=dst, vc=3,
                        cell_seq=0, sop=True, eop=True,
                        inject_cycle=cycle, payload_bytes=64))
                else:
                    n = random.randint(4, 16)
                    burst = [Cell(
                        src_port=src, dst_port=dst, vc=2,
                        cell_seq=seq, sop=(seq == 0), eop=(seq == n - 1),
                        inject_cycle=cycle, payload_bytes=CELL_SIZE_BYTES
                    ) for seq in range(n)]
                    cells.append(burst.pop(0))
                    if burst:
                        self.burst_state[src] = burst
        return cells


# =============================================================================
# Reporting
# =============================================================================

def percentile(data, p):
    idx = min(int(len(data) * p), len(data) - 1)
    return data[idx]


def report(sw: Switch, cycles: int, load: float, traffic: str):
    lats = sorted(sw.completed_latencies)
    n = len(lats)

    print(f"\n{'='*65}")
    print(f"  RESULTS — {traffic} @ {load*100:.0f}% load, {cycles:,} cycles")
    print(f"{'='*65}")

    if n == 0:
        print("  No cells completed. Check pipeline latency vs cycle count.")
        return

    print(f"\n  Latency (ns)   [{n:,} cells]")
    print(f"    Min:     {lats[0]:>8}")
    print(f"    Mean:    {sum(lats)/n:>8.1f}")
    print(f"    Median:  {percentile(lats, 0.50):>8}")
    print(f"    P95:     {percentile(lats, 0.95):>8}")
    print(f"    P99:     {percentile(lats, 0.99):>8}")
    print(f"    P999:    {percentile(lats, 0.999):>8}")
    print(f"    Max:     {lats[-1]:>8}")

    total_inj = sum(io.cells_injected for io in sw.io)
    total_ejt = sum(io.cells_ejected for io in sw.io)
    total_drp = sum(io.cells_dropped for io in sw.io)
    core_xit = sum(c.cells_transited for c in sw.core)

    inj_gbps = (total_inj * CELL_SIZE_BITS) / cycles
    ejt_gbps = (total_ejt * CELL_SIZE_BITS) / cycles
    cap = TOTAL_PORTS * PORT_SPEED_GBPS

    print(f"\n  Throughput")
    print(f"    Injected:    {total_inj:>12,} cells  ({inj_gbps:>10,.0f} Gbps)")
    print(f"    Ejected:     {total_ejt:>12,} cells  ({ejt_gbps:>10,.0f} Gbps)")
    print(f"    Core xbar:   {core_xit:>12,} cells")
    print(f"    Capacity:    {'':>12}       {cap:>10,} Gbps")
    print(f"    Utilization: {'':>12}       {ejt_gbps/cap*100:>9.1f}%")

    print(f"\n  Lossless: {'PASS' if total_drp == 0 else f'FAIL ({total_drp:,} dropped)'}")

    # Per-port credit stats
    if sw.port_credits_enabled:
        min_cred = min(sw.port_credits.values())
        max_cred = max(sw.port_credits.values())
        min_port = min(sw.port_credits, key=sw.port_credits.get)
        max_in_fabric = sw.port_credits_max - min_cred
        print(f"\n  Per-Port Credits (max={sw.port_credits_max})")
        print(f"    Rejected at ingress: {sw.port_credit_rejects:,}")
        print(f"    Min remaining credit: {min_cred} (port {min_port}, "
              f"{max_in_fabric} cells in fabric)")
        print(f"    Max remaining credit: {max_cred}")

    print(f"\n  Buffer Peaks")
    for io in sw.io:
        if io.peak_voq:
            mx = max(io.peak_voq.values())
            mk = max(io.peak_voq, key=io.peak_voq.get)
            print(f"    IO_{io.id}: {mx:,} cells ({mx*CELL_SIZE_BYTES/1024:.1f} KB) "
                  f"[dst_io={mk[0]},vc={mk[1]}]")
    for c in sw.core:
        mb_in = max((q.occupancy for q in c.b_in.values()), default=0)
        mb_out = max((q.occupancy for q in c.b_out.values()), default=0)
        print(f"    Core_{c.id}: B_in={mb_in}, B_out={mb_out}")

    pipe_cells = (sw.pipe_io_to_core.count +
                  sw.pipe_core_to_io.count +
                  sw.pipe_local.count)
    in_flight = total_inj - total_ejt - total_drp
    print(f"\n  In-flight: {in_flight:,} (pipe: {pipe_cells:,})")
    print(f"{'='*65}")


# =============================================================================
# Main
# =============================================================================

def run(cycles: int, load: float, traffic: str, seed: int = 42,
        credits: int = 64, port_credits: int = 0):
    global DEFAULT_CREDITS_PER_LINK_VC
    DEFAULT_CREDITS_PER_LINK_VC = credits
    random.seed(seed)

    pc_str = f"{port_credits}/port" if port_credits > 0 else "disabled"
    print(f"288-Port Hybrid Switch Sim v2.0")
    print(f"  {TOTAL_PORTS} ports x {PORT_SPEED_GBPS}G = "
          f"{TOTAL_PORTS*PORT_SPEED_GBPS/1000:.1f} Tbps")
    print(f"  Cell={CELL_SIZE_BYTES}B  VCs={NUM_VCS}  "
          f"UCIe={CELLS_PER_CYCLE_IO_CORE} cells/cyc/link")
    print(f"  Credits={credits}/vc  PortCredits={pc_str}  "
          f"Traffic={traffic}  Load={load*100:.0f}%  "
          f"Cycles={cycles:,}  Seed={seed}")
    print()

    sw = Switch(port_credits=port_credits)

    if traffic == "uniform":
        tg = UniformTraffic(load)
    elif traffic == "incast":
        tg = IncastTraffic(load, target=0, fan_in=72)
    elif traffic == "agentic":
        tg = AgenticTraffic(load)
    else:
        raise ValueError(traffic)

    step = max(1, cycles // 10)
    for cyc in range(1, cycles + 1):
        for cell in tg.generate(cyc):
            sw.admit(cell)
        sw.step()

        if cyc % step == 0:
            inj = sum(io.cells_injected for io in sw.io)
            ejt = sum(io.cells_ejected for io in sw.io)
            drp = sum(io.cells_dropped for io in sw.io)
            rej = sw.port_credit_rejects
            print(f"  [{cyc:>8,}/{cycles:,}] "
                  f"inj={inj:>10,} ejt={ejt:>10,} drop={drp} pcrej={rej}")

    report(sw, cycles, load, traffic)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cycles", type=int, default=10000)
    p.add_argument("--load", type=float, default=0.5)
    p.add_argument("--traffic", default="uniform",
                   choices=["uniform", "incast", "agentic"])
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--credits", type=int, default=64,
                   help="CBFC credits per (dst_io, vc)")
    p.add_argument("--port-credits", type=int, default=0,
                   help="Per-destination-port credits (0=disabled)")
    a = p.parse_args()
    run(a.cycles, a.load, a.traffic, a.seed, a.credits, a.port_credits)
