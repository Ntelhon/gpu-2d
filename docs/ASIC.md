# ASIC reference layout: G2D on IHP SG13G2

`g2d_top` (default parameters: DATA_W 64, AXI4-Lite configuration port, single clock, every feature) through the open
RTL-to-GDS flow LibreLane on the IHP SG13G2 130 nm open PDK. Goal (decision 2026-11-12): the highest clock
frequency this technology reaches, no scaled estimate for the 600 MHz target; then (2026-11-13) a 50 MHz clock
constraint and a finished GDS rather than the best one; then (2026-11-16) the layout below accepted as the reference.

## Flow

| Step | Tool | Notes |
|---|---|---|
| SystemVerilog → Verilog | sv2v 0.0.13.1 (`-DSYNTHESIS --top=g2d_top`) | Yosys 0.62 has no frontend for this RTL; the yosys-slang plugin is not packaged |
| Memories | `rtl/ram/ihp` | the drop-in RAM variant on the PDK's SRAM macros (below) |
| Synthesis | Yosys 0.62 via LibreLane 3.0.3 | `make asic-synth` (`scripts/asic_ihp.py synth`) |
| Floorplan, macro placement | `scripts/asic_ihp.py pnr` | macro blocks in a grid with standard-cell strips and bands around each block ("Floorplan" below) |
| PDN | LibreLane default + `syn/ihp/pdn_cfg.tcl` | the SRAMs bring power out as vertical Metal4 stripes; horizontal Metal5 straps over each macro tie them to the TopMetal1 grid |
| Place, CTS, route | OpenROAD | `make asic-pnr`; `asic_ihp.py resume` / `prune` for restarts and disk |
| Signoff timing | OpenSTA, one corner per run | `asic_ihp.py sta` (`syn/ihp/sta_signoff.tcl`) |
| DRC, LVS | KLayout, Magic, Netgen | not run to completion on the build machine ("Known defects") |
| Gate-level simulation | Verilator, `scripts/gls_netlist.py`, `dv/tests/test_gls_ihp.py` | `make asic-gls` |

Constraints: `syn/constraints/g2d_top.sdc` with `G2D_CORE_PERIOD` = the run's clock period and its defaults (60 % of
a period outside G2D on every input and output, 50 ps uncertainty). Corners: the PDK's LibreLane set, nominal RC:
slow 1.08 V 125 °C, typical 1.20 V 25 °C, fast 1.32 V −40 °C (the SRAM fast view is −55 °C, the closest provided).

## sv2v coding rule (v2.1)

The ASIC flow reads the RTL through sv2v. sv2v 0.0.13.1 rewrites an index into a packed array as an arithmetic
offset (`index * element_width`), and Verilog then sizes a bitwise NOT inside that expression to 32 bits: `a[~b]`
with a 1-bit `b` becomes an out-of-range offset. Rule: no bitwise NOT (or other width-sensitive operator) of a narrow
signal inside an index or part-select; give the value its own signal (`g2d_raster`: `nxt_par`). The whole design
converted by sv2v runs the RTL benches in `make test` (`dv/tests/test_sv2v_equiv.py`), so a new case shows up there.

## Memories on IHP SRAM macros

All 48 memories of the default `g2d_top` are one-read / one-write RAMs (`g2d_ram_1r1w`, 360 Kbit). `rtl/ram/ihp`
maps each byte-enable lane onto IHP two-port macros of the smallest depth that holds it (64, 256, 512, 1024 words):
32-bit tiles, the last tile the narrowest macro that holds the rest; port A reads, port B writes, the lane enable
drives the write enable (no bit masks), `DLY` tied to 1 as the datasheets require, BIST inputs tied off. `g2d_ram_sp`
uses the single-port macros the same way (not used by the default build). Memories under 1 Kbit or deeper than the
largest macro are flops.

Verification: `test_ram_variants.py::test_ram_variant[ihp]` (the top-level subset of the other RAM variants, on the
PDK's SRAM simulation models) and `test_ihp_ram_sizes` (8 sizes covering every tile path, random reads and lane
writes against a reference); a mutant that ignores the lane enable is caught.

## Results

Reference run `p20e` (2026-11-16), accepted by the user as the v2.0 reference layout **with the defects listed
below** (defect 0 was found after that acceptance, while finalizing): it is a demonstration layout, not a tape-out candidate. The GDS (607 MB, KLayout stream-out) is a build
output (`build/asic/ihp/final/g2d_top.gds`), not stored in the repository.

Command: `scripts/asic_ihp.py synth --tag s10 --period 10`, then `pnr --tag p20e --from-synth s10 --period 20
--util 30 --density 35 --io-frac 0.3 --hold-margin 0.3 --macro-hold 0.5 --setup-margin 2.0` with the STA-mid,
STA-pre, STA-post, IR-drop and design-LEF antenna steps skipped, detailed routing on 3 threads, then
`sta --tag p20e --period 20`.

### Layout

| Item | Value |
|---|---|
| Technology | IHP SG13G2 130 nm, 5 thin metals + 2 thick, `sg13g2_stdcell`, 131 two-port SRAM macros |
| Clock constraint | 20 ns (50 MHz) (decision 2026-11-13; the first runs used 10 ns) |
| Die | 7270 x 6580 um = 47.8 mm2 |
| Standard cells | 638 371 cells, 9.28 mm2: 57 464 flip-flops (2.8 mm2), 119 177 timing-repair buffers (about 62 000 of them hold buffers), tie cells, antenna diodes |
| SRAM macros | 131 (7.78 mm2): 70 x 64x32, 32 x 256x8, 10 x 512x32, 9 x 64x22, 8 x 256x32, 1 x 512x16, 1 x 1024x16 |
| Standard-cell density | 36 % of the free area (placement target 35 %) |
| Logic size after synthesis | 506 521 cells, 7.47 mm2: about 1.03 M NAND2 equivalents (7.26 um2 each) |
| Wire length | 42.7 m (Metal2 .. TopMetal2) |
| Fill | 2.57 M fill / decap cells |

### Signoff timing (routed, extracted, `syn/constraints/g2d_top.sdc`, 20 ns clock)

One OpenSTA run per corner (`syn/ihp/sta_signoff.tcl`), nominal RC extraction (OpenRCX). "Core" = flip-flop /
SRAM to flip-flop / SRAM paths; "all" adds the I/O paths with the template's 60 % external budget (the layout was
built with a 30 % budget, so the "all" figures are pessimistic for it).

| Corner | Core setup slack | Core fmax | All-paths fmax | Hold | Reset recovery |
|---|---|---|---|---|---|
| Typical 1.20 V 25 C | +0.16 ns | **50.4 MHz** | 36.8 MHz | 23 endpoints violated, worst -0.32 ns | +10.3 ns |
| Slow 1.08 V 125 C | -11.96 ns | **31.3 MHz** | 31.3 MHz | 29 endpoints violated, worst -0.34 ns | +6.6 ns |
| Fast 1.32 V -40 C | +7.21 ns | **78.2 MHz** | 38.3 MHz | worst -0.31 ns | +9.7 ns |

Flip-flop (`sg13g2_dfrbpq_1`): clock-to-Q 0.18-0.21 / 0.29-0.34 / 0.12-0.15 ns and setup about 0.12 / 0.20 /
0.08 ns (typical / slow / fast); clock insertion delay 2.6-3.1 / 3.7-4.3 / 1.9-2.3 ns.

Critical path (all corners): `u_pix.u_mask.u_rd.u_sq` (mask reader skid queue) to `u_pix.u_ramp`, `u_mask.u_rd.u_uq`
and the cache request queue `u_cache.g_mq[0].u_mq`: a ready / valid back-pressure chain across units, 47 cells, 13
of them fan-out buffers (`buf_1` / `buf_2` driving long wires at 1.0-2.4 ns per stage in the slow corner),
32 ns from flip-flop to flip-flop in the slow corner.

### v2.3 layout p23a (2026-11-24): defects 0-2 attacked

Same floorplan and settings as p20e, from the v2.3 RTL (v2.1 sv2v fix for defect 0; `g2d_dst_rd` request register
slice for defect 2, spec/arch.md) with the lessons of p20e as defaults of `scripts/asic_ihp.py pnr`: hold margin
1.3 ns at the SRAM inputs, timing repair after global routing (`RUN_POST_GRT_RESIZER_TIMING`, hold margin 0.3 ns,
setup margin 0.5 ns), detailed routing on 3 threads, the memory-heavy steps skipped (`HEAVY_STEPS`, now including
`Magic.DRC` (killed at 13.9 GB here), `KLayout.DRC`, `Magic.SpiceExtraction`, `Netgen.LVS`). The synthesized netlist
(s12) passed the gate-level `sys01` path streams before place and route.

Command: `synth --tag s12 --period 10`, `pnr --tag p23a --from-synth s12 --period 20 --util 30 --density 35
--io-frac 0.3`, `resume` after each container restart (the post-global-route design repair,
`RepairDesignPostGRT`, 2 h+, was skipped after it was interrupted twice: slew / capacitance repair on placement
estimates only), `final --tag p23a` (LibreLane's copy of the views filled the disk), `sta --tag p23a --period 20`.

| Corner | Core setup slack | Core fmax (p20e) | All-paths fmax (p20e) | Hold (p20e) | Reset recovery |
|---|---|---|---|---|---|
| Typical 1.20 V 25 C | +5.02 ns | **66.8 MHz** (50.4) | 36.2 MHz (36.8) | **met, +0.385 ns** (-0.32) | +9.4 ns |
| Slow 1.08 V 125 C | -4.05 ns | **41.6 MHz** (31.3) | 32.5 MHz (31.3) | **met, +0.626 ns** (-0.34) | +9.8 ns |
| Fast 1.32 V -40 C | +10.19 ns | **101.9 MHz** (78.2) | 38.0 MHz (38.3) | **met, +0.222 ns** (-0.31) | +9.1 ns |

| Item | p23a | p20e |
|---|---|---|
| Standard cells | 647 754 (57 900 flip-flops, 125 269 timing-repair buffers, 1 hold buffer after routing) | 638 371 |
| Detailed-routing DRC | 0 | 0 |
| GDS XOR (KLayout vs Magic stream-out) | 0 differences | not run |
| Antenna-rule nets | 3771 | 1637 |
| Max slew / cap / fan-out violations (typical, LibreLane checker) | 36 190 / 1538 / 4848 | not reported |
| Wire length | 42.8 m | 42.7 m |

Slow-corner critical path now: the AXI read engine's burst splitter, `u_axi.u_rd` `cur_q` / `rem_q` -> burst size
and end address (33-bit adder) -> address-window compare -> `issue` -> write of the per-client burst FIFO
`g_meta[4]`, 23.5 ns flip-flop to flip-flop in the slow corner, with `buf_1` fan-out stages at 1.0-2.5 ns.

Status of the defects below: **0 fixed** (gate-level `sys01` passes on the s12 and the routed p23a netlists), **1 fixed** (hold met in all corners), **2 improved, not closed** (slow corner 31.3 ->
41.6 MHz; needs a register stage in the read splitter and another layout), 3 worse (3771 nets), 4 and 5 still open
(DRC / LVS / extraction need more than 15 GB; XOR now 0). The register stage is in the v2.3 second RTL round. Its layout p23b
(next section) closes p23a's splitter path, which takes the slow corner to 45.3 MHz. Defect 2 is still open; defect 3
improves to 3255 nets.

### v2.3 layout p23b (2026-11-25 .. 26): second RTL round

RTL: register slices per client and a two-step burst splitter in `g2d_axi_rd`, an input register in `g2d_grad`,
a span register slice in `g2d_dst_rd` (spec/arch.md). Flow: as p23a, plus `--exclude-cell sg13g2_buf_1` (no 1x
buffers in place and route). Synthesis s13: 512 509 cells (the 131 SRAM macros included), 7.58 mm2 standard-cell area
(Yosys has no area for the SRAM macros, "area for cell type RM_IHPSG13_... is unknown", so they add 0; s12 by the
same flow: 508 577 cells, 7.51 mm2). The synthesized netlist s13 passed the gate-level `test_gls_top` and `test_gls_sys`.

Command: `synth --tag s13 --period 10`, `pnr --tag p23b --from-synth s13 --period 20 --util 30 --density 35
--io-frac 0.3`. Then the restarts:
- `RepairDesignPostGRT` stalled for more than 80 min at 11.7 GB and was killed; `resume` from `Odb.DiodesOnPorts`
  skips it, as in p23a.
- The container restarted during detailed routing; `resume` restarted detailed routing.
- The disk filled at RCX; prune, then `resume` from RCX.
- LibreLane's final copy filled the disk; `final --tag p23b`.

Signoff: `sta --tag p23b --period 20`. Wall time 24.5 h (2026-11-25 11:03 to 11-26 11:33, including the stall and
the restarts).

| Corner | Core setup slack | Core fmax (p23a) | All-paths fmax (p23a) | Hold (p23a) | Reset recovery |
|---|---|---|---|---|---|
| Typical 1.20 V 25 C | +6.01 ns | **71.5 MHz** (66.8) | 37.8 MHz (36.2) | met, +0.245 ns (+0.385) | +9.2 ns |
| Slow 1.08 V 125 C | -2.05 ns | **45.3 MHz** (41.6) | 35.4 MHz (32.5) | met, +0.457 ns (+0.626) | +9.4 ns |
| Fast 1.32 V -40 C | +10.44 ns | **104.6 MHz** (101.9) | 38.8 MHz (38.0) | met, +0.074 ns (+0.222) | +9.0 ns |

| Item | p23b | p23a |
|---|---|---|
| Standard cells | 656 322 (58 751 flip-flops, 129 117 timing-repair buffers, 640 plain buffers, no `buf_1`) | 647 754 |
| Detailed-routing DRC | 0 | 0 |
| GDS XOR (KLayout vs Magic stream-out) | 0 differences | 0 |
| Antenna-rule nets | 3255 | 3771 |
| Max slew / cap / fan-out violations (typical, LibreLane checker) | 39 641 / 1405 / 4988 | 36 190 / 1538 / 4848 |
| Wire length | 43.2 m | 42.8 m |

The AXI read splitter is no longer critical. The new slow-corner critical path (-2.05 ns) runs from a
rasterizer flip-flop through the edge arithmetic and the winding accumulator (`u_raster.u_acc`) to a CSR flip-flop.
It carries **11 hold-delay cells** (`dlygate4sd3`, 0.63-0.86 ns each, 7.6 ns in total). They come from the hold
repair before routing, which uses a 1.3 ns margin at SRAM inputs and 0.3 ns elsewhere. These cells sit on nets that
the setup-critical path shares with short paths into the accumulator SRAMs. Without them the path would have about
5.5 ns of slack. The next paths are raster SRAM to SRAM (`u_sbuf`, -1.92 ns) and raster SRAM to flip-flop
(`u_ebuf`), followed by the texture cache.

Defect 2 is **improved again, not closed** (slow corner 31.3 -> 41.6 -> 45.3 MHz; typical and fast meet 50 MHz).
Analysis of **all** 250 failing flip-flop / SRAM paths of the slow corner (OpenSTA on the routed netlist and its
parasitics, 2026-11-26). For each path we counted how many delay cells must go to recover the violation plus
0.2 ns. We then checked that the hold slack through those cells stays above 0.1 ns. One `dlygate4sd3` adds
0.29 / 0.42 / 0.65 ns in the fast / typical / slow corner.

| Group | Paths | Worst slack | Fixed without the extra delay cells? |
|---|---|---|---|
| Delay cells on the path, removable for hold in all corners | 225 | -2.05 ns | yes |
| Register block -> `u_state`, 2 delay cells each | 5 | -1.12 ns | no: needed for hold in the fast corner (typical would allow it) |
| Rasterizer edge SRAM (`u_ebuf`) -> rasterizer flip-flop, and one `u_xform` path | 20 | **-1.74 ns** | no: logic only, without delay cells |

- **The extra delay cells come from the hold repair before routing.** Only 29 of the 180 delay cells on these paths
  serve SRAM pins. Through all 180 the routed hold slack is above 0.3 ns in every corner, so the repair before
  routing was pessimistic.
- **A flow-only round cannot reach 50 MHz.** Fewer delay cells (smaller SRAM hold margin, hold repair on routed
  wires or only at SRAM pins) would leave the 20 logic-only paths, about 46 MHz in the slow corner.
- **The worst logic-only path** has 6.6 ns of SRAM read time (slow corner), then about 14.5 ns of single-strength
  gates through the edge arithmetic. Upsizing them might gain 1-2 ns (unverified).
- **The sure fix is in the RTL:** a register after the edge-buffer read in `g2d_raster`. Deferred to the next
  version (user, 2026-11-26).

Antenna-rule nets: 3255 in the final metrics (p23a 3771); the antenna check after routing lists 5800 pins:

| Ratio to the limit | Pins |
|---|---|
| under 1.5x | 3880 |
| 1.5-3x | 1498 |
| 3-10x | 411 |
| over 10x | 11 |

- **By layer:** Metal3 2455, Metal4 2147, Metal2 788, Metal5 249, TopMetal1 161.
- **By driver:** 67 are AXI input ports, 580 are wires into hold-delay cells, 1289 are fan-out buffers.
- **Why:** antenna repair runs only during global routing (3 iterations, 10 % margin), whose wire estimates are
  shorter than the detailed routes. The repair after detailed routing (`DRT_ANTENNA_REPAIR_ITERS`) is off, because it
  needs more than 15 GB.
- **Within 15 GB:** a larger global-routing margin and more iterations (most pins are barely over the limit),
  `DIODE_ON_PORTS` for the input ports, and fewer hold-delay cells.
- **Proper fix:** antenna repair after detailed routing on a larger machine.

The "all paths" figures stay at 35-39 MHz because of the template's 60 % I/O budget (the layout uses 30 %) and the
combinational AXI `RID` -> `RREADY` path (docs/OPEN_QUESTIONS.md Q-RTL-1).


### Known defects of the reference layout

| # | Defect | Effect | Cause | Fix |
|---|---|---|---|---|
| 0 | **The netlist is not equivalent to the RTL in path draws** (found 2026-11-16 by the gate-level simulation): the random system stream `sys01` writes wrong pixels on the routed netlist | The path rasterizer of this layout produces no coverage; fills, blits, soft reset and the random fill / blit streams are bit-exact | sv2v 0.0.13.1 converts the index `na_q[~cur_q]` (1-bit `cur_q`, 2-entry packed array) of `g2d_raster` into `~cur_q * (EI + 1)`; Verilog widens `cur_q` to 32 bits before the NOT, so the index is 0xFFFFFFFE / 0xFFFFFFFF and the active-edge count reads out of range (found by comparing waveforms of the RTL and the sv2v module on the raster unit bench: first divergence `na_q`). The FPGA flow reads SystemVerilog directly and is not affected | **Fixed in the RTL in v2.1** (`nxt_par`, a 1-bit signal for the other parity; `dv/tests/test_sv2v_equiv.py`: the sv2v output of `g2d_raster` and of the whole `g2d_top` pass the RTL benches, in `make test`). The p20e layout keeps the defect until it is routed again |
| 1 | **Hold violations**: 29 endpoints (slow), 23 (typical), worst -0.34 ns. All are SRAM data / address pins except two flip-flops at -0.04 ns (typical) | Silicon could fail at any clock frequency: not manufacturable as is | The SRAM macros need 1.05 ns hold; the post-CTS repair works on estimated wires and was about 0.65 ns optimistic at these pins (margins used: 0.3 ns everywhere + 0.5 ns at SRAM clock pins) | One more run with `--macro-hold 1.3` (only SRAM inputs get more buffers), or a post-route hold ECO on a machine with more memory |
| 2 | **Slow corner misses 50 MHz** (31.3 MHz) | The 50 MHz constraint is met only in the typical and fast corners | Long ready / valid chains with weak fan-out buffers; timing repair ran before routing, on estimated wires | RTL: register the back-pressure path between the mask reader, ramp and cache queues (spill registers); flow: post-global-route timing repair, stronger buffer cells for high fan-out nets |
| 3 | **1637 antenna-rule nets** | Yield / reliability risk in manufacturing | Antenna repair ran at the global-routing stage only; the post-route repair needs the global and the detailed router in memory together and was killed at 15 GB | Post-route antenna repair on a larger machine |
| 4 | **No DRC signoff**: detailed-routing DRC is 0, but the KLayout DRC deck was killed (9 GB+ at the derivation stage) and Magic DRC was not run | Layout rules beyond routing (density, fill, macro abutment) unchecked | Memory (15 GB) and disk | Run `KLayout.DRC` / `Magic.DRC` on a larger machine |
| 5 | **No LVS**, no GDS XOR, no IR-drop report | Layout-versus-netlist equivalence and the power grid are unchecked (the SRAM power hook-up over Metal5 straps is new in this flow) | Skipped: memory, disk, time | `Netgen.LVS`, `KLayout.XOR`, `OpenROAD.IRDropReport` on a larger machine |
| 6 | **No clock gating, no scan insertion, SRAM BIST pins tied off** | Power and production test not addressed | Out of scope of the open flow / v2.0 | Integrator's DFT / power flow |

### Floorplan

The SRAM macros decide whether this design routes. Each macro has all its signal pins on the bottom edge
(Metal2), so its roughly 80 nets leave through the channel under it. What was tried (`scripts/asic_ihp.py
place_macros`, logs under `build/asic/ihp`):

| Run | Floorplan | Result |
|---|---|---|
| p10, p10b | macro columns side by side at the die's left and right, 15 / 45 um between stacked macros, density 60 % | global route did not converge / 51 900 overflow; detailed routing stopped early (by mistake: it converges from several 100 k violations) |
| p20 | same, density 35 %, 20 ns | 27 700 overflow; detailed routing stuck at 17 000 shorts: the outer column's nets cannot cross the inner columns |
| p20b | die-high macro columns with logic strips between | 14 800 overflow; stuck at 12 000 shorts on two lines at the edges of the texture-cache column (2048 read-data wires running along it) |
| p20c | **blocks of at most 1900 um (one cache bank of 16 macros per block) in three tiers, logic strips and bands around every block** | 162 overflow; detailed routing clean (0 violations) in 3 h 20; hold violated (-0.5 ns, margin 0.1) |
| p20d | p20c + 0.8 ns hold margin on every path | 134 000 hold buffers: detailed routing out of memory |
| p20e | p20c + hold margin 0.3 ns, + 0.5 ns at the SRAM pins, 3 routing threads | **reference**: routed clean, hold -0.34 ns at 29 SRAM endpoints |

### Run time and memory (4 CPUs, 15 GB, run p20e)

| Step | Time | Peak memory |
|---|---|---|
| Synthesis (per module, flattened afterwards; a flat run needed 7 GB and was killed) | 55 min | 6.7 GB |
| Floorplan, power grid, placement | 25 min | 4.7 GB |
| Design repair, clock tree | 17 min | 4.6 GB |
| Timing repair after the clock tree | 36 min | 5.7 GB |
| Global routing | 14 min | 6.3 GB |
| Antenna check and repair (diode insertion) | 1 h 55 | 8.4 GB |
| Detailed routing, 3 threads (4 threads: 3 h 20 on p20c) | 5 h 06 | 12.9 GB |
| Post-route checks, fill, RCX, KLayout stream-out | 25 min | 4 GB (Magic stream-out: 28 min, 7 GB) |
| Signoff STA, three corners in turn | 9 min | about 4 GB |
| Not possible here | LibreLane's multi-corner STA steps (12.6 GB each), post-route antenna repair, KLayout DRC | over 15 GB |

A full place-and-route attempt is about 9.5 hours. The container restarted three times during the work (about
every 10-14 hours); `asic_ihp.py resume` continues from the last finished step and `prune` keeps the disk usable.

Lessons of p23a (v2.3), on the same machine:
- The cloud container is reclaimed when its session is idle with no tracked background job; a run left alone was
  stopped five times (twice inside the 2 h+ post-global-route design repair). Keep a background watcher on the
  flow's PID the whole time and start a new one when it reaches its time limit.
- `resume` handles a run that was stopped before it finished any step (it restarts that step from the previous
  run's state) and finds the next step by the name of the last finished one (composite steps such as
  `OpenROAD.RepairAntennas` log sub-steps that get no step directory).
- Disk: the routed database, the Magic and KLayout GDS files and LibreLane's final copy of every view need about
  12 GB at the end. Prune during the run (the watcher can call `prune` every 10 min), delete the heavy files of
  earlier resume runs once the newest state no longer refers to them, and use `final --tag` (hard links) when the
  final copy fails for disk.
- Detailed routing took 5 h 40 on 3 threads at 12.2 GB peak; timing repair after global routing about 3 h.

### How to improve it (in order of value)

0. Done in v2.3 (p23a): new layout from the fixed RTL (defect 0), `--macro-hold 1.3` and post-global-route timing
   repair (defect 1, hold met in all corners).
1. Slow corner to 50 MHz (p23b: 45.3 MHz). The AXI read-splitter stage was done in v2.3 (p23b). Still needed:
   a register after the edge-buffer read in `g2d_raster` (20 logic-only paths, -1.74 ns) together with fewer
   pre-route hold-delay cells (225 paths). Next version: RTL plus one layout (p23b analysis above).
2. Run the missing signoff (DRC, LVS, antenna repair, IR drop) on a machine with 32 GB or more.
3. Slow-corner speed: break the ready / valid chain of the critical path in RTL, then let timing repair work
   after global routing (`RUN_POST_GRT_RESIZER_TIMING`) with real wire estimates.
4. Area: 1.03 M gate equivalents is several times the size of typical MCU-class 2D GPUs. Candidates: the trimmed
   `FEATURES` build as a second reference, the texture cache's 64 small SRAMs (2 Kbit used per 64x32 macro), the
   29-stage perspective divider, the 119 k repair buffers (fewer with a better floorplan and stronger cells).
5. Harden the large blocks (rasterizer, texture cache, dividers) separately and assemble them: each stage then
   fits a small machine and the top level routes in minutes.
6. Power and test: clock gating at the unit level, scan insertion, memory BIST on the tied-off macro pins.

## Cross-check: Design Compiler on FreePDK45 (external run, 2026-11-26)

A third party synthesized the v2.3 RTL with the p23b fixes (the new burst registers of `g2d_axi_rd`, such as
`bv_q` and `b_chunk_q`, are in the netlist) with Synopsys Design Compiler Y-2026.03-SP1 at 45 nm. That machine
holds the scripts, reports and netlist. The repository keeps only this summary.

**Setup:**
- Library: `gscl45nm`, the OSU standard-cell library for FreePDK45. It is an academic library: 33 cells, typical
  corner only, drive strengths X1 to X8, no scan or clock-gating cells.
- Script: `compile_ultra -retime` with register merging. Retiming moved registers, so many flip-flops are named
  `R_<n>` and no longer match the RTL.
- Clock: the project SDC `syn/constraints/g2d_top.sdc` (same file as here) at its default 1.667 ns (600 MHz), with
  the 60 % input and output budgets. The reset synchronizer output is a false path.
- SRAMs: the 48 RAM instances (`g2d_sram_1p/2p`) are empty black boxes, with no area and no timing.
- No wire-load model, ideal clocks.
- The `dc.log` handed over is from a later rerun that stopped at license checkout. The reports are from the earlier
  successful run (about 29 min of compile time).

**Results:**

| Item | Value |
|---|---|
| Cell area (logic only, SRAMs excluded) | 1.449 mm2: combinational 0.975, sequential 0.474 |
| Cells | 391 678; 57 403 sequential; 82 946 buffers / inverters |
| NAND2 equivalents (NAND2X1 = 1.877 um2) | about 772 k (IHP s10 synthesis: about 1.03 M, different library and tool) |
| Setup at 600 MHz (typical) | **not met**: WNS -0.47 ns, TNS -1029 ns, 10 114 violating endpoints |
| Clock from the worst flop-to-flop path | 1.667 + 0.46 = 2.13 ns, **about 470 MHz**. This is an upper bound: no wires, ideal clocks, no SRAM timing, typical corner only |
| Hold, max transition, max capacitance | no violations (not meaningful with ideal clocks and no wire load) |

The flip-flop count matches our IHP synthesis to 0.1 % (57 403 against 57 464 for s10). Two different tools
keep the same state, so neither removes or duplicates registers by mistake.

Area by unit (local area of a hierarchy level includes the units that were flattened into it):

| Unit | Area (mm2) | Share |
|---|---|---|
| `u_pix` total | 1.242 | 85.7 % |
| `u_xform` (perspective transform, dividers) | 0.217 | 14.9 % |
| `u_raster` (edge setup, 3 dividers, winding accumulator) | 0.213 | 14.7 % |
| `u_cache` (texture cache tags / control, data in SRAM) | 0.178 | 12.3 % |
| `u_blend` | 0.138 | 9.5 % |
| `u_texel` | 0.135 | 9.3 % |
| `u_grad` (gradients; inverse square root 0.074) | 0.131 | 9.0 % |
| `u_pix` local (mask, walker, texture address, destination reader, ...) | 0.190 | 13.1 % |
| top local (AXI master, CSR, command fetch and parse) | 0.127 | 8.7 % |
| `u_check` / `u_state` / `u_fill` | 0.030 / 0.029 / 0.021 | 5.6 % |

Setup violations by unit at 600 MHz (count, worst slack, total negative slack):

| Unit | Endpoints | Worst | TNS |
|---|---|---|---|
| `u_cache` | 5195 | -0.24 | -406 |
| `u_axi` | 1220 | -0.31 | -75 |
| `u_blend` | 576 | -0.45 | -120 |
| `u_raster` | 522 | -0.44 | -79 |
| `u_texel` | 348 | -0.44 | -86 |
| `u_check` | 207 | -0.46 | -56 |
| `u_mask`, `u_walk`, `u_tex_addr`, `u_fill`, `u_fetch`, `u_csr` | 23-167 each | -0.31 .. -0.43 | -4 .. -38 each |

**Findings:**
1. The worst path, `m_axi_rid_i` to `m_axi_rready_o` (-0.47 ns), runs combinationally from an input port to an
   output port. RREADY is the ready of the client that RID addresses (`rtl/axi/g2d_axi_rd.sv:278`, spec/arch.md
   §4.3). This does not follow the AXI rule of no combinational paths between the inputs and outputs of a
   master or slave interface (corrected 2026-11-27; this summary first said AXI allows it, docs/v2.3 D-11), and it
   uses up the input and output budgets of the same cycle: at 60 % + 60 % it can never meet timing, whatever the
   clock. This is the R-channel part of Q-RTL-1 (docs/OPEN_QUESTIONS.md), now
   measured. Fix: an R register slice inside the IP, which gives one cycle more read latency.
2. `g2d_draw_check` stage 1 (multiply plus 34-bit adds): -0.46 ns even after retiming. This is the other part of
   Q-RTL-1. `g2d_fill` setup follows at -0.38 ns.
3. `g2d_blend`, `g2d_texel`, `g2d_raster`, `g2d_walk`, `g2d_tex_addr`: each is about 0.45 ns (27 %) too slow at
   600 MHz. Each needs one more pipeline stage, or a faster library.
4. The texture cache has the most violators (5195), but they are shallow (-0.24 ns worst).
5. These numbers are not a 600 MHz verdict for a production 40/45 nm process. The academic library is slower and
   larger than commercial ones, and wires, clock tree and SRAM timing are missing. They do give the order of the
   blocks to pipeline first. A real number needs a commercial library with SRAM timing models and a placed run
   (physical synthesis or place and route).

## Gate-level simulation

The post-route netlist runs the same test subset as the RAM variants (four top-level tests and the random system
streams, bit-exact against the golden model): the PDK's standard-cell Verilog uses UDPs, which Verilator does not
support, so `scripts/gls_netlist.py` rebuilds the cells from their Liberty functions in Yosys and writes plain
Verilog; the SRAM macros use the PDK's models. Zero-delay simulation: it checks the logic of synthesis, buffering,
resizing and CTS; timing is signed off by STA. It stands in for formal equivalence checking, which the open flow
does not provide (CLOSURE_V2 Q-TOOL-1).

Result on the reference netlist (run p20e, 638 k cells, 2026-11-16; `make asic-gls`):

| Test | Result |
|---|---|
| `test_gls_top`: fills in all formats, soft reset, random streams (3 of the 4 top-level tests of the RAM-variant subset; `mem_qos_system` reads internal signals and cannot run on a flat netlist) | pass, bit-exact against the golden model |
| `test_gls_sys`: random system streams (`sys01`: paths, gradients, blits) | **fails** on p20e: memory mismatch in a path draw (defect 0 above); strict expected failure |
| `test_sv2v_equiv`: the sv2v output alone on `sys01` (PDK SRAM models) | failed with the same bytes before the v2.1 fix; passes since |

Result on the v2.3 layout p23a (2026-11-24, `G2D_GLS_NETLIST=build/asic/ihp/p23a/runs/pnr_r7/final/nl/g2d_top.nl.v`):
`test_gls_top` and `test_gls_sys` (`sys01`, with path draws) **pass**, bit-exact against the golden model (1 h 12
including the netlist build); the synthesized netlist s12 passed the same pair before place and route (1 h 08).
Defect 0 is fixed in the layout.

Result on the v2.3 layout p23b (2026-11-26, `G2D_GLS_NETLIST=build/asic/ihp/p23b/runs/pnr_r3/final/nl/g2d_top.nl.v`):
`test_gls_top`, `test_gls_sys` (`sys01`) and `test_sv2v_equiv` **pass** (3 passed, 1 h 21 including the netlist
build); the synthesized netlist s13 passed the same tests before place and route (1 h 09).

The bench runs in black-box mode on a netlist (`dv/common/g2d_env.py`): all checks through the ports stay (memory
against the model, PERF draw / pixel / beat / stall counters, write signature, RAM-collision flags); the white-box
ones (state view, BUSY / DRAIN references, error coverage) are dropped. Building the Verilator model of the netlist
takes about 1.5 hours here (544 C++ files); the tests then run in about 6 minutes.
