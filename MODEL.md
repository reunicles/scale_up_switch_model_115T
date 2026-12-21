# Reference model assumptions and architecture decisions

## Service and scheduling

The default topology has four IO dies, each with 72 ports, and two parallel
4 × 4 cores. One clock tick is 1 ns. Each tick processes arrivals, egress,
core output, crossbar, IO dispatch and source injection, in that order.
External rate gates share a phase. A slot represents one whole cell service
opportunity. This abstracts the bit-level start and end of serialization.
A local path can serve 28.8 Tb/s per IO. Each remote hop adds 40 ns by
default. PHY delay is a lumped parameter. No individual FEC timing is implied.

Ingress selects active destination/VC queues in rotating order. Cells of a
flow may use different cores. Adaptive selection prefers the link with the
most unused slots, alternates ties by IO and tick, and checks credits. It
does not measure downstream delay. Hash uses source XOR destination XOR VC.
Parity uses the destination low bit. Egress tracks sequence per flow and
selects ready flows in FIFO order. Reservation at admission bounds reordering
and protects the destination. This is an optimistic global allocator.

Each core input has a FIFO per output, shared across VCs. The baseline uses
two request/grant/accept iterations per lane with independent round-robin
pointers advanced on first-iteration matches. The ideal comparator lifts the
input limit only. It retains finite queues and is not a mathematical optimum.
Banked mode limits reads to one per input bank per tick using the sum of
source, destination and sequence modulo bank count. A conflict wastes the grant.
Writes, metadata, ECC, wire congestion and bank remapping remain unmodeled.

## Credits and storage

Each L1 pool covers (source IO, core, destination IO, VC). Dispatch consumes a
credit. Crossbar transfer frees the B_in slot and schedules its credit return.
Each pool is capped at 160 KiB equivalent. B_out uses a shared 2.5 MiB per
core output. When full it blocks the crossbar. Local cells never use L1.
L2 covers one destination from admission through egress plus credit return.
The separate destination occupancy reservation ends at egress. Failed requests
consume neither credits nor storage. Source queues are unbounded and FIFO.
One blocked destination can therefore delay unrelated traffic from that source.
This deliberate source constraint can dominate the hotspot benchmark.

The old expression 256 × 128 × 4 × 8 × 4 equals 4 MiB. Its increase over
64 credits is 3 MiB. The new remote-only two-core mapping has 4 × 2 × 3 × 8
pools. At 256 credits of 128 B each, their combined window is 6 MiB.
These windows refer to existing storage and do not require duplicate SRAM.

| Default payload resource | Capacity |
|---|---:|
| Four shared IO ingress pools | 128 MiB |
| Remote B_in partitions, 192 × 160 KiB | 30 MiB |
| Eight shared B_out pools | 20 MiB |
| 288 destination reservations at 256 × 128 B | 9 MiB |
| Nominal provisioned capacity | 187 MiB |

The global destination reservations bound simultaneous admitted data much
more tightly. With 64 L2 credits per port, at most 288 × 64 × 128 B = 2.25 MiB
can be resident by default. Disabling the L2 cap leaves a 9 MiB reservation
bound. Thus the default workload cannot fill even one 32 MiB IO pool.
The 187 MiB total describes provisioning only.

This excludes descriptor storage, physical pipeline registers, source queues,
replay storage and ECC. Configurations can exceed a physical budget. At full
remote load, four stages each writing and reading 14.4 TB/s imply 115.2 TB/s
aggregate SRAM traffic before overhead. This calculation assumes no bypass.
At 400 Gb/s and 240 ns outstanding time, a full-rate 128 B flow needs at least
94 credits. Actual required windows depend on queueing and release points.

## Workload interpretation

Load is mean slot demand per active source. Incast uses ports 1 through fan,
targeting port 0. Remote incast targets the same port but selects senders
cyclically across IOs 1–3, advancing the local port after each group of three.
Its fan-in cannot exceed three times the number of ports per IO. Parity uses only IO 0 and unique remote even outputs.
Permutation rotates by one IO. Ring rotates by one port. Hotspot directs a
20% branch to port 0. MoE uses eight-cell bursts and a 25% branch to IO 0.
KV uses 32 cells. Gather uses one 64 B payload. Agentic uses 70% single
64 B transactions and 30% uniform four-to-sixteen-cell bursts. Memory uses
equal probabilities of a 64 B transaction and eight full slots. All cells
of a burst share a timestamp and one flow. A 64 B cell setting changes
burst byte counts. Compare byte rates carefully. These synthetic patterns
do not implement end-to-end workloads or request/response dependencies.

## Scope and next validation

The replay option injects a deterministic retry stall before admission.
With replay enabled, delay must be positive. A retry needs a new ingress
slot and successful capacity checks after the delay.
It does not implement ACK/NAK, corruption, replay buffers or link failover.
The model has eight VC indices but ordinary synthetic traffic uses VC0–5.
It offers no escape-path proof, minimum-bandwidth contract or protocol-specific
ordering beyond the stated flow. Credit transport has fixed delay and no
bandwidth cost. There is no endpoint memory service, multi-switch Clos,
RTL, package routing, measured power, or physical timing closure. A follow-up
system model needs explicit protocol rules, traces and target implementation data.
