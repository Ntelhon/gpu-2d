---
title: GPU IP User Guide
subtitle: G2D architecture, operation and register reference
document-id: G2D-UG
audience: Hardware architects, RTL and verification engineers, SoC engineers, and technical evaluators
---

# 1. Introduction

G2D is a command-buffer-driven two-dimensional (2D) graphics processing unit. A host submits command buffers to the IP through memory-mapped control and status registers (CSRs). G2D fetches those buffers, reads draw resources, and writes pixels through its AXI4 memory manager. A system that displays the result uses a separate display controller to read the target buffer.

This guide covers the synthesizable GPU top, the optional configuration adapters and the core behavior visible to an integrator or command producer. The companion Integration Guide covers clock constraints, system wiring, build options and implementation evidence. The Software Guide covers the VG-Lite implementation and platform drivers.

The delivery baseline is the G2D v2.3 development branch identified on the cover. The silicon identification register `ID` reads `0x47324420`. The RTL CSR `VERSION` reads `0x00000400`, encoding hardware ID version 0.4.0. Command-stream version 1 describes the stream format. These identifiers serve different purposes.

*Table 1. Hardware capabilities and scope*

| Function | Implemented behavior |
|---|---|
| Rectangles and fills | Clipped rectangles with exclusive maximum coordinates. Eligible solid rectangles use a dedicated fill engine. |
| Image draws | Inverse affine or perspective transform, point and bilinear sampling, and optional Gaussian filtering under its format restrictions. |
| Vector paths | Edge-list rasterization with nonzero or even-odd fill rules. Coverage can qualify solid, image or gradient paint. |
| Gradients | Linear paint and optional radial paint. Both use the shared ramp memory. |
| Compositing | Source/destination blending with optional OpenVG, SVG2 and Porter–Duff families. Optional A8 mask and image colour processing. |
| Buffer layouts | Packed 8/16/32-bit target classes. Additional source-only packed, indexed, sub-byte and optional YUV formats. |
| Host control | Kick queue, ordered command processing, fences, sticky error status and one output interrupt. |
| System architecture | No programmable shader core, display scan-out, compressed/tiled image mode or coherent CPU cache interface is implemented in this top. |

[Active top and core](../../../rtl/top) · [Format and rendering specification](../../../spec/rendering.md) · [Feature gates](../../../rtl/cmdproc/g2d_draw_check.sv) · [Version definitions](../../../spec/regs.yaml)

# 2. System and RTL architecture

![System context showing host, memory and interrupt connections across the GPU boundary](../figures/shared/soc-context.svg)

*Figure 1. G2D system context. The host maintains ownership and visibility of command and image memory. Any display controller is external to the GPU.*

The mapped configuration aperture exposes control, status and diagnostics. The memory manager uses a separate AXI4 connection to reach command lists, source and destination images, path edges, masks and ramp or palette data. Software programs the allowed address window and observes completion from `FENCE_SEQ` or from an interrupt followed by a status check. These paths are separate even when both use `clk_i`.

![Active GPU hierarchy and its command, draw, memory and interrupt connections](../figures/hardware/core.svg)

*Figure 2. Active top and execution domains. The configuration and memory clock-domain crossings (CDCs) exist only when enabled. The CSR, parser, draw and AXI blocks remain on the core side. Arrows represent grouped connections, and block names identify RTL modules or explicitly labeled core logic.*

`g2d_top` contains the reset distributor and `g2d_core u_core`. It selects direct wiring or a channel-by-channel CDC on either system bus. A generated `g2d_top_<bus>` wrapper places an adapter before the native configuration port. It leaves the memory and interrupt interfaces intact. Production datapath and protocol modules are under `rtl/`. Behavioral RAM wrappers and technology-specific replacements are selected in the source file list. The optional showcase, CPU, bus fabric, display, verification drivers and testbenches remain outside the GPU boundary.

[Top instances and crossings](../../../rtl/top/g2d_top.sv) · [Core instances](../../../rtl/top/g2d_core.sv) · [Generated configuration wrappers](../../../rtl/wrap/generated) · [Production source list](../../../Makefile)

## 2.1 Register interface and controller

`g2d_csr_top u_csr` contains `g2d_axil2reg u_axil2reg`, `g2d_csr_regs u_regs`, `g2d_ctrl u_ctrl`, `g2d_perf u_perf` and `g2d_wsig u_wsig`. The bus adapter holds write address and write data independently, plus one read address. It arbitrates complete writes and pending reads onto a single decoded request and registers the response. An access to an unmapped word produces `SLVERR`. The register file implements byte strobes, and explicitly distinguishes persistent, action, read-only and write-one-to-clear fields.

The controller packs the high 29 address bits and 24 size bits into the kick FIFO. It tracks errors, completion sequence, idle and soft reset. The performance block counts core activity and snapshots counters for software. The write-signature block computes a running CRC over accepted write beats. The register interface can continue to service software during soft reset, which is necessary to observe `SOFT_RESET_BUSY`.

[Register adapter](../../../rtl/csr/g2d_axil2reg.sv) · [CSR hierarchy](../../../rtl/csr/g2d_csr_top.sv) · [Controller](../../../rtl/csr/g2d_ctrl.sv) · [Generated register RTL](../../../rtl/csr/generated/g2d_csr_regs.sv)

## 2.2 Command fetch and state

`g2d_cmd_fetch u_fetch` dequeues a valid kick when the command stream can accept it. The fetcher checks the buffer size and memory range, reserves FIFO capacity before issuing reads on client 0, and converts beat data into a 32-bit word stream. It attaches the word address, remaining word count and read error indication. The RAM-backed prefetch queue holds two maximum-burst-size payloads in the default design formula.

`g2d_cmd_parse u_parse` validates each header against its opcode, reserved bits, argument limits and remaining word count. It serializes state-word updates to `g2d_state u_state`. A draw with a complete and valid payload enters the check and issue stages. The active engines capture the configuration they use on draw acceptance, so a subsequent state update cannot change the in-flight draw. A fence waits for the draw engines and write path to become idle. It then reports the supplied sequence value to the controller. The parser itself does not consume another header while in its fence state.

[Fetch logic and FIFO](../../../rtl/cmdproc/g2d_cmd_fetch.sv) · [Parser state machine](../../../rtl/cmdproc/g2d_cmd_parse.sv) · [State update mask](../../../rtl/cmdproc/g2d_state.sv)

## 2.3 Draw validation, dispatch and fills

`g2d_draw_check u_check` uses the current state, target and resource extents, the window registers and the optional-feature mask. Malformed encodings are a parser error. Invalid draw state produces `BAD_STATE` and a disallowed resource range produces `ADDR_RANGE`. A failing check prevents draw issue. The AXI request splitters apply range checks again on issued memory ranges.

In `g2d_core`, the fill path requires solid rectangle paint, the base blend family with mode NONE, and dither and mask disabled. `g2d_fill u_fill` intersects the rectangle with the effective clip, builds write requests and produces packed target data and strobes. It does not read source pixels or the destination. All other draws route to `g2d_pix u_pix`. A general-pipeline draw waits for earlier write acknowledgements before it starts. Core logic selects one write producer at a time.

[Draw validator](../../../rtl/cmdproc/g2d_draw_check.sv) · [Dispatch and write mux](../../../rtl/top/g2d_core.sv) · [Solid fill engine](../../../rtl/fill/g2d_fill.sv)

## 2.4 General pixel pipeline

![General draw pipeline through coordinate walking, paint, destination and coverage joining](../figures/hardware/pixel.svg)

*Figure 3. General draw stream and join inputs. An indexed image performs the palette lookup before texel processing. In other modes the shared stage follows texel processing. The destination, path and mask streams are conditional inputs.*

The general engine splits a draw into ordered work and rejoins the results by stream position. It allows backpressure at the join and write path. A stall can propagate to the producer of an affected stream. On soft reset the destination reader can withdraw a request still held inside its request slice. The later clear resets held credits and unpack state. Register slices isolate several timing paths without changing the draw order. The following blocks operate in the core clock domain.

*Table 2. Pixel and raster blocks in functional order*

| Block and instance | Operation and connections |
|---|---|
| Walker `g2d_walk u_walk` | Generates coordinates and tags in tile/span traversal order. Sends span descriptions to destination and mask readers when required. The draw clip and target layout bound the traversal. |
| Gradient index `g2d_grad u_grad` | Derives a ramp index from position and gradient state. This revision includes the input register preceding the arithmetic. The index is carried with the pixel tag. |
| Image transform `g2d_xform u_xform` | Applies inverse-transform coefficients to the target coordinate. Affine and perspective paths differ in their arithmetic. Transformed coordinates feed sampling. |
| Sample sequencer `g2d_tex_seq u_seq` | Emits sampling groups for the selected filter and format, including groups needed for multi-plane formats. |
| Address and split `g2d_tex_addr u_tex_addr`, `g2d_tex_split u_split` | Resolve samples to byte locations, border decisions and masks. Split requests when a texel or group requires distinct cache reads. |
| Source cache `g2d_src_cache u_cache` | Looks up and queues up to four sampled line references per group. Requests missed 64-byte lines through read client 2. Data stage waits for referenced lines and supplies samples. |
| Sample merge `g2d_tex_merge u_merge` | Reassembles data from split requests and their tags into one texel group. |
| Shared ramp/CLUT `g2d_ramp u_ramp` | Read client 4 loads 256 little-endian 32-bit words. Gradient mode uses the index computed by `u_grad`. Indexed-source mode uses the texel index to read a colour look-up table (CLUT). |
| Texel pipeline `g2d_texel u_texel` | Expands formats, forms filtered image colour and source qualification. YUV conversion and colour processing depend on configuration and draw state. |
| Destination reader `g2d_dst_rd u_dst` | Queues spans, requests data through client 1, and unpacks the previous target pixel when required. |
| Mask reader `g2d_mask_rd u_mask` | Uses an embedded destination reader on client 5 for A8 spans and emits zero coverage outside the mask. |
| Path rasterizer `g2d_raster u_raster` | Starts for path draws. Fetches edge records on client 3 through `g2d_edge_load u_load` and generates coverage using `g2d_wind_acc u_acc`. |
| Join and blend `g2d_blend u_blend` | Joins paint with any required destination or path coverage and optional mask. Selects paint, combines coverage and produces the packed target pixel. |
| Write combiner `g2d_wcomb u_wcomb` | Accumulates pixel writes into two span buffers, tracks enabled bytes, and supplies address, data and strobes to the AXI write path. |

[Pixel engine and joins](../../../rtl/pix/g2d_pix.sv) · [Texel processing blocks](../../../rtl/blit) · [Gradient arithmetic and ramp](../../../rtl/gradient) · [Raster blocks](../../../rtl/raster) · [Blend arithmetic](../../../rtl/blend/g2d_blend.sv)

## 2.5 Path rasterizer internals

![Path edge loading, crossing preparation, winding accumulation and coverage sweep](../figures/hardware/raster.svg)

*Figure 4. Path coverage flow. External edge records become per-edge constants and band state before the winding sweep produces the coverage stream.*

The loader clamps coordinates to the fixed-point guard band and discards edges that cannot affect winding samples in the clipped region. It derives the stepping terms and stores constants for the active calculation. The rasterizer organizes work in bands of up to 16 rows and prepares crossing state for the active edges. A row segment is at most 256 pixels wide in the accumulator. Edge crossings update winding events. The sweep converts per-sample winding totals into coverage, applying the selected fill rule. Long edge lists can use additional passes, so the physical edge-buffer depth is not the maximum command edge count.

[Edge load and division](../../../rtl/raster/g2d_edge_load.sv) · [Band and row state](../../../rtl/raster/g2d_raster.sv) · [Winding RAMs, forwarding and sweep](../../../rtl/raster/g2d_wind_acc.sv)

## 2.6 Memory request and write-back

`g2d_axi_mst u_axi` has independent read and write engines. Requests inside the GPU carry a byte address and byte length minus one. Read client IDs are fixed: 0 command fetch, 1 destination, 2 source cache, 3 edge load, 4 ramp/CLUT and 5 mask. Each read request enters a two-entry slice. The read engine arbitrates clients and splits bursts, computes byte masks and bounds before issue, and uses ID-tagged per-client metadata to match returning data. Clients reserve space for requested beats.

The write engine uses one AXI write ID, zero. A producer submits a byte range and the beats that cover it. The engine masks bytes outside the range, queues write descriptors and tracks responses. AW and W handshakes are independent. An interconnect must accept the possibility that W is presented before AW has handshaken. Read and write quality-of-service (QoS) gates enforce optional limits on address issue. While a request is valid at the port its payload is held until accepted.

[Memory manager](../../../rtl/axi/g2d_axi_mst.sv) · [Read splitter and metadata](../../../rtl/axi/g2d_axi_rd.sv) · [Write descriptors and response tracking](../../../rtl/axi/g2d_axi_wr.sv) · [QoS gates](../../../rtl/axi/g2d_axi_qos.sv)

# 3. From a submitted operation to completion

![Host, command parser and memory sequence for successful submission and fence completion](../figures/hardware/command.svg)

*Figure 5. A successful command-buffer submission. The operation ordering is architectural. Dashed lifelines and message spacing convey order and carry no latency specification.*

1. Bring the bus domains out of coordinated reset. Confirm the hardware ID, version and build configuration. Before drawing, configure a valid address window and prepare the target and resources in memory the GPU can reach.
2. Assemble little-endian command words. Use `LOAD_STATE` to set up the target, crop and paint state and any image, path or mask resources. Include a `FENCE` with a sequence value when the host needs a definite completion point.
3. Publish CPU writes to the GPU-visible memory. Observe a nonzero `STATUS.KICK_FREE` and write `CMD_ADDR` followed by `CMD_KICK.SIZE`. Preserve the command buffer and resources while in flight.
4. The GPU fetches, decodes and executes commands in order. It validates draws before dispatch. A fence completes after earlier draws and their writes have retired.
5. Read `FENCE_SEQ` or use an enabled fence interrupt as notification to check the sequence. Ensure the CPU's view of GPU-written data is current before CPU consumption. The GPU does not perform CPU cache maintenance.

*Table 3. Representative draws after state setup*

| Operation | Issued draw and inputs | Datapath and writes |
|---|---|---|
| Solid rectangle | `DRAW_RECT`, solid colour, base NONE blend, no dither or mask | Fill clip, pack target-format pixels and issue row writes. |
| Transformed image | `DRAW_RECT` with image paint, source rectangle, inverse matrix and filter | Sample source via the cache. Read destination if required. Compose qualified pixels and write byte-enabled spans. |
| Filled path | `DRAW_PATH` with conservative bounds and edge-list address/count | Fetch edges, rasterize coverage, generate the selected paint, and blend or write each qualified pixel. |
| Linear or radial paint | Rectangle or path draw, gradient coefficients and ramp address | Generate ramp index, look up colour, combine with coverage and blend. Radial requires the corresponding feature. |

### 3.1 Stall, idle, halt and recovery

Queue space and AXI handshakes provide backpressure. Transfer and draw latency depend on command work, competing transactions and memory response. A presented AXI transaction cannot be withdrawn simply because the core stalls or begins soft reset. Kicks attempted on a full queue are dropped and set `KICK_OVF`. This error does not halt. Decode, invalid-state, address-range and memory-response errors set the respective sticky bits and can halt the command side. An AXI read fault in prefetched command data can be reported while earlier valid commands still complete. `STATUS.CMD_ACTIVE = 0` indicates that the command side and engines have settled even when queued kicks keep `IDLE` low.

Read `ERR_STATUS`, `ERR_ADDR` and `ERR_CMD_ADDR` before issuing a soft reset. Capturing the first halting error is conditioned on the halting status bits all being clear. Clearing those bits does not clear `HALTED`. To recover, write `CTRL.SOFT_RESET`, wait for its busy status to clear, and rebuild draw state. An error during rendering can leave earlier writes visible. Software must handle the target contents accordingly.

[Kick, error capture and halt](../../../rtl/csr/g2d_ctrl.sv) · [Core drain and command activity](../../../rtl/top/g2d_core.sv) · [Command stream](../../../spec/commands.md) · [Error rules](../../../spec/arch.md#8-error-handling)

# 4. Bus interfaces, clocks and reset

*Table 4. External bus choices*

| Top or port | Protocol role | Verified interface constraints |
|---|---|---|
| `g2d_top` native configuration | AXI4-Lite subordinate | 32-bit address and data, independent AW/W and response. Decode uses address bits [11:2]. AxPROT is ignored. A host must use the documented word offsets and write strobes. |
| `g2d_top_axi` | AXI4 configuration subordinate | One burst at a time. FIXED, INCR and legal WRAP bursts are split into 32-bit CSR accesses. Width is parameterized, default 64. No AWATOP port. Exclusives are treated as ordinary accesses. |
| `g2d_top_apb` | APB3/APB4-style subordinate | 32-bit single transfers with PREADY, PSLVERR and byte strobes. APB3 connections tie PSTRB high. |
| `g2d_top_ahb` | AHB-Lite subordinate | 32-bit bus, byte/halfword/word sizes. Unaligned accesses and sizes above 32 bits return the implemented two-cycle error. Each burst beat is treated as an individual access. |
| `g2d_top_obi` | OBI 1.x subordinate with 1.0 response behavior | 32-bit request/grant, one active access, one-cycle response pulse, no response ready port. |
| `g2d_top_regintf` | PULP register interface subordinate | 32-bit request held until response-ready. |
| `g2d_top_wb` | Pipelined-style Wishbone B4 subordinate | 32-bit byte-addressed access with stall and ack/err. One transfer in flight. |
| `g2d_top_tlul` | TileLink-UL-style subordinate | 32-bit A and D channels. PutFullData, PutPartialData and Get. Unsupported opcodes return an error. |
| All tops, `m_axi_*` | AXI4 memory manager | Full-width INCR bursts, 64- or 128-bit data, 32–64-bit address, sufficient ID width for six read clients. Bursts are split at `MAX_BURST_BYTES`-aligned boundaries and do not cross 4 KiB. |

These names describe the implemented interfaces and restrictions. Formal protocol certification is not specified. Appendix A lists every declared port. Common clocks, resets, memory and interrupt pins are reused by all eight tops. Configuration pins use `clk_cfg_i` only when `CFG_ASYNC=1` and otherwise use `clk_i`. Memory pins use `clk_mem_i` only when `MEM_ASYNC=1` and otherwise use `clk_i`. VALID, READY and strobes are active high. For active-low reset pins and the selectable IRQ polarity, see the following sections.

![Illustrative native AXI4-Lite write showing independent AW and W handshakes](../figures/hardware/bus.svg)

*Figure 6. Illustrated native single-domain AXI4-Lite write. The diagram shows W accepted before AW. The CSR request is issued after both are held. Registered BVALID is then held until the host accepts the response.*

The manager drives `AxSIZE` from the memory beat width, AxLOCK and AxREGION low, and the cache, protection and QoS fields from `MEM_ATTR`. The core returns byte-selection masks internally on read data and uses WSTRB for partial writes. A 64-bit memory beat allows at most 2,048 burst bytes under the 256-beat limit. A 128-bit beat allows up to 4,096 burst bytes. Defaults are 256 burst bytes, 16 outstanding reads and 8 outstanding writes. Choose the build-time limits and `MEM_QOS` values to match the fabric.

[Native pins and domain wiring](../../../rtl/top/g2d_top.sv) · [Adapter implementations](../../../rtl/adapt) · [Manager elaboration checks](../../../rtl/axi/g2d_axi_mst.sv) · [Adapter verification](../../../dv/tests/test_adapt.py) · [AXI4 adapter verification](../../../dv/tests/test_axi2axil.py)

## 4.1 Clock and reset domains

![Core clock and reset distribution with optional configuration and memory crossings](../figures/hardware/clocks.svg)

*Figure 7. Clock and reset distribution. The dashed domains exist only if enabled. All command, rendering, CSR and AXI request engines remain on the core clock.*

*Table 5. Domain ownership and synchronization*

| Domain | Clock and external reset | Internals and requirements |
|---|---|---|
| Core | `clk_i`, `rst_ni` | Rising-edge engine, CSR and core-facing CDC logic. `u_rst_core` stretches release by `RST_STAGES` rising edges, two by default. `test_mode_i=1` bypasses these stages. Tie it low for functional operation. |
| Configuration | `clk_cfg_i`, `rst_cfg_ni` | Active when `CFG_ASYNC=1`. Configuration-facing CDC side and wrapper adapter when present. Otherwise the configuration port and adapter use `clk_i`. |
| Memory | `clk_mem_i`, `rst_mem_ni` | Active when `MEM_ASYNC=1`. Memory-facing CDC side. Otherwise the memory port uses `clk_i`. |

The integrator supplies each active clock and each reset. The native top selects or crosses clock domains and creates no derived or gated clock. Inputs are active-low resets with asynchronous assertion and synchronous external release to their domain. Under asynchronous configuration, assert the resets together and release each in its own domain. Resetting one side of a live crossing independently is outside the integration contract. Hold the host off until the applicable reset has released. On the native synchronous configuration path, reset clears the holding flags, so AWREADY, WREADY and ARREADY alone do not indicate reset completion.

Each enabled CDC uses five separate dual-clock FIFOs, one per AW/W/B/AR/R channel, with Gray-pointer synchronization. Their configured depth is `2**CFG_CDC_LOG_DEPTH` or `2**MEM_CDC_LOG_DEPTH` per channel. The default depths are two and eight entries if the crossings are enabled. The source side writes storage and the destination side reads an entry only after pointer publication. The FIFO pointers and validity reset. Data arrays do not need reset.

The `G2D_CORE_PERIOD` template timing target is not a measured maximum frequency. Achieved frequencies depend on parameters, technology, topology and the actual timing report. Refer to implementation evidence in the Integration Guide.

![Illustrative asynchronous assertion and two-edge release of the native core reset path](../figures/hardware/reset.svg)

*Figure 8. Illustrative hard-reset timing with RST_STAGES=2 and test_mode_i=0. External rst_ni releases before the first labeled core edge. Internal rst_core_n rises on the second sampled high edge. Assertion clears the chain asynchronously.*

A hardware reset discards in-flight execution and restores reset values. System reset coordination must address any outstanding interconnect traffic. `CTRL.SOFT_RESET` uses a different path: it stops admission of new work, keeps presented and accepted bus transactions valid until they are handled, then pulses `soft_clr` to clear execution state including queued kicks, state registers, errors and the fence sequence. CSR configuration and performance counters remain. A soft reset does not require an external CDC reset and does not clear the write signature.

[Top resets and CDC wiring](../../../rtl/top/g2d_top.sv) · [Core reset synchronizer](../../../rtl/common/g2d_rst_sync.sv) · [FIFO synchronization](../../../rtl/cdc/g2d_cdc_fifo.sv) · [Soft-reset sequencer](../../../rtl/csr/g2d_ctrl.sv) · [Timing constraints](../../../syn/constraints/g2d_top.sdc) · [CDC verification](../../../dv/tests/test_cdc.py)

# 5. Internal storage and external memory

G2D uses same-clock RAM wrappers for bulk data, flop FIFOs for shorter queues, and register arrays for state and metadata. Appendices B and C describe the software-visible words. Internal widths below are logical data widths. Storage used by an implementation can include more bits or macros due to padding, reads, write lane mapping and placement constraints.

![Memory ownership mapping showing external buffers, AXI clients and on-chip storage groups](../figures/hardware/memory.svg)

*Figure 9. Memory ownership by data path. External buffers remain in system memory. The local memories buffer, cache or stage specific streams and are not exposed for direct CSR reads or writes.*

All arrays in Table 6 use `g2d_ram_1r1w` on `clk_i`. Each has one registered read port and one write port. A read sampled at the rising edge updates the output for the next cycle and the output retains its value until the next read. A same-edge read/write to the same address with at least one enabled write lane is disallowed in the hardware contract. Data arrays have no reset port. For entries wrapped in `g2d_fifo_ram`, a separate two-entry flop FIFO holds returning data and the RAM depth listed is the array depth.

*Table 6. Default logical RAM inventory from elaborated g2d_top*

| Use and instance beneath u_core | Arrays | Width × depth per array | Total bits | Write lanes |
|---|---:|---:|---:|---:|
| Command beats, word masks and error tags, `u_fetch.u_prefetch.u_ram` | 1 | 67 × 64 | 4,288 | 1 |
| Destination data, `u_pix.u_dst.u_buf.u_ram` | 1 | 64 × 128 | 8,192 | 1 |
| Mask data, `u_pix.u_mask.u_rd.u_buf.u_ram` | 1 | 64 × 64 | 4,096 | 1 |
| Source lines, `u_pix.u_cache.g_bank[*].u_data` | 4 | 512 × 32 | 65,536 | 8 lanes of 64 bits |
| Source sample FIFO, `u_pix.u_cache.u_pix.u_ram` | 1 | 119 × 256 | 30,464 | 1 |
| Ramp/CLUT lookup, `u_pix.u_ramp.g_bank[*].u_ram` | 2 | 32 × 128 | 8,192 | 1 |
| Edge read data, `u_pix.u_raster.u_load.u_buf.u_ram` | 1 | 64 × 64 | 4,096 | 1 |
| Edge constants, `u_pix.u_raster.u_ebuf` | 1 | 202 × 512 | 103,424 | 1 |
| Raster state, `u_pix.u_raster.g_sbuf[*].u_sbuf` | 2 | 52 × 512 | 53,248 | 1 |
| Raster active lists, `u_pix.u_raster.u_abuf` | 1 | 9 × 1,024 | 9,216 | 1 |
| Winding accumulation, `u_pix.u_raster.u_acc.g_buf[*].g_bank[*].u_ram` | 32 | 8 × 256 | 65,536 | 1 |
| Target write combiner, `u_pix.u_wcomb.u_ram` | 1 | 64 × 64 | 4,096 | 8 byte lanes |
| **Sum, RAM wrappers only** | **48** | | **360,384** | |

`DATA_W` changes beat widths and beat counts in several FIFOs, the number of ramp banks, lane width on source-cache fills and the write combiner's lane count. `MAX_BURST_BYTES` changes the command prefetch depth. `SRC_CACHE_BYTES` changes data line count. The source sample FIFO width comes from the packed request type including tags. Raster array dimensions come from internal raster parameters, which are not exposed through the GPU top. A trimmed feature mask can affect the synthesized use of RAMs. Table 6 applies to default all-feature RTL elaboration and is not a physical macro count.

*Table 7. Other storage classes*

| Class | Instances and use | Array behavior |
|---|---|---|
| CSR and draw state | Generated CSR flops and `u_state.g_word` | Stores defined fields. Undefined draw-state fields read as zero in RTL and are masked out on write. |
| Source-cache metadata | Tags, valid/pending, locks and four-way LRU in `u_pix.u_cache` | Register arrays indexed by bank, set and way. Payload lives separately in the four RAM banks. |
| Queue and issue storage | All `g2d_fifo` instances, including kick, read reply metadata, write descriptors, B addresses, span and output queues | Same-clock flop arrays with push/pop and validity count. No lane writes. Data output selected from current head, and reset clears pointers/validity. |
| Elastic staging | `g2d_spill_reg` and datapath registers | One-entry or two-entry valid/ready staging. These registers are not RAM wrapper instances. |
| Optional configuration CDC payload | `g_cfg_cdc.u_cfg_cdc`, AW/W/B/AR/R each with default 2 words | Payload widths respectively 35, 36, 2, 35 and 34 bits. Write clock follows sender, read data is visible in the receiving domain after pointer propagation. |
| Optional memory CDC payload | `g_mem_cdc.u_mem_cdc`, AW/W/B/AR/R each with default 8 words | Payload widths respectively 65, 73, 6, 65 and 71 bits at default bus widths. With wider widths these values change. |

The core options include inference-oriented behavioral RAMs, Xilinx RAM style variants, generic ASIC macro wrappers and IHP SG13G2 wrappers. Each target selects matching module definitions and libraries. No single-port wrapper is instantiated by the default core. ASIC-specific macro counts and chosen organization require a specific implementation result. RTL simulation collision checks and `DBG_STATUS.RAM_COLL` help detect disallowed collisions on the tracked arrays.

[Common RAM, FIFO and staging](../../../rtl/common) · [FPGA and ASIC replacements](../../../rtl/ram) · [CSR storage](../../../rtl/csr/generated/g2d_csr_regs.sv) · [Cache storage declarations](../../../rtl/blit/g2d_src_cache.sv) · [RAM-variant verification](../../../dv/tests/test_ram_variants.py)

## 5.1 GPU-visible memory layout

The GPU uses low 32-bit address values in command buffers and state words. With `ADDR_W > 32`, `MEM_BASE_HI` contributes the selected upper address bits to every AXI memory transaction. `ADDR_WIN_LO` and `ADDR_WIN_HI` are inclusive bounds on the low address range, in 64-byte granularity. The reset aperture permits all low addresses. The configured high address is common to the resources used by one configuration. A request that wraps the low 32-bit address does not continue into a second high region.

*Table 8. Memory layouts relevant to command producers*

| Resource | Layout and restrictions |
|---|---|
| Command list | Little-endian 32-bit words. Base aligned to 8 bytes. Length nonzero and a multiple of 8 bytes. A NOP can pad an odd count of words. |
| Packed images | Rows organized by byte stride. Target/source extents and minimum row size are checked from the selected format. Dimensions are 1 to 8,192 where the draw validator applies a buffer dimension check. |
| Pixel packing | Format selects channel order and size. For example, target BGRA8888 is B, G, R, A in increasing byte order. RGB565 places R in bits [4:0], G in [10:5] and B in [15:11] of the little-endian word. |
| Additional sources | Supported sub-byte alpha/index and source-only RGB and YUV types follow the format-specific packing rules. Check the source format, sampling and plane restrictions before constructing a draw. |
| Mask | A8 linear bytes, with a target-space origin and a stride. Out-of-layer points receive zero mask value. |
| Edge list | 16-byte-aligned base. Each little-endian record contains four signed 32-bit fixed-point coordinates `x0, y0, x1, y1`, in 1/16-pixel units. |
| Ramp or CLUT | 1,024 bytes in little-endian 32-bit entries. Base word-aligned. A matching cached lookup may be reused until invalidated by a kick or accepted write, subject to the ramp loader's state. |

Address/stride alignment depends on the format and resource. Coordinate, extent, overflow and format checks reside in the draw validator. Cache publication and invalidation at the host/GPU boundary remain a software and interconnect responsibility.

[Window address assembly](../../../rtl/axi/g2d_axi_mst.sv) · [Buffer validation](../../../rtl/cmdproc/g2d_draw_check.sv) · [Ramp reuse logic](../../../rtl/gradient/g2d_ramp.sv) · [Pixel formats and packing](../../../spec/rendering.md#32-formats-and-hardware-format-code) · [Command and edge packing](../../../spec/commands.md)

# 6. Interrupts and diagnostics

![Fence, error and idle event aggregation to the IRQ pin](../figures/hardware/interrupt.svg)

*Figure 10. The three sticky status bits are masked by enables and combined in the core domain. Output mode and polarity are selected at elaboration.*

*Table 9. Interrupt events*

| Bit | Source | Usage |
|---:|---|---|
| 0 | FENCE | `FENCE` completes with its IRQ header bit high. Read `FENCE_SEQ` to determine which sequence completed. |
| 1 | ERROR | A halting error or kick overflow is reported by the controller. Read the error status and capture registers. |
| 2 | IDLE | Controller enters idle from a non-idle state. This is separate from the steady-state `STATUS.IDLE` value. Reset initializes the previous idle state high. |

Status is sticky and write-one-to-clear. `IRQ_ENABLE` selects which pending sources reach the registered level or pulse generator. Default `irq_o` is active-high level. Pulse mode observes transitions to enabled-and-pending, can coalesce multiple new events, and inserts at least one inactive cycle between pulses. `IRQ_ACTIVE_LOW` inverts the selected signal. During asynchronous configuration, the write response crosses back after the CSR access. The IRQ follows its registered update path in the core domain. The output originates in `clk_i`, so a system with an interrupt controller in another domain must use an appropriate level or event crossing. Clearing an interrupt bit neither releases a halt nor proves completion. For a fence, check the recorded sequence after acknowledging status.

`PERF_CTRL.EN` enables counters. `CLEAR` clears them, and `SNAPSHOT` copies current values to readable shadows. `WR_SIG` is the CRC-32 over accepted core-side W beats, with disabled lanes included as zeros. It resets on hard reset or `DBG_CTRL.SIG_CLEAR`. A signature is useful for reproducibility checks because it reflects beat order and byte-lane effects, rather than a readback of the destination buffer.

[Interrupt logic and status wiring](../../../rtl/csr/g2d_ctrl.sv) · [Top IRQ selection](../../../rtl/top/g2d_top.sv) · [Counter implementation](../../../rtl/csr/g2d_perf.sv) · [Write signature](../../../rtl/csr/g2d_wsig.sv)

# 7. Command encoding and register access

The command word's most significant byte is the opcode. All command-specific bits not shown in the next table are reserved and must be zero. A payload cannot extend past the end of the submitted buffer. `LOAD_STATE` uses a separate register namespace of 128 indexed words. Software writes only implemented field bits. There is no CSR window onto that array.

*Table 10. Command stream v1 header and payload*

| Opcode | Command | Non-opcode header bits | Payload |
|---:|---|---|---|
| 0x00 | NOP | [15:0] skip count | Skip count 32-bit words. Zero consumes only the header. |
| 0x01 | LOAD_STATE | [23:16] count, [7:0] starting index | Count state words. Count is nonzero and starting index + count ≤ 128. |
| 0x10 | DRAW_RECT | None | Two signed 16-bit coordinate pairs, packed X in low half and Y in high half. First pair inclusive, second exclusive. |
| 0x11 | DRAW_PATH | None | Two bounds pairs, edge-list address, edge count in bits [23:0]. Count-word bits [31:24] must be zero. |
| 0x20 | FENCE | [0] enable fence IRQ event | One 32-bit sequence value. Completes after earlier draw writes drain. |

The configuration port decodes 32-bit words within a 4 KiB aperture. On the native adapter, upper address bits and the low two byte address bits are ignored for word decode. Unmapped words return an error. Byte strobes control writes to fields. A `wo` field reads as zero and has an action strobe. An action that requires writing 1 is identified in Appendix B. A `w1c` field clears when the corresponding bit is written as 1 in an enabled byte. Hardware set has priority over an ordinary software clear. Unimplemented bits read zero. The low six readback bits of `ADDR_WIN_HI` are implemented constant-one bits. No clear-on-read CSR is implemented.

[Command checks](../../../rtl/cmdproc/g2d_cmd_parse.sv) · [Generated register read mux and writes](../../../rtl/csr/generated/g2d_csr_regs.sv) · [Register schema](../../../spec/regs.yaml) · [C definitions](../../../sw/include/generated/g2d_regs.h)

# 8. Performance scope and limitations

Image dimensions are bounded at validation and the memory system must accommodate the resource extents. Fills, filtered image draws, destination-read blending and path traversal consume different memory and processing work. The physical SRAM capacity or burst issue limit does not establish frame rate. Each accepted full-width memory data beat carries 8 or 16 byte lanes depending on the bus width. The gradient engine has a three-stage linear path and a 38-stage radial path, including input registration. The blend engine has 16 stages and an initiation capacity of one input per core cycle while it can advance. These are local pipeline properties and do not specify the latency of a command or its achieved throughput. [Gradient valid paths](../../../rtl/gradient/g2d_grad.sv) · [Blend pipeline](../../../rtl/blend/g2d_blend.sv) Defaults, target constraints and simulation results must be kept distinct from measured hardware throughput.

The architecture has one core and one memory manager. The kick queue holds pending work, and the drawing datapaths preserve order across draws. The available pixel formats and operations are limited by the configured feature mask and by draw-state rules. Unsupported formats and invalid combinations are rejected. Absolute clock maxima, guaranteed rendering throughput across systems and full protocol certification are not characterized for this snapshot. The Integration Guide reports available ASIC and FPGA evidence by build and stage.

The second-round timing registers of this revision add latency, not traffic. Measured on the live RTL against v2.2 with the same LVGL workloads, busy cycles grew by 0.1–0.4 % in the 64-bit and the 128-bit default-outstanding configurations and by up to 2.3 % in the 128-bit test configuration with four outstanding reads. Read and write beat counts were identical. The image-path throughput checks (prf02) gave the same results as v2.2 and pass their bounds.

[Format and draw restrictions](../../../spec/rendering.md) · [Core issue and write ordering](../../../rtl/top/g2d_core.sv) · [Performance design model and v2.3 measurements (§8, §8.1)](../../../spec/bandwidth.md) · [Implementation history](../../STATUS.md)

# 9. References

- Native port definition and active design hierarchy in the pinned RTL. [g2d_top](../../../rtl/top/g2d_top.sv) · [g2d_core](../../../rtl/top/g2d_core.sv)
- Rendering, command and register specifications. [Rendering](../../../spec/rendering.md) · [Commands](../../../spec/commands.md) · [Register schema](../../../spec/regs.yaml)
- Parameter variants and functional verification entry points. [Makefile](../../../Makefile) · [Verification tests](../../../dv/tests)
- Source-to-claim engineering map. [Hardware evidence](../reports/hardware-evidence.md)

# 10. Acronyms and abbreviations

*Table 11. Acronyms used in this guide*

| Acronym | Meaning |
|---|---|
| ASIC | Application-specific integrated circuit |
| AW/W/B | AXI write address, write data and write response channels |
| AR/R | AXI read address and read data channels |
| CDC | Clock-domain crossing |
| CLUT | Colour look-up table |
| CSR | Control and status register |
| FPGA | Field-programmable gate array |
| IRQ | Interrupt request |
| QoS | Quality of service |
| RAM | Random-access memory |
| RTL | Register-transfer level |
| SoC | System on chip |
| SRAM | Static random-access memory |

# 11. Glossary

*Table 12. G2D terminology*

| Term | Meaning |
|---|---|
| Beat | One data-channel transfer when VALID and READY are high on a rising active clock edge. |
| Draw | One rectangle or path command, using the state current when it is accepted. |
| Fence | Command that reports ordered completion through a software-provided sequence value. |
| Kick | Queue submission that binds the current command address and written byte length. |
| Paint | Colour source for a draw, selected from solid, image or gradient. |
| Span | A run of pixel positions or corresponding memory bytes processed as a unit. |
| Target | GPU-visible memory image that receives the draw output. |

# Appendix A. Pin reference

These tables derive names, directions and ranges from active top and generated wrapper declarations. All unlisted ports in a wrapper are common ports listed once. Bus operation and active clock domains are described in Section 4.

<!-- BEGIN PINOUT -->

¹ Ranges are copied from the declaration. `DB = DATA_W/8`.

*Table 13. Common clock, reset and interrupt ports*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `clk_cfg_i` | input | 1 bit | Configuration clock. Used with CFG_ASYNC=1 |
| `rst_cfg_ni` | input | 1 bit | Configuration reset input, active low. Used with CFG_ASYNC=1 |
| `clk_i` | input | 1 bit | Core clock, rising edge |
| `rst_ni` | input | 1 bit | Core reset input, active low |
| `clk_mem_i` | input | 1 bit | Memory clock. Used with MEM_ASYNC=1 |
| `rst_mem_ni` | input | 1 bit | Memory reset input, active low. Used with MEM_ASYNC=1 |
| `test_mode_i` | input | 1 bit | Active-high bypass of core reset stages |
| `irq_o` | output | 1 bit | Core interrupt. IRQ_ACTIVE_LOW and IRQ_PULSE select polarity and mode |

*Table 14. Native AXI4-Lite configuration AW channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axil_awaddr_i` | input | `[31:0]` | Byte address |
| `s_axil_awprot_i` | input | `[2:0]` | Protection attribute encoding, ignored |
| `s_axil_awvalid_i` | input | 1 bit | Sender marks request or response valid |
| `s_axil_awready_o` | output | 1 bit | Receiver can accept request or response |

*Table 15. Native AXI4-Lite configuration W channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axil_wdata_i` | input | `[31:0]` | Data word or beat |
| `s_axil_wstrb_i` | input | `[3:0]` | Active-high byte-lane write enables |
| `s_axil_wvalid_i` | input | 1 bit | Sender marks request or response valid |
| `s_axil_wready_o` | output | 1 bit | Receiver can accept request or response |

*Table 16. Native AXI4-Lite configuration B channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axil_bresp_o` | output | `[1:0]` | Response status encoding |
| `s_axil_bvalid_o` | output | 1 bit | Sender marks request or response valid |
| `s_axil_bready_i` | input | 1 bit | Receiver can accept request or response |

*Table 17. Native AXI4-Lite configuration AR channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axil_araddr_i` | input | `[31:0]` | Byte address |
| `s_axil_arprot_i` | input | `[2:0]` | Protection attribute encoding, ignored |
| `s_axil_arvalid_i` | input | 1 bit | Sender marks request or response valid |
| `s_axil_arready_o` | output | 1 bit | Receiver can accept request or response |

*Table 18. Native AXI4-Lite configuration R channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axil_rdata_o` | output | `[31:0]` | Data word or beat |
| `s_axil_rresp_o` | output | `[1:0]` | Response status encoding |
| `s_axil_rvalid_o` | output | 1 bit | Sender marks request or response valid |
| `s_axil_rready_i` | input | 1 bit | Receiver can accept request or response |

*Table 19. AXI4 memory AW channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `m_axi_awid_o` | output | `[ID_W-1:0]` | Transaction ID |
| `m_axi_awaddr_o` | output | `[ADDR_W-1:0]` | Byte address |
| `m_axi_awlen_o` | output | `[7:0]` | Number of beats minus one |
| `m_axi_awsize_o` | output | `[2:0]` | Log₂ of bytes per beat, full memory beat |
| `m_axi_awburst_o` | output | `[1:0]` | Burst address progression, INCR |
| `m_axi_awlock_o` | output | 1 bit | Exclusive-access indication, tied to zero |
| `m_axi_awcache_o` | output | `[3:0]` | Memory attribute encoding |
| `m_axi_awprot_o` | output | `[2:0]` | Protection attribute encoding |
| `m_axi_awqos_o` | output | `[3:0]` | Quality-of-service attribute |
| `m_axi_awregion_o` | output | `[3:0]` | Region identifier, tied to zero |
| `m_axi_awvalid_o` | output | 1 bit | Sender marks request or response valid |
| `m_axi_awready_i` | input | 1 bit | Receiver can accept request or response |

*Table 20. AXI4 memory W channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `m_axi_wdata_o` | output | `[DATA_W-1:0]` | Data word or beat |
| `m_axi_wstrb_o` | output | `[DB-1:0]` | Active-high byte-lane write enables |
| `m_axi_wlast_o` | output | 1 bit | Final beat of a burst |
| `m_axi_wvalid_o` | output | 1 bit | Sender marks request or response valid |
| `m_axi_wready_i` | input | 1 bit | Receiver can accept request or response |

*Table 21. AXI4 memory B channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `m_axi_bid_i` | input | `[ID_W-1:0]` | Transaction ID |
| `m_axi_bresp_i` | input | `[1:0]` | Response status encoding |
| `m_axi_bvalid_i` | input | 1 bit | Sender marks request or response valid |
| `m_axi_bready_o` | output | 1 bit | Receiver can accept request or response |

*Table 22. AXI4 memory AR channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `m_axi_arid_o` | output | `[ID_W-1:0]` | Transaction ID |
| `m_axi_araddr_o` | output | `[ADDR_W-1:0]` | Byte address |
| `m_axi_arlen_o` | output | `[7:0]` | Number of beats minus one |
| `m_axi_arsize_o` | output | `[2:0]` | Log₂ of bytes per beat, full memory beat |
| `m_axi_arburst_o` | output | `[1:0]` | Burst address progression, INCR |
| `m_axi_arlock_o` | output | 1 bit | Exclusive-access indication, tied to zero |
| `m_axi_arcache_o` | output | `[3:0]` | Memory attribute encoding |
| `m_axi_arprot_o` | output | `[2:0]` | Protection attribute encoding |
| `m_axi_arqos_o` | output | `[3:0]` | Quality-of-service attribute |
| `m_axi_arregion_o` | output | `[3:0]` | Region identifier, tied to zero |
| `m_axi_arvalid_o` | output | 1 bit | Sender marks request or response valid |
| `m_axi_arready_i` | input | 1 bit | Receiver can accept request or response |

*Table 23. AXI4 memory R channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `m_axi_rid_i` | input | `[ID_W-1:0]` | Transaction ID |
| `m_axi_rdata_i` | input | `[DATA_W-1:0]` | Data word or beat |
| `m_axi_rresp_i` | input | `[1:0]` | Response status encoding |
| `m_axi_rlast_i` | input | 1 bit | Final beat of a burst |
| `m_axi_rvalid_i` | input | 1 bit | Sender marks request or response valid |
| `m_axi_rready_o` | output | 1 bit | Receiver can accept request or response |


### g2d_top_ahb

[Port declaration](../../../rtl/wrap/generated/g2d_top_ahb.sv)

*Table 24. AHB configuration signals*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_ahb_hsel_i` | input | 1 bit | Subordinate select |
| `s_ahb_haddr_i` | input | `[31:0]` | Byte address |
| `s_ahb_htrans_i` | input | `[1:0]` | Transfer type |
| `s_ahb_hwrite_i` | input | 1 bit | Write when high |
| `s_ahb_hsize_i` | input | `[2:0]` | Transfer size |
| `s_ahb_hburst_i` | input | `[2:0]` | Burst type, ignored |
| `s_ahb_hprot_i` | input | `[3:0]` | Protection, ignored |
| `s_ahb_hmastlock_i` | input | 1 bit | Lock, ignored |
| `s_ahb_hwdata_i` | input | `[31:0]` | Write data |
| `s_ahb_hready_i` | input | 1 bit | Bus address phase advances when high |
| `s_ahb_hreadyout_o` | output | 1 bit | Subordinate completion / wait |
| `s_ahb_hresp_o` | output | 1 bit | High indicates error |
| `s_ahb_hrdata_o` | output | `[31:0]` | Read data |


### g2d_top_apb

[Port declaration](../../../rtl/wrap/generated/g2d_top_apb.sv)

*Table 25. APB configuration signals*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_apb_psel_i` | input | 1 bit | Peripheral select |
| `s_apb_penable_i` | input | 1 bit | Access phase |
| `s_apb_pwrite_i` | input | 1 bit | Write when high |
| `s_apb_paddr_i` | input | `[31:0]` | Byte address |
| `s_apb_pwdata_i` | input | `[31:0]` | Write data |
| `s_apb_pstrb_i` | input | `[3:0]` | Byte enables. Tie all high for APB3 |
| `s_apb_pprot_i` | input | `[2:0]` | Protection, ignored |
| `s_apb_pready_o` | output | 1 bit | Access completed |
| `s_apb_prdata_o` | output | `[31:0]` | Read data |
| `s_apb_pslverr_o` | output | 1 bit | Access error |


### g2d_top_axi

[Port declaration](../../../rtl/wrap/generated/g2d_top_axi.sv)

*Table 26. AXI4 configuration AW channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axi_awid_i` | input | `[CFG_ID_W-1:0]` | Transaction ID |
| `s_axi_awaddr_i` | input | `[CFG_ADDR_W-1:0]` | Byte address |
| `s_axi_awlen_i` | input | `[7:0]` | Number of beats minus one |
| `s_axi_awsize_i` | input | `[2:0]` | Log₂ of bytes per beat |
| `s_axi_awburst_i` | input | `[1:0]` | Burst address progression |
| `s_axi_awlock_i` | input | 1 bit | Exclusive-access indication, processed as an ordinary access |
| `s_axi_awcache_i` | input | `[3:0]` | Memory attribute encoding, ignored |
| `s_axi_awprot_i` | input | `[2:0]` | Protection attribute encoding, ignored |
| `s_axi_awqos_i` | input | `[3:0]` | Quality-of-service attribute, ignored |
| `s_axi_awregion_i` | input | `[3:0]` | Region identifier, ignored |
| `s_axi_awvalid_i` | input | 1 bit | Sender marks request or response valid |
| `s_axi_awready_o` | output | 1 bit | Receiver can accept request or response |

*Table 27. AXI4 configuration W channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axi_wdata_i` | input | `[CFG_DATA_W-1:0]` | Data word or beat |
| `s_axi_wstrb_i` | input | `[(CFG_DATA_W/8)-1:0]` | Active-high byte-lane write enables |
| `s_axi_wlast_i` | input | 1 bit | Final beat of a burst |
| `s_axi_wvalid_i` | input | 1 bit | Sender marks request or response valid |
| `s_axi_wready_o` | output | 1 bit | Receiver can accept request or response |

*Table 28. AXI4 configuration B channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axi_bid_o` | output | `[CFG_ID_W-1:0]` | Transaction ID |
| `s_axi_bresp_o` | output | `[1:0]` | Response status encoding |
| `s_axi_bvalid_o` | output | 1 bit | Sender marks request or response valid |
| `s_axi_bready_i` | input | 1 bit | Receiver can accept request or response |

*Table 29. AXI4 configuration AR channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axi_arid_i` | input | `[CFG_ID_W-1:0]` | Transaction ID |
| `s_axi_araddr_i` | input | `[CFG_ADDR_W-1:0]` | Byte address |
| `s_axi_arlen_i` | input | `[7:0]` | Number of beats minus one |
| `s_axi_arsize_i` | input | `[2:0]` | Log₂ of bytes per beat |
| `s_axi_arburst_i` | input | `[1:0]` | Burst address progression |
| `s_axi_arlock_i` | input | 1 bit | Exclusive-access indication, processed as an ordinary access |
| `s_axi_arcache_i` | input | `[3:0]` | Memory attribute encoding, ignored |
| `s_axi_arprot_i` | input | `[2:0]` | Protection attribute encoding, ignored |
| `s_axi_arqos_i` | input | `[3:0]` | Quality-of-service attribute, ignored |
| `s_axi_arregion_i` | input | `[3:0]` | Region identifier, ignored |
| `s_axi_arvalid_i` | input | 1 bit | Sender marks request or response valid |
| `s_axi_arready_o` | output | 1 bit | Receiver can accept request or response |

*Table 30. AXI4 configuration R channel*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_axi_rid_o` | output | `[CFG_ID_W-1:0]` | Transaction ID |
| `s_axi_rdata_o` | output | `[CFG_DATA_W-1:0]` | Data word or beat |
| `s_axi_rresp_o` | output | `[1:0]` | Response status encoding |
| `s_axi_rlast_o` | output | 1 bit | Final beat of a burst |
| `s_axi_rvalid_o` | output | 1 bit | Sender marks request or response valid |
| `s_axi_rready_i` | input | 1 bit | Receiver can accept request or response |


### g2d_top_obi

[Port declaration](../../../rtl/wrap/generated/g2d_top_obi.sv)

*Table 31. OBI configuration signals*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_obi_req_i` | input | 1 bit | Access request |
| `s_obi_gnt_o` | output | 1 bit | Request grant |
| `s_obi_addr_i` | input | `[31:0]` | Byte address |
| `s_obi_we_i` | input | 1 bit | Write when high |
| `s_obi_be_i` | input | `[3:0]` | Byte enables |
| `s_obi_wdata_i` | input | `[31:0]` | Write data |
| `s_obi_rvalid_o` | output | 1 bit | One-cycle response valid |
| `s_obi_rdata_o` | output | `[31:0]` | Read data |
| `s_obi_err_o` | output | 1 bit | Response error |


### g2d_top_regintf

[Port declaration](../../../rtl/wrap/generated/g2d_top_regintf.sv)

*Table 32. REGINTF configuration signals*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_reg_valid_i` | input | 1 bit | Request valid |
| `s_reg_write_i` | input | 1 bit | Write when high |
| `s_reg_addr_i` | input | `[31:0]` | Byte address |
| `s_reg_wdata_i` | input | `[31:0]` | Write data |
| `s_reg_wstrb_i` | input | `[3:0]` | Byte enables |
| `s_reg_ready_o` | output | 1 bit | Response available |
| `s_reg_rdata_o` | output | `[31:0]` | Read data |
| `s_reg_error_o` | output | 1 bit | Response error |


### g2d_top_tlul

[Port declaration](../../../rtl/wrap/generated/g2d_top_tlul.sv)

*Table 33. TLUL configuration signals*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_tl_a_valid_i` | input | 1 bit | A-channel request valid |
| `s_tl_a_ready_o` | output | 1 bit | A-channel request ready |
| `s_tl_a_opcode_i` | input | `[2:0]` | A-channel request opcode |
| `s_tl_a_param_i` | input | `[2:0]` | A-channel parameter, ignored |
| `s_tl_a_size_i` | input | `[CFG_SIZE_W-1:0]` | A-channel transfer-size encoding |
| `s_tl_a_source_i` | input | `[CFG_SRC_W-1:0]` | A-channel source tag |
| `s_tl_a_address_i` | input | `[31:0]` | A-channel byte address |
| `s_tl_a_mask_i` | input | `[3:0]` | A-channel write byte mask |
| `s_tl_a_data_i` | input | `[31:0]` | A-channel write data |
| `s_tl_d_valid_o` | output | 1 bit | D-channel response valid |
| `s_tl_d_ready_i` | input | 1 bit | D-channel response ready |
| `s_tl_d_opcode_o` | output | `[2:0]` | AccessAck or AccessAckData |
| `s_tl_d_param_o` | output | `[2:0]` | Response parameter, zero |
| `s_tl_d_size_o` | output | `[CFG_SIZE_W-1:0]` | Echo of request size |
| `s_tl_d_source_o` | output | `[CFG_SRC_W-1:0]` | Echo of source tag |
| `s_tl_d_sink_o` | output | 1 bit | Response sink, zero |
| `s_tl_d_data_o` | output | `[31:0]` | D-channel read data |
| `s_tl_d_error_o` | output | 1 bit | Unsupported operation or internal access error |


### g2d_top_wb

[Port declaration](../../../rtl/wrap/generated/g2d_top_wb.sv)

*Table 34. WB configuration signals*

| Port | Direction | Range¹ | Function |
| --- | --- | --- | --- |
| `s_wb_cyc_i` | input | 1 bit | Bus cycle active |
| `s_wb_stb_i` | input | 1 bit | Transfer request |
| `s_wb_we_i` | input | 1 bit | Write when high |
| `s_wb_adr_i` | input | `[31:0]` | Byte address |
| `s_wb_dat_w_i` | input | `[31:0]` | Write data |
| `s_wb_sel_i` | input | `[3:0]` | Byte selects |
| `s_wb_stall_o` | output | 1 bit | Request cannot be taken |
| `s_wb_ack_o` | output | 1 bit | Successful response |
| `s_wb_err_o` | output | 1 bit | Error response |
| `s_wb_dat_r_o` | output | `[31:0]` | Read data |

<!-- END PINOUT -->

# Appendix B. Control and status registers

Each CSR is a 32-bit word. Offsets are byte offsets from the configuration aperture base. The reset readback summary includes hardware-driven reset values for an idle default build. Hardware-driven values change at run time. For `HWCFG` the value always describes the elaborated build. Fields with — in the reset column do not have storage in the generated CSR file, and the summary gives their readback where relevant. Access codes are `rw` read/write, `ro` hardware-driven read-only, `const` fixed read-only, `wo` action/write, and `w1c` sticky status cleared by writing ones. Unlisted bits are reserved.

<!-- BEGIN CSRS -->

*Table 35. Register word summary (32-bit words)*

| Word | Byte offset | Reset readback | Description |
| --- | --- | --- | --- |
| `ID` | `0x000` | `0x47324420` | IP identifier, ASCII "G2D ". |
| `VERSION` | `0x004` | `0x00000400` | IP version (from the version key of this file). |
| `HWCFG` | `0x008` | `0xFC042008` (default build) | Build-time configuration. |
| `SCRATCH` | `0x00C` | `0x00000000` | Scratch register for bus tests. |
| `CTRL` | `0x010` | `0x00000000` | Control. |
| `STATUS` | `0x014` | `0x00000401` (default, idle) | Status. |
| `IRQ_STATUS` | `0x018` | `0x00000000` | Interrupt status, write 1 to clear. |
| `IRQ_ENABLE` | `0x01C` | `0x00000000` | Interrupt enable (same bit layout as IRQ_STATUS). |
| `CMD_ADDR` | `0x020` | `0x00000000` | Address of the next command buffer to kick (8-byte aligned). |
| `CMD_KICK` | `0x024` | `0x00000000` | An enabled write to the size field queues the current CMD_ADDR and size. Full queue drops the kick and flags KICK_OVF. Soft reset drops kicks without KICK_OVF. |
| `FENCE_SEQ` | `0x028` | `0x00000000` | Value of the last completed FENCE command. |
| `ERR_STATUS` | `0x02C` | `0x00000000` | Error flags (arch.md 8). Write 1 to clear; HALTED still needs a soft reset. |
| `ERR_ADDR` | `0x030` | `0x00000000` | Captured fault address for the first halting error while the halting status bits are all clear. CMD_DECODE and BAD_STATE use zero. |
| `ERR_CMD_ADDR` | `0x034` | `0x00000000` | Captured command context at the first halting error while the halting status bits are all clear. |
| `MEM_BASE_HI` | `0x038` | `0x00000000` | Upper AXI address bits [ADDR_W-1:32] for all GPU accesses (ignored when ADDR_W = 32). |
| `ADDR_WIN_LO` | `0x040` | `0x00000000` | Lowest permitted GPU address (inclusive), 64-byte granular (rendering.md 13.2). |
| `ADDR_WIN_HI` | `0x044` | `0xFFFFFFFF` | Highest permitted GPU address (inclusive); the low 6 bits always read as 1 (rendering.md 13.2). |
| `CUR_CMD_ADDR` | `0x048` | `0x00000000` | Command header address during execution. While the parser awaits a header, the fetch word address is exposed. |
| `DBG_CTRL` | `0x04C` | `0x00000000` | Debug control (v1.8, arch.md 9.1). |
| `DBG_STATUS` | `0x050` | `0x00000000` | Debug status (v1.8, arch.md 9.1). RAM_COLL bit i is set when on-chip RAM i was read and written at the same address in one cycle (undefined data on a real RAM; never happens by design): 0 raster edge buffer, 1 raster state buffers, 2 raster active list, 3 winding accumulator, 4 write combiner, 5 source cache, 6 gradient ramp. Write 1 to clear. |
| `WR_SIG` | `0x054` | `0x00000000` | Write signature (v1.8, arch.md 9.1): CRC-32 (IEEE 802.3, as zlib.crc32) over the bytes of every AXI W beat since reset or DBG_CTRL.SIG_CLEAR, byte lanes in order, lanes with WSTRB = 0 counted as 0x00. Not changed by a soft reset. |
| `MEM_ATTR` | `0x058` | `0x00030003` | AXI attributes of the memory port (v1.9, arch.md 4.2). Used by every burst request issued after the write; a request already waiting on the bus keeps its values. Reset values are the fixed values of v1.0..v1.8 (normal non-cacheable bufferable, unprivileged secure data access, QoS 0). |
| `MEM_QOS` | `0x05C` | `0x00000000` | Memory-port throttle (v1.9, arch.md 4.2.1). RD_MAX / WR_MAX: at most this many read / write bursts outstanding (0 = only the build-time limit RD_OUTSTANDING / WR_OUTSTANDING). RD_GAP / WR_GAP: at least this many cycles without a request handshake after each AR / AW handshake (0 = none). Reset = off, which is cycle-identical to v1.8. A request already waiting on the bus is never withdrawn. |
| `PERF_CTRL` | `0x080` | `0x00000000` | Performance counter control. |
| `PERF_CYCLES` | `0x084` | `0x00000000` | Cycles while EN. |
| `PERF_BUSY_CYCLES` | `0x088` | `0x00000000` | Cycles while not IDLE. |
| `PERF_DRAWS` | `0x08C` | `0x00000000` | Draw commands completed. |
| `PERF_PIXELS_OUT` | `0x090` | `0x00000000` | Pixels written. |
| `PERF_RD_BEATS` | `0x094` | `0x00000000` | AXI R beats accepted. |
| `PERF_WR_BEATS` | `0x098` | `0x00000000` | AXI W beats sent. |
| `PERF_RD_STALL` | `0x09C` | `0x00000000` | Cycles with AR or R back-pressure. |
| `PERF_WR_STALL` | `0x0A0` | `0x00000000` | Cycles with AW, W or B back-pressure. |
| `PERF_DRAIN_CYC` | `0x0A4` | `0x00000000` | Cycles spent in draw-ordering drains. |
| `PERF_SRC_CACHE_MISS` | `0x0A8` | `0x00000000` | Source cache line misses. |

*Table 36. Implemented fields (unlisted bits are reserved)*

| Word | Field | Bits | Access | Field reset² | Description |
| --- | --- | --- | --- | --- | --- |
| `ID` | `VALUE` | `31:0` | `const` | `0x47324420` | IP identifier, ASCII "G2D ". |
| `VERSION` | `PATCH` | `7:0` | `const` | `0x0` | Patch revision |
| `VERSION` | `MINOR` | `15:8` | `const` | `0x4` | Minor revision |
| `VERSION` | `MAJOR` | `23:16` | `const` | `0x0` | Major revision |
| `HWCFG` | `DATA_BYTES` | `7:0` | `ro` | — | AXI master data width in bytes (8 or 16). |
| `HWCFG` | `ADDR_W` | `15:8` | `ro` | — | AXI master address width. |
| `HWCFG` | `KICK_DEPTH` | `20:16` | `ro` | — | Kick queue depth. |
| `HWCFG` | `CFG_ASYNC` | `24` | `ro` | — | Config-port CDC present. |
| `HWCFG` | `MEM_ASYNC` | `25` | `ro` | — | Memory-port CDC present. |
| `HWCFG` | `FEAT_FAMILY` | `26` | `ro` | — | Blend families OpenVG / SVG2 / Porter-Duff built (v1.7, EN_FAMILY). |
| `HWCFG` | `FEAT_GAUSS` | `27` | `ro` | — | Gaussian filter built (v1.7, EN_GAUSS). |
| `HWCFG` | `FEAT_YUV` | `28` | `ro` | — | YUV sources built (v1.7, EN_YUV). |
| `HWCFG` | `FEAT_COLOR` | `29` | `ro` | — | Colour unit built (v1.7, EN_COLOR). |
| `HWCFG` | `FEAT_RADIAL` | `30` | `ro` | — | Radial gradient built (v1.7, EN_RADIAL). |
| `HWCFG` | `FEAT_MASK` | `31` | `ro` | — | Mask layer built (v1.7, EN_MASK). |
| `SCRATCH` | `VALUE` | `31:0` | `rw` | `0x0` | Scratch register for bus tests. |
| `CTRL` | `SOFT_RESET` | `0` | `wo` | — | Write 1: graceful soft reset (arch.md 2.2). |
| `STATUS` | `IDLE` | `0` | `ro` | — | Kick queue empty, no command or draw in flight, no AXI outstanding. |
| `STATUS` | `HALTED` | `1` | `ro` | — | Stopped by an error; needs soft reset. |
| `STATUS` | `SOFT_RESET_BUSY` | `2` | `ro` | — | Soft reset in progress. |
| `STATUS` | `CMD_ACTIVE` | `3` | `ro` | — | Commands still executing: the command side is live or the engines are not drained (v1.4, Q-RTL-9; arch.md 8). After an AXI_RD halt, 0 means the halt has settled even with kicks queued. |
| `STATUS` | `KICK_FREE` | `12:8` | `ro` | — | Free kick queue entries. |
| `IRQ_STATUS` | `FENCE` | `0` | `w1c` | `0x0` | A FENCE with IRQ=1 completed. |
| `IRQ_STATUS` | `ERROR` | `1` | `w1c` | `0x0` | An ERR_STATUS bit was set. |
| `IRQ_STATUS` | `IDLE` | `2` | `w1c` | `0x0` | Entered idle. |
| `IRQ_ENABLE` | `FENCE` | `0` | `rw` | `0x0` | Enable the FENCE status source at the interrupt output |
| `IRQ_ENABLE` | `ERROR` | `1` | `rw` | `0x0` | Enable the ERROR status source at the interrupt output |
| `IRQ_ENABLE` | `IDLE` | `2` | `rw` | `0x0` | Enable the IDLE status source at the interrupt output |
| `CMD_ADDR` | `ADDR` | `31:3` | `rw` | `0x0` | Address of the next command buffer to kick (8-byte aligned). |
| `CMD_KICK` | `SIZE` | `23:0` | `wo` | — | Buffer size in bytes, multiple of 8, non-zero. |
| `FENCE_SEQ` | `VALUE` | `31:0` | `ro` | — | Value of the last completed FENCE command. |
| `ERR_STATUS` | `CMD_DECODE` | `0` | `w1c` | `0x0` | Malformed command stream or command buffer |
| `ERR_STATUS` | `BAD_STATE` | `1` | `w1c` | `0x0` | Draw uses invalid or unavailable state |
| `ERR_STATUS` | `ADDR_RANGE` | `2` | `w1c` | `0x0` | A command, resource or burst exceeds the programmed window |
| `ERR_STATUS` | `AXI_RD` | `3` | `w1c` | `0x0` | Memory read response reported an error |
| `ERR_STATUS` | `AXI_WR` | `4` | `w1c` | `0x0` | Memory write response reported an error |
| `ERR_STATUS` | `KICK_OVF` | `5` | `w1c` | `0x0` | Submission attempted while the kick FIFO was full. Non-halting. |
| `ERR_ADDR` | `ADDR` | `31:0` | `ro` | — | Captured fault address for the first halting error while the halting status bits are all clear. CMD_DECODE and BAD_STATE use zero. |
| `ERR_CMD_ADDR` | `ADDR` | `31:0` | `ro` | — | Captured command context at the first halting error while the halting status bits are all clear. |
| `MEM_BASE_HI` | `ADDR` | `31:0` | `rw` | `0x0` | Upper AXI address bits [ADDR_W-1:32] for all GPU accesses (ignored when ADDR_W = 32). |
| `ADDR_WIN_LO` | `ADDR` | `31:6` | `rw` | `0x0` | Lowest permitted GPU address (inclusive), 64-byte granular (rendering.md 13.2). |
| `ADDR_WIN_HI` | `ONES` | `5:0` | `const` | `0x3F` | Always reads all ones |
| `ADDR_WIN_HI` | `ADDR` | `31:6` | `rw` | `0x3FFFFFF` | Upper bits of the inclusive low-address limit |
| `CUR_CMD_ADDR` | `ADDR` | `31:0` | `ro` | — | Command header address during execution. While the parser awaits a header, the fetch word address is exposed. |
| `DBG_CTRL` | `SIG_CLEAR` | `0` | `wo` | — | Write 1: restart the write signature (WR_SIG reads 0). |
| `DBG_STATUS` | `RAM_COLL` | `6:0` | `w1c` | `0x0` | Debug status (v1.8, arch.md 9.1). RAM_COLL bit i is set when on-chip RAM i was read and written at the same address in one cycle (undefined data on a real RAM; never happens by design): 0 raster edge buffer, 1 raster state buffers, 2 raster active list, 3 winding accumulator, 4 write combiner, 5 source cache, 6 gradient ramp. Write 1 to clear. |
| `WR_SIG` | `VALUE` | `31:0` | `ro` | — | Write signature (v1.8, arch.md 9.1): CRC-32 (IEEE 802.3, as zlib.crc32) over the bytes of every AXI W beat since reset or DBG_CTRL.SIG_CLEAR, byte lanes in order, lanes with WSTRB = 0 counted as 0x00. Not changed by a soft reset. |
| `MEM_ATTR` | `AR_CACHE` | `3:0` | `rw` | `0x3` | Read address channel cache attribute |
| `MEM_ATTR` | `AR_PROT` | `6:4` | `rw` | `0x0` | Read address channel prot attribute |
| `MEM_ATTR` | `AR_QOS` | `11:8` | `rw` | `0x0` | Read address channel qos attribute |
| `MEM_ATTR` | `AW_CACHE` | `19:16` | `rw` | `0x3` | Write address channel cache attribute |
| `MEM_ATTR` | `AW_PROT` | `22:20` | `rw` | `0x0` | Write address channel prot attribute |
| `MEM_ATTR` | `AW_QOS` | `27:24` | `rw` | `0x0` | Write address channel qos attribute |
| `MEM_QOS` | `RD_MAX` | `4:0` | `rw` | `0x0` | Read outstanding-burst cap. Zero uses the build limit. |
| `MEM_QOS` | `WR_MAX` | `12:8` | `rw` | `0x0` | Write outstanding-burst cap. Zero uses the build limit. |
| `MEM_QOS` | `RD_GAP` | `23:16` | `rw` | `0x0` | Minimum core cycles without a read-address handshake after accepting AR |
| `MEM_QOS` | `WR_GAP` | `31:24` | `rw` | `0x0` | Minimum core cycles without a write-address handshake after accepting AW |
| `PERF_CTRL` | `EN` | `0` | `rw` | `0x0` | Enable performance counting |
| `PERF_CTRL` | `CLEAR` | `1` | `wo` | — | Write 1: clear all counters. |
| `PERF_CTRL` | `SNAPSHOT` | `2` | `wo` | — | Write 1: copy all counters to the readable shadows. |
| `PERF_CYCLES` | `VALUE` | `31:0` | `ro` | — | Cycles while EN. |
| `PERF_BUSY_CYCLES` | `VALUE` | `31:0` | `ro` | — | Cycles while not IDLE. |
| `PERF_DRAWS` | `VALUE` | `31:0` | `ro` | — | Draw commands completed. |
| `PERF_PIXELS_OUT` | `VALUE` | `31:0` | `ro` | — | Pixels written. |
| `PERF_RD_BEATS` | `VALUE` | `31:0` | `ro` | — | AXI R beats accepted. |
| `PERF_WR_BEATS` | `VALUE` | `31:0` | `ro` | — | AXI W beats sent. |
| `PERF_RD_STALL` | `VALUE` | `31:0` | `ro` | — | Cycles with AR or R back-pressure. |
| `PERF_WR_STALL` | `VALUE` | `31:0` | `ro` | — | Cycles with AW, W or B back-pressure. |
| `PERF_DRAIN_CYC` | `VALUE` | `31:0` | `ro` | — | Cycles spent in draw-ordering drains. |
| `PERF_SRC_CACHE_MISS` | `VALUE` | `31:0` | `ro` | — | Source cache line misses. |

<!-- END CSRS -->

² Field reset is the unshifted value inside its indicated bit range.

[CSR schema](../../../spec/regs.yaml) · [Generated offsets](../../../rtl/pkg/generated/g2d_csr_pkg.sv) · [RTL access semantics](../../../rtl/csr/generated/g2d_csr_regs.sv) · [Software offsets and masks](../../../sw/include/generated/g2d_regs.h)

# Appendix C. Command state words

State words are written by `LOAD_STATE`, using word indices. `state` denotes a command-written field. The hardware masks reserved bits and unimplemented indices and both hard and soft reset restore the indicated values. The state word is 32 bits wide. A zero in the reset readback column expresses reset state defined by the register mask and reset function, without claiming a separate software readback path.

<!-- BEGIN STATE -->

*Table 37. Register word summary (32-bit words)*

| Word | Word index | Reset readback | Description |
| --- | --- | --- | --- |
| `TGT_ADDR` | `0x00` | `0x00000000` | Target buffer GPU address. |
| `TGT_STRIDE` | `0x01` | `0x00000000` | Target stride in bytes. |
| `TGT_SIZE` | `0x02` | `0x00000000` | Target dimensions (1..8192). |
| `TGT_FMT` | `0x03` | `0x00000000` | Target pixel format (rendering.md 3.2). |
| `CLIP_MIN` | `0x04` | `0x00000000` | Scissor, inclusive minimum. |
| `CLIP_MAX` | `0x05` | `0x00000000` | Scissor, exclusive maximum (up to 8192). |
| `BLEND` | `0x08` | `0x00000000` | Blend mode (rendering.md 5.6, 5.7). |
| `ALPHA_CTRL` | `0x09` | `0x00FFFF00` | Global alpha (rendering.md 5.3, 5.5). Modes 0=NORMAL 1=GLOBAL 2=SCALED. |
| `PAINT_CTRL` | `0x0A` | `0x00000000` | Paint source and image options. |
| `PAINT_COLOR` | `0x0B` | `0x00000000` | Solid paint / multiply colour, ARGB32 (A<<24\|R<<16\|G<<8\|B). |
| `RAST_CTRL` | `0x0C` | `0x00000002` | Path rasterizer control. |
| `GAUSS_W` | `0x0D` | `0x00000000` | Gaussian edge and corner weights (rendering.md 7.3, v1.6b), signed s3.12. |
| `GAUSS_W0` | `0x0E` | `0x00000000` | Gaussian centre weight (rendering.md 7.3, v1.6b), signed s3.12. |
| `CKEY0_LO` | `0x10` | `0x00000000` | Colour key 0 low bound and enable. |
| `CKEY0_HI` | `0x11` | `0x00000000` | Colour key 0 high bound and alpha. |
| `CKEY1_LO` | `0x12` | `0x00000000` | Colour key 1 low bound and enable. |
| `CKEY1_HI` | `0x13` | `0x00000000` | Colour key 1 high bound and alpha. |
| `CKEY2_LO` | `0x14` | `0x00000000` | Colour key 2 low bound and enable. |
| `CKEY2_HI` | `0x15` | `0x00000000` | Colour key 2 high bound and alpha. |
| `CKEY3_LO` | `0x16` | `0x00000000` | Colour key 3 low bound and enable. |
| `CKEY3_HI` | `0x17` | `0x00000000` | Colour key 3 high bound and alpha. |
| `GRAD_UP` | `0x18` | `0x00000000` | Radial gradient U x coefficient (rendering.md 10.4). |
| `GRAD_UQ` | `0x19` | `0x00000000` | Radial gradient U y coefficient. |
| `GRAD_UR` | `0x1A` | `0x00000000` | Radial gradient U constant, bits 31:0 of 48-bit signed. |
| `GRAD_UR_HI` | `0x1B` | `0x00000000` | Radial gradient U constant, bits 47:32. |
| `GRAD_VP` | `0x1C` | `0x00000000` | Radial gradient V x coefficient (rendering.md 10.4). |
| `GRAD_VQ` | `0x1D` | `0x00000000` | Radial gradient V y coefficient. |
| `GRAD_VR` | `0x1E` | `0x00000000` | Radial gradient V constant, bits 31:0 of 48-bit signed. |
| `GRAD_VR_HI` | `0x1F` | `0x00000000` | Radial gradient V constant, bits 47:32. |
| `SRC_ADDR` | `0x20` | `0x00000000` | Source image GPU address. |
| `SRC_STRIDE` | `0x21` | `0x00000000` | Source stride in bytes. |
| `SRC_SIZE` | `0x22` | `0x00000000` | Source image dimensions (1..8192). |
| `SRC_FMT` | `0x23` | `0x00000000` | Source pixel format and options. |
| `SRC_RECT_MIN` | `0x24` | `0x00000000` | Source sub-rectangle, inclusive minimum. |
| `SRC_RECT_MAX` | `0x25` | `0x00000000` | Source sub-rectangle, exclusive maximum. |
| `BORDER_COLOR` | `0x26` | `0x00000000` | Texel colour outside the source rectangle under WRAP = COLOR, ARGB32 (rendering.md 7.5). |
| `CLUT_ADDR` | `0x27` | `0x00000000` | Colour table (256 x ARGB32) GPU address for indexed sources, 4-byte aligned (rendering.md 3.5). |
| `XF_A` | `0x28` | `0x00010000` | Inverse transform u row, x coefficient (s15.16). |
| `XF_B` | `0x29` | `0x00000000` | Inverse transform u row, y coefficient (s15.16). |
| `XF_C` | `0x2A` | `0x00000000` | Inverse transform u row, constant (s15.16). |
| `XF_D` | `0x2B` | `0x00000000` | Inverse transform v row, x coefficient (s15.16). |
| `XF_E` | `0x2C` | `0x00010000` | Inverse transform v row, y coefficient (s15.16). |
| `XF_F` | `0x2D` | `0x00000000` | Inverse transform v row, constant (s15.16). |
| `XF_G` | `0x2E` | `0x00000000` | Inverse transform w row, x coefficient (s1.30). |
| `XF_H` | `0x2F` | `0x00000000` | Inverse transform w row, y coefficient (s1.30). |
| `XF_I` | `0x30` | `0x40000000` | Inverse transform w row, constant (s1.30). |
| `MASK_ADDR` | `0x31` | `0x00000000` | Mask layer (A8) GPU address, any alignment (rendering.md 6.1, v1.6). |
| `MASK_STRIDE` | `0x32` | `0x00000000` | Mask layer stride in bytes. |
| `MASK_SIZE` | `0x33` | `0x00000000` | Mask layer dimensions (1..8192). |
| `MASK_ORIGIN` | `0x34` | `0x00000000` | Target position of mask pixel (0, 0), signed 16-bit each. |
| `MASK_CTRL` | `0x35` | `0x00000000` | Mask layer control (rendering.md 6.1). |
| `BLEND_FUNC` | `0x36` | `0x00000000` | Porter-Duff blend (BLEND.FAMILY = 3, rendering.md 5.7, v1.6). |
| `GRAD_P` | `0x38` | `0x00000000` | Gradient T x coefficient (rendering.md 10). |
| `GRAD_Q` | `0x39` | `0x00000000` | Gradient T y coefficient. |
| `GRAD_R` | `0x3A` | `0x00000000` | Gradient T constant, bits 31:0 of 48-bit signed. |
| `GRAD_RAMP_ADDR` | `0x3B` | `0x00000000` | Gradient ramp (256 x ARGB32) GPU address, 4-byte aligned. |
| `GRAD_R_HI` | `0x3C` | `0x00000000` | Gradient T constant, bits 47:32 of 48-bit signed (rendering.md 10.1). |
| `SRC_PLANE1_ADDR` | `0x3D` | `0x00000000` | YUV plane 1 (U V / U plane) address (rendering.md 3.7, v1.6b). |
| `SRC_PLANE2_ADDR` | `0x3E` | `0x00000000` | YUV plane 2 (V / alpha plane) address (rendering.md 3.7, v1.6b). |
| `SRC_PLANE_STRIDE` | `0x3F` | `0x00000000` | YUV plane strides in bytes (rendering.md 3.7, v1.6b). |
| `COLOR_CTRL` | `0x40` | `0x00000000` | Colour unit on the filtered image colour (rendering.md 5.2.1, v1.6b). Bit 3 earmarked for a future un-premultiply-first mode. |
| `COLOR_M0` | `0x41` | `0x00000000` | Colour matrix row A: coefficients of A and R, signed s7.8 (256 = 1.0). |
| `COLOR_M1` | `0x42` | `0x00000000` | Colour matrix row A: coefficients of G and B, signed s7.8 (256 = 1.0). |
| `COLOR_M2` | `0x43` | `0x00000000` | Colour matrix row R: coefficients of A and R, signed s7.8 (256 = 1.0). |
| `COLOR_M3` | `0x44` | `0x00000000` | Colour matrix row R: coefficients of G and B, signed s7.8 (256 = 1.0). |
| `COLOR_M4` | `0x45` | `0x00000000` | Colour matrix row G: coefficients of A and R, signed s7.8 (256 = 1.0). |
| `COLOR_M5` | `0x46` | `0x00000000` | Colour matrix row G: coefficients of G and B, signed s7.8 (256 = 1.0). |
| `COLOR_M6` | `0x47` | `0x00000000` | Colour matrix row B: coefficients of A and R, signed s7.8 (256 = 1.0). |
| `COLOR_M7` | `0x48` | `0x00000000` | Colour matrix row B: coefficients of G and B, signed s7.8 (256 = 1.0). |
| `COLOR_B0` | `0x49` | `0x00000000` | Colour matrix bias of A, signed, 1/256 channel steps. |
| `COLOR_B1` | `0x4A` | `0x00000000` | Colour matrix bias of R, signed, 1/256 channel steps. |
| `COLOR_B2` | `0x4B` | `0x00000000` | Colour matrix bias of G, signed, 1/256 channel steps. |
| `COLOR_B3` | `0x4C` | `0x00000000` | Colour matrix bias of B, signed, 1/256 channel steps. |

*Table 38. Implemented fields (unlisted bits are reserved)*

| Word | Field | Bits | Access | Field reset² | Description |
| --- | --- | --- | --- | --- | --- |
| `TGT_ADDR` | `ADDR` | `31:0` | `state` | `0x0` | Target buffer GPU address. |
| `TGT_STRIDE` | `STRIDE` | `15:0` | `state` | `0x0` | Target stride in bytes. |
| `TGT_SIZE` | `W` | `13:0` | `state` | `0x0` | Width in pixels |
| `TGT_SIZE` | `H` | `29:16` | `state` | `0x0` | Height in pixels |
| `TGT_FMT` | `FMT` | `7:0` | `state` | `0x0` | Pixel format code |
| `TGT_FMT` | `DITHER` | `8` | `state` | `0x0` | Ordered 4x4 dither on R, G, B channels packed to fewer than 8 bits (rendering.md 3.6). |
| `TGT_FMT` | `FLIP_Y` | `9` | `state` | `0x0` | Target row y stored at row H - 1 - y (rendering.md 5.8, v1.6). |
| `CLIP_MIN` | `X0` | `13:0` | `state` | `0x0` | Inclusive minimum X coordinate |
| `CLIP_MIN` | `Y0` | `29:16` | `state` | `0x0` | Inclusive minimum Y coordinate |
| `CLIP_MAX` | `X1` | `13:0` | `state` | `0x0` | Exclusive maximum X coordinate |
| `CLIP_MAX` | `Y1` | `29:16` | `state` | `0x0` | Exclusive maximum Y coordinate |
| `BLEND` | `MODE` | `3:0` | `state` | `0x0` | Blend code interpreted within the selected family |
| `BLEND` | `FAMILY` | `5:4` | `state` | `0x0` | 0 VG_LITE modes (5.6), 1 OpenVG, 2 SVG2, 3 Porter-Duff (BLEND_FUNC) (5.7, v1.6). |
| `ALPHA_CTRL` | `SRC_MODE` | `1:0` | `state` | `0x0` | Source global alpha mode |
| `ALPHA_CTRL` | `DST_MODE` | `3:2` | `state` | `0x0` | Destination global alpha mode |
| `ALPHA_CTRL` | `SRC_VALUE` | `15:8` | `state` | `0xFF` | Source global alpha value |
| `ALPHA_CTRL` | `DST_VALUE` | `23:16` | `state` | `0xFF` | Destination global alpha value |
| `PAINT_CTRL` | `SRC` | `1:0` | `state` | `0x0` | 0 SOLID, 1 IMAGE, 2 LINEAR_GRAD, 3 RADIAL_GRAD (rendering.md 10.4). |
| `PAINT_CTRL` | `IMG_MUL` | `2` | `state` | `0x0` | Image mode MULTIPLY by PAINT_COLOR. |
| `PAINT_CTRL` | `SRC_PREMUL` | `3` | `state` | `0x0` | Premultiply source texels on read. |
| `PAINT_CTRL` | `FILTER` | `4` | `state` | `0x0` | 0 POINT, 1 BILINEAR. |
| `PAINT_CTRL` | `PERSP` | `5` | `state` | `0x0` | Perspective divide enable. |
| `PAINT_CTRL` | `SPREAD` | `7:6` | `state` | `0x0` | Gradient spread: 0 PAD, 1 REPEAT, 2 REFLECT, 3 FILL. |
| `PAINT_CTRL` | `WRAP` | `10:8` | `state` | `0x0` | Image wrap: 0 NONE, 1 COLOR, 2 PAD, 3 REPEAT, 4 REFLECT (rendering.md 7.5). |
| `PAINT_CTRL` | `STENCIL` | `12` | `state` | `0x0` | Stencil image mode: the image is per-channel alpha for PAINT_COLOR (rendering.md 5.3.1, v1.6). |
| `PAINT_CTRL` | `BORDER_SOLID` | `11` | `state` | `0x0` | WRAP = COLOR only: 0 the border colour is a texel (default), 1 a plain colour for pixels whose sample centre is outside (rendering.md 7.5). |
| `PAINT_CTRL` | `GAUSS` | `13` | `state` | `0x0` | 3 x 3 Gaussian filter with GAUSS_W, overrides FILTER (rendering.md 7.3, v1.6b). |
| `PAINT_COLOR` | `ARGB` | `31:0` | `state` | `0x0` | Solid paint / multiply colour, ARGB32 (A<<24\|R<<16\|G<<8\|B). |
| `RAST_CTRL` | `FILL_RULE` | `0` | `state` | `0x0` | 0 NON_ZERO, 1 EVEN_ODD. |
| `RAST_CTRL` | `AA` | `1` | `state` | `0x1` | 1 = 16 samples, 0 = 1 sample. |
| `GAUSS_W` | `W1` | `15:0` | `state` | `0x0` | Edge weight, signed, 1/4096 units. |
| `GAUSS_W` | `W2` | `31:16` | `state` | `0x0` | Corner weight, signed, 1/4096 units. |
| `GAUSS_W0` | `W0` | `15:0` | `state` | `0x0` | Centre weight, signed, 1/4096 units. |
| `CKEY0_LO` | `B` | `7:0` | `state` | `0x0` | Inclusive lower bound for blue |
| `CKEY0_LO` | `G` | `15:8` | `state` | `0x0` | Inclusive lower bound for green |
| `CKEY0_LO` | `R` | `23:16` | `state` | `0x0` | Inclusive lower bound for red |
| `CKEY0_LO` | `EN` | `31` | `state` | `0x0` | Enable this colour key |
| `CKEY0_HI` | `B` | `7:0` | `state` | `0x0` | Inclusive upper bound for blue |
| `CKEY0_HI` | `G` | `15:8` | `state` | `0x0` | Inclusive upper bound for green |
| `CKEY0_HI` | `R` | `23:16` | `state` | `0x0` | Inclusive upper bound for red |
| `CKEY0_HI` | `ALPHA` | `31:24` | `state` | `0x0` | Alpha selected when the key matches |
| `CKEY1_LO` | `B` | `7:0` | `state` | `0x0` | Inclusive lower bound for blue |
| `CKEY1_LO` | `G` | `15:8` | `state` | `0x0` | Inclusive lower bound for green |
| `CKEY1_LO` | `R` | `23:16` | `state` | `0x0` | Inclusive lower bound for red |
| `CKEY1_LO` | `EN` | `31` | `state` | `0x0` | Enable this colour key |
| `CKEY1_HI` | `B` | `7:0` | `state` | `0x0` | Inclusive upper bound for blue |
| `CKEY1_HI` | `G` | `15:8` | `state` | `0x0` | Inclusive upper bound for green |
| `CKEY1_HI` | `R` | `23:16` | `state` | `0x0` | Inclusive upper bound for red |
| `CKEY1_HI` | `ALPHA` | `31:24` | `state` | `0x0` | Alpha selected when the key matches |
| `CKEY2_LO` | `B` | `7:0` | `state` | `0x0` | Inclusive lower bound for blue |
| `CKEY2_LO` | `G` | `15:8` | `state` | `0x0` | Inclusive lower bound for green |
| `CKEY2_LO` | `R` | `23:16` | `state` | `0x0` | Inclusive lower bound for red |
| `CKEY2_LO` | `EN` | `31` | `state` | `0x0` | Enable this colour key |
| `CKEY2_HI` | `B` | `7:0` | `state` | `0x0` | Inclusive upper bound for blue |
| `CKEY2_HI` | `G` | `15:8` | `state` | `0x0` | Inclusive upper bound for green |
| `CKEY2_HI` | `R` | `23:16` | `state` | `0x0` | Inclusive upper bound for red |
| `CKEY2_HI` | `ALPHA` | `31:24` | `state` | `0x0` | Alpha selected when the key matches |
| `CKEY3_LO` | `B` | `7:0` | `state` | `0x0` | Inclusive lower bound for blue |
| `CKEY3_LO` | `G` | `15:8` | `state` | `0x0` | Inclusive lower bound for green |
| `CKEY3_LO` | `R` | `23:16` | `state` | `0x0` | Inclusive lower bound for red |
| `CKEY3_LO` | `EN` | `31` | `state` | `0x0` | Enable this colour key |
| `CKEY3_HI` | `B` | `7:0` | `state` | `0x0` | Inclusive upper bound for blue |
| `CKEY3_HI` | `G` | `15:8` | `state` | `0x0` | Inclusive upper bound for green |
| `CKEY3_HI` | `R` | `23:16` | `state` | `0x0` | Inclusive upper bound for red |
| `CKEY3_HI` | `ALPHA` | `31:24` | `state` | `0x0` | Alpha selected when the key matches |
| `GRAD_UP` | `V` | `31:0` | `state` | `0x0` | Radial gradient U x coefficient (rendering.md 10.4). |
| `GRAD_UQ` | `V` | `31:0` | `state` | `0x0` | Radial gradient U y coefficient. |
| `GRAD_UR` | `V` | `31:0` | `state` | `0x0` | Radial gradient U constant, bits 31:0 of 48-bit signed. |
| `GRAD_UR_HI` | `V` | `15:0` | `state` | `0x0` | Radial gradient U constant, bits 47:32. |
| `GRAD_VP` | `V` | `31:0` | `state` | `0x0` | Radial gradient V x coefficient (rendering.md 10.4). |
| `GRAD_VQ` | `V` | `31:0` | `state` | `0x0` | Radial gradient V y coefficient. |
| `GRAD_VR` | `V` | `31:0` | `state` | `0x0` | Radial gradient V constant, bits 31:0 of 48-bit signed. |
| `GRAD_VR_HI` | `V` | `15:0` | `state` | `0x0` | Radial gradient V constant, bits 47:32. |
| `SRC_ADDR` | `ADDR` | `31:0` | `state` | `0x0` | Source image GPU address. |
| `SRC_STRIDE` | `STRIDE` | `15:0` | `state` | `0x0` | Source stride in bytes. |
| `SRC_SIZE` | `W` | `13:0` | `state` | `0x0` | Width in pixels |
| `SRC_SIZE` | `H` | `29:16` | `state` | `0x0` | Height in pixels |
| `SRC_FMT` | `FMT` | `7:0` | `state` | `0x0` | Pixel format code |
| `SRC_FMT` | `FORCE_OPAQUE` | `8` | `state` | `0x0` | Source alpha forced to 255 (VG_LITE_IMAGE_OPAQUE). |
| `SRC_FMT` | `SUB_ORDER` | `9` | `state` | `0x0` | Sub-byte sources: 0 first pixel in the low bits, 1 in the high bits (rendering.md 3.5). |
| `SRC_FMT` | `TRANSPARENT` | `10` | `state` | `0x0` | Skip pixels whose sampled source has A = 0 (rendering.md 5.2 step 6). |
| `SRC_FMT` | `YUV_709` | `11` | `state` | `0x0` | YUV sources: BT.709 (else BT.601) limited range (rendering.md 3.7, v1.6b). |
| `SRC_FMT` | `UV_SWAP` | `12` | `state` | `0x0` | YUV sources: U and V exchanged (VG_LITE_SWIZZLE_VU, v1.6b). |
| `SRC_FMT` | `YUV_FULL` | `13` | `state` | `0x0` | Reserved for full-range YUV (not implemented): must be 0, 1 is BAD_STATE (rendering.md 3.7, 13.1). |
| `SRC_RECT_MIN` | `X0` | `13:0` | `state` | `0x0` | Inclusive minimum X coordinate |
| `SRC_RECT_MIN` | `Y0` | `29:16` | `state` | `0x0` | Inclusive minimum Y coordinate |
| `SRC_RECT_MAX` | `X1` | `13:0` | `state` | `0x0` | Exclusive maximum X coordinate |
| `SRC_RECT_MAX` | `Y1` | `29:16` | `state` | `0x0` | Exclusive maximum Y coordinate |
| `BORDER_COLOR` | `ARGB` | `31:0` | `state` | `0x0` | Texel colour outside the source rectangle under WRAP = COLOR, ARGB32 (rendering.md 7.5). |
| `CLUT_ADDR` | `ADDR` | `31:0` | `state` | `0x0` | Colour table (256 x ARGB32) GPU address for indexed sources, 4-byte aligned (rendering.md 3.5). |
| `XF_A` | `V` | `31:0` | `state` | `0x10000` | Inverse transform u row, x coefficient (s15.16). |
| `XF_B` | `V` | `31:0` | `state` | `0x0` | Inverse transform u row, y coefficient (s15.16). |
| `XF_C` | `V` | `31:0` | `state` | `0x0` | Inverse transform u row, constant (s15.16). |
| `XF_D` | `V` | `31:0` | `state` | `0x0` | Inverse transform v row, x coefficient (s15.16). |
| `XF_E` | `V` | `31:0` | `state` | `0x10000` | Inverse transform v row, y coefficient (s15.16). |
| `XF_F` | `V` | `31:0` | `state` | `0x0` | Inverse transform v row, constant (s15.16). |
| `XF_G` | `V` | `31:0` | `state` | `0x0` | Inverse transform w row, x coefficient (s1.30). |
| `XF_H` | `V` | `31:0` | `state` | `0x0` | Inverse transform w row, y coefficient (s1.30). |
| `XF_I` | `V` | `31:0` | `state` | `0x40000000` | Inverse transform w row, constant (s1.30). |
| `MASK_ADDR` | `ADDR` | `31:0` | `state` | `0x0` | Mask layer (A8) GPU address, any alignment (rendering.md 6.1, v1.6). |
| `MASK_STRIDE` | `STRIDE` | `15:0` | `state` | `0x0` | Mask layer stride in bytes. |
| `MASK_SIZE` | `W` | `13:0` | `state` | `0x0` | Width in pixels |
| `MASK_SIZE` | `H` | `29:16` | `state` | `0x0` | Height in pixels |
| `MASK_ORIGIN` | `X` | `15:0` | `state` | `0x0` | Signed target X at mask origin |
| `MASK_ORIGIN` | `Y` | `31:16` | `state` | `0x0` | Signed target Y at mask origin |
| `MASK_CTRL` | `EN` | `0` | `state` | `0x0` | Multiply every draw's coverage by the mask. |
| `BLEND_FUNC` | `FSA` | `3:0` | `state` | `0x0` | Source alpha factor. |
| `BLEND_FUNC` | `FSC` | `8:4` | `state` | `0x0` | Source colour factor. |
| `BLEND_FUNC` | `FDA` | `12:9` | `state` | `0x0` | Destination alpha factor. |
| `BLEND_FUNC` | `FDC` | `17:13` | `state` | `0x0` | Destination colour factor. |
| `BLEND_FUNC` | `EQ` | `20:18` | `state` | `0x0` | Equation: 0 ADD, 1 SUB, 2 REVERSE_SUB, 3 MIN, 4 MAX. |
| `BLEND_FUNC` | `SCM` | `24:21` | `state` | `0x0` | Source channel mode (0..10, 15 bypass). |
| `BLEND_FUNC` | `DCM` | `28:25` | `state` | `0x0` | Destination channel mode (0..10, 15 bypass). |
| `GRAD_P` | `V` | `31:0` | `state` | `0x0` | Gradient T x coefficient (rendering.md 10). |
| `GRAD_Q` | `V` | `31:0` | `state` | `0x0` | Gradient T y coefficient. |
| `GRAD_R` | `V` | `31:0` | `state` | `0x0` | Gradient T constant, bits 31:0 of 48-bit signed. |
| `GRAD_RAMP_ADDR` | `ADDR` | `31:0` | `state` | `0x0` | Gradient ramp (256 x ARGB32) GPU address, 4-byte aligned. |
| `GRAD_R_HI` | `V` | `15:0` | `state` | `0x0` | Gradient T constant, bits 47:32 of 48-bit signed (rendering.md 10.1). |
| `SRC_PLANE1_ADDR` | `ADDR` | `31:0` | `state` | `0x0` | YUV plane 1 (U V / U plane) address (rendering.md 3.7, v1.6b). |
| `SRC_PLANE2_ADDR` | `ADDR` | `31:0` | `state` | `0x0` | YUV plane 2 (V / alpha plane) address (rendering.md 3.7, v1.6b). |
| `SRC_PLANE_STRIDE` | `S1` | `15:0` | `state` | `0x0` | Plane 1 byte stride |
| `SRC_PLANE_STRIDE` | `S2` | `31:16` | `state` | `0x0` | Plane 2 byte stride |
| `COLOR_CTRL` | `EN` | `0` | `state` | `0x0` | 4 x 5 matrix COLOR_M / COLOR_B. |
| `COLOR_CTRL` | `GAMMA` | `2:1` | `state` | `0x0` | 0 none, 1 sRGB to linear, 2 linear to sRGB (3: BAD_STATE). |
| `COLOR_M0` | `C0` | `15:0` | `state` | `0x0` | M[A][A]. |
| `COLOR_M0` | `C1` | `31:16` | `state` | `0x0` | M[A][R]. |
| `COLOR_M1` | `C0` | `15:0` | `state` | `0x0` | M[A][G]. |
| `COLOR_M1` | `C1` | `31:16` | `state` | `0x0` | M[A][B]. |
| `COLOR_M2` | `C0` | `15:0` | `state` | `0x0` | M[R][A]. |
| `COLOR_M2` | `C1` | `31:16` | `state` | `0x0` | M[R][R]. |
| `COLOR_M3` | `C0` | `15:0` | `state` | `0x0` | M[R][G]. |
| `COLOR_M3` | `C1` | `31:16` | `state` | `0x0` | M[R][B]. |
| `COLOR_M4` | `C0` | `15:0` | `state` | `0x0` | M[G][A]. |
| `COLOR_M4` | `C1` | `31:16` | `state` | `0x0` | M[G][R]. |
| `COLOR_M5` | `C0` | `15:0` | `state` | `0x0` | M[G][G]. |
| `COLOR_M5` | `C1` | `31:16` | `state` | `0x0` | M[G][B]. |
| `COLOR_M6` | `C0` | `15:0` | `state` | `0x0` | M[B][A]. |
| `COLOR_M6` | `C1` | `31:16` | `state` | `0x0` | M[B][R]. |
| `COLOR_M7` | `C0` | `15:0` | `state` | `0x0` | M[B][G]. |
| `COLOR_M7` | `C1` | `31:16` | `state` | `0x0` | M[B][B]. |
| `COLOR_B0` | `BIAS` | `19:0` | `state` | `0x0` | Colour matrix bias of A, signed, 1/256 channel steps. |
| `COLOR_B1` | `BIAS` | `19:0` | `state` | `0x0` | Colour matrix bias of R, signed, 1/256 channel steps. |
| `COLOR_B2` | `BIAS` | `19:0` | `state` | `0x0` | Colour matrix bias of G, signed, 1/256 channel steps. |
| `COLOR_B3` | `BIAS` | `19:0` | `state` | `0x0` | Colour matrix bias of B, signed, 1/256 channel steps. |

<!-- END STATE -->

² Field reset is the unshifted value inside its indicated bit range.

[State schema](../../../spec/regs.yaml) · [State indices and masks](../../../rtl/pkg/generated/g2d_state_pkg.sv) · [State storage and reset](../../../rtl/cmdproc/g2d_state.sv)

# Appendix D. Synchronous flop FIFO payloads

The instance paths below are relative to `g2d_top.u_core`. A bracket wildcard identifies replicated instances with identical geometry. The 29 arrays are distinct from the 48 RAM-wrapper arrays in Table 6. Each uses `g2d_fifo` and its push/pop protocol. The consumer sees the selected head word qualified by output-valid. Pointer and count registers, elastic slices and arithmetic stage registers are outside the payload counts.

*Table 39. Default flop FIFO payload geometry*

| Function | Instance | Arrays | Width × depth each | Total bits |
|---|---|---:|---:|---:|
| Command kicks | `u_csr.u_ctrl.u_kick_q` | 1 | 53 × 4 | 212 |
| Command RAM return stage | `u_fetch.u_prefetch.u_out` | 1 | 67 × 2 | 134 |
| Walker pixel spans | `u_pix.u_walk.u_pq` | 1 | 38 × 4 | 152 |
| Sample RAM return stage | `u_pix.u_cache.u_pix.u_out` | 1 | 119 × 2 | 238 |
| Source-cache miss queues | `u_pix.u_cache.g_mq[*].u_mq` | 4 | 31 × 4 | 496 |
| Cache fill tracking | `u_pix.u_cache.u_trk` | 1 | 7 × 16 | 112 |
| Ramp output | `u_pix.u_ramp.u_of` | 1 | 80 × 2 | 160 |
| Destination span queue | `u_pix.u_dst.u_sq` | 1 | 49 × 16 | 784 |
| Destination RAM return stage | `u_pix.u_dst.u_buf.u_out` | 1 | 64 × 2 | 128 |
| Destination unpacking queue | `u_pix.u_dst.u_uq` | 1 | 41 × 16 | 656 |
| Mask descriptors | `u_pix.u_mask.u_dq` | 1 | 27 × 8 | 216 |
| Mask span queue | `u_pix.u_mask.u_rd.u_sq` | 1 | 48 × 16 | 768 |
| Mask RAM return stage | `u_pix.u_mask.u_rd.u_buf.u_out` | 1 | 64 × 2 | 128 |
| Mask unpacking queue | `u_pix.u_mask.u_rd.u_uq` | 1 | 41 × 16 | 656 |
| Edge RAM return stage | `u_pix.u_raster.u_load.u_buf.u_out` | 1 | 64 × 2 | 128 |
| Coverage output | `u_pix.u_raster.u_acc.u_of` | 1 | 8 × 2 | 16 |
| Target write spans | `u_pix.u_wcomb.u_sq` | 1 | 41 × 32 | 1,312 |
| Target write output | `u_pix.u_wcomb.u_of` | 1 | 72 × 2 | 144 |
| AXI read response metadata | `u_axi.u_rd.g_meta[*].u_meta` | 6 | 49 × 16 | 4,704 |
| AXI write descriptors | `u_axi.u_wr.u_wdesc` | 1 | 25 × 10 | 250 |
| AXI response address tracking | `u_axi.u_wr.u_baddr` | 1 | 32 × 8 | 256 |
| **Total** | | **29** | | **11,650** |

[Flop FIFO implementation](../../../rtl/common/g2d_fifo.sv) · [Independent elaboration audit](../reports/independent-review.md)
