# 288-Port Hybrid ESUN/UALink Switch
# Architecture & Microarchitecture Specification v2.0

---

## 1. Overview

A 288-port, 115.2 Tbps AI/ML scale-up switch supporting ESUN and UALink protocols
via static per-instance configuration. Designed for rack-scale inference deployments
as a memory backplane and for training workloads as a collective accelerator.

### Key Parameters

| Parameter | Value |
|---|---|
| Total ports | 288 logical |
| Port speed | 400 Gbps (2 × 224G SerDes lanes) |
| Aggregate bandwidth | 115.2 Tbps |
| Internal cell size | 128 bytes |
| Virtual channels | 8 (VC0–5 data, VC6 control, VC7 escape) |
| Latency target | ≤ 240 ns (uncongested, 128B packet) |
| Latency budget | ≤ 400 ns (light congestion) |
| Lossless model | CBFC with LLR (shared across both protocols) |
| Total SRAM | 256 MB (expandable to 512 MB) |
| Chiplets | 4 IO (5nm) + 2 Core (3nm), UCIe interconnect |
| Protocol mode | Static: ESUN/SUE-T **or** UALink **or** future transport (ATL, etc.) |

---

## 2. Chiplet Architecture

### 2.1 Physical Partitioning

![Physical Partitioning](diagrams/01_physical_partitioning.svg)

### 2.2 IO Chiplet (5nm) — 4 instances

Each IO chiplet handles 72 external ports (72 × 400G = 28.8 Tbps).

**Contains:**
- 144 SerDes lanes (72 ports × 2 lanes at 224G)
- 72 MAC engines
- Protocol parser block (ESUN AFH parser **or** UALink flit parser, selected at config)
- Cell segmentation and reassembly engines
- Ingress VOQ arrays
- CBFC credit counters (per link, per VC)
- LLR replay buffers (per egress link)
- Egress reassembly and framing
- UCIe PHY interfaces to both Core chiplets

**SRAM allocation per IO chiplet: 40 MB**
- Ingress VOQs: 32 MB
- LLR replay buffers: 6 MB
- Egress reassembly: 2 MB

**Total IO SRAM: 4 × 40 = 160 MB**

![IO Chiplet Internals](diagrams/03_io_chiplet_internals.svg)

### 2.3 Core Chiplet (3nm) — 2 instances

Each Core chiplet implements half of the buffered crossbar fabric.

**Contains:**
- UCIe PHY interfaces to all 4 IO chiplets
- B_in buffers (ingress from UCIe)
- Crossbar switch matrix (4×4 IO chiplet granularity)
- B_out buffers (egress to UCIe)
- iSLIP schedulers (S0 ingress grant, S2 egress grant)
- Credit managers for internal fabric flow control

**SRAM allocation per Core chiplet: 48 MB**
- B_in: 20 MB
- B_mid (crossbar transit): 8 MB
- B_out: 20 MB

**Total Core SRAM: 2 × 48 = 96 MB**

**Total switch SRAM: 160 + 96 = 256 MB**

![Core Chiplet Internals](diagrams/04_core_chiplet_internals.svg)

### 2.4 UCIe Interconnect

Each IO chiplet connects to both Core chiplets. Bandwidth per UCIe link:

- Required: 28.8 Tbps per IO chiplet (worst case: all traffic transits core)
- Split across 2 Core chiplets: 14.4 Tbps per IO-to-Core link
- UCIe Advanced Package: 32 GT/s × 64 lanes × 16 modules = ~32 Tbps per direction
- Headroom: ~2.2× overprovisioned

---

## 3. Packaging

### 3.1 Package Technology: TSMC CoWoS-L

The 6-chiplet switch uses TSMC CoWoS-L (Local Silicon Interconnect) packaging
with an organic RDL interposer and embedded LSI bridges at each chiplet-to-chiplet
interface. Intel EMIB is the qualified fallback for dual-source supply resilience.

| Parameter | Value |
|---|---|
| Package technology | CoWoS-L (RDL interposer + LSI bridges) |
| Package body | ~80 × 90 mm |
| Substrate | Organic (multi-layer, high-density) |
| LSI bridges | 8 (one per IO↔Core interface) |
| Bridge dimensions | ~4 × 8 mm each |
| External I/O | Electrical: 576 SerDes lanes (224G) to package balls |
| Optical | Standard pluggable (QSFP-DD / OSFP at board level) |
| Power delivery | Through organic substrate PDN |
| Thermal | Lid + heat sink, ≤500 W TDP |
| Fallback packaging | Intel EMIB (same UCIe-A bump map) |

### 3.2 UCIe-A Interconnect

All IO↔Core links use UCIe-A (Advanced Package) with forwarded clock,
single-ended, DDR signaling.

| Parameter | Value |
|---|---|
| UCIe version | 2.0 (32 GT/s), PHY designed for 3.0 (64 GT/s) upgrade |
| Lanes per module | 64 (UCIe-A) |
| Bandwidth per module | 64 × 32 Gbps = 2.048 Tbps |
| Modules per IO↔Core link | 7 (= 14.3 Tbps, ~2.0× overprovisioned vs line rate) |
| Total modules | 8 links × 7 modules = 56 modules |
| Bump pitch | 45 µm |
| Power per bit | ~0.5 pJ/bit |
| Total UCIe power | 8 links × 14.3 Tbps × 0.5 pJ/bit ≈ 57 W |
| Beachfront per module | ~1.2 mm |
| Beachfront per link | 7 × 1.2 = ~8.4 mm |

**Upgrade path:** At UCIe 3.0 (64 GT/s), each module delivers 4.096 Tbps.
Only 4 modules per link needed (28 total), halving beachfront and UCIe power.
PHY designed with 64 GT/s analog front-end; firmware update enables higher speed.

### 3.3 Package Floor Plan

![Package Floor Plan](diagrams/07_package_floorplan.svg)

**Layout rationale:**
- Core chiplets are centered to minimize worst-case UCIe trace length to any IO chiplet
- IO chiplets are placed on the four sides, with external SerDes facing outward
  toward package ball field
- LSI bridges sit at each IO↔Core boundary (8 total)
- Power/ground ball field underneath and between chiplets on organic substrate
- No HBM stacks (memory is external, accessed via scale-up ports)
- Package balls on bottom: SerDes breakout + power + management I/O

### 3.4 Supply Strategy

CoWoS capacity is constrained through 2027. Mitigation:

1. **Primary:** TSMC CoWoS-L via OSAT partner (Amkor or ASE/SPIL).
   Our 6-chiplet design without HBM is lower complexity than GPU packages,
   well within OSAT capability for outsourced CoWoS-L.
2. **Fallback:** Intel EMIB. UCIe-A bump map is packaging-substrate agnostic.
   Same chiplets, same electrical interface, different substrate vendor.
3. **Timing:** Engage packaging partner 18–24 months before production.
   Sign capacity reservation at design start.
4. **Future (next generation):** Evaluate silicon photonics integration
   (CPO engines at package periphery) for scale-up optical interconnect.
   CoWoS-L package is extensible to accommodate photonic chiplets.

---

## 4. Packet/Flit Processing Pipeline

### 4.1 Protocol Parser Block

Statically configured at deployment. One of:

**ESUN Mode:**
- Parse AI Fabric Header (AFH): ~10 bytes
- Extract: destination ID, VC, ordering hints, traffic class
- Variable packet size (64B–2048B)
- Segment into 128B cells, last cell padded
- Cell header: {dst_port[8:0], vc[2:0], cell_seq[3:0], eop, sop, pad_len[6:0]}

**UALink Mode:**
- Parse 640B Data Link flit (contains packed transaction-layer flits)
- Unpack TL flits (64B each, up to 10 per DL flit)
- Each TL flit → 1 cell (128B, 64B payload + 64B pad/metadata)
- Alternatively: 2 TL flits → 1 cell (128B, 2×64B packed) for efficiency
- Extract: destination ID from TL flit header, VC mapping, ordering tag
- Cell header: same format as ESUN mode

**Key design choice:** Both modes produce identical 128B cells with unified cell headers.
Everything downstream of the parser is protocol-agnostic.

### 4.2 Cell Segmentation

| Source | Cell Count | Padding |
|---|---|---|
| ESUN 128B packet | 1 cell | 0 bytes (aligned) |
| ESUN 256B packet | 2 cells | 0 bytes |
| ESUN 1024B packet | 8 cells | 0 bytes |
| UALink 64B TL flit | 1 cell | 64 bytes (or pack 2 per cell) |
| UALink 640B DL flit | 5 cells | 0 bytes (5 × 128B) |

---

## 5. Ingress Pipeline (IO Chiplet)

### 5.1 Ingress VOQ Organization

Each IO chiplet maintains Virtual Output Queues indexed by:

**VOQ[DestGroup][VC]**

- DestGroup: 4 groups (one per IO chiplet, including local)
  - Local (same IO chiplet): switched without traversing core
  - Remote IO_0, IO_1, IO_2, IO_3: via Core chiplets
- VC: 8 virtual channels
- Total VOQ count per IO chiplet: 4 × 8 = 32 queues
- Per-queue depth (32 MB / 32 queues): 1 MB = 8,192 cells

![VOQ Organization](diagrams/06_voq_organization.svg)

### 5.2 CBFC Credit Management

**Two-level credit scheme:**

**Level 1 — Per-(dst_io, vc) fabric credits:**
Controls IO↔Core flow. Prevents internal fabric overcommitment.
- 4 dst_io × 8 VCs = 32 credit counters per IO chiplet
- 1 credit = 1 cell (128B)
- Default depth: 256 credits per (dst_io, vc) — programmable 64–1024
- Credit decrement: on cell transfer to Core chiplet
- Credit increment: on cell dequeue at destination IO chiplet egress

**Level 2 — Per-destination-port credits:**
Controls admission at switch boundary. Prevents any single hot port from
consuming unbounded fabric resources.
- 288 credit counters per switch (one per destination port)
- Default depth: 64 credits per port — programmable 32–256
- Credit decrement: on cell admission to switch (before VOQ enqueue)
- Credit increment: on cell exit from egress port
- If credit exhausted: cell rejected at ingress (backpressure to source)

**Sizing rationale:** Pipeline RTT ≈ 160 ns. At 400G, BDP = 160/2.56 ≈ 63 cells.
64 credits per port sustains line rate. Under N:1 incast, limits total in-fabric
cells for the victim port to 64, regardless of fan-in.

**VC7 credits:** VC7 credits are never blocked by VC0–6 (escape channel guarantee).
Buffer space for VC7 is statically reserved and cannot be borrowed.

![Two-Level Credit Flow](diagrams/05_credit_flow.svg)

### 5.3 LLR (Link-Layer Retry)

Per egress link:
- Replay buffer depth: 128 cells (16 KB) per link
- Covers ~640 ns of wire time at 200G net rate
- Acknowledgment: CRC-based, per-cell or per-group
- On error: replay from last good ACK point
- Shared mechanism for both ESUN and UALink modes

---

## 6. Switching Pipeline (IO → Core → IO)

![End-to-End Cell Pipeline](diagrams/02_cell_pipeline.svg)

### 6.1 Stage S0: IO → Core (Ingress Scheduling)

**Scheduler:** iSLIP (iterative round-robin matching)
- Inputs: VOQs from IO chiplet (requests to DestGroups)
- Outputs: UCIe links to Core chiplets
- Credit-gated: only schedule if downstream Core B_in has space
- Grant: 1 cell per cycle per IO→Core link
- Iterations: 4 (convergence in log(N) iterations for N=4)

**Routing decision:**
- Deterministic: packet pinned to CoreID based on hash(dst_port)
- CoreID = dst_port[0] (simple bit selection, balances across 2 cores)
- All cells of a packet go to the same Core (no reordering)

**Latency: ~20 ns (scheduler) + ~40 ns (UCIe transfer) = 60 ns**

### 6.2 Stage S1: Core Buffering

**B_in (20 MB per Core chiplet):**
- Organized as: VOQ[src_IO_chiplet][dst_IO_chiplet][VC]
- 4 src × 4 dst × 8 VC = 128 queues per Core
- Per-queue: ~160 KB = 1,280 cells

**Crossbar:**
- 4×4 non-blocking (src IO chiplet → dst IO chiplet)
- Cell-level switching: 1 cell per crossbar port per cycle
- Internal credit flow control between B_in and B_out

**B_out (20 MB per Core chiplet):**
- Organized as: queue[dst_IO_chiplet][VC]
- 4 dst × 8 VC = 32 queues per Core
- Per-queue: ~640 KB = 5,120 cells

**Latency: ~60 ns (scheduling + crossbar transit + buffering)**

### 6.3 Stage S2: Core → IO (Egress Scheduling)

**Scheduler:** iSLIP baseline, optional DRRM (Dual Round-Robin Matching)
- Inputs: B_out queues
- Outputs: UCIe links to destination IO chiplets
- Credit-gated: only schedule if downstream IO egress has space
- Grant: 1 cell per cycle per Core→IO link

**Latency: ~20 ns (scheduler) + ~40 ns (UCIe transfer) = 60 ns**

### 6.4 Stage S3: IO Egress

**Cell reassembly:**
- Collect cells belonging to the same packet/flit (using sop/eop markers)
- Reframe into ESUN AFH packet or UALink DL flit
- Strip internal cell headers, restore protocol framing

**Egress queue:**
- Minimal: ~2 MB per IO chiplet
- CBFC enforced: do not transmit without downstream credit
- Credit return sent upstream when cell is dequeued

**Latency: ~40 ns (reassembly + SerDes)**

### 6.5 Total Latency Budget

| Stage | Duration |
|---|---|
| Ingress parse + enqueue | 20 ns |
| S0 scheduler + IO→Core UCIe | 60 ns |
| S1 Core buffering + crossbar | 60 ns |
| S2 scheduler + Core→IO UCIe | 60 ns |
| S3 Egress reassembly + SerDes | 40 ns |
| **Total (uncongested)** | **240 ns** |

---

## 7. Virtual Channels

| VC | Purpose | Scheduling Priority |
|---|---|---|
| VC0 | Bulk data (collectives, tensor transfers) | Normal |
| VC1 | Bulk data (second traffic class) | Normal |
| VC2 | KV-cache transfers | Normal |
| VC3 | Atomic operations (RL reward updates) | Normal |
| VC4 | Reserved / future | Normal |
| VC5 | Reserved / future | Normal |
| VC6 | Control plane (credit returns, management) | Elevated |
| VC7 | Escape / deadlock-breaking | Highest (never blocked) |

**VC7 guarantee:** VC7 cells are never blocked by VC0–6 congestion.
Buffer space for VC7 is statically reserved and cannot be borrowed.

**Future enhancement (v2.1):** Deficit-and-delay scheduler overlay for programmable
minimum bandwidth guarantees per VC. Ensures tool-call traffic (VC3/VC6) gets
guaranteed service even under heavy bulk transfer load.

---

## 8. Deadlock Avoidance

**Mechanism:** Escape channel (VC7) + routing constraints

- All normal traffic uses VC0–6
- If a VC0–6 queue is blocked beyond a programmable threshold (default: 1,024 cycles),
  the head cell is rerouted to VC7
- VC7 uses a separate, statically allocated buffer pool
- VC7 routing is restricted to shortest-path (no adaptive detours)
- Guarantees: VC7 always makes forward progress

**Verification requirement:** Formal proof that no circular dependency exists
in the credit graph when VC7 is excluded from blocking.

---

## 9. Ordering Rules

- **Packet pinning:** All cells of a single packet/flit are pinned to the same CoreID.
  No reordering within a packet across Core chiplets.
- **Per-VC ordering:** Within a VC, cells from the same source to the same destination
  are delivered in order.
- **Cross-VC:** No ordering guarantee across VCs (by design — enables independent progress).
- **UALink mode:** Ordering maintained per source-destination pair within a VC,
  matching UALink spec requirement for memory consistency.

---

## 10. Local Switching (Same IO Chiplet)

When source and destination ports are on the same IO chiplet:
- Cells bypass the Core chiplets entirely
- Local crossbar within IO chiplet: 72×72 at cell granularity
- Latency: ~80 ns (parse + local switch + egress)
- Reduces Core chiplet load by ~25% (assuming uniform traffic)

---

## 11. Power Estimation

| Component | Estimated Power |
|---|---|
| SerDes (576 lanes × 224G) | ~200 W |
| IO chiplet logic (4 × MAC/parser/VOQ) | ~80 W |
| Core chiplet logic (2 × crossbar/scheduler) | ~60 W |
| SRAM (256 MB total) | ~40 W |
| UCIe PHY | ~30 W |
| I/O and misc | ~20 W |
| **Total** | **~430 W** |

Target: ≤ 450 W with active cooling, ≤ 500 W thermal budget.

---

## 12. Programmability

The following parameters are software-configurable at deployment or runtime:

**At deployment (static):**
- Protocol mode: ESUN / UALink / ATL / custom
- Port speed: 400G (2×224G) or 200G (1×224G, higher port count mode)
- VC-to-traffic-class mapping

**At runtime (dynamic):**
- Per-(link, VC) credit allocation
- VC7 escalation threshold (cycles before escape reroute)
- Future: deficit-and-delay scheduler weights per VC

---

## 13. Verification Requirements

1. **No buffer overflow:** Under any admissible traffic pattern, no cell is dropped.
   CBFC credits must prevent overcommitment.
2. **No deadlock:** Formal proof that VC7 escape channel guarantees forward progress.
3. **Bounded tail latency:** Under 50% load, P99 latency ≤ 400 ns.
   Under 80% load, P99 latency ≤ 1,000 ns.
4. **Ordering correctness:** Per-VC, per-src-dst ordering preserved end-to-end.
5. **Credit conservation:** Credits are neither created nor destroyed — sum invariant.
6. **LLR correctness:** No silent data corruption. All bit errors detected and replayed.

---

## 14. Simulation Model Requirements

The Python simulation model shall:

1. Model all 4 IO chiplets and 2 Core chiplets at cycle granularity
2. Implement iSLIP scheduling at S0 and S2
3. Track per-cell latency through the full pipeline
4. Implement CBFC credit flow (decrement/increment)
5. Support traffic generators:
   - Uniform random
   - Worst-case incast (N:1)
   - Bursty/agentic (Pareto-distributed message sizes, Poisson arrival)
6. Collect statistics:
   - Throughput (cells/cycle, Gbps)
   - Latency histogram (min, mean, P50, P95, P99, max)
   - Buffer occupancy per VOQ
   - Credit utilization
7. Validate:
   - No cell loss under lossless CBFC
   - Latency targets met under specified load
   - VC7 forward progress under adversarial traffic
