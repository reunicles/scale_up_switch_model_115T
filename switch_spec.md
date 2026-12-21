# 115.2 Tb/s scale-up switch architecture • v3

This specification describes the single-switch reference model in [switch_sim.py](switch_sim.py).
The default configuration has 288 full-duplex 400 Gb/s ports. Rates below count one direction.
The main design change is that an IO can send successive cells of one flow through
different cores. A destination reservation bounds outstanding cells, and sequence
tracking restores order at egress.

The [v2 hardware proposal](https://github.com/reunicles/scale_up_switch_model_115T/blob/87c122f6482d0b995911515d877d29e166346f36/switch_spec.md)
preserves the original header formats, latency targets, package assumptions, power
estimates and protocol requirements. Those proposals are outside the executable
contract unless restated here. ESUN and UALink remain potential interfaces.

## 1. Topology and capacity

![Four IOs with a link to each of two cores](diagrams/01_physical_partitioning.svg)

| Resource | Default | Derivation |
|---|---:|---|
| IO port group | 28.8 Tb/s | 72 × 400 Gb/s |
| External aggregate | 115.2 Tb/s | 4 × 28.8 Tb/s |
| IO to core, or reverse | 16.384 Tb/s gross | Independent link budget in each direction |
| Both links from one IO | 32.768 Tb/s | 1.138× the IO line rate |
| Core crossbar | 65.536 Tb/s | 4 inputs × 16 cells × 128 B × 8 bits per ns |
| Both cores | 131.072 Tb/s | Aggregate scheduled capacity before contention |

Port numbers are zero-based. Integer division by `ports` gives the IO index.
Each source IO has a separate local path rated at its aggregate external bandwidth.
Local cells never spill onto a core. Local and remote arrivals compete for the same
destination serializer. The model permits simultaneous use of local and remote paths
without a common IO SRAM read limit.

## 2. Pipeline and timing

![Local and remote eligibility for an uncongested cell](diagrams/02_cell_pipeline.svg)

Time advances in 1 ns ticks. The simulator first handles arriving cells and credits,
then services egress, drains core outputs, performs crossbar matches, dispatches
IO queues and finally generates traffic and admits source cells. The order matters.
A cell that enters a core output FIFO must wait at least one tick for its link.

With no stalls, the earliest local eligibility relative to admission is
`1 + local_delay + phy` ns. Remote eligibility is `2 + 2 × hop + phy` ns.
The defaults are 80 ns local delay, 40 ns per hop and zero added PHY delay.
The output gate can serve an eligible cell in that tick. These are model events,
not first-bit or last-bit measurements. The v2 240 ns silicon target remains unverified.

Each rate gate adds its bit budget each tick, takes the integer quotient in
cell slots and retains only the fractional remainder. Unused whole slots expire.
At 400 Gb/s a continuously busy port gets 25 slots per 64 ns for 128 B cells,
or 50 for 64 B cells. Both external gates charge one full slot even for a shorter
payload. Internal links charge `cell + header` bytes per hop. The local path and
crossbar charge the cell alone. For example, adding a 16 B internal header to a
128 B cell reduces link payload capacity to 14.564 Tb/s.

## 3. IO data path and admission

![Source admission, dispatch, resequencing and destination service](diagrams/03_io_chiplet_internals.svg)

The generator appends transactions to an unbounded FIFO per source. All cells in
one transaction share a creation tick. Each cell carries source, destination, VC,
per-flow sequence number, creation tick, useful byte count and an end flag.
These are Python fields, not a wire encoding.

A source needs an ingress slot, enough bytes in the shared IO pool, an available
destination reservation and, when enabled, an L2 credit. The source visits run in
ascending port order. Simultaneous contenders for the final credit can therefore
see index bias. A blocked head delays later traffic from the same source.
The optional replay setting pauses every Nth eligible first attempt at the source.
It consumes no buffer or credit until admission succeeds.

### Destination queues and core selection

![Example occupancy in the per-IO logical queue matrix](diagrams/06_voq_organization.svg)

Each IO can instantiate 2,304 logical FIFOs, one per destination port and VC.
A rotating list tracks nonempty queues. Each visit attempts one head cell.
A blocked queue returns to the list. A full pass without progress ends dispatch
for that IO in this tick. Multiple passes can drain several cells from a busy FIFO.

| Remote route | First choice | Alternate core |
|---|---|---|
| adaptive, default | Most unused source link slots this tick. Break ties with (tick + source IO) modulo 2. | Try the other core if the first lacks slots or credit |
| hash | (source port XOR destination port XOR VC) modulo 2 | None |
| parity | Destination port modulo 2 | None |

Adaptive selection has no downstream latency estimate. The parity test drives
one IO toward distinct even ports on remote IOs. One 16.384 Tb/s link limits
parity to 14.22% of system capacity. Both links together can serve the 25%
external ceiling of that IO. See the [measured comparison](validation_report.md).

## 4. Core switching

![Four inputs and four outputs with independent crossbar lanes](diagrams/04_core_chiplet_internals.svg)

A 4 × 4 core has 16 possible input/output pairs. The four diagonal pairs
bypass the core. Each input can therefore use three remote FIFOs, for 12
reachable FIFOs per core. The simulator creates those FIFOs on demand. VCs share
each FIFO even though dispatch accounts for their credits separately. Each
destination IO has one shared output FIFO. A full output suppresses requests.
Output service uses a separate rate gate for each core-to-IO direction.

The default scheduler instantiates `width × 128 / cell` parallel lanes.
Each lane runs up to two iSLIP iterations by default. Unmatched outputs grant
requesting inputs. Each unmatched input accepts at most one grant. Only first
iteration matches advance grant and accept pointers. Later lanes see earlier
dequeues. At 128 B, each input and output can transfer at most 16 cells per tick.

- **banked** applies the same matching and checks reads against 32 banks per
  input by default. The bank index is (source + sequence + destination) modulo
  bank count. A second read of that input bank in the same tick wastes its grant.
- **ideal** retains the per-output limit and rotates among eligible inputs using
  the tick index. It lifts the input constraint and does not guarantee optimal scheduling.

## 5. Credits, ordering and progress

![L1 and L2 consumption and delayed return paths](diagrams/05_credit_flow.svg)

| Resource | Scope | Acquire | Release |
|---|---|---|---|
| IO payload bytes | Source IO | Admission | Local or remote dispatch |
| Destination reservation | Destination port, 256 cells | Admission | Egress delivery |
| L1 | Source IO, core, destination IO, VC | Remote dispatch | 40 ns after crossbar transfer |
| L2 | Destination port, 64 cells | Admission | 40 ns after egress delivery |

The return delay is configurable. Setting `--port-credits 0` removes only the
L2 admission cap. Reservations remain mandatory. Both controls use immediate
global visibility at admission. A physical implementation would require an
allocator or distributed quotas and modeled feedback transport.

L1 defaults to 256 cells per pool, capped at 160 KiB divided by cell size.
Only remote pairs consume L1. The 4 × 2 × 3 × 8 = 192 remote pools represent
6 MiB of outstanding window at 128 B. This is part of the buffer accounting,
not another 6 MiB of physical storage.

Destination pending entries use (source port, destination port, VC, sequence).
Only the next expected sequence makes a flow ready. Egress selects the oldest
ready flow and returns it to the tail if its next cell is already present.
There is no order across VCs. Ordinary generators use VC0–5. Neither VC6 nor
VC7 has special scheduling or guaranteed escape behavior. The model does not
establish starvation bounds, deadlock freedom or minimum bandwidth per class.

## 6. Capacity and package assumptions

| Payload resource | Default allocation | Total |
|---|---|---:|
| IO shared pools | 4 × 32 MiB | 128 MiB |
| Core input protection | 192 remote partitions × 160 KiB | 30 MiB |
| Core output queues | 8 × 2.5 MiB | 20 MiB |
| Destination reservations | 288 × 256 × 128 B | 9 MiB |
| **Nominal payload envelope** | | **187 MiB** |

The default L2 cap bounds all admitted resident data to **2.25 MiB**
(288 × 64 × 128 B). Outstanding credit returns reduce that bound further.
Disabling L2 still limits admitted data to 9 MiB through reservations.
Across 72 destinations, one core output can hold at most 72 × 256 × 128 B
= 2.25 MiB even with L2 disabled at default depth. The 2.5 MiB output
limit therefore cannot bind in the default geometry. To exercise saturation,
increase destination depth and the credit window together, or reduce the
buffer under test. Source backlog remains unbounded.

These are sizing allowances, not measured simultaneous occupancy. Reservations
cover outstanding cells that can still be upstream. The model does not allocate
a separate physical array for every counter. At 64 B, destination storage falls
to 4.5 MiB at unchanged depth. The byte limits for IO and core buffers stay fixed.
Neither case includes metadata, ECC, replay storage or pipeline registers.
Four full-rate write/read stages would require 115.2 TB/s aggregate SRAM traffic
for all-remote operation. Only optional core read conflicts are simulated.

![Conceptual six-die connectivity and illustrative per-link lane count](diagrams/07_package_floorplan.svg)

The candidate package retains four IO dies and two core dies, with eight
IO–core interfaces. Assuming 64 lanes at 32 Gb/s per direction per module,
seven modules provide 14.336 Tb/s, below even the 14.4 Tb/s balanced line-rate
requirement. Eight provide 16.384 Tb/s gross. Across the package that is
64 groups of lanes per direction. This arithmetic assumes no coding loss.
The simulator takes a gross link rate directly. It does not determine bridge
placement, process node, module feasibility, thermal limits or power.

## 7. Verification and interpretation

Run `python -m unittest -v` for regression tests, `python validate.py` for
the scenario matrix and `python sweep.py` for the independent link-rate sweep.
See [model notes](MODEL.md) for traffic distributions and [README](README.md)
for the metric definitions. Keep Python assertions enabled.

Every tick checks offered = queued at sources + admitted, and admitted =
delivered + resident. It also checks aggregate credit and occupancy counts.
Every 64 ticks and at exit the simulator reconstructs live identities and credit
ownership from queue and pipeline contents. A completed drain requires empty
sources, no resident cells and no pending events, including credit returns.
The report and JSON suppress all tails until data and credit events drain.
For a nonempty sample of N completed observations, P99 selects index
floor(0.99 × (N − 1)) in ascending order, starting at zero. Creation after
warmup determines latency cohort membership. Rate windows exclude drain.
The regression matrix includes both mixed and remote-only incast, and
paired gather cases at identical request rates. Neither a finite drain nor an
aggregate 400 Gb/s result proves stability or per-source fairness.
