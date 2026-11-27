---
title: GPU IP Integration Guide
subtitle: G2D SoC attachment, implementation and bring-up
document-id: G2D-IG
audience: SoC integration, ASIC and FPGA implementation, and hardware bring-up engineers
---

# 1. Introduction

This guide takes the G2D hardware from a source checkout to a connected and testable system component. It covers the memory-mapped configuration port, system memory, reset and clock domains, technology-specific memories, implementation flows, and first-operation checks. The companion User Guide describes the internal architecture and every external pin. The Software Guide describes the command stream, driver and platform software.

## 1.1 Scope and target systems

G2D renders into buffers in system memory. The host submits work through a memory-mapped control and status register (CSR) aperture. G2D fetches command and source data and writes the results through its own AXI4 memory master port. The display controller, if present, is supplied by the SoC. Route the G2D interrupt to the SoC interrupt controller if the host uses interrupt-based completion. The default IP has one clock domain, a 32-bit AXI4-Lite configuration interface, and a 64-bit memory port. ASIC and FPGA flows in this guide are the repository's IHP SG13G2 and Digilent Genesys2 integrations. [Top-level definition](../../../rtl/top/g2d_top.sv) · [Core connections](../../../rtl/top/g2d_core.sv)

![G2D system integration showing the host, register interconnect, memory fabric, system memory and interrupt controller](../figures/shared/soc-context.svg)

*Figure 1. Reference attachment. System components are outside the GPU boundary. The configuration route carries CSR transactions. Command buffers, drawing resources and output surfaces reside on the memory route.*

## 1.2 Files and prerequisites

Build from a fixed source snapshot. Use the checked-in generated definitions with the matching RTL and software. From the repository root, run `make regs-check` with Python and PyYAML to verify the register, wrapper and packaging outputs. The SDC check in that target checks the constraint file's vocabulary. Timing a netlist requires an implementation tool and its libraries. The Verilator lint and simulation targets require Verilator 5.036 or newer and the dependencies listed under `make check-tools`. [Build recipes](../../../Makefile) · [Tools and versions](../../TOOLS.md)

*Table 1. Integration delivery files.*

| Path | Integration role |
|---|---|
| `rtl/pkg/generated/`, `rtl/pkg/g2d_pkg.sv` | Load CSR, state and gamma packages before the package consumers. The Makefile defines the package order as `RTL_PKGS`. |
| `rtl/csr/generated/g2d_csr_regs.sv`, other `rtl/` sources in `RTL_SRCS` | Generated CSR implementation and synthesizable functional units. |
| `rtl/top/g2d_top.sv`, `rtl/wrap/generated/` | Native top and configuration-bus alternatives. Select a synthesis top explicitly. |
| `g2d.core`, `Bender.yml`, `ipxact/g2d_top.xml` | FuseSoC CAPI2, Bender sources, and IEEE 1685-2014 component metadata. Select the timing, RAM and port configuration appropriate to the system. |
| `rtl/common/g2d_ram_*.sv`, `rtl/ram/` | Mutually exclusive RAM wrapper implementations. Select a single pair. |
| `syn/constraints/g2d_top.sdc` | Shared Synopsys Design Constraints (SDC) template. |
| `fpga/`, `syn/ihp/`, `scripts/asic_ihp.py` | Board-specific system logic and pin constraints, or IHP macro power and timing integration. |
| `spec/regs.yaml`, `sw/include/generated/g2d_regs.h` | Register specification and matching C definitions. |
| `dv/`, `model/`, `rtl/ram/asic/models/`, `rtl/ram/ihp/stubs/` | Verification harnesses, golden model, behavioral SRAM stand-ins and port-only lint stubs. The IHP timing and physical flow uses the PDK macro views. |

The repository has no Git submodule entries. Cheshire is an external checkout pinned to `6c6dd5e834347f72c7be31cd6c41021ec293c5b9` by the FPGA setup script. The setup applies this repository's patch and uses Bender to obtain and generate Cheshire hardware dependencies. The IHP flow reads an external open process design kit (PDK) and the SRAM library supplied in it. Keep the tool and library revisions with the output reports. [FuseSoC core](../../../g2d.core) · [Bender file list](../../../Bender.yml) · [IP-XACT component](../../../ipxact/g2d_top.xml) · [Cheshire setup](../../../fpga/scripts/setup_cheshire.sh) · [IHP flow](../../../scripts/asic_ihp.py)

# 2. Select the integration configuration

## 2.1 Native top and configuration adapters

The configuration port translates a host operation into 32-bit register accesses. The decode uses address bits `[11:2]` at the native CSR interface. Reserve a 4 KiB aperture on a 4 KiB boundary in the system address map, and block other addresses from reaching the GPU. Native AXI4-Lite ignores upper address bits, the two low byte-offset bits and AxPROT. Use aligned register offsets for word accesses and byte strobes for partial writes. The native adapter can hold address and data independently, issues a write when it has both AW and W, and serializes write and read requests into the register interface. It returns SLVERR for an unmapped CSR offset. An implementation of a configuration adapter defines its supported transactions. The table describes that implemented subset. [Native configuration adapter](../../../rtl/csr/g2d_axil2reg.sv) · [Generated CSR decode](../../../rtl/csr/generated/g2d_csr_regs.sv) · [Alternative adapters](../../../rtl/adapt)

*Table 2. Supported configuration ports and attachment rules.*

| Top | Interface | Verified source-level constraints |
|---|---|---|
| `g2d_top` | AXI4-Lite, `s_axil_*` | 32-bit address and data, 4-bit write strobes. B/R responses are held until the host accepts them. |
| `g2d_top_axi` | AXI4, `s_axi_*` | One burst at a time. Accepts legal INCR, FIXED and WRAP (2, 4, 8 or 16 transfers) and splits beats into 32-bit accesses. Preserves AXI response IDs. An exclusive access is processed as a normal access without exclusive success. Add a filter when a fabric can issue AXI5 atomic operations. |
| `g2d_top_apb` | APB3 or APB4, `s_apb_*` | 32-bit data. PREADY waits for completion and PSLVERR reports error. Tie the required PSTRB input high for APB3. PPROT has no effect on the CSR access. |
| `g2d_top_ahb` | AHB-Lite, `s_ahb_*` | 32-bit data. Byte, halfword and word writes derive strobes from HSIZE and address. Reject unsupported widths and misalignment. Connect `s_ahb_hready_i` to selected HREADY. In the single-subordinate example it may come from `s_ahb_hreadyout_o`. |
| `g2d_top_obi` | OBI 1.x, `s_obi_*` | 32-bit data. Grant indicates a free request slot. The manager must accept the response on RVALID. The adapter does not expose the optional response-ready handshake. |
| `g2d_top_regintf` | PULP register interface, `s_reg_*` | 32-bit data. Hold request valid and payload until ready, which also qualifies the response data and error. |
| `g2d_top_wb` | Wishbone B4 pipelined, `s_wb_*` | 32-bit data and byte selects. Accepts one in-flight access and stalls further requests. An early CYC drop suppresses the external response even if an accepted write completes internally. |
| `g2d_top_tlul` | TileLink-UL, `s_tl_*` | 32-bit data. PutFullData, PutPartialData and Get are supported, with errors for other opcodes. The D response is held until accepted. |

An alternative wrapper places its protocol adapter **before** the IP's optional configuration clock-domain crossing (CDC). `CFG_ASYNC` therefore determines the clock seen by the adapter as well as the wrapper pins. `DATA_W`, `ADDR_W` and `ID_W` continue to describe the GPU memory master. No configuration adapter changes those memory pin widths. The legal adapter subset is exercised by the adapter tests. Use the User Guide pin appendix when making the final port connections. [Wrapper generator](../../../scripts/gen_wrappers.py) · [Generated tops](../../../rtl/wrap/generated) · [Adapter tests](../../../dv/tests/test_adapt.py) · [AXI adapter tests](../../../dv/tests/test_axi2axil.py)

## 2.2 Top-level parameters

Choose the smallest set of overrides the integration needs. Parameter types and defaults below are the declarations at the selected revision. A stated RTL restriction is backed by an elaboration check or an implementation dependency. A documented envelope or a tested sample does not qualify all values or combinations for timing, synthesis, hardware or software interoperability.

*Table 3. Native top parameters. U32 denotes SystemVerilog `int unsigned`.*

| Identifier and type | Default | Contract and dependencies |
|---|---:|---|
| `DATA_W` U32 | 64 | RTL allows 64 or 128 bits. Sets AXI data and strobe widths, byte offset and beat size, cache/fetch beat packing, and several buffer widths and depths. |
| `ADDR_W` U32 | 32 | RTL allows 32 through 64. Sets AR/AW address pin width. The implemented bits above bit 31 come from `MEM_BASE_HI`. Command and surface addresses remain 32-bit representations inside one selected aperture. |
| `ID_W` U32 | 4 | At least 3 bits for the six read clients. Write ID is zero. Match the interconnect ID width and check response routing. The repository's Cheshire bridge uses its configured master ID width. |
| `MAX_BURST_BYTES` U32 | 256 | Power of two from 64 to 4096, limited to `256 × (DATA_W / 8)` bytes. Bounds the alignment split and sets the command prefetch capacity. For 64-bit data the effective upper bound is 2048 bytes. |
| `RD_OUTSTANDING` U32 | 16 | Read bursts permitted in flight. Sizes request metadata queues and counters. The architecture documents 1–32. Preserve response ordering for the same ID. |
| `WR_OUTSTANDING` U32 | 8 | Write bursts permitted in flight. Sizes write metadata/data tracking and counters. The architecture documents 1–32. Match the fabric's ability to accept address and data independently. |
| `KICK_DEPTH` U32 | 4 | Queued command buffer entries. The architecture documents 2–16. Count reported in `HWCFG.KICK_DEPTH` and free entries in `STATUS.KICK_FREE`. |
| `SRC_CACHE_BYTES` U32 | 8192 | Source texel cache data capacity. The architecture documents powers of two from 2048 through 32768. RTL uses four banks, four ways and 64-byte lines. The choice changes the number of sets and the RAM dimensions. |
| `CFG_ASYNC` bit | 0 | 1 enables the configuration AXI4-Lite CDC. Select `clk_cfg_i` and `rst_cfg_ni` for the adapter and cfg-side FIFO logic. |
| `MEM_ASYNC` bit | 0 | 1 enables the memory AXI4 CDC. Select `clk_mem_i` and `rst_mem_ni` for memory-side FIFO logic and pins. |
| `FEATURES` logic [5:0] | `6'h3f` | Six build-time enables for optional rendering functionality. The read-only `HWCFG` register advertises them. |
| `RST_STAGES` U32 | 2 | Core reset distribution stages. 0 bypasses the stages. The architecture documents 0–4. This setting changes core release latency and timing. |
| `SYNC_STAGES` U32 | 2 | CDC pointer synchronizer stages. RTL requires at least 2 and the architecture documents 2–4. A higher setting changes pointer visibility latency. Determine physical CDC suitability for the target library and clocks. |
| `CFG_CDC_LOG_DEPTH` U32 | 1 | Each configuration CDC channel FIFO has `2^CFG_CDC_LOG_DEPTH` entries when enabled. RTL requires at least 1. The architecture documents 1–4. |
| `MEM_CDC_LOG_DEPTH` U32 | 3 | Each memory CDC channel FIFO has `2^MEM_CDC_LOG_DEPTH` entries when enabled. RTL requires at least 1. The architecture documents 1–5. |
| `IRQ_PULSE` bit | 0 | 0 selects the registered pending level. 1 selects a core-clock pulse. The interrupt controller must support the selected mode or receive it through a suitable bridge. |
| `IRQ_ACTIVE_LOW` bit | 0 | 1 inverts the selected IRQ output. Match the SoC interrupt controller polarity. |

[Native declaration and parameter forwarding](../../../rtl/top/g2d_top.sv) · [AXI guards](../../../rtl/axi/g2d_axi_mst.sv) · [Cache geometry](../../../rtl/blit/g2d_src_cache.sv) · [Documented parameter ranges](../../../spec/arch.md) · [CDC parameters](../../../rtl/cdc/g2d_cdc_fifo.sv)

*Table 4. Parameters added by configuration wrappers.*

| Wrapper | Parameter and type | Default | Interface impact and limits |
|---|---|---|---|
| `g2d_top_axi` | `CFG_DATA_W`, U32 | 64 | AXI configuration data width, powers of two 32–512. Changes WDATA, RDATA and WSTRB. |
| `g2d_top_axi` | `CFG_ADDR_W`, U32 | 32 | AXI configuration address width, 32–64. Only the CSR aperture's word offset is decoded by the native layer. |
| `g2d_top_axi` | `CFG_ID_W`, U32 | 4 | Configuration transaction ID width for incoming and returned IDs. Use a positive width matching the host. |
| `g2d_top_tlul` | `CFG_SRC_W`, U32 | 8 | A/D source ID width. Match the host source field width. |
| `g2d_top_tlul` | `CFG_SIZE_W`, U32 | 2 | A/D size field width. Match the host size field width. This does not widen the 32-bit data interface. |

[AXI wrapper and width checks](../../../rtl/wrap/generated/g2d_top_axi.sv) · [AXI adapter](../../../rtl/adapt/g2d_axi2axil.sv) · [TileLink-UL wrapper](../../../rtl/wrap/generated/g2d_top_tlul.sv)

The generated FuseSoC configuration exposes `DATA_W`, `ADDR_W`, `CFG_ASYNC` and `MEM_ASYNC`. Other customizations can be applied at RTL instantiation. Internal local parameters such as `DB = DATA_W / 8`, the six AXI read clients in `g2d_core`, and cache bank and way counts are implementation constants. `SYNTHESIS` in the IHP converter selects synthesis preprocessing and removes simulation guards. `FUNCTIONAL` is used with the IHP simulation models in the memory tests. Neither preprocessing define is a feature control. [FuseSoC parameter definitions](../../../g2d.core) · [Core](../../../rtl/top/g2d_core.sv) · [IHP converter](../../../scripts/asic_ihp.py) · [RAM test build defines](../../../dv/tests/test_ram_variants.py)

![G2D configuration dependency diagram showing effects of width, async, optional feature, and interrupt parameters](../figures/integration/options.svg)

*Figure 2. Parameter dependencies. Each arrow leads to the corresponding functional area or externally visible interface.*

## 2.3 Optional graphics functions

Clear a `FEATURES` bit at elaboration to disable the associated graphics function while keeping the CSR and bus structure. A command that requires a disabled function is rejected with `BAD_STATE` when the relevant draw validation condition applies. The VG-Lite driver reads `HWCFG` and gates corresponding feature queries and API paths. A bit set to 1 enables the RTL capability within its normal mode and format restrictions. Removal of particular gates or macros is a synthesis result and depends on the tool and parameters. [Feature constants](../../../rtl/pkg/g2d_pkg.sv) · [Build status encoding](../../../rtl/csr/g2d_ctrl.sv) · [Draw validation](../../../rtl/cmdproc/g2d_draw_check.sv) · [Feature test](../../../dv/tests/test_feat.py) · [VG-Lite driver](../../../sw/driver/vg_lite)

*Table 5. Optional capabilities and discovery bits.*

| FEATURES bit | HWCFG bit | Function gated by the build |
|---:|---:|---|
| 0 | 26 | OpenVG, SVG2 and Porter-Duff blend families. Base blending remains available. |
| 1 | 27 | Gaussian filtering for applicable image formats. |
| 2 | 28 | YUV source handling and conversion. |
| 3 | 29 | Image color processing including color matrix and gamma selection. |
| 4 | 30 | Radial-gradient paint. Linear-gradient paint remains available. |
| 5 | 31 | Mask-layer access and coverage. |

For example, `FEATURES=6'h30` enables radial gradients and masking among these six optional functions. The all-on and all-off cases have dedicated feature tests. Intermediate masks and the product's buffer and content workloads need their own qualification. The FPGA `FPGA_TRIM_MASK` removes resources from **Cheshire**, whereas `G2D_FPGA_FEATURES` sets the six GPU build enables through the generated board top. [Feature tests](../../../dv/tests/test_feat.py) · [Board top generator](../../../fpga/scripts/gen_top.py)

# 3. Connect the interfaces

## 3.1 Host configuration and address map

On the host fabric, map the CSR aperture as device I/O. Reserve a disjoint normal-memory region for GPU-visible commands, surfaces and auxiliary data. The native GPU AXI master has no memory-management unit or cache-snoop interface at its boundary. A platform may supply external address translation or an external coherency mechanism. Ensure that GPU bus addresses, software buffer addresses, and the GPU access-window settings agree after translation. Run configuration writes that alter the GPU memory aperture while idle. [Top boundary](../../../rtl/top/g2d_top.sv) · [Memory address assembly](../../../rtl/axi/g2d_axi_mst.sv) · [Bare-metal HAL](../../../sw/hal/baremetal/g2d_hal_baremetal.c)

*Table 6. Initial register and runtime policy controls.*

| Control | Effect and integration rule |
|---|---|
| `MEM_BASE_HI` (0x038) | With `ADDR_W > 32`, provides the common high bits for GPU memory requests. With `ADDR_W = 32`, the register has no effect on the memory address pins. |
| `ADDR_WIN_LO` (0x040), `ADDR_WIN_HI` (0x044) | Inclusive, low-32-bit memory window with 64-byte granularity. Upper-limit low bits read as ones. Give command buffers and drawing data legal addresses within this window. The fabric remains responsible for access control independent of GPU programming. |
| `MEM_ATTR` (0x058) | Provides per-direction AXI cache, protection and QoS attributes. Reset gives AxCACHE 3, AxPROT 0 and AxQOS 0. Program for the memory system. A burst already presented retains its attributes through a stall. |
| `MEM_QOS` (0x05C) | `RD_MAX` and `WR_MAX` (5 bits each), with zero retaining the corresponding build-time limit. `RD_GAP` and `WR_GAP` (8 bits each) hold off new handshakes for the specified number of core cycles after a handshake. Zero adds no gap. With async memory enabled the control sits on the core side of the crossing. |
| `IRQ_ENABLE`, `IRQ_STATUS` (0x01C, 0x018) | Enable selected causes and acknowledge using write-one-to-clear status bits. They operate in the core domain. |
| `CTRL.SOFT_RESET` (0x010 bit 0) | Write 1 to request a graceful reset. Stop submitting work and wait for `STATUS.SOFT_RESET_BUSY` to clear before resuming. |

[Register definitions](../../../spec/regs.yaml) · [Throttle handshake and count](../../../rtl/axi/g2d_axi_qos.sv) · [QoS placement](../../../rtl/axi/g2d_axi_mst.sv)

For a TrustZone design, place configuration access under the intended security policy or have the fabric force the permitted security attribute on GPU memory requests. `MEM_ATTR` resets `AR_PROT` and `AW_PROT` to 0, which denotes unprivileged Secure data under AXI. A master with CSR write access can change those fields. The active RTL has no attribute lock. Treat the hardware address window as an address-range check and enforce system isolation in the fabric. [Configuration security rules](../../INTEGRATION.md#4-memory-port-and-quality-of-service) · [Register fields](../../../spec/regs.yaml)

## 3.2 AXI4 memory fabric

- Connect AW, W, B, AR and R with independent AXI ready/valid handshakes. The fabric must accept legal independent advancement of AW and W. W can be offered before an AW handshake. Use each channel's ready signals to apply backpressure.
- The engines issue INCR bursts with beat size equal to the full data width. Byte lane masks handle partial writes. Read handling selects the requested byte lanes from full-width beats. Requests split at `MAX_BURST_BYTES`-aligned boundaries, which also prevent a burst crossing 4 KiB. Accept the returned low-address window fault when a request cannot fit within the configured GPU aperture.
- Route read responses with the issued ARID. The read engine uses one ID per client and tracks outstanding metadata by ID. Preserve order within each ID. Writes use AWID 0. Complete every accepted read burst and write with the corresponding final beat or completion response so fences and graceful reset can drain.
- AWLOCK, ARLOCK, AWREGION and ARREGION are driven to zero. The GPU memory port has no USER field. If the fabric's convention requires USER or atomic sidebands, connect them according to the fabric's non-atomic transaction convention, as the Cheshire bridge does.
- Return bus errors through AXI responses. The memory engines flag read/write errors and the controller records the fault and halts as defined by `ERR_STATUS`; fabric errors do not turn into successful draw completion. Ordinary external memory must tolerate the full beat accesses aligned by the engine at either end of a buffer.

In the synchronous memory configuration, incoming read ID can affect outgoing RREADY combinationally through client selection. Include this path in boundary timing analysis. If the fabric requires a registered boundary, qualify the chosen register slice or crossing with the actual bus and timing checks. [Read response routing](../../../rtl/axi/g2d_axi_rd.sv#L267-L283)

[Read engine](../../../rtl/axi/g2d_axi_rd.sv) · [Write engine](../../../rtl/axi/g2d_axi_wr.sv) · [Memory port attributes](../../../rtl/axi/g2d_axi_mst.sv) · [Error controller](../../../rtl/csr/g2d_ctrl.sv)

## 3.3 Interrupt, debug and miscellaneous connections

The default `irq_o` is a registered active-high level for any pending enabled FENCE, ERROR or IDLE cause. Pulse mode detects a rising condition in the enabled-status vector. Simultaneous events can coalesce. A newly pending condition detected during a pulse is retained for a subsequent pulse with an inactive cycle between. `IRQ_ACTIVE_LOW` inverts the selected result. When the interrupt controller is in another domain, use a crossing appropriate to a registered level or a core-clock pulse. The IP's bus CDCs do not transfer IRQ. When interrupts are not used, software can poll completion and error CSRs. [Pending and pulse logic](../../../rtl/csr/g2d_ctrl.sv) · [Output selection and inversion](../../../rtl/top/g2d_top.sv)

Debug and performance facilities are accessed through CSRs, including `DBG_STATUS.RAM_COLL`, `WR_SIG` and the `PERF_*` snapshots. There is no external display stream, debug trace bus, or dedicated clock-enable input in the top-level port lists. Tie `test_mode_i` low in functional service and apply the same case analysis in functional timing. The high value selects a core reset-distribution bypass. Adding a scan/MBIST flow is a separate physical integration task. [Top-level ports](../../../rtl/top/g2d_top.sv) · [Register specification](../../../spec/regs.yaml) · [Reset bypass](../../../rtl/common/g2d_rst_sync.sv)

## 3.4 Checked RTL attachment example

The accompanying [single-clock integration wrapper](examples/g2d_ig_single_clock.sv) connects the entire native AXI4-Lite and AXI4 memory interfaces as named ports. The host-side fabric decodes the CSR base, provides both clocks and reset on the system domain, and connects the active-high level interrupt. The example interface widths are 32-bit configuration, 64-bit memory data, 32-bit memory address and 4-bit memory ID. The approach also applies to an alternative configuration adapter by replacing the IP instance and wiring the corresponding protocol. This example is a structural attachment, so it leaves memory and interrupt-controller behavior to the rest of the system.

```systemverilog
g2d_top #(
  .DATA_W(64),
  .ADDR_W(32),
  .ID_W(4),
  .CFG_ASYNC(1'b0),
  .MEM_ASYNC(1'b0),
  .IRQ_PULSE(1'b0),
  .IRQ_ACTIVE_LOW(1'b0)
) u_g2d (
  .clk_i(clk_i), .rst_ni(rst_ni),
  .clk_cfg_i(clk_i), .rst_cfg_ni(rst_ni),
  .clk_mem_i(clk_i), .rst_mem_ni(rst_ni),
  .test_mode_i(1'b0),
  // Continued in g2d_ig_single_clock.sv: all AXI and IRQ connections.
  .irq_o(irq_o)
);
```

The abbreviated listing illustrates parameter and domain connections. Use the complete source for elaboration. For a reference that carries a full AXI4 configuration port and wider memory addresses, the FPGA bridge `g2d_cheshire` instantiates `g2d_top_axi` behind an AXI atomic-operation filter and sends its memory traffic to the external Cheshire AXI manager port. [Cheshire integration RTL](../../../fpga/cheshire/g2d_cheshire.sv)

# 4. Clock and reset integration

## 4.1 Clock domains and concurrency

Supply a rising-edge clock at `clk_i` for the core. With `CFG_ASYNC=0`, configuration runs on it, including a generated wrapper's protocol adapter. With `MEM_ASYNC=0`, the memory port is also in this domain. Tie unused clock and reset pairs to the core-domain pair as in the single-clock example. Each enabled CDC introduces a FIFO for each independent AXI channel. The FIFOs store data in the sending domain and transfer Gray-encoded pointers through per-direction synchronizers. The receiver sees a qualified payload only after the pointer becomes visible. Configuration and memory can independently use separate clock and reset pairs. The CSR bank, render pipeline and AXI engines stay in the core. [Native CDC branches](../../../rtl/top/g2d_top.sv) · [AXI4-Lite CDC](../../../rtl/cdc/g2d_cdc_axil.sv) · [AXI4 CDC](../../../rtl/cdc/g2d_cdc_axi.sv) · [FIFO pointer logic](../../../rtl/cdc/g2d_cdc_fifo.sv)

## 4.2 System reset sequence

![A common reset controller asserting the core, configuration and memory resets with per-domain release](../figures/integration/reset.svg)

*Figure 3. Reset ownership with both CDCs enabled. The SoC generates the active-low input resets and synchronizes release per clock. The IP separately distributes the core reset through its configured stages.*

1. Assert `rst_ni`, `rst_cfg_ni` and `rst_mem_ni` together when using either CDC. Assertion is asynchronous. A one-sided reset can clear one client's FIFO pointers while the other side retains state and is outside the design's reset contract.
2. Establish the clocks. Use an external deassertion synchronizer for each active domain. Release each active-low reset on its respective clock. Keep upstream VALID inactive until reset release at both ends of each link. For example, the native configuration bridge drives address/data READY from empty holding registers, so READY can be high during reset.
3. In functional mode, the core's `g2d_rst_sync` then advances release by `RST_STAGES` rising edges. Default 2 means two core-clock edges after `rst_ni` goes high. In the single-clock build, start no configuration transaction until `RST_STAGES` + 1 core cycles after `rst_ni` rises: the bridge's READY is already high while the distributed core reset still holds it, and a request started in that window completes its handshake but is lost. A later revision gates READY until the core reset is released. In a CDC build the port-side logic uses its domain reset directly. In a synchronous generated wrapper the adapter selects the external core reset, while the core itself uses the distributed reset. Each `g2d_cdc_fifo` has both of its pointer domains reset through the corresponding core or port reset.
4. Begin bring-up with a read of ID, VERSION and HWCFG. Hard reset discards local transactions, including CDC FIFO state. The system must deal with any fabric transactions already accepted outside the IP.
5. Use the soft-reset CSR while the system clocks and fabric remain functional. The controller stops new engine work, waits for drain, and clears pipeline and queue state. It needs the fabric to return completions. This operation does not assert pin resets or clear the CDC FIFOs as a hard reset would.

[Wrapper clock/reset select](../../../rtl/wrap/generated/g2d_top_axi.sv) · [Reset distribution](../../../rtl/common/g2d_rst_sync.sv) · [Core reset logic](../../../rtl/csr/g2d_ctrl.sv) · [Reset sequence architecture](../../../spec/arch.md)

## 4.3 Constraints and timing responsibilities

Set `G2D_CORE_PERIOD` and any enabled `G2D_CFG_PERIOD` or `G2D_MEM_PERIOD` to the actual implementation clocks in nanoseconds. Set `G2D_CFG_ASYNC` and `G2D_MEM_ASYNC` to match the RTL build. Adjust the configuration and memory port patterns if the tool sees wrapper-level names. For example, the template default `s_*` selects the configuration port family on the IP top. Set input/output budgets and uncertainty for the SoC. The template's 1.667 ns core default is a design target and carries no guaranteed operating frequency. Its other defaults are configuration period 10.0 ns, memory period 1.667 ns, external input and output budget fractions 0.6, and uncertainty 0.05 ns.

The SDC template creates clocks for the active domains, times reset and interrupt pins, applies functional `test_mode_i` case analysis, and gives asynchronous paths a maximum delay equal to the faster of the two periods with hold checks disabled on those inter-domain paths. Preserve these bounds when adding surrounding design constraints. Blanket clock-group exceptions can remove the delay constraints. Arrange synchronizer instances for the technology's CDC flow. Check timing recovery/removal, pointer skew or delay, and reset assumptions in post-route timing and CDC reports. For Vivado, the separate board Tcl sets datapath-only and bus-skew bounds for pointers, bounds FIFO storage paths, and constrains the reset and interrupt crossings. [SDC template](../../../syn/constraints/g2d_top.sdc) · [Vivado CDC Tcl](../../../fpga/genesys2/g2d_cdc.tcl) · [SDC vocabulary checker](../../../scripts/check_sdc.py)

# 5. RAM and external memory integration

## 5.1 Local RAM contract

The logical main datapath memories are exposed through wrappers selected in the source file list. `g2d_ram_1r1w` has a single clock, one independently enabled synchronous read and one write. Sampling an enabled address at a rising edge updates the registered read value after that edge. With read disabled, the previous output holds. A concurrent read and enabled write to different addresses are permitted. A same-address read and enabled write is outside the contract and raises `coll_o`. The behavioral model's old-data result in that case must not be depended on. For `g2d_ram_sp`, `en_i` enables one operation and `we_i` selects a write. A write leaves the registered read output unchanged. Both wrappers use `BE_W` equal-width write lanes, so `WIDTH` must be a multiple of `BE_W`. These wrappers have no reset or guaranteed initialization. Surrounding pointers and validity logic qualify use. CDC FIFOs and flop queues are separate storage and are not replaced by the RAM wrappers. [Dual-port contract](../../../rtl/common/g2d_ram_1r1w.sv) · [Single-port contract](../../../rtl/common/g2d_ram_sp.sv) · [CDC storage](../../../rtl/cdc/g2d_cdc_fifo.sv)

![RAM replacement paths from common wrapper names to behavioral, Xilinx, compiler and IHP implementations](../figures/integration/ram.svg)

*Figure 4. RAM selection is a file-list decision. Use one definition for each wrapper name and qualify the technology-specific backend against the common port contract.*

## 5.2 Implementation choices

*Table 7. RAM implementations and selection evidence.*

| Implementation | How to select | What integration must verify |
|---|---|---|
| Behavioral | `rtl/common/g2d_ram_1r1w.sv` and `g2d_ram_sp.sv`. Default in the checked-in source lists and the supplied FPGA build. | Correct synchronous read latency, lane data and enable mapping, and tool inference results if synthesized. |
| Xilinx attributes | Replace the two common sources with `rtl/ram/xilinx/` equivalents or select the relevant package target. | The default threshold `BRAM_MIN_BITS=4096` requests block inference at or above that size and distributed inference below. Read/write behavior stays the same at the RTL interface. Confirm actual BRAM/LUTRAM mapping and the inferred output stages in reports. |
| Compiler-style ASIC | Replace with `rtl/ram/asic/` and bind physical macros or shims for `g2d_sram_2p` and `g2d_sram_1p`. | Active-low chip enable and bit-write masks, one read and one write port on the dual-port mapping, output hold, timing/physical views. The supplied `models/` sources are behavioral stand-ins. The supplied wrappers tie memory built-in self-test (MBIST) access controls inactive. |
| IHP SG13G2 | Use `rtl/ram/ihp/` as selected by `scripts/asic_ihp.py`. Include IHP tile wrapper modules and bind the PDK SRAMs. | For the dual-port wrapper, each independently written lane is tiled across supported depths 64, 256, 512 and 1024, with appropriate width padding. Logical arrays below 1024 bits or beyond supported depth use flop storage at the default policy. Qualify all LEF, GDS, Liberty and simulation views, pin ties, supply nets and macro placement. The single-port mapping has its own depth table through 4096. |

The IHP flow maps read and write to separate macro ports, using lane-derived macro write enables. It ties off the macro's BIST controls where present and uses the delay selection in the tile RTL. Preserve the SRAM power-domain connections described by the IHP power distribution network (PDN) configuration. On a different process, adapt the low-level port polarities and masks while preserving the logical latency and collision contract. Run the appropriate `dv/tests/test_ram_variants.py` cases to exercise render reads, writes and bit masking, and verify generated static timing analysis (STA) against the actual macro models. Port-only stub lint exercises connectivity and does not test SRAM data behavior. [Xilinx wrapper](../../../rtl/ram/xilinx/g2d_ram_1r1w.sv) · [Compiler wrapper](../../../rtl/ram/asic/g2d_ram_1r1w.sv) · [IHP wrappers](../../../rtl/ram/ihp) · [PDN](../../../syn/ihp/pdn_cfg.tcl) · [RAM tests](../../../dv/tests/test_ram_variants.py)

## 5.3 System-memory ownership and coherency

Allocate GPU buffers in normal memory backed by an AXI target that accepts full-width beat accesses. Host software is responsible for the command layout, formats, alignment and strides described in the User and Software Guides. Before a kick, make the command list and its CPU-written inputs visible to G2D. After a completion fence, make GPU-written bytes visible to the CPU or display client. On a noncoherent platform this means cache maintenance or suitable uncached mappings. Use the platform HAL as the ownership boundary. The CSR window and `MEM_ATTR` programming alone do not establish CPU cache coherency. Protect active buffers and their bounds until completion. [Architecture and address-window rules](../../../spec/arch.md) · [Memory-format rules](../../../spec/rendering.md) · [HAL contract](../../../sw/hal/g2d_hal.h)

# 6. ASIC implementation on IHP SG13G2

## 6.1 Prepare synthesis and layout

The checked-in flow selects the IHP wrappers, converts the default `g2d_top` with sv2v, and runs Yosys through LibreLane. The reference setup uses sv2v 0.0.13.1, LibreLane 3.0.3 with Yosys 0.62 and OpenROAD 26Q2, and OpenSTA 3.2.0 for separate extracted timing analysis. `IHP_PDK_ROOT` defaults to `~/tools/pdk/IHP-Open-PDK`. The tool notes record PDK revision `158c8ccb` with `ihp-sg13g2/libs.ref/sg13g2_sram` included. The script selects the SG13G2 standard-cell library `sg13g2_stdcell`. Use matching macro Liberty, LEF and GDS views, and the corresponding functional SRAM Verilog for gate-level simulation (GLS). The command-line flow selects the native top and its default parameters. A different top or parameter override requires changing the elaboration inputs and matching the constraints and physical macro views. [ASIC tool notes](../../TOOLS.md) · [Selection and macro configuration](../../../scripts/asic_ihp.py)

![ASIC flow from source and macro views through synthesis, synthesized GLS, physical design and final checks](../figures/integration/asic-flow.svg)

*Figure 5. Reference implementation sequence. The synthesized-netlist simulation precedes routing. Extracted timing and physical-rule checks require a routed design and the corresponding views.*

Run the following from the repository root after setting up the tools and PDK. The output tags are examples. The argument to `G2D_GLS_NETLIST` must point to the actual netlist for the synthesis run, and the same model and simulator setup used by the tests must be available. The default `asic-gls` selection looks for the most recently modified routed netlist, so name the target explicitly when validating a particular stage. Use the same explicit selection for the routed run after stream-out and extraction.

```sh
make asic-synth ASIC_SYNTH=example_synth ASIC_PERIOD=10
G2D_GLS_NETLIST=/path/to/synthesized/g2d_top.nl.v make asic-gls
python3 scripts/asic_ihp.py pnr --tag example_pnr \
  --from-synth example_synth --period 20 --util 30 --density 35 --io-frac 0.3
make asic-report ASIC_TAG=example_pnr
python3 scripts/asic_ihp.py sta --tag example_pnr --period 20
G2D_GLS_NETLIST=/path/to/routed/g2d_top.nl.v make asic-gls
```

The flow emits its configuration and logs under `build/asic/ihp/<tag>/`. It groups SRAMs into blocks separated by routing and logic space and generates macro locations. The PDN Tcl and macro connection entries give the implementation flow the library-specific supply names. `pnr` sets clock, hold and I/O constraints for implementation. `sta` can report an individual corner or the configured three corners, with separate all-path and register-to-register reports using the selected I/O fractions. Keep those fractions with any reported timing. `resume`, `final` and `prune` are run-management commands that act on tagged implementation output. Use the run logs and latest finished state to recover an interrupted run. [Script commands, constraints and reports](../../../scripts/asic_ihp.py) · [Extracted STA Tcl](../../../syn/ihp/sta_signoff.tcl) · [GLS inputs](../../../dv/tests/test_gls_ihp.py)

## 6.2 Qualify the implementation before use

Record the resulting implementation stage, exact tools, PDK revision, clock constraint, I/O timing budget, corner, extracted parasitics and run tag. As well as function and timing, an ASIC release needs its applicable design rule checks (DRC), layout versus schematic (LVS), antenna, capacitance, slew and other technology checks. The out-of-box v2.3 script skips a set of memory-heavy steps by default. Inspect `HEAVY_STEPS` and `--all-steps` in the script before claiming a complete physical check. Final site placement, memory hard macros, clock distribution, power distribution and DFT need target-process qualification. The repository supplies an external reset bypass and RAM test provisions as described earlier. A complete scan implementation, low-power intent or verified silicon measurement is not established by these artifacts. [Skipped-step list and command flags](../../../scripts/asic_ihp.py) · [Reference implementation limitations](../../ASIC.md)

## 6.3 Recorded ASIC evidence

The following are repository-recorded runs on SG13G2 with the IHP SRAM mapping and the native 64-bit, single-clock, full-feature `g2d_top` configuration. The source files identify changes and the run summaries name the associated artifacts. Generated raw logs, final netlists and reports from these runs are absent from this checkout. The values below reproduce the recorded evidence at the named stage. None are silicon measurements.

*Table 8. ASIC run evidence by implementation stage.*

| Run and date | Stage and constraint | Recorded result and provenance |
|---|---|---|
| `p20e`, 16 November 2026, historical v2.0 | Routed at 20 ns from `s10` (10 ns synthesis). | 47.8 mm² die, 638,371 standard cells, 9.28 mm² standard-cell area and 131 SRAM macros occupying 7.78 mm². Path rendering defect in the converted netlist, hold violations and incomplete signoff checks are recorded. See the historical reference in `docs/ASIC.md`. |
| `s12`, 23–24 November, earlier v2.3 RTL including `b858c95` | Synthesis at 10 ns, then synthesized GLS. | Synthesis completed with 508,577 cells and 7.51 mm². The area is standard cells only: synthesis gives the SRAM macros no area, although they are in the cell count. Top and system GLS checks passed. |
| `p23a`, 24 November, from `s12` | Routed and extracted at 20 ns. Place/route I/O fraction 0.3. Independent all-path STA used the template's 0.6 external budget. | 647,754 standard cells, including 57,900 flip-flops. Router DRC count 0 and GDS comparison 0 differences. 3,771 antenna-rule nets and at typical corner 36,190 slew, 1,538 capacitance and 4,848 fan-out violations. Routed GLS top and system checks passed. Magic DRC failed to complete and KLayout DRC, SPICE extraction and LVS were skipped. Core hold met all three reported corners. Slow core and all-path setup did not close at 20 ns. `docs/ASIC.md` cites the STA and run paths. |
| `s13`, 25 November, second v2.3 timing RTL at `89530f3` | Synthesis at 10 ns, then synthesized GLS. | Synthesis return code 0, 512,509 cells including the 131 SRAM macros, and 7.58 mm² of standard-cell area (the run's `metrics.json`; Yosys reports no area for the macros). `test_gls_top` and `test_gls_sys` passed. Expected logs `build/logs/v23b_synth_s13.log` and `build/logs/v23b_gls_s13.log`. |
| `p23b`, 25–26 November, from `s13` | Routed and extracted at 20 ns after restart and resume. | 656,322 standard cells, including 58,751 flip-flops. Detailed-router DRC count 0 and GDS XOR 0 differences. 3,255 antenna-rule nets and 39,641 slew, 1,405 capacitance and 4,988 fan-out violations at the typical corner. Extracted hold met at all three reported corners. Slow core setup remained 2.05 ns short of 20 ns. Routed-netlist GLS passed (`test_gls_top`, `test_gls_sys`, `test_sv2v_equiv`, 1 h 21 min). The run log is `build/logs/v23b_gls_p23b.log`. Expected route and STA logs are `build/logs/v23b_pnr_p23b_r3.log` and `build/logs/v23b_sta_p23b.log`. |

*Table 9. v2.3 `p23b` routed results, nominal extraction, 20 ns analysis.*

| Standard-cell corner | Core setup slack (ns) | Reported core fmax (MHz) | All-path fmax (MHz) | Worst hold slack (ns) | Reset recovery slack (ns) |
|---|---:|---:|---:|---:|---:|
| Slow, 1.08 V, 125 °C | −2.05 | 45.3 | 35.4 | +0.457 | +9.4 |
| Typical, 1.20 V, 25 °C | +6.01 | 71.5 | 37.8 | +0.245 | +9.2 |
| Fast, 1.32 V, −40 °C | +10.44 | 104.6 | 38.8 | +0.074 | +9.0 |

![Recorded p23b extracted timing estimates by corner for core paths and all paths, in MHz](../figures/integration/p23b-timing.svg)

*Figure 6. p23b routed frequency estimates by corner. The all-path analysis uses a 60% external I/O budget. The chart reproduces the frequencies in Table 9.*

In `p23a`, core estimates were 41.6, 66.8 and 101.9 MHz at slow, typical and fast respectively, with all-path estimates of 32.5, 36.2 and 38.0 MHz and positive hold slack at all three corners. The core figures describe register/SRAM-to-register/SRAM paths. The fast standard-cell corner is paired with the −55 °C SRAM view selected by the script. The reference IHP targets are constrained at 50 MHz after routing. Neither quoted routed run closed that target across all reported core corners or all paths. The full-chip physical check set is incomplete. [SG13G2 layout records](../../ASIC.md) · [Project status](../../STATUS.md) · [Macro corner selection](../../../scripts/asic_ihp.py)

## 6.4 External synthesis cross-check

The repository separately summarizes an external Design Compiler Y-2026.03-SP1 experiment on the second-round timing RTL using the FreePDK45 `gscl45nm` academic standard-cell library. The experiment used an ideal 1.667 ns clock, 60% I/O budget, typical corner only, retiming, no wire-load model and 48 SRAM black boxes without timing or area. Reported logic area was 1.449 mm², comprising 0.975 mm² combinational and 0.474 mm² sequential, with 391,678 logic cells. Setup at 600 MHz failed with −0.47 ns worst negative slack, −1,029 ns total negative slack and 10,114 violating endpoints. The approximately 470 MHz flop-to-flop estimate is a synthesis-only upper bound for that setup. The source scripts, reports and netlist were held off-checkout. These results establish neither routed timing nor a production-process guarantee. [External synthesis summary](../../ASIC.md#cross-check-design-compiler-on-freepdk45-external-run-2026-11-26)

# 7. FPGA implementation on Genesys2

## 7.1 Board configuration and build

The reference FPGA system targets a Digilent Genesys2 with a Kintex-7 XC7K325T-2. Cheshire hosts the IP and handles the system memory controller, FPGA pin connections and Platform-Level Interrupt Controller (PLIC). The board bridge implements a filtered AXI4 configuration path to `g2d_top_axi`, a separate GPU AXI master path back into the fabric, and a level interrupt on Cheshire external interrupt 0 (PLIC source 58 in the patched system). It connects the CSR aperture at `0x48000000` for 4 KiB. The reference software allocates a 32 MiB GPU pool at `0x81000000`. The bridge uses 64-bit data, 48-bit addresses and the Cheshire IP configuration's memory transaction ID width. Its synchronous mode uses the 50 MHz SoC clock throughout. Async mode enables both GPU CDCs and uses the clock wizard's 100 MHz core output, with configuration and memory ports at the 50 MHz SoC clock. [Bridge RTL](../../../fpga/cheshire/g2d_cheshire.sv) · [Cheshire configuration](../../../fpga/cheshire/g2d_chs_pkg.sv) · [Cheshire patch](../../../fpga/cheshire/cheshire-g2d.patch) · [Core clock source](../../../fpga/genesys2/g2d_clkwiz_ip.tcl) · [Bare-metal build](../../../fpga/scripts/build_sw.sh)

Prepare Vivado 2024.2, Bender, the Genesys2 board files, the Cheshire generator Python environment and a RISC-V bare-metal GCC toolchain that can link RV64GC/LP64D code. Make the correct Vivado and project tools available, then run:

```sh
source /path/to/Vivado/2024.2/settings64.sh
source scripts/env.sh
make fpga-setup
make fpga FPGA_TRIM_MASK=6
make fpga-sw
make fpga-package FPGA_TRIM_MASK=6
```

The build script generates the Cheshire top with G2D, uses the required Cheshire FPGA source list and Xilinx IP, and hands the result to the board implementation Tcl. The FPGA flow uses RAM inference from the common RTL plus the board constraints. The mask 6 build removes Cheshire iDMA and bus-error units and keeps all default GPU features. The untrimmed system was recorded as exceeding the LUT budget. The full trim is a separate historical option with a recorded board hang. `FPGA_RASTER=v12` is a bisection build using legacy RTL. Use the current rasterizer for the current integration baseline. Use `FPGA_ASYNC=1` deliberately and select the corresponding bitstream and timing constraints.

Verify the timing and utilization reports alongside the bitstream, especially the post-physical-optimization report `timing_summary.impl.rpt`. The mask 6 bitstream is generated at `build/fpga/impl_tm6/g2d_chs.genesys2.bit`. Board software includes hardware and simulation ELF variants and expected CRCs. The board package uses the existing software outputs, so rebuild those before packaging whenever the software changes. `make fpga-ooc FPGA_MHZ=50` implements the G2D top on the part in isolation. It does not build a Cheshire bitstream. The separate SoC simulation path is `make fpga-sim FPGA_ELF=build/fpga/sw/g2d_fpga_test.sim.elf` after building the test software. [FPGA target recipes](../../../Makefile) · [Build script](../../../fpga/scripts/build_fpga.sh) · [Implementation Tcl](../../../fpga/genesys2/impl_g2d.tcl) · [Board files](../../../fpga/genesys2) · [FPGA setup and known limitations](../../FPGA.md)

## 7.2 Programming and checking the board

Use the test package on the board host. Set the documented passive boot switches, connect JTAG and UART, and run the packaged `run_board.sh` with the appropriate UART device. Use `--program` when loading the bitstream. The default assumes the board already has the correct bitstream. The package uses OpenOCD to load and verify the test image, starts execution and checks the UART log against the supplied expected results. Capture the UART, OpenOCD and result reports with the bitstream and software identities.

```sh
tar xzf g2d_board_pkg.tar.gz
cd pkg
./run_board.sh --program --uart /dev/ttyUSB0
```

Use the actual serial device on the board host. For async tests select the async package option. Expected output includes completed scene records with CRC matches, a successful IRQ check, and the terminal `G2D_TEST_END` marker. The framebuffer, interrupt and timing results exercise the integrated system that produced them. [Board procedure and switch settings](../../FPGA.md) · [Board runner](../../../fpga/scripts/run_board.sh) · [Output checker](../../../scripts/fpga_check.py)

## 7.3 Recorded FPGA evidence

The sources below summarize specific prerevision FPGA builds. Vivado 2024.2 is the documented tool for this reference board flow. Raw Vivado and board UART reports are absent from this checkout. Version labels and run scope are preserved and unstated metrics are left out. The available evidence does not establish a new board run of the final v2.3 timing RTL.

*Table 10. Historical FPGA results and scope.*

| Record | Configuration and stage | Recorded result |
|---|---|---|
| FPG-02, 18 October 2026 | Earlier 50 MHz Cheshire + G2D, routed and bitstream. | +0.015 ns setup worst slack and +0.051 ns hold worst slack. Device 178,666 LUTs, 134,883 FFs, 204.5 BRAM tiles, 69 DSPs. These are whole-device values for that system build. |
| FPG-05, 18 October, v1.1 | 100 MHz core, 50 MHz port clocks, async Cheshire build. | Whole-design setup worst slack +0.012 ns, hold +0.051 ns, 180,035 LUTs. Separate six-kind SoC simulation passed reference comparisons and IRQ check. This asynchronous build evidence does not establish a current async hardware result. |
| FPG-18, 23 November, prerevision build at `b57392e` as recorded | Genesys2 mask 6 Vivado build and board regression. | +0.029 ns setup worst slack, +0.050 ns hold worst slack. The primary 22 scenes, LVGL, VGA and IRQ checks passed. `paths_1` mismatched in five repeat sweeps after a radial scene. The retained test-program state issue was fixed and regression-tested on live RTL, with the repeated board check pending in the handoff. |
| FPG-19, 23 November, prerevision showcase | Board workload with full-frame redraw. | All five page check frames matched the model. Recorded 6.0–8.8 frames/s and 11–20% GPU busy on this application and system. |

Resource counts and slack cannot be applied to a different parameterization or another FPGA. A current design's LUT, FF, BRAM, DSP, optional clock and board resources, and power should come from its own reports. Current power and implementation resource metrics were not characterized here. [FPGA results FPG-02, FPG-05, FPG-18 and FPG-19](../../FPGA.md) · [FPG-18 run and repeat-sweep details](../../FPGA.md) · [Showcase measurements](../../SHOWCASE.md)

# 8. Verification and validation

## 8.1 Choose the tests that match the integration

*Table 11. Verification coverage and remaining qualification.*

| Interface or implementation choice | Relevant cases and boundary |
|---|---|
| Configuration CSR, interrupts and reset | `dv/tests/test_csr_top.py` and `dv/tests/test_top.py` cover CSR behavior and system operation. `test_top_irq_modes` exercises pulse plus active-low. Verify port-side reset sequencing and the interrupt controller in the actual system. |
| Alternate configuration ports | `test_adapt.py` exercises APB, AHB, OBI, PULP reg_intf, Wishbone and TileLink-UL. `test_axi2axil.py` exercises AXI splitting. Adapter tests use bus functional models. Product-fabric configuration and timing are outside those cases. |
| Width and clock combinations | `test_top.py` defines 64-bit default, 128-bit/48-bit-address and asynchronous variants, including both CDCs with three synchronizer stages and a two-entry memory-channel FIFO. `test_cdc.py` checks FIFO behavior. Lint also has single-side CDC variants and several widths/queue configurations. |
| Feature and memory substitutions | `test_feat.py` checks all-on and all-off. `test_ram_variants.py` exercises Xilinx attribute RTL, generic macro stand-ins, and IHP functional models when the PDK is installed. `make lint` uses port-only IHP stubs. A successful lint or behavioral test is distinct from actual implementation and timing. |
| Rasterization, command streams and AXI | `dv/tests/test_sys.py`, memory BFM and protocol checks exercise drawing streams. Compare emitted bytes and error behavior to the golden model under response stalls and window faults. |
| Synthesis, layout and board | Match gate-level simulation to a named netlist, distinguish synthesis and routed versions, and check timing and physical-rule results separately. Verify the board with the exact bitstream/ELF pair. |

The project status for the second-round timing RTL (development commit `89530f3`) records `make lint` clean and `make test` 140/140 with 100% reported functional coverage. The result is the project's regression and coverage summary for the test workload. It does not establish hardware coverage or exhaustive timing validation, and the full raw log `build/logs/v23b_test.log` is unavailable for independent review in this checkout. This guide separately uses a verified HDL compilation for the integration example and identifies test results by their source in the documentation validation report. [Lint variants and regression targets](../../../Makefile) · [Verification plan](../../../spec/verification-plan.md) · [v2.3 regression and run provenance](../../STATUS.md)

# 9. Bring-up procedure and diagnostics

## 9.1 First operation

1. Confirm the selected top-level module, package order and RTL RAM implementation. Capture the source revision and all top parameter values in the build record.
2. Integrate the chosen CSR interface, memory port, reset pairs and IRQ. Allocate the 4 KiB CSR aperture and one normal-memory region for GPU-visible storage. Verify that the AXI fabric can preserve the required ordering and complete bursts.
3. Match the timing template to the RTL clocks and port mappings. Check the synchronizer and SRAM implementation, timing reports and warnings for the actual target.
4. Release reset according to §4.2. Read `ID` at 0x000 and expect `0x47324420`. Read `VERSION` at 0x004 and expect `0x00000400`. Decode `HWCFG` at 0x008 against the selected widths, enables and queue depth. The example in §3.4 uses the default feature mask and queue depth, so `HWCFG` is `0xFC042008`.
5. Write and read a pattern in `SCRATCH` at 0x00C to validate the bus path, alignment and strobes. Check `STATUS.IDLE` and compare `STATUS.KICK_FREE` with the expected empty queue.
6. Use the platform driver, or program the GPU address window and memory attributes while idle. Make the initial command list and its buffers accessible in the selected aperture. Clean host-written contents if required by the platform.
7. Submit a minimal destination clear using an aligned command buffer in shared memory. Write its address followed by its byte count to the submission registers, observing the free queue count. Include a fence and correlate completion with `FENCE_SEQ`. For IRQ bring-up enable the FENCE bit and choose a fence command with interrupt requested.
8. After completion, perform the platform's CPU visibility operation and compare the destination with expected clear bytes or a CRC from the golden model. Acknowledge any pending IRQ, inspect errors and repeat under backpressure and, where used, the other clock domain boundaries.
9. Extend the workload to supported buffer formats, blits, paths, optional features and maximum supported widths and bursts for the product. Keep DUT configuration, recorded fences, commands, CRC results and evidence with the run.

[Register specification](../../../spec/regs.yaml) · [Command encoding and completion](../../../spec/commands.md) · [End-to-end test](../../../dv/tests/test_top.py) · [Board test software](../../../sw/apps/baremetal/g2d_fpga_test.c)

*Table 12. Diagnostic observations and supported checks.*

| Observation | Check and corrective action |
|---|---|
| No CSR response or wrong ID | Verify clocks and reset release in all active domains, CSR address decode, protection of unrelated apertures, and bus channel handshakes. Check that the wrapper matches the host protocol and that the FPGA image contains the intended GPU integration. |
| `BAD_STATE` or `ADDR_RANGE` | Capture `ERR_STATUS`, `ERR_CMD_ADDR` and `ERR_ADDR` before clearing or recovering. Verify state layout and the selected feature bits, low address window and high bits. Check all buffers accessed by that operation. |
| Outstanding AXI traffic or soft reset remains busy | Inspect AW/W/B and AR/R separately, including ready/valid, LAST, response errors and transaction IDs. Graceful reset waits for completion. Check that the fabric handles transactions already accepted outside the GPU. |
| Frame CRC differs from model | Confirm memory ownership and cache maintenance. Compare the exact source, command, and feature configuration, then inspect `DBG_STATUS.RAM_COLL` and `WR_SIG`. The RAM collision flag is diagnostic and does not make unsupported collisions valid. |
| No IRQ or stuck IRQ | Compare `IRQ_STATUS`, `IRQ_ENABLE` and fence request. Check level/pulse, polarity, any crossing, and write-one-to-clear handling before debugging the render pipeline. |
| FPGA fits but board startup is silent | Check image and board clock/reset first, then UART and JTAG adapters, boot switch settings and the package's expected CRCs. Keep the board script log. |

## 9.2 Completion checklist

- The configuration base, memory window, bus widths and IRQ behavior agree across RTL, firmware and the platform description.
- Every active clock/reset pair and CDC has been exercised with the actual domain relationships and startup sequence.
- The replacement RAMs preserve lane masks, registered read behavior and collision rules.
- Simulation checks configuration accesses, data traffic, faults and fence ordering with the selected features and parameter combination.
- The target implementation has matching timing constraints, memory library views and stage-specific reports.
- A known clear completes with the expected fence, interrupt behavior and pixel data. The record identifies the tested design and software revision.
- ASIC signoff or FPGA board validation is tracked separately from this integration bring-up.

# 10. Known limitations and evidence boundaries

- The configuration register aperture aliases offsets through `[11:2]`. Use external decode to prevent unintended aliases.
- The local low address space is 32 bits with a common high value on wider AXI builds. It does not implement per-buffer high-address translation.
- Product-specific width, depth and feature combinations require dedicated verification and timing closure. Source inspection and a stated parameter range do not qualify each combination.
- The recorded `p23b` routed timing leaves a slow-corner setup deficit and outstanding physical checks (Magic and KLayout DRC, LVS, post-route antenna repair). Its routed-netlist GLS passed. The available board checks predate the second-round timing RTL.
- Reference flows use a specific PDK or board. Substitute libraries or devices need separate validation of macro behavior, physical constraints, clocking and external interfaces.

# 11. References

- Design and integration contracts. [Architecture](../../../spec/arch.md) · [Rendering](../../../spec/rendering.md) · [Register specification](../../../spec/regs.yaml) · [Command encoding](../../../spec/commands.md)
- Implementation and verification. [RTL top and core](../../../rtl/top) · [Build targets](../../../Makefile) · [Verification plan](../../../spec/verification-plan.md) · [Tools](../../TOOLS.md)
- Recorded results. [ASIC](../../ASIC.md) · [FPGA](../../FPGA.md) · [Showcase](../../SHOWCASE.md) · [Project status](../../STATUS.md)

# 12. Acronyms and abbreviations

*Table 13. Acronyms used in this guide.*

| Term | Meaning |
|---|---|
| AHB / APB / AXI | Advanced High-performance Bus / Advanced Peripheral Bus / Advanced eXtensible Interface |
| ASIC / FPGA | Application-specific integrated circuit / field-programmable gate array |
| BFM | Bus functional model |
| BRAM / LUT | Block random-access memory / lookup table |
| CDC / CSR | Clock-domain crossing / control and status register |
| DFT / MBIST | Design for test / memory built-in self-test |
| DRC / LVS | Design rule check / layout versus schematic |
| ELF / GLS | Executable and Linkable Format / gate-level simulation |
| HAL / IRQ | Hardware abstraction layer / interrupt request |
| OBI / PLIC | Open Bus Interface / Platform-Level Interrupt Controller |
| PDK / PDN | Process design kit / power distribution network |
| QoS / SDC / STA | Quality of service / Synopsys Design Constraints / static timing analysis |
| WNS / WHS | Worst negative slack for setup (reported sign may be positive) / worst hold slack |

# 13. Glossary

*Table 14. Terms used in this guide.*

| Term | Meaning |
|---|---|
| Aperture | Address range the system assigns to a device or that the GPU uses for memory operations. |
| Fence | Ordered completion marker. Software checks its sequence value after previous commands and writes retire. |
| Kick | Register write that queues a GPU command-buffer address and byte length. |
| Read/write lane | Group of RAM data bits sharing one write enable. |
| Trim mask | Cheshire build option that removes selected SoC resources independently of the GPU feature enables. |

# Appendix A. Complete named-port example

The source companion is [`examples/g2d_ig_single_clock.sv`](examples/g2d_ig_single_clock.sv). It is a structural example using the exact pin names of the native top, with all memory and configuration channels exposed to the integrator's fabric. The streamlined clock wiring and pin tie-offs are shown in §3.4. The compound configuration and interface contracts are above. The example and the native top were elaborated with the same checked-in RTL, as detailed in the documentation validation report.
