"""Reproduce the report with python validate.py."""
from switch_sim import Config, simulate
import json
from pathlib import Path

cases = [
    ('uniform',.5,{}),('uniform',.8,{'credits':64}),('uniform',.8,{}),
    ('incast',.5,{'port_credits':0}),('incast',.5,{}),
    ('agentic',.5,{}),('agentic',.8,{}),('agentic',.8,{'port_credits':0}),
    ('parity',1.,{'route':'parity'}),('parity',1.,{}),
    ('remote',.9,{}),('permutation',1.,{}),('local',1.,{}),
    ('memory',.8,{}),('memory',.8,{'scheduler':'banked'}),
    ('memory',.8,{'scheduler':'ideal'}),('hotspot',.7,{}),
    ('ring',.9,{}),('moe',.8,{}),('kv',.8,{}),('gather',.8,{'cell':64}),
    ('remote_incast',.5,{}),('gather',.8,{'cell':64,'port_credits':128}),
    ('gather',.8,{'cell':64,'credits':512}),
    ('gather',.8,{'cell':64,'credits':512,'port_credits':128}),
    ('gather',.4,{'cell':64}),('gather',.8,{'cell':128}),
]
results=[]
for t,load,opt in cases:
    c=Config(traffic=t,cycles=1280,warmup=256,load=load,drain=1600,**opt)
    r=simulate(c)
    assert r['max_port_gbps']<=400
    results.append(r)
    print(t,opt,r['wire_pct'],r['drained'],flush=True)
Path('results.json').write_text(json.dumps(results,indent=2)+'\n')
with open('validation_report.md','w') as f:
    print('''# Switch v3 validation

Run `python validate.py` with Python 3.11+. See results.json for every parameter.
All runs use 288 ports and seed 42. Injection lasts 1,280 ns. Rates cover
the last 1,024 ns. Drain adds up to 1,600 ns for outstanding work only.
Demand and output use full external cell slots as a percentage of 115.2 Tb/s.
Peak port is the busiest port averaged over the rate window.
Queued counts source cells at injection stop. Remaining counts all undelivered cells after drain. Tail times include source waiting
and cover transactions generated after warmup. A dash suppresses censored tails.
A completed drain also requires all credits back.

|Traffic|Load|Override|Demand %|Output %|Payload %|Peak port Gb/s|Queued|Remaining|P99 ns|Drained|
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|''',file=f)
    for (t,l,o),r in zip(cases,results):
        override=', '.join(f'{k}={v}' for k,v in o.items()) or 'default'
        tail=r['transaction_p99'] if r['drained'] else '—'
        print(f"|{t}|{l:.0%}|{override}|{r['offered_pct']}|{r['wire_pct']}|{r['payload_pct']}|{r['max_port_gbps']}|{r['source_end']}|{r['backlog']+r['resident']}|{tail}|{r['drained']}|",file=f)
    print("""
Both incasts overload port 0. Incast uses 71 local sources and one remote.
Remote incast uses 24 sources on each of the other three IOs. Both have
the same demand trace. Neither establishes fairness among the senders.

The final two gather rows offer the same 64 B payload trace. A 64 B slot
at 40% and a 128 B slot at 80% give the same transaction arrival probability.
Compare payload rates rather than wire rates. The four 80% cases with 64 B
slots vary the two credit windows independently.

Parity drives only IO 0, so its
aggregate ceiling is 25%. Compare its two routes on the same random trace.
An undrained row means outstanding work remains. It cannot establish eventual
delivery. A drained finite trace cannot establish stability under sustained load.
These are regression experiments, not confidence intervals or silicon estimates.
The previous T1–T11 results used different service and rejection rules and are retired.
""",file=f)
