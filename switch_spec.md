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
| Virtual channels | 8 (VC0–5 data, VC6 control, VC7 management) |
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

## 4. Protocol Headers and Cell Format

### 4.1 Supported Protocols

The switch supports exactly two ingress protocol formats, statically configured
per switch instance at deployment:

| Protocol | Header type | Organization |
|---|---|---|
| ESUN / SUE-T | AI Fabric Header Gen 2 (AFH-G2) | OCP |
| UALink | Transaction Layer (TL) flit | UALink Consortium |

Both protocols carry their own sequencing, addressing, and traffic class fields.
The parser extracts these into a common internal cell header. No other protocol
formats are accepted; unrecognized frames are dropped at ingress.

### 4.2 ESUN — AI Fabric Header Gen 2

AFH Gen 2 replaces the standard 14-byte Ethernet header with a compressed
6-byte header optimized for scale-up. It carries 16-bit XPU addresses,
a virtual channel, and traffic class. The packet payload following the AFH
contains SUE-T PDUs (packed transactions).

**AFH Gen 2 wire format (6 bytes):**

```
Byte   0       1       2       3       4       5
    +-------+-------+-------+-------+-------+-------+
    | dst_xpu[15:0] | src_xpu[15:0] |TC |VC |Rsvd/Seq|
    +-------+-------+-------+-------+-------+-------+
```

| Field | Bits | Width | Description |
|---|---|---|---|
| dst_xpu | [47:32] | 16 bits | Destination XPU identifier (0–65535) |
| src_xpu | [31:16] | 16 bits | Source XPU identifier |
| tc | [15:12] | 4 bits | Traffic class (maps to DSCP-like priority) |
| vc | [11:9] | 3 bits | Virtual channel (0–7) |
| seq | [8:0] | 9 bits | Per-(src, dst, VC) sequence number (mod 512) |

**Notes:**
- dst_xpu maps to a physical switch port via a forwarding table (1024-entry SRAM, indexed by dst_xpu[9:0])
- seq is set by the source XPU's SUE-T transport layer for multi-path reordering
- The AFH does not carry a length field — packet length is determined from the Ethernet FCS boundary
- Variable packet size: 64B to 1024B payload (SUE Lite may pack up to 1KB)

**ESUN packet structure:**

```
+--------+---------------------------+-----+
| AFH-G2 |   SUE-T PDU (payload)     | CRC |
| 6 bytes|   64B – 1024B             | 4B  |
+--------+---------------------------+-----+
```

### 4.3 UALink — Transaction Layer Flit

UALink uses fixed-size flits at both the Transaction Layer (TL) and Data Link
Layer (DL). The DL flit (640B) packs up to 10 TL flits (64B each). Our switch
parses at the TL flit level — the DL layer is terminated at ingress MAC.

**TL flit structure (64 bytes):**

```
Byte  0       1       2       3
   +-------+-------+-------+-------+
   |opcode | flags |  vc   |  tag  |      Control half-flit
   +-------+-------+-------+-------+      (first 32 bytes)
   |     dst_acc_id[9:0]   | rsvd  |
   +-------+-------+-------+-------+
   |     src_acc_id[9:0]   | rsvd  |
   +-------+-------+-------+-------+
   |        address[56:0]          |
   +-------+-------+-------+-------+
   |    seq[15:0]   |  length     |
   +-------+-------+-------+-------+
   |        reserved / vendor      |
   +-------+-------+-------+-------+
                  ...
   +-------------------------------+
   |     Data half-flit            |      Data half-flit
   |     (32 bytes, if present)    |      (last 32 bytes)
   +-------------------------------+
```

| Field | Width | Description |
|---|---|---|
| opcode | 8 bits | Operation: read, write, atomic, completion, vendor-defined |
| flags | 8 bits | Ordering, poison, security bits |
| vc | 4 bits | Virtual channel (0–15, mapped to our 0–7) |
| tag | 12 bits | Per-port transaction tag for request/completion matching |
| dst_acc_id | 10 bits | Destination accelerator ID (0–1023) |
| src_acc_id | 10 bits | Source accelerator ID |
| address | 57 bits | Physical address in destination accelerator memory space |
| seq | 16 bits | Per-(src, dst, VC) sequence number (mod 65536) |
| length | 8 bits | Payload length in 64B units |

**Notes:**
- dst_acc_id maps to a physical switch port (1024-entry table, same as ESUN)
- Requests are ordered per (src, dst, VC); completions are unordered per spec
- The switch does not interpret opcode, address, tag, or data — only routing
  fields (dst_acc_id, src_acc_id, vc, seq) are consumed by the parser
- DL flit CRC is verified and stripped at MAC; TL flits arrive CRC-clean

**DL flit packing:**

```
+----------------------------------------------------+
| DL header | TL flit 0 | TL flit 1 | ... | TL flit 9 | DL CRC |
|   (MAC)   |   64B     |   64B     |     |   64B     |        |
+----------------------------------------------------+
          640B total (10 × 64B TL flits)
```

### 4.4 Parser Logic

The parser is a hardened block in each IO chiplet, statically configured at
deployment for either ESUN or UALink mode. It performs:

**ESUN mode:**
1. Identify AFH-G2 by EtherType in preamble (2-byte marker before AFH)
2. Extract dst_xpu, src_xpu, vc, tc, seq from AFH-G2 (6 bytes)
3. Look up dst_xpu → dst_port via forwarding table
4. Pass payload to cellifier

**UALink mode:**
1. DL flit received and CRC-verified at MAC
2. Unpack DL flit into individual TL flits (up to 10 per DL flit)
3. For each TL flit: extract dst_acc_id, src_acc_id, vc, seq, opcode
4. Map UALink vc[3:0] → internal vc[2:0] (programmable mapping table)
5. Look up dst_acc_id → dst_port via forwarding table
6. Pass TL flit to cellifier

**Forwarding table:** Single 1024-entry SRAM, indexed by 10-bit destination
ID (dst_xpu[9:0] for ESUN, dst_acc_id[9:0] for UALink). Each entry contains
the 9-bit physical port number. Populated by management plane at startup.

### 4.5 Common Cell Header

Both protocol parsers produce a unified 8-byte cell header prepended to
each 128B cell. Everything downstream of the parser — VOQs, schedulers,
crossbar, credit managers, egress — operates exclusively on this header.

**Cell header format (8 bytes / 64 bits):**

```
Bit   63      54  53    51  50  49   46  45   44  43      28  27           12  11    0
   +----------+--------+---+------+---+---+----------+---------------+----------+
   | dst_port | vc     |sop| cell |eop|ord|  src_port |    pkt_seq    | pad_len  |
   |  [9 bits]| [3 bits]|   | _seq |   |   |  [9 bits] |   [16 bits]  | [12 bits]|
   +----------+--------+---+------+---+---+----------+---------------+----------+
```

| Field | Bits | Width | Description |
|---|---|---|---|
| dst_port | [63:55] | 9 | Destination port (0–287). From forwarding table lookup. |
| vc | [54:52] | 3 | Virtual channel (0–7). Directly from protocol header. |
| sop | [51] | 1 | Start-of-packet. Set on first cell of a packet/flit. |
| cell_seq | [50:47] | 4 | Cell sequence within packet (0–15). For multi-cell reassembly. |
| eop | [46] | 1 | End-of-packet. Set on last cell of a packet/flit. |
| ord | [45:44] | 2 | Ordering mode: 00=strict, 01=relaxed, 10=unordered (completions). |
| src_port | [43:35] | 9 | Source port (0–287). For credit return routing. |
| pkt_seq | [34:19] | 16 | Packet sequence number. Copied from protocol header. ESUN: zero-extended from 9-bit AFH seq. UALink: 16-bit TL seq. Carried transparently — switch does not consume or modify. |
| pad_len | [18:7] | 12 | Padding bytes in last cell (0–127). Only meaningful when eop=1. |
| reserved | [6:0] | 7 | Reserved for future use (debug, vendor-defined). |

**Ordering mode mapping:**

| Protocol | Traffic type | ord value |
|---|---|---|
| ESUN | All traffic (strict VCs) | 00 (strict) |
| ESUN | Bulk data (relaxed VCs) | 01 (relaxed) |
| UALink | Requests (read/write/atomic) | 00 (strict) |
| UALink | Completions | 10 (unordered) |

**Key invariants:**
- pkt_seq is never modified by the switch. It enters at ingress, traverses the
  fabric, and exits at egress bit-identical. The destination XPU uses it for
  reordering.
- For a single-cell packet (e.g., 64B ESUN or single TL flit): sop=1, eop=1,
  cell_seq=0.
- For a multi-cell packet (e.g., 1024B ESUN = 8 cells): first cell has sop=1,
  cell_seq=0. Last cell has eop=1, cell_seq=7, pad_len set if needed.
  Intermediate cells have sop=0, eop=0.
- All cells of a packet share the same dst_port, vc, src_port, pkt_seq, and ord.
  They are pinned to the same CoreID for in-order delivery.

### 4.6 Cellification

The cellifier segments protocol payloads into 128-byte cells and prepends
the cell header.

| Source | Cell Count | Padding |
|---|---|---|
| ESUN 64B payload | 1 cell | 64 bytes |
| ESUN 128B payload | 1 cell | 0 bytes |
| ESUN 256B payload | 2 cells | 0 bytes |
| ESUN 512B payload | 4 cells | 0 bytes |
| ESUN 1024B payload | 8 cells | 0 bytes |
| UALink single TL flit (64B) | 1 cell | 64 bytes (or pack 2 per cell) |
| UALink DL flit (10 × 64B) | 5 cells | 0 bytes (2 TL flits per 128B cell) |

**Efficient packing:** In UALink mode, the cellifier packs 2 TL flits (2 × 64B)
into a single 128B cell when both flits share the same (dst_port, vc). This
halves cell count and doubles effective fabric throughput for UALink traffic.
When flits have different destinations, they are cellified individually with
64B padding.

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

**VC7 credits:** VC7 management traffic uses the same credit scheme as other VCs.
VC7 has a small guaranteed buffer allocation (4 cells per dst_io per IO chiplet)
to ensure management packets are never blocked by data plane congestion.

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
| VC6 | Control plane (telemetry, buffer occupancy reports) | Elevated |
| VC7 | Management (Caliptra, link control, FW config) | Highest (strict priority) |

### 7.1 VC7 — Management Channel

VC7 is a high-priority management virtual channel, **not** a deadlock escape
channel. Deadlock escape is unnecessary in this architecture because:

1. **Single-hop fabric.** No packet transits more than one switch. No routing
   cycles can form.
2. **VOQ isolation.** Each (dst_io, vc) has independent buffer and credit
   resources. Congestion on one flow cannot block another.
3. **Per-VC credit independence.** No VC can borrow or consume another VC's
   buffer space. No cross-VC resource dependency exists.

These three properties make deadlock structurally impossible. No escalation
mechanism, restricted routing, or formal escape-channel proof is required.

**VC7 purpose:** Carries management plane traffic originated by the Caliptra
RISC-V subsystem and inter-chiplet control messages:
- Forwarding table updates
- Credit depth reconfiguration
- Telemetry collection commands
- UCIe link training coordination
- Error reporting and fault isolation
- Firmware download and boot coordination

**VC7 scheduling:** Strict priority over VC0–6. When VC7 has cells waiting,
the S0 and S2 schedulers serve VC7 before considering any other VC.
Management traffic is low-bandwidth (typically <1 Gbps aggregate), so this
priority does not starve data VCs in practice.

**VC7 buffer:** Small guaranteed allocation — 4 cells per (dst_io) per IO
chiplet (= 4 × 4 × 4 = 64 cells = 8 KB total). Not statically isolated;
can borrow from the shared pool when other VCs are idle. Sufficient for
all management operations, which are small packets (<128B each).

**Future enhancement (v2.1):** Deficit-and-delay scheduler overlay for
programmable minimum bandwidth guarantees per VC. Ensures tool-call traffic
(VC3/VC6) gets guaranteed service even under heavy bulk transfer load.

---

## 8. Deadlock Freedom

**Claim:** The switch is deadlock-free by construction, without any escape
channel or special mechanism.

**Proof sketch:**

Deadlock requires a circular wait: resource A waits for resource B, resource B
waits for resource A. In our switch, every cell's resource dependency chain is
strictly linear and acyclic:

```
ingress port → VOQ[dst_io][vc] → Core B_in[src_io][dst_io][vc]
  → crossbar → B_out[dst_io][vc] → egress queue → egress port
```

At each stage, the cell holds exactly one resource and waits for exactly one
downstream resource. No cell ever holds a downstream resource while waiting
for an upstream one. No cell ever recirculates. The dependency graph is a DAG
(directed acyclic graph) with no cycles.

Additionally, all per-VC resources are independent — VC0 buffers and credits
cannot be consumed by VC1 traffic. This eliminates any cross-VC dependency.

**Sufficient conditions (all hold):**

| Condition | Status |
|---|---|
| Single-hop (no multi-switch routing cycles) | Yes |
| VOQ per (dst_group, vc) — no HOL blocking | Yes |
| Per-VC credit isolation — no cross-VC dependency | Yes |
| No adaptive routing — deterministic path per packet | Yes |
| No recirculation — cells traverse fabric exactly once | Yes |
| Request/response on separate VCs — no protocol-level cycle | Yes (by VC mapping) |

**Verification:** Formal proof of deadlock freedom is reduced to verifying
the five conditions above hold in the implementation. No complex escape-channel
analysis required.

---

## 9. Ordering Model

### 9.1 Scope

This section defines ordering guarantees at three levels: within a packet
(cell ordering), within a single switch (per-VC FIFO), and across a multi-switch
fabric (endpoint-driven reordering). The switch does not perform path selection
or packet spraying — those decisions belong to the source XPU. The switch
provides the ordering contract and telemetry that endpoints need to make
good spraying decisions and perform correct reordering.

### 9.2 Intra-Packet Ordering (Switch Guarantee)

All cells belonging to a single packet/flit are pinned to the same CoreID
and travel the same internal path. Cell sequence within a packet is preserved
end-to-end through the switch. Egress reassembly uses {sop, eop, cell_seq}
markers to reconstruct the original packet. This is unconditional — no
endpoint involvement required.

### 9.3 Single-Switch Ordering (Switch Guarantee)

Within a single switch instance, for a given (src_port, dst_port, VC) tuple:
- Packets are delivered in the order they were admitted
- VOQs are strict FIFO per (dst_io, vc)
- Crossbar does not reorder within a VC
- Egress drains in arrival order per (src_port, vc)

No ordering guarantee exists across VCs. VC0 and VC1 packets between the
same (src, dst) may be delivered in any relative order. This is by design —
independent VC progress prevents head-of-line blocking across traffic classes.

### 9.4 Multi-Switch Ordering (Endpoint Responsibility)

In a multi-switch fabric (2, 4, or 8 switches forming a multi-plane topology),
the source XPU may spray packets across different switches for load balancing.
Each switch preserves per-VC order independently, but inter-switch arrival
order at the destination is not guaranteed.

**The switch does not select paths or perform spraying.** Path selection is
performed by the source XPU (or its NIC). The switch forwards packets
deterministically based on the destination port in the cell header.

**Reordering contract:**

| Responsibility | Owner |
|---|---|
| Path selection / spray decision | Source XPU |
| Per-VC order within a single switch | Switch (guaranteed) |
| Intra-packet cell order | Switch (guaranteed) |
| Inter-switch packet reordering | Destination XPU |
| Sequence number generation | Source XPU |
| Buffer occupancy telemetry | Switch (provided) |

### 9.5 Sequence Number

For multi-switch deployments, the source XPU stamps each packet with a
sequence number before transmission. The switch carries this field
transparently — it does not generate, modify, or consume it.

**Sequence number field (in protocol header, not cell header):**
- Width: 16 bits (wraps at 65,536)
- Scope: per (src_xpu, dst_xpu, VC)
- Granularity: per packet (not per cell — cells inherit parent packet's seqnum)
- Set by: source XPU
- Consumed by: destination XPU reorder logic

The switch treats the sequence number as opaque payload. It is preserved
through cellification, crossbar transit, and reassembly without modification.

### 9.6 Per-VC Ordering Modes

The ordering mode is a system-level convention between endpoints. The switch
behavior is identical regardless — strict per-VC FIFO internally, transparent
sequence number forwarding. The difference is in how endpoints use the paths.

**Strict-order VCs (recommended: VC3, VC6, VC7):**
Atomics, control, and management traffic. Source XPU pins all packets for a given
(src, dst, VC) to a single switch (hash-based or static mapping). No reordering
needed at destination. Simplest, lowest latency, required for memory consistency
on atomic operations.

**Relaxed-order VCs (recommended: VC0, VC1, VC2):**
Bulk data, tensor transfers, KV-cache. Source XPU may spray packets across
multiple switches. Destination XPU uses sequence numbers to reorder before
delivery to consumer. Enables full fabric load balancing.

**VC4, VC5 (reserved):** Ordering mode TBD by deployment. May be assigned
strict or relaxed depending on workload requirements.

### 9.7 Buffer Occupancy Reporting

The switch provides per-VC buffer occupancy information to endpoints,
enabling intelligent spray decisions. Source XPUs can avoid switches with
congested paths.

**Reported telemetry (via VC6 control packets):**

| Field | Description | Update rate |
|---|---|---|
| egress_port_occupancy[port][vc] | Cells queued at egress for this (port, vc) | Periodic (programmable, default 1 µs) |
| voq_occupancy[dst_io][vc] | Cells in ingress VOQ for this destination group | Periodic |
| port_credit_available[port] | L2 per-port credits remaining | On-change (piggyback on credit returns) |
| congestion_flag[port] | Binary: port is backpressured (credits < threshold) | On-change |

**Delivery mechanism:** Telemetry is encapsulated in VC6 control packets and
sent to the management address of each connected XPU. The reporting interval
is programmable (default 1 µs). On-change fields (credit availability,
congestion flags) may be piggybacked on normal credit return messages for
lower latency.

**XPU use:** The source XPU maintains a per-switch congestion map built from
these reports. Spray logic avoids switches reporting congestion on the target
VC. The specific spray algorithm (round-robin, weighted, adaptive) is an
XPU implementation choice — the switch is not prescriptive.

### 9.8 Reorder Buffer Contract

The switch does not contain a reorder buffer. The destination XPU is
responsible for reordering packets that arrive out of sequence due to
multi-switch spraying. The switch defines the following contract to bound
the reorder buffer requirements:

**Switch-side guarantees:**
- Maximum single-switch latency (uncongested): 240 ns
- Maximum single-switch latency (congested, P99): 1,000 ns
- All packets on a given VC exit the switch in admission order
- Sequence numbers are carried transparently and without modification

**Implications for XPU reorder buffer sizing:**
- Path differential: maximum latency difference between fastest and slowest
  switch in the fabric. With identical switches and symmetric topology,
  expected differential is <200 ns uncongested, <1,000 ns under load.
- At 400G per port, 1,000 ns differential ≈ 50 KB ≈ 390 cells in flight
  per (src, dst, VC) flow
- XPU should size its shared reorder buffer based on the number of active
  flows and expected path differential
- Reordering granularity: **per packet** (not per cell — cells within a
  packet always arrive in order from a single switch)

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

## 12. Clocking, Datapath Width, and Internal Speedup

### 12.1 Throughput Requirement

Each IO chiplet must sustain 28.8 Tbps (72 ports × 400G). In the worst case,
all traffic is remote and must cross UCIe links to the Core chiplets, split
across 2 cores: 14.4 Tbps per IO→Core link. Each Core crossbar input port
must sustain 14.4 Tbps.

At the cell level: 14,400 Gbps ÷ 1,024 bits/cell = 14.06 Gcells/sec per port.

### 12.2 Datapath Width

No digital logic runs at 14 GHz. The solution is a wide datapath at a moderate
clock frequency. Rounding to 16 cells/cycle (next power of 2):

| Core clock | Cells/cycle/port | Datapath width per port | Throughput per port |
|---|---|---|---|
| 1.0 GHz | 16 | 16 × 128B = 2,048B = 16,384 bits | 16.384 Tbps |
| 1.2 GHz | 12 | 12 × 128B = 1,536B = 12,288 bits | 14.746 Tbps |
| 1.5 GHz | 10 | 10 × 128B = 1,280B = 10,240 bits | 15.360 Tbps |

**Design choice: 1.0 GHz core clock, 16-cell-wide datapath.**

Rationale: 1.0 GHz is conservative for 3nm SRAM-heavy logic, gives generous
timing closure margin, and is proven in production switch ASICs. The 16-cell
width is a natural power-of-2 granularity for addressing and scheduling.

The crossbar at the Core chiplet is 4 input ports × 4 output ports. Each
port moves 16 cells per cycle. Total crossbar throughput:
4 ports × 16 cells × 128B × 8 bits × 1.0 GHz = **65.536 Tbps per Core chiplet.**
Two Core chiplets: **131 Tbps aggregate fabric throughput.**

### 12.3 Internal Speedup

Internal speedup is the ratio of fabric throughput to aggregate line rate.
Our line rate is 115.2 Tbps. Each Core chiplet provides 65.5 Tbps, but each
port only needs 14.4 Tbps, and we deliver 16.4 Tbps:

**Speedup = 16.384 / 14.4 = 1.14×**

This ~14% implicit speedup arises naturally from rounding 14.06 cells/cycle
to 16. It is not an explicit design parameter but a consequence of datapath
granularity. No additional speedup is required because:

- **VOQ + iSLIP achieves 100% throughput** for uniform traffic at 1× speed.
  VOQs absorb input contention that would otherwise require speedup.
- **The 14% headroom absorbs real-world losses:** scheduling inefficiency
  under non-uniform traffic (iSLIP doesn't find a perfect matching every
  cycle), cell header tax (8B header on 128B cell = 6.25% overhead),
  pipeline bubbles from CDC crossings and SRAM access latency, and LLR
  replay bandwidth when link errors trigger retransmission.
- **No output queuing required.** Classical output-queued switches need N×
  speedup (288× for our port count — impossible). VOQ + crossbar eliminates
  this requirement entirely.

### 12.4 IO Chiplet Datapath

The IO chiplet runs at the same 1.0 GHz clock. Each of its 72 ports
operates at 400G = 100 Gcells/sec per port (at 128B cells, after header
removal). The MAC block aggregates SerDes lanes into a wide internal bus.

**Per-port ingress pipeline width:**
- 400G ÷ 1.0 GHz = 400 bits/cycle = 50 bytes/cycle per port
- 72 ports × 50 B/cycle = 3,600 B/cycle aggregate ingress bandwidth
- This matches the 16 × 128B = 2,048 B/cycle UCIe output to each Core
  (72 ports split across 4 dst_io groups, ~18 ports per group on average)

The IO chiplet local crossbar (for same-chiplet switching) is 72 ports wide
but only needs to sustain the fraction of traffic that stays local (~25%
under uniform traffic).

### 12.5 Scheduler Rate

The S0 and S2 iSLIP schedulers at each Core chiplet produce grant vectors
at 1.0 GHz. Each cycle, the scheduler selects up to 16 cells per input port
× 4 input ports = 64 cell grants per Core chiplet per cycle. iSLIP runs
4 iterations per cycle (convergence in log(N) for N=4 input ports),
pipelined: iteration i of cycle t overlaps with iteration i+1 of cycle t-1.

### 12.6 Clock Domains

| Domain | Frequency | Location | CDC boundary |
|---|---|---|---|
| SerDes lane clock | 224 Gbps (analog, per lane) | IO chiplet PHY | SerDes ↔ MAC (handled by Synopsys IP) |
| IO chiplet core | 1.0 GHz | IO chiplet digital | MAC ↔ core (async FIFO in MAC IP) |
| Core chiplet core | 1.0 GHz | Core chiplet digital | UCIe ↔ core (async FIFO in UCIe IP) |
| UCIe forwarded clock | Per UCIe 2.0 spec | IO ↔ Core boundary | UCIe PHY handles CDC internally |
| Caliptra / RISC-V | 500 MHz – 1.0 GHz | IO_0 chiplet (host) | Sideband bus to other chiplets |

**CDC strategy:** All domain crossings occur at IP boundaries (SerDes, MAC,
UCIe PHY) where the third-party IP handles synchronization. Our RTL stays
within a single 1.0 GHz domain per chiplet. No custom CDC logic required in
the datapath.

The IO and Core chiplets may use the same 1.0 GHz PLL source distributed
through the package, with per-chiplet clock trees. Alternatively, each
chiplet can run an independent PLL with UCIe's forwarded clock handling the
mesochronous or plesiochronous relationship. The UCIe spec supports both.

---

## 13. Programmability

The following parameters are software-configurable at deployment or runtime:

**At deployment (static):**
- Protocol mode: ESUN / UALink / ATL / custom
- Port speed: 400G (2×224G) or 200G (1×224G, higher port count mode)
- VC-to-traffic-class mapping

**At runtime (dynamic):**
- Per-(link, VC) credit allocation
- Buffer occupancy reporting interval (default 1 µs)
- Congestion flag threshold (credits remaining before flagging)
- Future: deficit-and-delay scheduler weights per VC

---

## 14. Verification Requirements

1. **No buffer overflow:** Under any admissible traffic pattern, no cell is dropped.
   CBFC credits must prevent overcommitment.
2. **No deadlock:** Verify the five structural conditions for deadlock freedom
   hold in RTL: single-hop, VOQ isolation, per-VC credit independence,
   deterministic routing, no recirculation.
3. **Bounded tail latency:** Under 50% load, P99 latency ≤ 400 ns.
   Under 80% load, P99 latency ≤ 1,000 ns.
4. **Ordering correctness:**
   a. Intra-packet: cells of a packet exit in cell_seq order (unconditional).
   b. Single-switch: packets between (src_port, dst_port, VC) exit in admission order.
   c. Sequence number transparency: seqnum in protocol header is not modified by switch.
   d. Cross-VC: no spurious ordering imposed (VCs are independent).
5. **Telemetry correctness:** Buffer occupancy reports reflect actual state within
   one reporting interval. Congestion flags are set/cleared within one cycle of
   threshold crossing.
6. **Credit conservation:** Credits are neither created nor destroyed — sum invariant.
7. **LLR correctness:** No silent data corruption. All bit errors detected and replayed.

---

## 15. Simulation Model Requirements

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
   - Per-(src_port, dst_port, VC) admission-order preservation
   - Intra-packet cell sequence integrity
   - VC7 management traffic delivery under 100% data plane load
