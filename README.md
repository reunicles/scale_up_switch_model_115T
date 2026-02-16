# 288-Port Hybrid ESUN/UALink AI/ML Scale-Up Switch

A 115.2 Tbps AI/ML scale-up switch supporting ESUN and UALink protocols via static per-instance configuration. Designed for rack-scale inference (memory backplane, KV-cache disaggregation, PD splitting) and training (collective acceleration).

**288 ports × 400G | 128B internal cells | 8 VCs | 4 IO chiplets (5nm) + 2 Core chiplets (3nm) | 256 MB SRAM | ≤240 ns uncongested latency**

## Repository Contents

| File | Description |
|------|-------------|
| `switch_spec.md` | Architecture & microarchitecture specification (v2.0) |
| `switch_sim.py` | Cycle-accurate Python simulation model |
| `validation_report.md` | Simulation results and design findings |
| `diagrams/` | Block diagrams (7 SVGs — see list below) |

### Diagrams

| Diagram | Description |
|---------|-------------|
| `01_physical_partitioning.svg` | 4 IO + 2 Core chiplet layout, UCIe mesh, SRAM budgets |
| `02_cell_pipeline.svg` | End-to-end data path with per-stage latency budget |
| `03_io_chiplet_internals.svg` | Full ingress/egress paths, LLR, credit return loops |
| `04_core_chiplet_internals.svg` | B_in/B_out arrays, 4×4 crossbar, VC priority |
| `05_credit_flow.svg` | Two-level CBFC: L1 fabric + L2 per-port credits |
| `06_voq_organization.svg` | 4×8 VOQ matrix, VC mapping, HOL blocking prevention |
| `07_package_floorplan.svg` | CoWoS-L floor plan: 6 chiplets, 8 LSI bridges, UCIe-A |

## Architecture

![Physical Partitioning](diagrams/01_physical_partitioning.svg)

![Cell Pipeline](diagrams/02_cell_pipeline.svg)

![Credit Flow](diagrams/05_credit_flow.svg)

![Package Floor Plan](diagrams/07_package_floorplan.svg)

## Packaging

CoWoS-L (TSMC) with organic RDL interposer and 8 embedded LSI bridges. UCIe-A at 32 GT/s (PHY designed for 64 GT/s upgrade). Intel EMIB qualified as dual-source fallback. Standard electrical I/O (pluggable optics at board level); silicon photonics reserved for next generation. See Section 3 of the spec for full details.

## Running the Simulation

```bash
python switch_sim.py --cycles 10000 --load 0.5 --traffic uniform --credits 256 --port-credits 64
```

**Traffic patterns:** `uniform`, `incast` (72:1), `agentic` (bursty tool calls + KV-cache bulk transfers)

**Key parameters:**
- `--load` — Offered load as fraction of capacity (0.0–1.0)
- `--credits` — L1 fabric credits per (dst_io, vc), default 64
- `--port-credits` — L2 per-destination-port credits (0 = disabled)

## Key Findings

- **Credit window sizing is critical.** Default 64 credits starves fabric at 80% load (68.5% utilization). 256 credits restores full throughput (79.5%) with P99 < 90 ns.
- **Per-port CBFC eliminates lossless violations.** Agentic traffic at 80% load drops 6K cells without it, zero with 64 per-port credits.
- **Internal fabric is not the bottleneck.** Core crossbar peaks at 3–7 cells. Performance is bounded by credit windows and VOQ allocation.

## Status

- [x] Architecture spec v2.0 (with packaging)
- [x] Cycle-accurate simulation model
- [x] Two-level CBFC (fabric + per-port)
- [x] Three traffic profiles validated
- [x] Package floor plan (CoWoS-L, UCIe-A, supply strategy)
- [ ] VC7 deadlock escape mechanism
- [ ] Deficit-and-delay scheduler (programmable min BW per VC)
- [ ] LLR replay modeling
- [ ] Ordering validation (per-src-dst, per-VC)
- [ ] Protocol-specific parsing latency
