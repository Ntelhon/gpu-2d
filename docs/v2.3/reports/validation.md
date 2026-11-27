# Documentation validation report

## Snapshot and source control

**Release update (26 November 2026).** The edition is now pinned to the `v2.3` release on `main`, commit `27225213c11f78df0bb96dceb19cabf3ceeefae8`. Between the review snapshot below and the release, the RTL, register schema, model, driver, HAL, Linux and verification sources are identical; the release adds the showcase application's scissor fix, the v2.3 performance re-measure (`spec/bandwidth.md` §8.1), the passing routed-netlist GLS of `p23b` and release records. After the update the hardware and software reference checks, the SPDX check and the elaboration audit passed again on the release tree, and the PDFs were rebuilt.

The review snapshot was `v2.3-asic` at `652c8f1cd88da9c43ff3b5c57c0453db873842f4`, committed on 26 November 2026 at 14:52:12 Istanbul time (UTC+03:00). The remote exposed `v2.3-asic` as the matching development branch. Analysis began at `b2ab04f57081196fb04121c8ba25b4c1cef8c32a`. The branch advanced by eight commits during review. A path-scoped Git comparison showed identical RTL, verification, software, model, integration tooling, packages, register schema and command format between the two revisions. The final review incorporated the newer engineering records, revised source citations, and pinned all covers to the newer commit. The earlier executable checks apply to its identical implementation files. [Final source commit](https://github.com/Ntelhon/gpu-2d/commit/1b0c4a6d927e56c2333e2a13d7a65583ac102f20) · [Machine-readable baseline](../shared/baseline.json)

No submodules are present in the final Git tree. External setup pins are recorded in the [traceability matrix](traceability.md#external-dependency-identity). No production RTL, software, verification source, check-in evidence or earlier guides were edited by the new documentation task. The documentation changes were left in the workspace for review.

## Inspection and cross-checks

| Area | Sources inspected and method |
|---|---|
| Native hardware and wrappers | Read `rtl/top`, `rtl/wrap/generated`, `rtl/adapt`, `rtl/cdc`, `rtl/axi`, `rtl/csr`, `rtl/common` and production file lists. Followed clock/reset and memory-interface signal connectivity. Compared declaration-based pin inventory to Verilator's resolved port and instance records. |
| Command and drawing implementation | Read `rtl/cmdproc`, `rtl/pix`, `rtl/fill`, `rtl/raster`, `rtl/blit`, `rtl/gradient` and `rtl/blend`. Compared the drawings and command sequences to the active module graph, request clients and conditions at the join. |
| RAM, registers and state | Inspected memories and elaborated their default shapes. Verified alternative mappings structurally, including the IHP port-stub case. Used `spec/regs.yaml`, generated CSR/state packages and `sw/include/generated/g2d_regs.h` to check the field inventory and access model. |
| Integration and results | Inspected `g2d.core`, `Bender.yml`, `Bender.lock`, IP-XACT, the SDC and Vivado Tcl, Cheshire bridge, IHP netlist/build/STA flow and named implementation logs in the checked-in summaries. Compared each result's stage, configuration, technology, date and limitations. |
| Software and examples | Inspected public headers, generated API serialization and stub paths, driver implementation, `sw/lib/geom`, `sw/hal`, `sw/linux`, `sw/apps`, `model`, `dv/live`, build recipes and tests. Matched APIs and example calls to the actual declarations. |
| Documentation audit | Reviewed `spec/arch.md`, `spec/commands.md`, `spec/rendering.md`, `spec/api-subset.md`, `docs/PROGRAMMING.md`, `docs/INTEGRATION.md`, `docs/ASIC.md`, `docs/FPGA.md`, the development log `docs/HANDOFF.md` (not published), `docs/TOOLS.md`, `docs/SHOWCASE.md` and the 26 November review. Recorded contradictions in the [discrepancy register](discrepancies.md). |

## Executed engineering validation

| Check | Result and scope |
|---|---|
| Generated definitions | `make regs-check` passed. This covered register definitions, wrappers, packaging, public API wrappers and the SDC vocabulary check. [Output](test-results/regs-check.txt) |
| RTL lint | Verilator 5.052 passed 63 units, 20 parameter variants, Xilinx, generic ASIC and IHP RAM variants, and 10 IHP RAM sizes using the lint file set. It did not perform physical timing or data-level IHP macro verification. [Summary](test-results/rtl-lint-summary.txt) |
| Independent elaboration | Thirteen elaborations passed. Coverage includes the native top, seven adapters, dual-clock configuration and memory ports, a 128-bit/48-bit feature-trimmed combination, and three alternate RAM file sets. The audit verified 66 native port declarations, 47 inherited wrapper signals, 48 default logical 1R1W RAM instances totaling 360,384 bits, ten dual-CDC FIFOs, and 131 IHP macro references for the default mapping. [Independent review and commands](independent-review.md) |
| Targeted RTL functions | Eleven pytest invocations ran in an isolated archive. The jobs covered register file access, CSR controller behavior, both feature settings, IRQ modes, and CDC FIFO variants and passed without failures or skips. The independent reviewer also ran adapter-focused tests. The suites overlap and their counts are not added. [JUnit results](test-results/targeted-rtl.xml) · [Independent simulation results](independent-review.md) |
| Native model and drivers | Seven CTest cases passed from a fresh model build, including geometry, core model, driver, feature options, recovery/robustness, threads and the Linux fake device. [CTest output](test-results/native-ctest.txt) |
| HDL attachment | The complete named-port `g2d_ig_single_clock` example linted/elaborated using the default RAM file set with Verilator 5.052 and `-Wall`. This checks signal names, widths and directions, and does not exercise a parent fabric. [Example](../integration_guide/examples/g2d_ig_single_clock.sv) |
| Example applications | The VG-Lite clear/translated-blit example and the raw rectangle/fence example were independently compiled, linked and executed on the host model. They verified 16 and 8 output pixels respectively. The raw example also checked fence pending status in the model. The direct Linux query and VG-Lite application linked with the Linux HAL compiled and linked. Real-device execution remains unverified because no target `/dev/g2d` was available. [Software validation detail](software-evidence.md) |
| Public software reference | The generator checked the public signatures and definitions for 102 VG-Lite declarations, including the three G2D extensions. It distinguished 86 implemented functions from 16 generated stubs and embedded the checked example sources. HAL exports and callback contracts were checked separately against their header and backends. |
| Documentation-derived references | The hardware and software generator check modes passed. The independent script checked the pin appendix against the Verilator declarations and compared 34 CSR words and 70 fields and 73 implemented state words and 144 fields against their source values. |

## PDF and figure verification

| PDF | Pages | Numbered figures | Numbered technical tables |
|---|---:|---:|---:|
| GPU IP User Guide | 52 | 10 | 39 |
| GPU IP Integration Guide | 26 | 6 | 14 |
| GPU IP Software Guide | 46 | 4 | 17 |

The 20 figure placements use 19 unique SVGs because the User and Integration guides share the system-context diagram. The figure sources and generators are in the edition's figure folders. The system overview was authored in the requested Diagram Design workflow, checked with the skill's accessibility and geometry tools, and exported with the pinned skill's standalone SVG exporter. The remaining figures use the same print palette and orthogonal connector conventions with editable generator sources. All SVG roots, view boxes and accessible name/description references passed XML checks. Illustrative timing diagrams use audited RTL edges and have no measured latency scale.

The tagged A4 PDFs use the shared template and stylesheet. Each page passed the header, footer, page numbering and text-bound checks. Contact sheets for every page and full-size views of key diagrams were inspected. The review found and corrected an SVG font shorthand rendering defect, clipped connector labels, crowded labels, underallocated parameter-table columns and a broken pixel-format reference. Covers, contents, figure/table lists, headings, bookmarks and source links were checked against the final snapshot. [Build and review procedures](../README.md)

## Evidence that remains incomplete

- The working checkout has checked-in ASIC/FPGA summaries and flow scripts. Original implementation reports, UART captures and synthesized or routed netlists from the recorded runs were unavailable. The manuals cite the specific records and distinguish reported results from checks executed here.
- The latest `p23b` IHP layout completed routing and extraction. Its recorded slow-corner core-path setup estimate is 45.3 MHz against the 50 MHz target, and hold met across the three reported corners. Routed-netlist GLS passed after the review snapshot (three tests, recorded in `docs/ASIC.md`). Complete physical checks and full implementation signoff remain incomplete. Reported antenna and electrical violations are preserved. The `s13` passing synthesized-netlist tests apply at their earlier stage.
- Genesys2 and Linux target hardware were unavailable. The FPGA board comparisons are historical, and the newer timing RTL has no documented equivalent board recheck in this snapshot. The external FreePDK45 results are synthesis estimates with SRAM black boxes. No silicon measurements or conformance certification were established.
- The parameter checks cover named configurations and selected behavior. Unexercised parameter combinations, target-specific timing, actual PDK SRAM behavior in this environment, and performance over unspecified workloads remain uncharacterized.
- Before formal engineering release, attach the raw implementation results, complete the outstanding physical checks, repeat the board checks using the same production RTL configuration, and verify target software and platform-specific DMA/IRQ behavior. The source describes pending work and does not record approval.

[Technical traceability matrix](traceability.md) · [Discrepancy register](discrepancies.md) · [Independent review](independent-review.md) · [Hardware evidence](hardware-evidence.md) · [Integration evidence](integration-evidence.md) · [Software evidence](software-evidence.md)
