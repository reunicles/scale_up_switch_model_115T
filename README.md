# 115.2 Tb/s scale-up switch

Personal architecture research project. This Python reference model explores how
routing, buffering, link rates and credit windows affect a 288 × 400 Gb/s switch.
It models one switch at 1 ns resolution. ESUN and UALink are design contexts.
No protocol conformance, package qualification or silicon timing is implied.

## Run

Python 3.11+ with the standard library. Keep assertions enabled.

```sh
python -m unittest -v
python switch_sim.py --cycles 10000 --load 0.5 --traffic uniform --credits 256 --port-credits 64 --warmup 1024 --drain 4096
python switch_sim.py --help
python validate.py
python sweep.py
```

The last two commands regenerate [the validation table](validation_report.md),
[raw results](results.json) and [the bandwidth sweep](sweep.csv).
See the [v3 architecture specification](switch_spec.md) for the seven diagrams,
timing, flow control and hardware assumptions. [Model notes](MODEL.md) cover
the workload generators and implementation limits.

## What changed

* Both port directions enforce 400 Gb/s. Fractional service preserves 25 full
  128-byte slots per 64 ns. Idle slots expire.
* Blocked cells stay in a source FIFO. The simulator checks cell and credit
  totals each cycle and reconstructs individual identities and credit pools
  every 64 cycles and at exit. It reports remaining work explicitly.
* Each IO uses one shared payload budget and logical destination-port/VC queues.
  Local traffic stays local. Remote cells can take either core and retire in
  sequence within each source, destination and VC.
* Each crossbar lane matches at most one grant per input and output in iSLIP
  mode. Compare with unconstrained input reads or a bank-conflict model.
* Traffic generation runs independently of serialization. The report separates
  demand, delivered slots, useful bytes, source stalls and completion times.

## Selected measurements

All rows below use a 1,024 ns rate window after 256 ns of warmup. Rates are
percentages of the full 115.2 Tb/s. These short seeded experiments test model
behavior. They do not establish sustainable throughput.

| Experiment | Output | Interpretation |
|---|---:|---|
| 72 senders to one port, mixed or all remote | 0.347% | The destination reaches 400 Gb/s. Upstream demand accumulates. |
| Even destinations, parity routing | 14.22% | One IO drives a single 16.384 Tb/s link. |
| Same trace, adaptive routing | 24.44% | One active IO limits this case to 25%. |
| Agentic 80%, 64 port credits | 63.79% | 24,718 cells remain at sources when injection stops. |
| Same trace, port cap disabled | 76.58% | 4,777 cells remain. Physical reservations still apply. |

The default `incast` uses 71 local sources and one remote source.
Use `--traffic remote_incast --fan 72` to drive all three remote IOs equally.
Both reach the same port limit. Neither measures fairness across senders.

### Credit sensitivity for 64 B gathers

The default windows count cells. Halving the cell size while keeping the
counts fixed halves the bytes each window covers. With the same 80.172%
offered trace on VC3, the two windows interact.

| L1 cells per pool | L2 cells per port | Output | Undelivered after drain |
|---:|---:|---:|---:|
| 256 | 64 | 25.539% | 58,955 |
| 256 | 128 | 38.192% | 13,628 |
| 512 | 64 | 56.250% | 0 |
| 512 | 128 | 80.158% | 0 |

Doubling both windows restores the default 128 B byte budgets. With L2 at
64 cells, the minimum remote credit cycle of 82 + 40 ns limits a sustained remote-only
port to at most 64 × 512 / 122 ≈ 269 Gb/s before additional contention.
The mixed gather trace also includes the slightly shorter local path.
These results describe one finite workload. They do not establish a universal
credit setting. In particular, the 512/64 case drained only after injection
stopped with 66,426 cells still queued at sources.

The original 85 ns, lossless and credit-sizing conclusions are retired.
An empty drain proves completion for that finite trace only. A nonempty drain
requires examination of backlog, outstanding credits and the drain budget.
The same seed reproduces offered traffic across routing and scheduler modes.

## Experiment controls

| Option | Meaning |
|---|---|
| --traffic | uniform, permutation, remote, local, parity, incast, remote_incast, hotspot, agentic, memory, ring, moe, kv or gather |
| --route | adaptive (default), hash or parity |
| --scheduler | islip (default), banked or ideal |
| --width / --link | 128 B equivalents per core port per cycle / gross Gb/s per IO-core direction |
| --cell / --header | 64 or 128 external slot bytes / additional internal link bytes |
| --credits / --port-credits | Per fabric pool / per destination, in cells. Zero disables only the latter cap. |
| --pool / --depth | Shared ingress bytes per IO / reserved cells per destination |
| --hop / --local-delay / --phy | One remote hop / local path / added forward delay, in ns |
| --credit-delay | Return latency in ns, separately scheduled for each credit release |
| --replay-every / --replay-delay | Inject a source pause every N first attempts, with a configurable delay |
| --cycles / --warmup / --drain | Injection duration, excluded prefix and maximum additional drain, in ns |

### Read the results

`offered_pct` counts generated cell slots. `wire_pct` counts delivered slots.
`payload_pct` counts useful bytes. In short windows, stochastic demand may exceed
100%. On windows that span a fractional number of port slots, delivered
rates may exceed line rate by less than one slot per port. The simulator checks
the exact slot budget. `blocked_slots` counts admission failures due to
credits, reservations or pool space. It excludes replay pauses.
`source_end` and `fabric_end` sample injection stop. `backlog` and `resident`
sample the end of drain. `drained` also checks pending credit events.

All P99 fields use ns. Fabric time begins at IO dispatch. Switch time begins
at admission. Cell and transaction times begin at generation. Transaction time
ends on delivery of its final cell. Small-message time covers only the
64 B messages on VC3 in agentic, memory and gather traffic. A random VC3
assignment in other workloads does not identify a small message.

All tails are null for unfinished runs or an empty sample. The default
`--drain 0` usually leaves work outstanding. Increase the drain budget to
measure tails. Compare `transactions_generated` with `transactions_completed`
for the post-warmup creation cohort. Completed transactions include those
finishing during drain. Rates count events in the measurement window only.
`local_cells`, `core0` and `core1` count dispatches over the entire run.
`credit_returns_pending` counts scheduled credit messages at exit, including
the bookkeeping returns tracked when the optional port cap is off.

## Internal bandwidth sensitivity

Mean output across seeds 17, 42 and 91 for 98% all-remote demand with 192
port credits. Each seed uses 768 ns of injection and excludes 256 ns of warmup.
The crossbar width rounds up to whole 128 B lanes. Link rate uses the exact
multiplier. The 1.14× row therefore differs slightly from the default link.

| Link speedup | No internal header | 16 B header |
|---|---:|---:|
| 1.00× | 93.70% | 88.59% |
| 1.14× | 94.22% | 94.19% |
| 1.25× | 94.23% | 94.22% |
| 1.50× | 94.24% | 94.24% |
| 2.00× | 94.26% | 94.25% |

The 16 B header costs about five percentage points at 1.00× in this trace.
Beyond 1.14×, extra bandwidth adds little here. Longer runs and more traffic
matrices are needed before selecting a link speed.
