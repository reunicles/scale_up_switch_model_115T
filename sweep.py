"""Pair each fabric rate with a matching rounded-up crossbar width."""
from switch_sim import Config,simulate
from math import ceil
from csv import writer

with open('sweep.csv','w',newline='') as f:
    out=writer(f,lineterminator='\n')
    out.writerow('speedup header_B per_link_Gbps width_128B seed offered_pct wire_pct source_end drained'.split())
    for speed in (1,1.14,1.25,1.5,2):
        for h in (0,16):
            for seed in (17,42,91):
                rate=round(14400*speed)
                c=Config(traffic='remote',cycles=768,warmup=256,load=.98,
                         header=h,link=rate,width=ceil(rate/1024),seed=seed,
                         drain=700,port_credits=192)
                r=simulate(c)
                out.writerow([speed,h,rate,c.width,seed,r['offered_pct'],r['wire_pct'],
                              r['source_end'],r['drained']])
                f.flush()
