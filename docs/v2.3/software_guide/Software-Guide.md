---
title: "GPU IP Software Guide"
subtitle: "VG-Lite programming, device backends and Linux ABI"
document-id: "G2D-SG"
audience: "Firmware, embedded software, Linux driver and application engineers"
---

# 1. Introduction and scope

G2D is a 2D rendering IP with a memory-resident command stream. An application normally uses the C implementation of the VG-Lite API in this repository. The driver validates a draw, prepares GPU-visible data, and generates commands. A link-selected hardware abstraction layer (HAL) handles device access for the selected target. This guide covers the C driver, its device backends, the command and buffer contract, and the Linux kernel and userspace interface.

The three version identifiers serve different purposes. The development baseline is v2.3. The hardware `VERSION` register encodes 0.4.0 (`0x00000400`). The included VG-Lite header declares API 3.0, header 7 and upstream release 4.0.135. Those header identifiers describe the API declarations. The function-by-function appendix identifies the implemented subset. The Linux kernel/userspace ioctl application binary interface (ABI) has its own version, 1. [Hardware register schema](../../../spec/regs.yaml) · [VG-Lite declarations](../../../sw/include/vg_lite.h) · [Linux ABI](../../../sw/linux/uapi/g2d_ioctl.h)

# 2. Software architecture and repository layout

![Application, API, C driver and alternative G2D backends](../figures/software/software-stack.svg)

*Figure 1. Software stack and link-time backend selection. The simulation alternatives provide the same HAL contract. FreeRTOS supplies scheduling and interrupt glue over a device backend.*

The application includes `vg_lite.h`, with `vg_lite_g2d.h` for G2D-specific extensions. It links the C driver and geometry helpers with one provider of `g2d_hal_open` and `g2d_hal_close`. The driver shapes paths into line edges on the CPU and submits drawing state, geometry, images, ramps and commands in GPU-visible memory. The same draw API can drive the reference model, live register-transfer-level (RTL) simulation, or a physical device through the bare-metal or Linux HAL. The Linux kernel module provides memory, register and interrupt services to the userspace HAL. Command construction stays in userspace.

*Table 1. Software source map.*

| Location | Responsibility |
|---|---|
| `sw/include/vg_lite.h`, `vg_lite_g2d.h` | Public types, enumerations, declarations and G2D-specific memory and pattern controls. |
| `sw/include/generated/` | Generated C register offsets, state indices, masks, constants and gamma tables. |
| `sw/driver/vg_lite/drv_core.c` | Driver context, command buffer management, state shadow, fence waits, timeout and recovery. |
| `sw/driver/vg_lite/drv_api.c`, `drv_api.h` | Generated public wrappers and internal renaming for implemented APIs. Each wrapper calls the backend's lock hooks. |
| `sw/driver/vg_lite/drv_buffer.c`, `drv_draw.c`, `drv_color.c`, `drv_matrix.c` | Surfaces and formats, rectangle and image draws, colour configuration and transforms. |
| `sw/driver/vg_lite/drv_path.c`, `drv_grad.c`, `drv_mask.c`, `drv_pattern.c` | Paths and strokes, ramps and gradients, mask layers and image patterns. |
| `sw/lib/geom/` | CPU geometry shared by the driver and model tools. |
| `sw/hal/g2d_hal.h`, `sw/hal/{baremetal,linux,model,freertos}/` | HAL contract, production and model backends, and FreeRTOS helpers. The historical `sw/driver/baremetal` and `sw/driver/linux` directories contain placeholders. |
| `sw/linux/` | Linux platform driver, Kbuild wrapper, device tree binding and Cheshire device tree fragment, and shared ABI header. |
| `model/`, `dv/live/` | C++ reference renderer and Python bindings, and a C++ AXI harness for Verilated GPU executions. |
| `sw/apps/`, `sw/tests/` | Bare-metal and FreeRTOS programs, LVGL demonstrations, feature showcase and DOOM integration, and driver/geometry/interface tests. |
| `sw/CMakeLists.txt`, `model/CMakeLists.txt`, `Makefile`, `fpga/scripts/` | Host libraries and tests, build targets, firmware packaging and platform-specific builds. |

[Software build](../../../sw/CMakeLists.txt) · [Driver internals](../../../sw/driver/vg_lite/vg_lite_drv.h) · [C++ model build](../../../model/CMakeLists.txt) · [Live RTL harness](../../../dv/live/g2d_live.cpp)

# 3. Hardware and software contract

## 3.1 Device identification and register access

Use 32-bit register transactions at byte offsets in the device's 4 KiB control and status register (CSR) aperture. The integration defines the host's base address. Device identification uses `ID = 0x47324420`. `VERSION` is the hardware identification value, and `HWCFG` reports the elaborated widths, command queue size, clock-domain crossings and optional units. The driver reads `ID` and `HWCFG` during initialization. Draw state uses indices written by `LOAD_STATE` in the command stream. Consult the User Guide register appendix and the generated C definitions when writing a command producer or diagnosing a driver.

*Table 2. Software-visible control paths.*

| Register group | Use |
|---|---|
| `ID`, `VERSION`, `HWCFG`, `SCRATCH` | Identify the IP and build, and diagnose register connectivity. |
| `CMD_ADDR`, `CMD_KICK`, `STATUS.KICK_FREE` | Submit the GPU low address and byte count of a command buffer when a queue entry is free. A kick into a full queue is dropped and sets `ERR_STATUS.KICK_OVF`. |
| `CTRL.SOFT_RESET`, `STATUS` | Request a drain and reset of the execution state. Observe reset busy, idle and halted state. |
| `FENCE_SEQ`, `IRQ_STATUS`, `IRQ_ENABLE` | Observe fence payloads, interrupt source state and enables. Pending sources use write-one-to-clear (W1C). |
| `ERR_STATUS`, `ERR_ADDR`, `ERR_CMD_ADDR`, `CUR_CMD_ADDR` | Diagnose a reported error and locate the relevant access and command according to the error class. |
| `MEM_BASE_HI`, `ADDR_WIN_LO`, `ADDR_WIN_HI` | Select the common upper address bits and allowed low-address window. Linux sets and protects these at probe. |
| `MEM_ATTR`, `MEM_QOS` | Configure AXI memory attributes and throttle. The G2D extension functions write these CSRs. |

[Generated C register header](../../../sw/include/generated/g2d_regs.h) · [CSR RTL](../../../rtl/csr/g2d_csr_top.sv) · [Controller RTL](../../../rtl/csr/g2d_ctrl.sv)

## 3.2 GPU addresses and surfaces

The HAL returns a CPU pointer and a 32-bit GPU address for each allocation. The GPU address is the low part of the bus address within one common 4 GiB region. With a memory address width above 32, the memory port takes upper bits from `MEM_BASE_HI` up to that width. The address window restricts accepted low addresses with 64-byte granularity. Code that maps a resource outside an allocator must ensure device reachability, lifetime and access bounds. A CPU virtual pointer cannot in general be used as a GPU bus address.

Initialize `vg_lite_buffer_t` to zero, set `width`, `height` and `format`, then call `vg_lite_allocate`. An owned buffer returns `memory`, `address`, `handle`, `base_address` and `stride`. Width and height must each be 1–8192 for the allocation and draw helpers. The default allocated stride is row bytes rounded up to 64 bytes. A larger caller stride is retained subject to the size check. A usable surface stride is less than 65,536 bytes, covers at least one row, and obeys format-specific address and stride alignment. Use the returned stride to traverse rows. The target and source format support differ.

*Table 3. Surface classes and layout constraints.*

| Class | Examples and scope |
|---|---|
| Ordinary linear source and target | RGBA/BGRA/ARGB/ABGR8888 and X variants, RGB/BGR565, supported 4444/5551/1555/2222 channel layouts, A8 and L8. Keep address and stride aligned to the pixel byte width for ordinary 16- and 32-bit surfaces. |
| Packed, indexed, luminance/alpha and extended sources | A1/A2/A4/L4, INDEX_1/2/4/8, A8L8 and supported 24-bit RGB / 565+alpha layouts. These are source-only. Sub-byte packing and indexed bit order are format-dependent. Indexed sources use point sampling and a colour lookup table (CLUT). |
| YUV sources | NV12, ANV12, NV16, NV24, YV12, YV16, YV24, YUY2 and AYUY2 when the YUV unit is present. The allocation helper lays out used additional planes after the main plane in one block and sets the corresponding `yuv` fields. Packed YUY2-family rows use whole two-pixel groups and 4-byte alignment. NV interleaved chroma needs 2-byte alignment. Gaussian filtering of YUV is rejected. |
| OpenVG-named formats | Compile-time mapping `G2D_DRV_OPENVG_FORMATS` defaults to enabled. The driver maps the defined compatible layouts and rejects unsupported variants such as `OPENVG_BW_1`. Test the selected format and rendering mode. |
| Unsupported draw layouts | Tiling, DEC compression and fast-clear metadata fail draw validation. `vg_lite_allocate` independently checks geometry, format, linear layout and stride, so allocation alone does not validate a draw. |

For multi-byte layouts, use the format's component ordering and the implementation's little-endian memory representation. For example `VG_LITE_BGRA8888` stores B, G, R and A bytes in increasing address order. An API colour literal has red in the low byte and alpha in the high byte. For a solid blue pixel, `vg_lite_clear` accepts `0xffff0000`, whereas a raw `PAINT_COLOR` state word uses `0xff0000ff` (AARRGGBB). Never substitute an API format enumeration directly for a raw hardware `FMT` code.

For existing memory, `vg_lite_map` accepts `VG_LITE_MAP_USER_MEMORY`. Supply the GPU address, dimensions, stride and format. The driver uses the existing CPU pointer, or asks the HAL to map the address if the pointer is absent. It ignores `fd`. Use `vg_lite_unmap` for a borrowed surface and `vg_lite_free` for a HAL-owned surface. The Linux HAL checks that a range it translates fits in the DMA pool. The bare-metal `mem_cpu` only reconstructs a pointer in the pool's high-address region. Its caller remains responsible for valid and accessible backing storage.

[Format mapping, alignment, ownership and upload](../../../sw/driver/vg_lite/drv_buffer.c) · [Source validation](../../../sw/driver/vg_lite/drv_draw.c) · [Hardware draw validation](../../../rtl/cmdproc/g2d_draw_check.sv) · [Pixel layouts](../../../spec/rendering.md)

## 3.3 Command records and submission

Command records contain little-endian 32-bit words. A buffer base must be 8-byte aligned, its size must be a multiple of eight bytes, and a command may not extend past its end. Headers use bits [31:24] for an opcode. Reserved header bits are zero. Program only defined draw-state fields. The draw reads the configuration state available at its position in the ordered stream.

*Table 4. Command encoding and GPU effect.*

| Opcode | Header fields below bit 24 | Payload words and effect |
|---|---|---|
| `0x00` `NOP` | `SKIP[15:0]` | Skip that many payload words. With zero skip the header alone pads the stream by one word. |
| `0x01` `LOAD_STATE` | `COUNT[23:16]`, `INDEX[7:0]` | Write COUNT consecutive state words starting at INDEX. COUNT is nonzero, and INDEX + COUNT is at most 128. |
| `0x10` `DRAW_RECT` | All reserved | Two signed XY pairs with X in bits [15:0] and Y in bits [31:16]. The first corner is inclusive and the second exclusive. Draw with the current paint, target and clip. |
| `0x11` `DRAW_PATH` | All reserved | Two bounds words as for a rectangle, GPU edge-list address aligned to 16 bytes, and an edge count in bits [23:0]. Zero the upper byte of the count word. The edge list stores four little-endian signed 32-bit coordinates per edge in order x0, y0, x1, y1, in sixteenths of a pixel. |
| `0x20` `FENCE` | `IRQ[0]` | One 32-bit sequence payload. Publish it to `FENCE_SEQ` after prior writes are acknowledged and optionally set the fence interrupt source. |

![The driver waits for fence completion before invalidating and returning](../figures/software/draw-sequence.svg)

*Figure 2. Logical order of one draw followed by finish on a hardware backend. Source uploads, validation, timeout checks and possible intermediate flushes are omitted. Vertical spacing has no timing significance.*

The driver holds two alternating command buffers (64 KiB each by default) and a 256 KiB scratch arena per buffer. The driver compares desired state against its current hardware shadow and emits changed fields. It may submit work when it needs room. Explicit `vg_lite_flush` queues the current buffer without deliberately waiting for all GPU work. It can still wait for queue space or for the other buffer to retire. `vg_lite_finish` submits pending work and retires all in-flight buffers before returning successfully. Before a buffer is kicked, the driver appends an IRQ-enabled fence, pads to an even word count, cleans the used command and scratch ranges, and programs `CMD_ADDR` then `CMD_KICK`.

The driver decides completion using the signed difference between observed and requested 32-bit fence sequences, assuming the outstanding sequence distance fits within half the numbering space. The hardware fence follows previous write acknowledgements. Waits use polling or interrupt-driven wakeups according to the HAL. The driver clears the fence pending bit and rechecks the sequence before sleeping. Interrupt handling wakes a waiter. Reading the sequence or status establishes whether an operation completed.

[Command specification](../../../spec/commands.md) · [Parser](../../../rtl/cmdproc/g2d_cmd_parse.sv) · [Fence and submission implementation](../../../sw/driver/vg_lite/drv_core.c) · [Buffer configuration](../../../sw/driver/vg_lite/vg_lite_drv.h)

## 3.4 Memory ordering, synchronization and error recovery

Write and clean CPU-produced source pixels, edge lists, ramps and command data before a GPU use. Keep all queued and in-flight memory stable. The driver cleans its submitted command buffers and scratch, and cleans data copied through its upload functions. The application must arrange publication for direct CPU writes to GPU inputs. `vg_lite_flush_mapped_buffer` cleans then invalidates the main surface range. It does not iterate YUV planes. Use `vg_lite_upload_buffer` for multi-plane uploads or platform-specific range maintenance for separately written planes.

Before CPU readback, wait for the relevant GPU fence and invalidate GPU-written cache lines on platforms that require it. `vg_lite_finish` invalidates the tracked destination ranges when it retires the buffers. On direct command paths arrange ordering and visibility in the platform HAL. A portable RISC-V `fence` orders accesses, while the Cheshire deployment relies on a specific CVA6 cache configuration for writeback and invalidation. Confirm the target's behaviour before reusing that hook.

On a reported halt the driver samples `ERR_STATUS` and attempts a soft reset. If reset succeeds and the device is idle, the driver reports `VG_LITE_GENERIC_IO`, repairs its command bookkeeping, and retires in-flight allocations. A fence timeout may instead return `VG_LITE_TIMEOUT`. Lifetime operations, such as free and close, attempt to quiesce or reset the GPU before ending ownership. If they cannot verify that the GPU stopped, the driver latches a fault and skips its per-buffer frees. Backend shutdown remains platform-specific. In particular, Linux file release independently returns its recorded allocations to the kernel pool. Keep the device isolated and resolve a failed reset before starting another client. The default wait budget is 10,000,000 microseconds with a monotonic HAL clock. With no clock hook it counts nominal 100-microsecond wait requests.

The implemented VG-Lite entry points take the backend's lock around each function. The weak default lock is a no-op. Linux uses a process-wide pthread mutex and FreeRTOS supplies its task mutex. A sequence of calls with shared mutable draw state needs separate application serialization, even where each function takes a lock. Do not call drawing APIs from an interrupt service routine (ISR).

[Driver recovery, waits and ownership](../../../sw/driver/vg_lite/drv_core.c) · [Buffer cache operations](../../../sw/driver/vg_lite/drv_buffer.c) · [Linux file release](../../../sw/linux/g2d_drv.c) · [Non-coherent and fault scenario tests](../../../sw/tests/test_robust.c)

# 4. HAL interface and porting

## 4.1 HAL contract

`g2d_hal_t` holds the backend context and callback table. The link selects the backend. Direct HAL clients supply the selected table's `ctx` to callbacks and serialize access themselves. An application using VG-Lite lets its driver own the table and the command stream. Section 8 includes one direct HAL example configured for the host reference model.

*Table 5. HAL entry points and callbacks. The declarations are from `sw/hal/g2d_hal.h`.*

| C declaration | Contract |
|---|---|
| `const g2d_hal_t *g2d_hal_open(void)` | Acquire the backend and return its callback table, or NULL on open failure. The model retains a reference. The Linux backend opens and maps the device. The bare-metal backend returns its static table. |
| `void g2d_hal_close(const g2d_hal_t *hal)` | Release a backend acquired by open. Call after safe retirement of work. Model references are counted. The Linux backend unmaps and closes its file. Bare-metal close is empty. |
| `void g2d_hal_lock(void)`, `void g2d_hal_unlock(void)` | Serialize individual implemented public C driver calls. These hooks can block on Linux and FreeRTOS. Use a nonrecursive lock, pair the calls in the same execution context, and keep them out of ISRs. |
| `uint32_t (*reg_read)(void *ctx, uint32_t off)` | Read the 32-bit CSR at aligned byte offset `off`. The interface returns data only. Linux returns `0xffffffff` on an ioctl failure. |
| `void (*reg_write)(void *ctx, uint32_t off, uint32_t value)` | Write the 32-bit value to the aligned CSR address. Device writes may trigger queue or reset effects. The callback has no error-return channel. |
| `int (*mem_alloc)(void *ctx, size_t size, size_t align, void **cpu, uint32_t *gpu)` | Allocate a contiguous GPU-visible range with power-of-two alignment of at least 64 bytes. On zero return, output the CPU pointer and low device address. Nonzero indicates failure. Backend limits apply. |
| `void (*mem_free)(void *ctx, void *cpu, uint32_t gpu)` | Release the prior allocation using the returned addresses after GPU access has ended. |
| `void *(*mem_cpu)(void *ctx, uint32_t gpu, size_t size)` | Obtain a CPU view of an existing range of `size` bytes. NULL is possible. Bare metal reconstructs the address without validating the range. |
| `void (*cache_clean)(void *ctx, const void *cpu, size_t size)` | Publish the CPU-written range before GPU reads. A coherent backend can implement the required ordering without cache writeback. |
| `void (*cache_invalidate)(void *ctx, void *cpu, size_t size)` | Make completed GPU writes visible to the CPU. Act only after completion and keep CPU writers out of the range during GPU ownership. |
| `void (*wait)(void *ctx, uint32_t timeout_us)` | Allow time for progress, using an interrupt wait or a polling delay. A wakeup does not imply a fence. Real scheduler granularity can round the requested interval. The driver rereads the CSR status. |
| `uint64_t (*time_us)(void *ctx)` | Optional monotonic microsecond time for deadlines. NULL makes the driver count nominal wait intervals. |
| `uint32_t (*mem_base_hi)(void *ctx)` | Optional common address high word. All GPU-visible memory must fit in the identified region. |

[HAL declaration](../../../sw/hal/g2d_hal.h) · [Bare-metal backend](../../../sw/hal/baremetal/g2d_hal_baremetal.c) · [Linux backend](../../../sw/hal/linux/g2d_hal_linux.c) · [Model backend](../../../sw/hal/model/g2d_hal_model.cpp)

## 4.2 Device backends and simulation controls

*Table 6. Backend selection and verification boundary.*

| Backend | Use and scope |
|---|---|
| Model | `sw/hal/model/g2d_hal_model.cpp` emulates registers and runs the golden renderer on kick. A host application can execute without a board. Use the default arena for the examples here. |
| Live RTL | `dv/live/g2d_live.cpp` models configuration and memory transactions around Verilated G2D RTL. `make live` builds driver and scene tests for 64- and 128-bit variants. `G2D_LIVE_PROFILE` selects `random`, `ideal` or a `latN` latency profile. These are simulation tools. |
| Bare metal | `sw/hal/baremetal/g2d_hal_baremetal.c` implements volatile memory-mapped I/O (MMIO) and a contiguous GPU pool. The board examples supply Cheshire-specific runtime and interrupt hooks. |
| FreeRTOS | `sw/hal/freertos/g2d_freertos.c` adds task locks and interrupt semaphore waits over a device HAL. The Cheshire application uses the bare-metal HAL. The POSIX host regression uses the model HAL. |
| Linux | `sw/hal/linux/g2d_hal_linux.c` implements the common HAL through the G2D platform-driver ABI. The host Linux HAL test selects a fake device at compile time using `G2D_LINUX_FAKE`. |

The model HAL can record memory and commands for replay with `G2D_RECORD`. Recorder file version 2 starts with its magic and version, then contains memory snapshot, kick, optional soft-reset, optional post-kick and final check records, followed by end. `G2D_RECORD_POST` enables per-kick post-write records. `G2D_MODEL_FEATURES` accepts a hexadecimal optional-unit mask. Identity mode treats representable CPU addresses as GPU low addresses and serves specific host demonstrations. Use arena mode for general portability. Model controls in `g2d_hal_model.h` exist for test observations, fault injection and non-coherent memory emulation.

[Model controls and recorder format](../../../sw/hal/model/g2d_hal_model.h) · [Model implementation](../../../sw/hal/model/g2d_hal_model.cpp) · [Live simulation parameters](../../../dv/live/g2d_live.cpp) · [Host tests and backend targets](../../../sw/CMakeLists.txt)

# 5. Bare metal and FreeRTOS

## 5.1 Cheshire bare-metal configuration

The firmware owns the device and uses the bare-metal HAL. The hardware must be clocked and out of reset, the configuration aperture must be mapped to the CPU, and the reserved pool must be accessible on the GPU's memory master. The supplied Cheshire build passes CSR base `0x48000000`, pool base `0x81000000`, and pool length `0x02000000` (32 MiB). The HAL's independent defaults are CSR base `0x48000000` and an 8 MiB aligned static array if no fixed pool address is defined. Its first-fit allocator tracks up to 256 live ranges by default. Replace the defaults for a different integration. A fixed pool is a platform reservation and must stay clear of firmware images and other owners.

Call `vg_lite_init(0, 0)` before a drawing call. It checks identification, reads feature and queue settings, allocates command and scratch buffers, issues a soft reset, and enables fence/error sources. The driver uses polling through the default wait hook. In the Cheshire runtime, `G2D_HAL_IRQ=1` enables a Platform-Level Interrupt Controller (PLIC) wait path with source 58 and a machine timer timeout. The runtime's wait-for-interrupt (WFI) path is specific to the Cheshire machine-mode layout and handles PLIC claim/complete. The VG-Lite driver establishes completion from registers. For a new target implement the equivalent interrupt routing and acknowledgement contract.

Before shutdown, call finish, free the buffers, then close the driver. Obtain and confirm idle before resetting, unmapping or repurposing the pool. The bare-metal backend does not automatically power-manage the device.

*Table 7. Bare-metal platform hooks. Override these weak defaults where the target requires it.*

| C declaration | Required behaviour and supplied default |
|---|---|
| `void g2d_platform_cache_clean(const void *p, size_t n)` | Make CPU writes to the range visible before GPU reads. Default issues the RISC-V `fence` used by Cheshire's CVA6 deployment. |
| `void g2d_platform_cache_invalidate(const void *p, size_t n)` | Expose completed GPU writes to the CPU. Default uses the same platform-dependent `fence`. |
| `void g2d_platform_delay_us(uint32_t us)` | Polling delay. Default is a spin loop. Cheshire's runtime implements delay using the machine timer. |
| `int g2d_platform_time_us(uint64_t *us)` | Return nonzero and write a monotonic microsecond sample when available. The default returns zero, so the backend leaves the HAL time callback absent. |
| `void g2d_platform_wait_irq(uint32_t timeout_us)` | Wait for progress or return when the interval has elapsed. The default polls with at most a nominal 10-microsecond delay. The Cheshire runtime optionally uses the PLIC and machine timer. |

For the maintained board example, use the [complete source](../../../sw/apps/baremetal/g2d_fpga_test.c) and [runtime](../../../sw/apps/baremetal/syscalls.c). After preparing Cheshire, the RISC-V compiler and the FPGA build prerequisites, run `make fpga-sw` from the repository root. It builds `build/fpga/sw/g2d_fpga_test.board.elf`, the simulation ELF and `expected.txt`. Run the test against the corresponding bitstream and compare the UART CRC and completion records with the expected serial output as described in the board guide. The test drives the actual VG-Lite APIs and includes interrupt and latency probes. `make baremetal-check` is a compile target for the driver, HAL and geometry and emits `build/baremetal/libg2d_vglite.a`. Port startup, the linker memory map and newlib integration remain platform responsibilities.

[Board firmware build](../../../fpga/scripts/build_sw.sh) · [HAL hook definitions](../../../sw/hal/baremetal/g2d_hal_baremetal.c) · [Board deployment and result checking](../../FPGA.md)

## 5.2 FreeRTOS integration

Use the FreeRTOS kernel pinned by `scripts/fetch_freertos.sh`. Call `g2d_freertos_init(void)` once before the first VG-Lite call to initialize the static mutex and binary semaphore and acquire the backend used for acknowledgement. In the platform ISR, claim the device interrupt, route G2D to `g2d_freertos_irq_from_isr(void)`, and complete it at the controller. The helper acknowledges G2D status and notifies a waiter from interrupt context. The task waits with FreeRTOS tick granularity and a minimum of one tick once the scheduler is running. Before startup the lock hooks skip scheduler locking and the wait path polls.

The registered task-level `g2d_hal_lock` and `g2d_hal_unlock` serialize calls. They do not make multi-call state changes atomic. The example uses a shared device with separate task jobs. Its board build disables the alternative bare-metal IRQ wait hook so the FreeRTOS hook supplies waits. The optional `G2D_FREERTOS_TIME` tick-based time hook is disabled unless explicitly built in. The Cheshire app uses the platform timer instead.

To build the existing firmware with its dependencies, run `scripts/fetch_freertos.sh`, then `make freertos-sw`. The outputs are `build/fpga/freertos/g2d_freertos.board.elf`, `g2d_freertos.sim.elf` and `expected.txt`. Check the `FREERTOS_CRC` records, interrupt count and `FREERTOS_END fails=0`. The repository records historical matching CRCs and serviced IRQs in Cheshire SoC simulation. The board execution was unverified in this documentation build.

[FreeRTOS API](../../../sw/hal/freertos/g2d_freertos.h) · [Scheduler and ISR glue](../../../sw/hal/freertos/g2d_freertos.c) · [Cheshire application](../../../sw/apps/freertos/main_chs.c) · [Firmware build](../../../fpga/scripts/build_freertos_sw.sh) · [Historical test record](../../STATUS.md)

# 6. Linux kernel and userspace

## 6.1 Platform device and probe

The Linux implementation is the G2D platform module `g2d.ko` and the userspace HAL linked into the C application. The device tree binding requires a compatible string of `g2d,g2d`, one four-kibibyte register window and one interrupt. Cheshire connects the aperture at `0x48000000` and uses PLIC source 58. Its fragment also raises `riscv,ndev` to cover that source. The driver is designed around the level interrupt. Match polarity and controller wiring to the selected hardware integration.

During probe the driver maps registers, verifies the ID, obtains the IRQ, requests a 64-bit coherent DMA mask, and allocates a coherent pool. It tries `pool_mb` MiB (default 32), then halves the failed size while the next attempt remains at least 4 MiB. A successful allocation spanning two 4 GiB regions is rejected. The DMA bus address must fit the implemented AXI memory address width. The probe code checks for a region crossing and does not independently validate the pool against `HWCFG.ADDR_W`.

The driver installs the low and high window registers, clears pending IRQ status, registers the shared ISR, and registers a miscellaneous character device named `g2d` with mode 0660. Opening a second device file fails with `EBUSY`. Device access is suitable for trusted clients, since a client can program commands and write other writable control registers. The window registers are protected from userspace writes. There is no kernel graphics scheduler. The driver provides no system or runtime power management callbacks.

[Binding](../../../sw/linux/bindings/gpu/g2d.yaml) · [Cheshire node](../../../sw/linux/dts/g2d-cheshire.dtsi) · [Probe and removal](../../../sw/linux/g2d_drv.c)

## 6.2 DMA pool and ABI

![Linux GPU and CPU address translation](../figures/software/linux-pool.svg)

*Figure 3. One allocation has two address views. Use the pool-relative offset returned by the kernel. The common high bus-address word is reported separately by INFO.*

An allocation occupies a range in the coherent pool. The response returns an offset and a device view is `pool_gpu + offset` in low address arithmetic. The host maps the pool and calculates a CPU virtual address as mapping base plus offset. The kernel uses the DMA address obtained from its DMA API. Physical interconnect reachability depends on the platform. Maintain buffer lifetime until the device has completed all accesses.

*Table 8. Linux UAPI v1 operations on one open /dev/g2d file. See the header for binary layout and ioctl encoding.*

| Operation | Structure | Arguments and result |
|---|---|---|
| `G2D_IOC_INFO` | `struct g2d_info` | Returns ioctl version, device ID, `VERSION`, `HWCFG`, pool bytes, the low device address of offset zero and `mem_base_hi`. |
| `G2D_IOC_REG_READ` | `struct g2d_reg` | Aligned byte offset `off < 4096` in, CSR `value` out. |
| `G2D_IOC_REG_WRITE` | `struct g2d_reg` | Aligned byte offset and write value in. Access to `MEM_BASE_HI`, `ADDR_WIN_LO` and `ADDR_WIN_HI` is rejected with `EPERM`. |
| `G2D_IOC_ALLOC` | `struct g2d_alloc` | Size and alignment in, offset out. Reject zero size and invalid alignment. The ABI accepts a power of two up to PAGE_SIZE or zero, promotes values below 64 to 64 and rounds size up to 64 bytes. The allocated range is zeroed. |
| `G2D_IOC_FREE` | `struct g2d_alloc` | Release the previously allocated offset belonging to the open file. Invalid offset returns `EINVAL`. Wait for GPU completion before calling. |
| `G2D_IOC_WAIT` | `struct g2d_wait` | Supply timeout in microseconds and last observed `irq_count`. Wait interruptibly for a changed count or timeout, then return the current count. Zero timeout queries at once. A wait interrupted by a signal can fail. |
| `G2D_IOC_SYNC` | `struct g2d_sync` | Provide offset, size and direction flag. The current driver validates the range and executes `mb()` regardless of direction. There is no per-range kernel cache operation. Set the reserved padding to zero. |
| `mmap` | System call | Use file offset zero and length at most the pool size. The userspace HAL maps the full pool shared with read and write access. |

Each ioctl returns zero on success or a negative kernel error converted to userspace `errno`. The kernel's allocation mutex protects allocation records. The IRQ count uses an atomic and a wait queue. A valid mapping is the coherent pool view, and an ioctl allocation is storage ownership within that view. Per-allocation access protection is outside this interface.

On file release the kernel frees allocations still recorded for that file and clears its exclusive-open flag. Release does not drain the GPU or reset it. A driver close that cannot verify device idle may still close the underlying file, so report a fault and stop other users from reopening until the platform has recovered the device. Quiesce and close the application before unbinding or unloading the driver. Remove deregisters the miscellaneous device and relies on device-managed resource release.

[UAPI declarations](../../../sw/linux/uapi/g2d_ioctl.h) · [Kernel ioctl, mmap and release](../../../sw/linux/g2d_drv.c) · [HAL address translation](../../../sw/hal/linux/g2d_hal_linux.c)

## 6.3 Userspace HAL and interrupt handling

Set `G2D_DEVICE` to select a device path. The default is `/dev/g2d`. The HAL opens it read/write with close-on-exec, verifies the INFO ABI version, and maps the full pool. The VG-Lite layer then checks the GPU ID. The HAL exposes a monotonic `CLOCK_MONOTONIC` clock. It serializes API calls with a pthread mutex. Linux's device protections can reject a register write even when the HAL callback cannot report failure. Probe has already set the high word of the DMA address and the window. The VG-Lite initialization attempts the generic high-word write, which this backend's kernel rejects as intended.

![Linux interrupt acknowledgement and waiting sequence](../figures/software/linux-interrupt.svg)

*Figure 4. One possible Linux completion sequence when the caller waits before the interrupt. The changed counter also handles interrupts that occur before the wait. The waiter establishes completion by reading fence and engine status.*

The ISR reads `IRQ_STATUS & IRQ_ENABLE`. It returns `IRQ_NONE` for an empty mask. Otherwise it acknowledges those W1C bits, increments the interrupt count and wakes waiters. The HAL supplies its last-seen count on `G2D_IOC_WAIT` and updates it after a successful ioctl. The count identifies service events even after the ISR clears the source. Several sources can be acknowledged in one interrupt invocation. Timeout or interrupt return by itself is separate from the driver's fence test.

[Linux userspace open and wait](../../../sw/hal/linux/g2d_hal_linux.c) · [Kernel ISR and waits](../../../sw/linux/g2d_drv.c) · [Host ABI test](../../../sw/tests/linux/test_linux_hal.c)

## 6.4 Build and deployment

With a configured kernel tree and its target compiler, use `make linux-kmod KDIRS=/path/to/prepared/kernel KMOD_CROSS=/path/to/cross-prefix-` from the repository root. Its wrapper uses `scripts/build_kmod.py` for prepared trees and records build output under `build/linux`. Follow the kernel tree's build preparation requirements, including symbol version information when configured. For the Cheshire image, `make linux-image` runs the repository's image pipeline after model build and depends on prepared Cheshire, cva6-sdk, Linux and host tooling. It incorporates `g2d.ko`, a board test binary, a device tree and expected rendering checks. The image path is `build/linux/image/g2d_linux_sd.img`. Use the documented board image procedure and match image, kernel and bitstream.

On a prepared target with the kernel module and matching device-tree node, a privileged integrator can load the module with `insmod ./g2d.ko`. Inspect the kernel log for probe status and confirm that `/dev/g2d` is present for the intended client. The image's target self-test provides a runtime verification path. Shut down applications before module removal. A successful host build proves compiler and link compatibility in that environment.

The repository records historical module checks against Linux 5.10.7 with Cheshire patches and Linux 6.12.117 LTS, an ABI host test with a fake device, and selected Cheshire image build-step checks. This documentation build ran the fake-device CTest. No real device node or configured target kernel tree was available for a new target runtime or module test.

[Module build target](../../../Makefile) · [Module build procedure](../../../scripts/build_kmod.py) · [Image build script](../../../fpga/scripts/build_linux.sh) · [Cheshire deployment and validation status](../../FPGA.md) · [Historical Linux result record](../../STATUS.md)

# 7. API usage and portability

## 7.1 Public objects and capability discovery

*Table 9. Public software data and ownership.*

| Public type | Use and visible data |
|---|---|
| `vg_lite_buffer_t` | Byte stride, dimensions, format, CPU pointer, low GPU address, allocation handle and optional plane metadata. Set applicable source image mode, premultiplication and indexed-bit order before a draw. |
| `vg_lite_rectangle_t` | X, Y, width and height. Argument role is API-dependent. The clear rectangle is a destination region and the blit rectangle selects a source region. |
| `vg_lite_matrix_t` | 3 × 3 transform. Initialize explicitly and compose with the supplied matrix helpers. Paths and images have separate matrix arguments in patterned and gradient calls. |
| `vg_lite_path_t` | Encoded path data, coordinate format, bounds, quality, C-side stroke properties and possible uploaded geometry. Use path initialization, set type as needed, and clear after the last use. |
| `vg_lite_linear_gradient_t`, `vg_lite_ext_linear_gradient_t`, `vg_lite_radial_gradient_t` | Gradient geometry and spread, matrix, stop storage and a GPU ramp surface. Prepare stops, update the ramp, draw, and clear the gradient data. |
| `vg_lite_info_t` | API, header and upstream release metadata from `vg_lite_get_info`. |
| `vg_lite_color_t`, `vg_lite_color_ramp_t`, `vg_lite_color_key4_t` | Packed C API draw colour, ramp stops, and four key definitions. Use the public layout and the relevant setter. |
| `vg_lite_g2d_axi_attr_t` | Read or write memory attributes with members `cache`, `prot` and `qos`. The G2D setter validates their ranges. |

Call `vg_lite_query_feature` after initialization to inspect capabilities represented by its implemented cases. The return is 1 for its fixed capabilities, a hardware-dependent result for recognized optional cases, and 0 by default. This switch does not cover all header enumerations or every implemented drawing call. For example, the driver implements mask operations and the mirror setter even though `gcFEATURE_BIT_VG_MASK` and `gcFEATURE_BIT_VG_MIRROR` fall through to 0. Inspect `HWCFG` and check the result of the actual operation. Draw-time checks can reject a combination despite available individual features.

The implementation uses ordinary 32-bit CSR offsets and no opaque per-application command context handle. The global driver state is shared by all calls in a process image. Mutable settings such as scissor, masks, colours and dither apply to subsequently generated draws. The manner in which an API return depends on the hardware and arguments is given below and in the appendix.

*Table 10. Optional hardware capability and software dependency.*

| Hardware indication | Effect in the C driver |
|---|---|
| `HWCFG.FEAT_FAMILY` | Controls use of nonzero blend families in draw state. Check the draw result when using OpenVG, SVG2 or programmable Porter-Duff modes. |
| `HWCFG.FEAT_GAUSS` | Gaussian filter availability for eligible images. The coefficient setter validates or quantizes coefficients separately from the draw. |
| `HWCFG.FEAT_YUV` | YUV format acceptance and YUV feature query results. |
| `HWCFG.FEAT_COLOR` | Gate for colour transform, matrix and gamma controls and their feature queries. |
| `HWCFG.FEAT_RADIAL` | Gate for radial draws and the radial feature query. Ramp setup and radial rendering have different validation paths. |
| `HWCFG.FEAT_MASK` | Gate for mask-layer allocation/use, subject to operation validation. Read the hardware bit directly if needed. |

[Public types](../../../sw/include/vg_lite.h) · [G2D extension API](../../../sw/include/vg_lite_g2d.h) · [Capability queries](../../../sw/driver/vg_lite/drv_core.c) · [Optional-feature test](../../../sw/tests/test_driver_opts.c)

## 7.2 Result handling

*Table 11. Common API return codes observed in the driver.*

| Return value | Meaning in context |
|---|---|
| `VG_LITE_SUCCESS` | Operation was accepted or completed as defined by that call. A successful draw submission does not imply device completion. |
| `VG_LITE_INVALID_ARGUMENT` | Invalid argument such as null required storage, invalid dimensions, range, index or enumerated value. |
| `VG_LITE_NO_CONTEXT` | Operation requires an initialized driver context. |
| `VG_LITE_OUT_OF_MEMORY` | Host or HAL allocation failed. |
| `VG_LITE_OUT_OF_RESOURCES` | A driver work or representation limit was exceeded, such as state emission capacity or clipping representation. |
| `VG_LITE_TIMEOUT` | A queue, fence or recovery wait exceeded its budget. |
| `VG_LITE_GENERIC_IO` | Device open or ID check failed, a device halt was handled, or an unrecovered sticky fault blocked the call. |
| `VG_LITE_NOT_SUPPORT` | Unsupported combination, optional unit absent, unsupported value or generated stub. |
| `VG_LITE_ALREADY_EXISTS` | For example, a command-buffer-size change attempted after initialization. |
| `VG_LITE_NOT_ALIGNED` | An address or stride violates the alignment required by the call. |

Some APIs return a count, pointer or feature flag. Use the exact type and per-call contract in Appendix A. ABI-v1 Linux ioctls use operating-system errors separately from VG-Lite status values.

[Error enumeration](../../../sw/include/vg_lite.h) · [Recovery and configuration](../../../sw/driver/vg_lite/drv_core.c) · [Buffer validation](../../../sw/driver/vg_lite/drv_buffer.c)

# 8. Verified software examples

The complete new C examples are included in Appendix B and available as source files. They use the checked-in ABI and generated register definitions. Build the host model with a C99 compiler, C++17 compiler, CMake 3.20 or later, and the configured Python 3 development and pybind11 environment. Run commands below from the repository root. Use the target's C toolchain and sysroot for cross-compiling native Linux applications.

*Table 12. Examples and evidence of execution.*

| Example | Environment | Expected result and verification |
|---|---|---|
| [VG-Lite clear and blit](examples/vg_lite_demo.c) | Host model HAL. Ordinary 32-bit linear surfaces. | Reads ID, allocates two images, uploads four source pixels, clears the target and blits at (1, 1). Explicit flush and finish precede readback. Prints `PASS: clear and translated blit (16 pixels)` after checking all target pixels. Compiled, linked and executed here. |
| [Raw command clear](examples/raw_clear_model.c) | Host model HAL in the default fresh arena. Separate process that owns the full device. | Encodes a little-endian solid rectangle command followed by an interrupt-requesting fence. Polls `FENCE_SEQ`, checks and acknowledges sticky fence status, then checks all eight target pixels. Compiled, linked and executed here. The model completes kicks synchronously and the result does not qualify physical interrupt latency or delivery. |
| [Linux INFO](examples/linux_info.c) | Linux userspace with the native ABI header and trusted access to a real device. | Opens the device, issues `G2D_IOC_INFO`, checks ABI version and ID, and prints hardware version, configuration and pool size. Compiled and linked here. Real-device execution remains unverified. |
| VG-Lite example with Linux HAL | Linux userspace. Same application source, Linux HAL and link dependencies described below. | Same pixel checks as the model version. Compiled and linked here. Real-device execution remains unverified. |
| [Cheshire board firmware](../../../sw/apps/baremetal/g2d_fpga_test.c) | Bare-metal HAL with board startup and memory map. | Existing board program built with `make fpga-sw`. Compare completion lines and CRCs with its generated expectations. See the Integration Guide for historical board results and their build identity. |
| [Linux shared sequence](../../../sw/tests/linux/test_linux_hal.c) | Existing CTest with fake ioctl/mmap, or target image with the real device. | Host CTest validated a fake Linux device backed by the golden model. Its real-device form is built by the Linux image scripts. |

## 8.1 Host model

```sh
make model JOBS=4
examples=docs/v2.3/software_guide/examples
out=build/doc-software-examples
mkdir -p "$out"

cc -std=c99 -Wall -Wextra -Werror -Isw/include \
  -c "$examples/vg_lite_demo.c" -o "$out/vg_lite_demo.o"
c++ "$out/vg_lite_demo.o" build/model/sw/libvg_lite.a \
  build/model/sw/libg2d_hal_model.a build/model/libg2d_model.a \
  build/model/libg2d_geom.a -lm -pthread -o "$out/vg_lite_demo"
"$out/vg_lite_demo"

cc -std=c99 -Wall -Wextra -Werror -Isw/include -Isw/hal \
  -c "$examples/raw_clear_model.c" -o "$out/raw_clear_model.o"
c++ "$out/raw_clear_model.o" build/model/sw/libg2d_hal_model.a \
  build/model/libg2d_model.a build/model/libg2d_geom.a \
  -lm -pthread -o "$out/raw_clear_model"
"$out/raw_clear_model"
```

The raw clear example is limited to the host model. Its fence value is 1 because the device is fresh. A persistent direct producer must allocate distinct fence values, supply the real memory window, budget waits, handle error and timeout, and retain hardware-visible allocations if idle cannot be confirmed. The example leaves allocations to the model's teardown on an uncertain completion. A physical backend needs platform recovery before reclaiming memory.

## 8.2 Native Linux application

When building natively on the target, the previous model build can supply `libvg_lite.a` and `libg2d_geom.a` if the target also provides the host model build dependencies. Link the application with the Linux HAL object. This build never uses the C++ model HAL library.

```sh
cc -std=gnu99 -Wall -Wextra -Werror -Isw/include -Isw/linux \
  "$examples/linux_info.c" -o "$out/linux_info"

cc -std=gnu99 -Wall -Wextra -Werror -Isw/hal -Isw/linux \
  "$out/vg_lite_demo.o" sw/hal/linux/g2d_hal_linux.c \
  build/model/sw/libvg_lite.a build/model/libg2d_geom.a \
  -lm -pthread -o "$out/vg_lite_demo_linux"
```

On a system with the prepared platform driver, run `"$out/linux_info" /dev/g2d`, then `G2D_DEVICE=/dev/g2d "$out/vg_lite_demo_linux"`. Applications cannot hold separate opens simultaneously. For a cross-build, compile all C objects and geometry for the target in the device sysroot. The repository's target compiler invocation for the board's test is in `fpga/scripts/build_linux.sh` and uses the same driver source set, generated stubs and userspace HAL.

[Model tool requirements](../../../model/CMakeLists.txt) · [Linux target compiler invocation](../../../fpga/scripts/build_linux.sh) · [Host CTest targets](../../../sw/CMakeLists.txt)

# 9. Build, deployment and troubleshooting

*Table 13. Build target index. Run from the repository root using the required platform toolchain.*

| Need | Target and output |
|---|---|
| Generated headers and wrapper freshness | `make regs-check` checks the generated register and API wrapper files. `make regs` regenerates them when working on their authoritative sources. |
| Host C and model libraries | `make model` builds `build/model` and runs CTests. The optional FreeRTOS host test requires the pinned kernel in the configured tree. |
| Live simulation | `make live` builds the Verilated backend and driver/scene executables under `build/live/live`. Requires the RTL tools verified by `make check-tools`. Use software reference checks rather than assuming timing equals a board. |
| LVGL demonstration | `make lvgl` builds the host drivers and examples using the pinned LVGL download. The platform demo provides a complete application-specific configuration. |
| Bare-metal compile or board deployment | `make baremetal-check` compiles the library using RISC-V GCC. `make fpga-sw` adds complete Cheshire test firmware. See §5.1. |
| RTOS firmware | `make freertos-sw` with the FreeRTOS and Cheshire dependencies. See §5.2. |
| Linux module and device tree | `make linux-kmod` for preconfigured trees and `make linux-dt-check` with the expected schema and device-tree tools. See §6.4. |
| Board Linux image | `make linux-image` with the Cheshire SDK and host image tooling. See §6.4. |

*Table 14. Diagnostic sequence for common software failures.*

| Symptom | Check and corrective action |
|---|---|
| Initialization returns `VG_LITE_GENERIC_IO` | Confirm the backend linked in, the device is out of reset, and ID is `0x47324420`. On Linux inspect permissions, exclusive-open status, ABI version, probe log and coherent mapping. |
| Initialization returns `VG_LITE_OUT_OF_MEMORY` | Check available contiguous pool space for two command buffers and their scratch arenas. Free prior ranges if safe. Change the pre-init command buffer size only within its contract. |
| CSR diagnostic reads all ones | Verify the MMIO aperture, width and mapped offsets. The Linux backend's register read uses all ones as an ioctl failure sentinel. An ID check distinguishes the expected device from an invalid response. |
| Kick was ignored | Read `STATUS.KICK_FREE`, `STATUS.HALTED` and `ERR_STATUS`. Wait for space, check command alignment, size and low GPU address, and determine whether the queue overflowed. |
| GPU busy or fence does not advance | Read `STATUS`, `FENCE_SEQ`, `CUR_CMD_ADDR`, `ERR_STATUS`, `ERR_ADDR` and `ERR_CMD_ADDR` where relevant. Check the AXI memory path and response, hardware clock/reset, window, command bytes and fence payload. After a timeout do not reclaim memory without confirmed completion or platform recovery. |
| IRQ never arrives | Verify source status, source enable, fence header IRQ flag, controller routing and polarity. Check IRQ acknowledgement. Poll the fence to separate completion from interrupt delivery. |
| Wrong pixels | First check format and byte order, source/target stride, clip and matrix. Confirm cache clean before reads and invalidate after completion. Run a known clear then the model-backed blit. Compare the same command input and output across backends. |
| Module fails to probe | Inspect device tree binding, matching kernel module/configuration, register ID, IRQ, DMA allocation and the common address region. Verify the resulting pool fits the hardware address width before GPU use. |
| Optional call or rendering mode rejected | Read `HWCFG`, query implemented capability cases, and inspect format, filter and blend restrictions. Confirm that the API has a backing implementation in Appendix A. |
| Build has missing headers, libraries or scripts | Use the pinned dependencies, regenerate only when appropriate, and match the compiler target to the selected HAL. Do not link both the model HAL and the Linux HAL into one executable. |

[Repository targets](../../../Makefile) · [Tool versions and pins](../../TOOLS.md) · [HAL and driver tests](../../../sw/tests) · [Error and execution specification](../../../spec/arch.md)

# 10. Known limits and references

The C driver implements a subset of the public header. FLEXA streaming, target mesh configuration, path splitting, upstream command-cache/debug dump calls and other Appendix A stubs return `VG_LITE_NOT_SUPPORT`. DEC-compressed and tiled surfaces are outside the active draw path. The G2D renderer uses a 32-bit command address in a common high-address region, and the selected platform must make all referenced storage reachable. The Linux module provides a single open device file and no multiprocess job scheduler or power management. The driver serializes individual calls where the HAL supplies a lock. Clients remain responsible for sequencing shared mutable state and resource lifetime.

The guide's fresh test results cover the model and the fake Linux device. This does not establish real-device Linux, FreeRTOS board, noncoherent board, or hardware performance qualification for this snapshot. Refer to the Integration Guide for classified implementation results.

*Table 15. Primary software references.*

| Evidence | Scope |
|---|---|
| [Public header](../../../sw/include/vg_lite.h) and [extension header](../../../sw/include/vg_lite_g2d.h) | Exact declarations, types and compatibility constants. |
| [Generated register definitions](../../../sw/include/generated/g2d_regs.h) and [register source](../../../spec/regs.yaml) | Software-visible offsets, masks, encodings and reset constants. |
| [Parser RTL](../../../rtl/cmdproc/g2d_cmd_parse.sv) and [draw checker](../../../rtl/cmdproc/g2d_draw_check.sv) | Command dispatch, validation and errors. |
| [Command format](../../../spec/commands.md) and [rendering specification](../../../spec/rendering.md) | Encoding and specified pixel semantics. |
| [HAL declarations](../../../sw/hal/g2d_hal.h) and [Linux UAPI](../../../sw/linux/uapi/g2d_ioctl.h) | Backend callbacks and userspace kernel ABI. |
| [Driver sources and test cases](../../../sw) | Operational implementation and test scenarios. |
| [Verification records](../reports/software-evidence.md) | Claim/source crosswalk and validation limits for this guide. |

# 11. Acronyms and glossary

*Table 16. Software terms.*

| Term | Meaning in this guide |
|---|---|
| ABI | Application binary interface, including the G2D ioctl command numbers and structure layouts. |
| AXI | Advanced eXtensible Interface. G2D's memory port uses AXI4. |
| CLUT | Colour lookup table used by indexed sources. |
| CSR | Control and status register. |
| DMA | Direct memory access. Linux uses its coherent DMA API to allocate the pool. |
| ELF | Executable and Linkable Format used for the board programs. |
| HAL | Hardware abstraction layer. |
| IRQ, ISR | Interrupt request and interrupt service routine. |
| MMIO | Memory-mapped input/output. |
| PLIC | Platform-Level Interrupt Controller on the Cheshire target. |
| RTL | Register-transfer level. |
| UAPI | Userspace-facing Linux API definitions. |
| W1C | Write one to clear a pending bit. |
| WFI | RISC-V wait-for-interrupt instruction. |
| Fence | GPU command that publishes a sequence after the preceding write acknowledgements. |
| GPU low address | A 32-bit address in the common hardware-selected high-address region. |
| Owned surface | Storage allocated through the HAL and released through `vg_lite_free`. |
| Borrowed surface | Caller-managed backing storage referenced with `vg_lite_map` and released from the driver's view with `vg_lite_unmap`. |

# Appendix A. Public APIs

The reference below derives declarations from the repository headers and matches implemented functions to the generated API wrappers and their C definitions. The common error and context rules are in §7. Optional hardware and operation restrictions apply even for implemented functions. The examples are chosen to show correct use of each API group. Refer to §8 for complete buildable examples.

<!-- BEGIN API REFERENCE -->

The headers declare 102 entry points. 86 have driver definitions and generated locking wrappers. 16 are generated stubs.

## A.1 Context, submission, discovery and memory-port controls

### vg_lite_init

```c
vg_lite_error_t vg_lite_init(
    vg_lite_uint32_t tess_width,
    vg_lite_uint32_t tess_height);
```

Opens the linked HAL, checks ID, allocates command and scratch buffers, soft-resets the device and enables fence/error IRQs. Both tessellation dimensions are ignored. A repeated init on an open context returns success. Use init(0, 0) at startup.

### vg_lite_close

```c
vg_lite_error_t vg_lite_close(vg_lite_void);
```

Retires work or attempts reset, releases driver resources when safe, closes the HAL and clears the context. An already closed context succeeds. Call after freeing application buffers.

### vg_lite_get_info

```c
vg_lite_error_t vg_lite_get_info(vg_lite_info_t* info);
```

Writes the API, header and release version constants and clears the reserved field. Requires non-null info. No open device is needed.

### vg_lite_get_product_info

```c
vg_lite_uint32_t vg_lite_get_product_info(
    vg_lite_char *name,
    vg_lite_uint32_t *chip_id,
    vg_lite_uint32_t *chip_rev);
```

Returns name length 3. If supplied, name receives G2D plus terminator and must have room for four characters. Optional outputs return ID and hardware version, or the compile-time version when closed.

### vg_lite_query_feature

```c
vg_lite_uint32_t vg_lite_query_feature(vg_lite_feature_t feature);
```

Returns 1 for fixed supported cases, the relevant feature value for recognized optional cases, and 0 otherwise. Query after init. Use HWCFG and check draw results for capabilities that this switch does not report.

### vg_lite_finish

```c
vg_lite_error_t vg_lite_finish(vg_lite_void);
```

Flushes pending work and retires all outstanding driver-owned command buffers. Successful return permits CPU readback of tracked target ranges.

### vg_lite_flush

```c
vg_lite_error_t vg_lite_flush(vg_lite_void);
```

Kicks pending work unless none is queued locally. Can wait for queue space or buffer reuse. Call finish before relying on all results.

### vg_lite_get_register

```c
vg_lite_error_t vg_lite_get_register(
    vg_lite_uint32_t address,
    vg_lite_uint32_t* result);
```

Reads an aligned byte offset below 4096 into non-null result with an open context. Use G2D_CSR_ID to check device identity. The HAL read itself returns a value without an error channel.

### vg_lite_get_mem_size

```c
vg_lite_error_t vg_lite_get_mem_size(vg_lite_uint32_t *size);
```

Writes zero to non-null size and returns success. The driver leaves memory-pool accounting to the HAL.

### vg_lite_set_tess_buffer

```c
vg_lite_error_t vg_lite_set_tess_buffer(
    vg_lite_uint32_t physical,
    vg_lite_uint32_t size);
```

Checks the context and accepts the arguments without configuring tessellation memory.

### vg_lite_set_command_buffer_size

```c
vg_lite_error_t vg_lite_set_command_buffer_size(vg_lite_uint32_t size);
```

Sets each driver-allocated command buffer size before init. Supply at least 4096 bytes in multiples of 64. Changing it while open returns VG_LITE_ALREADY_EXISTS.

### vg_lite_set_command_buffer

```c
vg_lite_error_t vg_lite_set_command_buffer(
    vg_lite_uint32_t physical,
    vg_lite_uint32_t size);
```

Replaces command storage in an open context after quiescing. The caller supplies a 64-byte-aligned, HAL-mappable GPU low address and size in one 4 GiB window. Each half rounds down to a multiple of 64 and must be at least 4096 bytes. The caller retains ownership.

### vg_lite_set_memory_pool

```c
vg_lite_error_t vg_lite_set_memory_pool(
    vg_lite_buffer_type_t type,
    vg_lite_memory_pool_t pool);
```

Accepts command, tessellation and render buffer types with POOL_1. POOL_2 returns VG_LITE_NOT_SUPPORT. Unknown type or pool is invalid.

### vg_lite_frame_delimiter

```c
vg_lite_error_t vg_lite_frame_delimiter(
    vg_lite_frame_flag_t flag,
    vg_lite_bool_t stall_flag);
```

Accepts END_FLAG and FRAME_END_FLAG. Submits pending commands and additionally waits for retirement if stall_flag is nonzero.

### vg_lite_g2d_set_mem_attr

```c
vg_lite_error_t vg_lite_g2d_set_mem_attr(
    const vg_lite_g2d_axi_attr_t *read,
    const vg_lite_g2d_axi_attr_t *write);
```

Writes the separate read/write MEM_ATTR directions from non-null structures. Each cache and qos value is at most 15 and each prot value at most 7.

### vg_lite_g2d_set_mem_qos

```c
vg_lite_error_t vg_lite_g2d_set_mem_qos(
    vg_lite_uint32_t rd_max,
    vg_lite_uint32_t wr_max,
    vg_lite_uint32_t rd_gap,
    vg_lite_uint32_t wr_gap);
```

Programs read/write burst counts and gaps. Limits accept 0–31 and gaps 0–255. Zero selects no added run-time restriction for that field.

[Definitions in drv_core.c](../../../sw/driver/vg_lite/drv_core.c)

## A.2 Surfaces and CPU data transfer

### vg_lite_allocate

```c
vg_lite_error_t vg_lite_allocate(vg_lite_buffer_t *buffer);
```

Allocates a GPU-visible buffer and fills stride, CPU pointer, handle and address fields. Set width, height, format and a supported linear layout. Allocation and rendering validation differ.

### vg_lite_free

```c
vg_lite_error_t vg_lite_free(vg_lite_buffer_t *buffer);
```

Releases an owned allocation after successful quiescence or a confirmed recovery. On an unconfirmed stop it skips freeing the buffer. Use on a surface returned by allocate.

### vg_lite_upload_buffer

```c
vg_lite_error_t vg_lite_upload_buffer(
    vg_lite_buffer_t *buffer,
    vg_lite_uint8_t *data[3],
    vg_lite_uint32_t stride[3]);
```

Copies input rows from data and stride arrays into a configured CPU-visible surface and cleans the written ranges. Supply plane 0 and any additional data required by the format.

### vg_lite_map

```c
vg_lite_error_t vg_lite_map(
    vg_lite_buffer_t *buffer,
    vg_lite_map_flag_t flag,
    vg_lite_int32_t fd);
```

Wraps existing GPU-visible memory with VG_LITE_MAP_USER_MEMORY. Requires a valid address, stride and format and either a CPU pointer or a HAL-readable address. fd is ignored.

### vg_lite_unmap

```c
vg_lite_error_t vg_lite_unmap(vg_lite_buffer_t *buffer);
```

Quiesces GPU access and clears the caller's borrowed buffer memory and address fields if safe. The caller still owns the backing store.

### vg_lite_flush_mapped_buffer

```c
vg_lite_error_t vg_lite_flush_mapped_buffer(vg_lite_buffer_t * buffer);
```

Cleans then invalidates the main stride-by-height range for a buffer with non-null memory. This call does not wait for GPU completion or iterate auxiliary YUV planes.

[Definitions in drv_buffer.c](../../../sw/driver/vg_lite/drv_buffer.c)

## A.3 Rectangle and image draws, clipping, blend and filters

### vg_lite_clear

```c
vg_lite_error_t vg_lite_clear(
    vg_lite_buffer_t *target,
    vg_lite_rectangle_t *rect,
    vg_lite_color_t color);
```

Queues a no-blend solid clear of a usable target. A null rect covers the surface before clipping. Use finish before CPU inspection.

### vg_lite_blend_func

```c
vg_lite_error_t vg_lite_blend_func(
    vg_lite_uint32_t factor_src_alpha,
    vg_lite_uint32_t factor_src_color,
    vg_lite_uint32_t factor_dst_alpha,
    vg_lite_uint32_t factor_dst_color,
    vg_lite_uint32_t final_equation_opcode,
    vg_lite_uint32_t srcchannelmode,
    vg_lite_uint32_t dstchannelmode);
```

Configures source/destination factors, final equation and channel modes for programmable Porter-Duff blend. Alpha factors are at most 8, colour factors at most 16, equation at most 4, and channel codes are 0–10 or bypass. Draw-time feature checks still apply.

### vg_lite_blit

```c
vg_lite_error_t vg_lite_blit(
    vg_lite_buffer_t *target,
    vg_lite_buffer_t *source,
    vg_lite_matrix_t *matrix,
    vg_lite_blend_t blend,
    vg_lite_color_t color,
    vg_lite_filter_t filter);
```

Queues an image draw from source to target, using the transform, blend, filter and image-mode colour. The source covers the full image. The selected mode and formats must form a supported combination.

### vg_lite_blit_rect

```c
vg_lite_error_t vg_lite_blit_rect(
    vg_lite_buffer_t *target,
    vg_lite_buffer_t *source,
    vg_lite_rectangle_t *rect,
    vg_lite_matrix_t *matrix,
    vg_lite_blend_t blend,
    vg_lite_color_t color,
    vg_lite_filter_t filter);
```

Selects the input rectangle of the source. A non-null rect's upper-left texel is placed at the matrix origin. Uses the same draw validation as blit.

### vg_lite_blit2

```c
vg_lite_error_t vg_lite_blit2(
    vg_lite_buffer_t *target,
    vg_lite_buffer_t *source0,
    vg_lite_buffer_t *source1,
    vg_lite_matrix_t *matrix0,
    vg_lite_matrix_t *matrix1,
    vg_lite_blend_t blend,
    vg_lite_filter_t filter);
```

Queues two image draws in source0 then source1 order with separate matrices and common blend/filter. Multiplication colour is white. If the second call fails, the first may already have been queued.

### vg_lite_copy_image

```c
vg_lite_error_t vg_lite_copy_image(
    vg_lite_buffer_t *target,
    vg_lite_buffer_t *source,
    vg_lite_int32_t dx,
    vg_lite_int32_t dy,
    vg_lite_int32_t sx,
    vg_lite_int32_t sy,
    vg_lite_uint32_t width,
    vg_lite_uint32_t height);
```

Copies the source region at sx and sy into the target at dx and dy using integer translation, point sampling and blend NONE. Pass width and height in pixels.

### vg_lite_set_CLUT

```c
vg_lite_error_t vg_lite_set_CLUT(
    vg_lite_uint32_t count,
    vg_lite_uint32_t *colors);
```

Sets the driver table used by indexed image sources. Provide 1–256 colour words. The driver copies the generation into command-buffer scratch when needed.

### vg_lite_set_scissor

```c
vg_lite_error_t vg_lite_set_scissor(
    vg_lite_int32_t x,
    vg_lite_int32_t y,
    vg_lite_int32_t right,
    vg_lite_int32_t bottom);
```

Sets and enables the single clipping rectangle by endpoints and replaces the rectangle union. The all-minus-one tuple disables clipping.

### vg_lite_scissor_rects

```c
vg_lite_error_t vg_lite_scissor_rects(
    vg_lite_buffer_t *target,
    vg_lite_uint32_t nums,
    vg_lite_rectangle_t rect[]);
```

Builds a disjoint union from nums rectangles in target space. Zero disables scissor. The driver can return VG_LITE_OUT_OF_RESOURCES if the internal representation is exceeded.

### vg_lite_enable_scissor

```c
vg_lite_error_t vg_lite_enable_scissor(vg_lite_void);
```

Enables the previously configured clipping state for subsequent draws.

### vg_lite_disable_scissor

```c
vg_lite_error_t vg_lite_disable_scissor(vg_lite_void);
```

Disables clipping from the configured scissor. Target bounds still apply.

### vg_lite_source_global_alpha

```c
vg_lite_error_t vg_lite_source_global_alpha(
    vg_lite_global_alpha_t alpha_mode,
    vg_lite_uint8_t alpha_value);
```

Sets source alpha mode and byte value for subsequent applicable draws. Mode must be normal, global or scaled.

### vg_lite_dest_global_alpha

```c
vg_lite_error_t vg_lite_dest_global_alpha(
    vg_lite_global_alpha_t alpha_mode,
    vg_lite_uint8_t alpha_value);
```

Sets destination alpha mode and byte value for subsequent applicable draws. Mode must be normal, global or scaled.

### vg_lite_set_color_key

```c
vg_lite_error_t vg_lite_set_color_key(vg_lite_color_key4_t colorkey);
```

Programs four source colour-key entries. Use the header's per-key channel fields; image draws apply the configured keys.

### vg_lite_enable_dither

```c
vg_lite_error_t vg_lite_enable_dither(vg_lite_void);
```

Enables ordered target dithering for subsequent draws.

### vg_lite_disable_dither

```c
vg_lite_error_t vg_lite_disable_dither(vg_lite_void);
```

Disables target dithering for subsequent draws.

### vg_lite_gaussian_filter

```c
vg_lite_error_t vg_lite_gaussian_filter(
    vg_lite_float_t w0,
    vg_lite_float_t w1,
    vg_lite_float_t w2);
```

Sets finite centre, axial and corner weights. The implementation quantizes to signed fixed point and the optional strict build rejects invalid normalization or negative weights. The draw must request Gaussian filtering on an eligible source.

### vg_lite_set_mirror

```c
vg_lite_error_t vg_lite_set_mirror(vg_lite_orientation_t orientation);
```

Selects top-bottom or bottom-top target row orientation for subsequent draws. Other orientation values are invalid.

[Definitions in drv_draw.c](../../../sw/driver/vg_lite/drv_draw.c)

## A.4 Matrix operations

### vg_lite_identity

```c
vg_lite_error_t vg_lite_identity(vg_lite_matrix_t *matrix);
```

Writes a 3 × 3 identity matrix into a non-null destination. Useful before translation or scaling.

### vg_lite_translate

```c
vg_lite_error_t vg_lite_translate(
    vg_lite_float_t x,
    vg_lite_float_t y,
    vg_lite_matrix_t *matrix);
```

Composes translation by x and y with an existing matrix in place. Initialize the matrix first.

### vg_lite_scale

```c
vg_lite_error_t vg_lite_scale(
    vg_lite_float_t scale_x,
    vg_lite_float_t scale_y,
    vg_lite_matrix_t *matrix);
```

Composes scale_x and scale_y with an existing matrix in place. Initialize the matrix first.

### vg_lite_rotate

```c
vg_lite_error_t vg_lite_rotate(vg_lite_float_t degrees, vg_lite_matrix_t *matrix);
```

Composes a rotation in degrees with an existing matrix in place. Initialize the matrix first.

### vg_lite_get_transform_matrix

```c
vg_lite_error_t vg_lite_get_transform_matrix(
    vg_lite_float_point4_t src,
    vg_lite_float_point4_t dst,
    vg_lite_matrix_t *mat);
```

Constructs a projective transform from four input and output points. Invalid or unsolvable point geometry produces an error. Supply valid arrays and matrix storage.

[Definitions in drv_matrix.c](../../../sw/driver/vg_lite/drv_matrix.c)

## A.5 Pixel matrices, transform and gamma

### vg_lite_set_pixel_matrix

```c
vg_lite_error_t vg_lite_set_pixel_matrix(
    vg_lite_pixel_matrix_t matrix,
    vg_lite_pixel_channel_enable_t *channel);
```

Copies 20 coefficients and the channel enable mask, then recomposes colour state. Supply both arguments. Requires the colour unit.

### vg_lite_set_gamma

```c
vg_lite_error_t vg_lite_set_gamma(vg_lite_gamma_conversion_t gamma_value);
```

Stores no, linear or nonlinear conversion for subsequent applicable draws. Other values are invalid. Requires the colour unit.

### vg_lite_enable_color_transform

```c
vg_lite_error_t vg_lite_enable_color_transform(vg_lite_void);
```

Enables the stored colour transform and recomposes colour state. Requires the colour unit.

### vg_lite_disable_color_transform

```c
vg_lite_error_t vg_lite_disable_color_transform(vg_lite_void);
```

Disables the stored colour transform and recomposes colour state. Requires the colour unit.

### vg_lite_set_color_transform

```c
vg_lite_error_t vg_lite_set_color_transform(vg_lite_color_transform_t *values);
```

Stores A, R, G and B scale and bias pairs from non-null values, then recomposes colour state. Enable it for affected draws. Requires the colour unit.

[Definitions in drv_color.c](../../../sw/driver/vg_lite/drv_color.c)

## A.6 Path objects, fill and stroke

### vg_lite_init_path

```c
vg_lite_error_t vg_lite_init_path(
    vg_lite_path_t *path,
    vg_lite_format_t format,
    vg_lite_quality_t quality,
    vg_lite_uint32_t length,
    vg_lite_pointer data,
    vg_lite_float_t min_x,
    vg_lite_float_t min_y,
    vg_lite_float_t max_x,
    vg_lite_float_t max_y);
```

Initializes a caller-owned path descriptor and references the supplied encoded storage. Supply S8, S16, S32 or FP32, a supported quality and bounds. A nonzero byte length requires a data pointer.

### vg_lite_init_arc_path

```c
vg_lite_error_t vg_lite_init_arc_path(
    vg_lite_path_t *path,
    vg_lite_format_t format,
    vg_lite_quality_t quality,
    vg_lite_uint32_t length,
    vg_lite_pointer data,
    vg_lite_float_t min_x,
    vg_lite_float_t min_y,
    vg_lite_float_t max_x,
    vg_lite_float_t max_y);
```

Uses the same initialization contract as init_path, including arc-capable path data support.

### vg_lite_clear_path

```c
vg_lite_error_t vg_lite_clear_path(vg_lite_path_t *path);
```

Drops driver-held edge and stroke resources and clears fields. Caller-owned path storage remains the caller's.

### vg_lite_upload_path

```c
vg_lite_error_t vg_lite_upload_path(vg_lite_path_t *path);
```

Marks a path for cached GPU edge storage. The first compatible draw builds the edge list. Reuse requires compatible path state and transform.

### vg_lite_get_path_length

```c
vg_lite_uint32_t vg_lite_get_path_length(
    vg_lite_uint8_t *opcode,
    vg_lite_uint32_t count,
    vg_lite_format_t format);
```

Returns bytes required for the opcode sequence in the selected encoding, or 0 for an unknown opcode, unsupported format or null opcode array.

### vg_lite_append_path

```c
vg_lite_error_t vg_lite_append_path(
    vg_lite_path_t *path,
    vg_lite_uint8_t *opcode,
    vg_lite_pointer data,
    vg_lite_uint32_t seg_count);
```

Packs segment opcodes and coordinates into existing path storage. Supply the segment count and enough capacity. The implementation writes from the start and updates path length.

### vg_lite_set_path_type

```c
vg_lite_error_t vg_lite_set_path_type(
    vg_lite_path_t *path,
    vg_lite_path_type_t path_type);
```

Selects fill, stroke, fill-and-stroke or the recognized fill alias on a valid path descriptor.

### vg_lite_set_stroke

```c
vg_lite_error_t vg_lite_set_stroke(
    vg_lite_path_t *path,
    vg_lite_cap_style_t cap_style,
    vg_lite_join_style_t join_style,
    vg_lite_float_t line_width,
    vg_lite_float_t miter_limit,
    vg_lite_float_t *dash_pattern,
    vg_lite_uint32_t pattern_count,
    vg_lite_float_t dash_phase,
    vg_lite_color_t color);
```

Sets caps, joins, line width, miter limit, optional dash pattern/phase and stroke colour. The driver owns a copy of the dash settings. Update and then draw the path using stroke mode.

### vg_lite_update_stroke

```c
vg_lite_error_t vg_lite_update_stroke(vg_lite_path_t *path);
```

Requires stored stroke data and marks it valid for drawing. Call after configuring the stroke.

### vg_lite_draw

```c
vg_lite_error_t vg_lite_draw(
    vg_lite_buffer_t *target,
    vg_lite_path_t *path,
    vg_lite_fill_t fill_rule,
    vg_lite_matrix_t *matrix,
    vg_lite_blend_t blend,
    vg_lite_color_t color);
```

Queues a solid path draw with the selected target, fill rule, path transform, blend and colour. The driver prepares edge records and implements the requested fill/stroke path type.

[Definitions in drv_path.c](../../../sw/driver/vg_lite/drv_path.c)

## A.7 Gradient preparation and drawing

### vg_lite_init_grad

```c
vg_lite_error_t vg_lite_init_grad(vg_lite_linear_gradient_t *grad);
```

Initializes an empty legacy linear-gradient object, assigns its identity matrix and allocates stop and ramp storage. Clear the object after use.

### vg_lite_clear_grad

```c
vg_lite_error_t vg_lite_clear_grad(vg_lite_linear_gradient_t *grad);
```

Releases legacy ramp and host stop storage. Pass the object initialized by init_grad.

### vg_lite_update_grad

```c
vg_lite_error_t vg_lite_update_grad(vg_lite_linear_gradient_t *grad);
```

Generates and uploads a ramp from the configured legacy stops. Set at least one stop and retain the initialized ramp allocation.

### vg_lite_get_grad_matrix

```c
vg_lite_matrix_t* vg_lite_get_grad_matrix(vg_lite_linear_gradient_t *grad);
```

Returns a borrowed pointer to the legacy gradient matrix, or NULL for a null object. Modify before drawing.

### vg_lite_set_grad

```c
vg_lite_error_t vg_lite_set_grad(
    vg_lite_linear_gradient_t *grad,
    vg_lite_uint32_t count,
    vg_lite_uint32_t *colors,
    vg_lite_uint32_t *stops);
```

Copies a nonempty legacy stop list of up to 16 entries. Each stop position lies in 0–255, in nondecreasing order. Call update_grad after changing it.

### vg_lite_draw_grad

```c
vg_lite_error_t vg_lite_draw_grad(
    vg_lite_buffer_t *target,
    vg_lite_path_t *path,
    vg_lite_fill_t fill_rule,
    vg_lite_matrix_t *matrix,
    vg_lite_linear_gradient_t *grad,
    vg_lite_blend_t blend);
```

Queues a path draw using the legacy linear ramp. Provide the target, path, fill rule, path matrix, prepared gradient and supported blend.

### vg_lite_clear_linear_grad

```c
vg_lite_error_t vg_lite_clear_linear_grad(vg_lite_ext_linear_gradient_t *grad);
```

Frees extended linear-gradient ramp and host stop storage. Use on the zero-initialized and prepared gradient object.

### vg_lite_update_linear_grad

```c
vg_lite_error_t vg_lite_update_linear_grad(vg_lite_ext_linear_gradient_t *grad);
```

Builds the extended linear ramp from the configured stops and pre-multiplication option. Set the stops before updating.

### vg_lite_get_linear_grad_matrix

```c
vg_lite_matrix_t* vg_lite_get_linear_grad_matrix(
    vg_lite_ext_linear_gradient_t *grad);
```

Returns the extended linear gradient's mutable matrix, or NULL for a null object. The object retains ownership.

### vg_lite_set_linear_grad

```c
vg_lite_error_t vg_lite_set_linear_grad(
    vg_lite_ext_linear_gradient_t *grad,
    vg_lite_uint32_t count,
    vg_lite_color_ramp_t *color_ramp,
    vg_lite_linear_gradient_parameter_t grad_param,
    vg_lite_gradient_spreadmode_t spread_mode,
    vg_lite_uint8_t pre_mult);
```

Updates a zero-initialized extended linear object with a nonempty supported stop count, geometry and spread mode. Creates an identity matrix and ramp storage on first use. Call update_linear_grad before drawing.

### vg_lite_draw_linear_grad

```c
vg_lite_error_t vg_lite_draw_linear_grad(
    vg_lite_buffer_t *target,
    vg_lite_path_t *path,
    vg_lite_fill_t fill_rule,
    vg_lite_matrix_t *path_matrix,
    vg_lite_ext_linear_gradient_t *grad,
    vg_lite_color_t paint_color,
    vg_lite_blend_t blend,
    vg_lite_filter_t filter);
```

Draws a path with an extended linear ramp and separate gradient transform. An affine gradient matrix is required. Filter is ignored. Paint colour is used for FILL spread.

### vg_lite_clear_radial_grad

```c
vg_lite_error_t vg_lite_clear_radial_grad(vg_lite_radial_gradient_t *grad);
```

Frees radial ramp and host stop storage after the relevant draw work is safe to retire.

### vg_lite_update_radial_grad

```c
vg_lite_error_t vg_lite_update_radial_grad(vg_lite_radial_gradient_t *grad);
```

Builds and uploads a configured radial ramp. Requires a set radial gradient with stop data and ramp storage.

### vg_lite_get_radial_grad_matrix

```c
vg_lite_matrix_t* vg_lite_get_radial_grad_matrix(vg_lite_radial_gradient_t *grad);
```

Returns the radial gradient's mutable matrix, or NULL for a null object. The object retains ownership.

### vg_lite_set_radial_grad

```c
vg_lite_error_t vg_lite_set_radial_grad(
    vg_lite_radial_gradient_t *grad,
    vg_lite_uint32_t count,
    vg_lite_color_ramp_t *color_ramp,
    vg_lite_radial_gradient_parameter_t grad_param,
    vg_lite_gradient_spreadmode_t spread_mode,
    vg_lite_uint8_t pre_mult);
```

Stores the nonempty radial stop list, geometry, pre-multiplication and spread in a zero-initialized or existing gradient. Allocates ramp storage when needed. Call update_radial_grad before drawing.

### vg_lite_draw_radial_grad

```c
vg_lite_error_t vg_lite_draw_radial_grad(
    vg_lite_buffer_t *target,
    vg_lite_path_t *path,
    vg_lite_fill_t fill_rule,
    vg_lite_matrix_t *path_matrix,
    vg_lite_radial_gradient_t *grad,
    vg_lite_color_t paint_color,
    vg_lite_blend_t blend,
    vg_lite_filter_t filter);
```

Draws a path with a prepared radial gradient. Requires the radial unit and supported geometry and affine gradient transform. The filter argument is ignored.

[Definitions in drv_grad.c](../../../sw/driver/vg_lite/drv_grad.c)

## A.8 Mask-layer operations

### vg_lite_create_masklayer

```c
vg_lite_error_t vg_lite_create_masklayer(
    vg_lite_buffer_t *masklayer,
    vg_lite_uint32_t width,
    vg_lite_uint32_t height);
```

Creates an A8 mask surface and queues an initial fill of 255. Requires the mask unit and dimensions in 1–8192.

### vg_lite_fill_masklayer

```c
vg_lite_error_t vg_lite_fill_masklayer(
    vg_lite_buffer_t *masklayer,
    vg_lite_rectangle_t *rect,
    vg_lite_uint8_t value);
```

Queues replacement alpha in a rectangle of an allocated A8 layer. A null rect selects the whole layer.

### vg_lite_blend_masklayer

```c
vg_lite_error_t vg_lite_blend_masklayer(
    vg_lite_buffer_t *dst,
    vg_lite_buffer_t *src,
    vg_lite_mask_operation_t operation,
    vg_lite_rectangle_t *rect);
```

Queues clear, fill, set, union, intersect or subtract on an A8 mask destination. Requires an A8 source for operations other than clear/fill. Rect limits the destination region.

### vg_lite_render_masklayer

```c
vg_lite_error_t vg_lite_render_masklayer(
    vg_lite_buffer_t *masklayer,
    vg_lite_mask_operation_t operation,
    vg_lite_path_t *path,
    vg_lite_fill_t fill_rule,
    vg_lite_color_t color,
    vg_lite_matrix_t *matrix);
```

Applies a path to an A8 layer using the selected mask operation and fill rule. The path coverage and paint alpha supply the rendered mask input where applicable.

### vg_lite_set_masklayer

```c
vg_lite_error_t vg_lite_set_masklayer(
    vg_lite_buffer_t* masklayer,
    vg_lite_int32_t x,
    vg_lite_int32_t y);
```

Selects an allocated A8 layer and signed 16-bit X/Y origin for subsequent masked draws.

### vg_lite_enable_masklayer

```c
vg_lite_error_t vg_lite_enable_masklayer(vg_lite_void);
```

Turns masking on where the layer is set. With the mask unit absent it returns VG_LITE_NOT_SUPPORT.

### vg_lite_disable_masklayer

```c
vg_lite_error_t vg_lite_disable_masklayer(vg_lite_void);
```

Turns masking off for subsequent drawing.

### vg_lite_destroy_masklayer

```c
vg_lite_error_t vg_lite_destroy_masklayer(vg_lite_buffer_t *masklayer);
```

Releases an allocated A8 layer and clears active mask selection if it matches the destroyed layer.

[Definitions in drv_mask.c](../../../sw/driver/vg_lite/drv_mask.c)

## A.9 Image-pattern drawing

### vg_lite_draw_pattern

```c
vg_lite_error_t vg_lite_draw_pattern(
    vg_lite_buffer_t *target,
    vg_lite_path_t *path,
    vg_lite_fill_t fill_rule,
    vg_lite_matrix_t *path_matrix,
    vg_lite_buffer_t *pattern_image,
    vg_lite_matrix_t *pattern_matrix,
    vg_lite_blend_t blend,
    vg_lite_pattern_mode_t pattern_mode,
    vg_lite_color_t pattern_color,
    vg_lite_color_t color,
    vg_lite_filter_t filter);
```

Queues a path filled from pattern_image, with independent path and pattern transforms. Pass the supported wrap mode, blend, filter and relevant paint/border colours.

### vg_lite_g2d_set_pattern_color_mode

```c
vg_lite_error_t vg_lite_g2d_set_pattern_color_mode(
    vg_lite_g2d_pattern_color_mode_t mode);
```

Chooses whether VG_LITE_PATTERN_COLOR uses a border texel or a solid colour outside the image. Set before subsequent pattern draws.

[Definitions in drv_pattern.c](../../../sw/driver/vg_lite/drv_pattern.c)

## A.10 Declared but unsupported APIs

Each entry in this group returns `VG_LITE_NOT_SUPPORT`. The generated stub ignores its inputs and performs no device operation.

```c
vg_lite_error_t vg_lite_cache_command(
    vg_lite_cmdcache_operation_t operation,
    vg_lite_int32_t *buf_index,
    vg_lite_matrix_t *matrix);
vg_lite_error_t vg_lite_dump_command_buffer(vg_lite_void);
vg_lite_error_t vg_lite_dump_png(
    const vg_lite_char *filename,
    vg_lite_buffer_t *buffer);
vg_lite_error_t vg_lite_flexa_bg_buffer(
    vg_lite_uint8_t stream_id,
    vg_lite_buffer_t *buffer,
    vg_lite_uint32_t seg_count,
    vg_lite_uint32_t seg_size);
vg_lite_error_t vg_lite_flexa_disable();
vg_lite_error_t vg_lite_flexa_enable();
vg_lite_error_t vg_lite_flexa_set_consumer(
    vg_lite_flexa_config_t* flexa_cfg,
    vg_lite_buffer_t* buffer);
vg_lite_error_t vg_lite_flexa_set_producer(
    vg_lite_flexa_config_t* flexa_cfg,
    vg_lite_buffer_t* buffer);
vg_lite_error_t vg_lite_flexa_set_stream(vg_lite_uint8_t stream_id);
vg_lite_error_t vg_lite_flexa_stop_consumer(vg_lite_flexa_config_t* flexa_cfg);
vg_lite_error_t vg_lite_flexa_stop_frame(vg_lite_void);
vg_lite_error_t vg_lite_flexa_stop_producer(vg_lite_flexa_config_t* flexa_cfg);
vg_lite_error_t vg_lite_get_parameter(
    vg_lite_param_type_t type,
    vg_lite_int32_t count,
    vg_lite_pointer params);
vg_lite_error_t vg_lite_set_dump_api(vg_lite_char flag);
vg_lite_error_t vg_lite_set_target_mesh(
    vg_lite_mesh_mode_t mesh_mode,
    vg_lite_uint32_t mesh_height,
    vg_lite_uint32_t mesh_count);
vg_lite_error_t vg_lite_split_path(vg_lite_uint32_t endis);
```

[Stub implementation rule](../../../scripts/gen_vglite_stubs.py)

<!-- END API REFERENCE -->

# Appendix B. Complete example sources

<!-- BEGIN EXAMPLE SOURCES -->

## B.1 Source listings

### B.1.1 VG-Lite clear and translated blit

[Editable C source](examples/vg_lite_demo.c)

```c
// SPDX-License-Identifier: Apache-2.0
/* Draw a 2 by 2 image into a 4 by 4 linear surface and check every pixel. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "generated/g2d_regs.h"
#include "vg_lite.h"

static int check(const char *name, vg_lite_error_t status)
{
    if (status == VG_LITE_SUCCESS)
        return 1;
    fprintf(stderr, "%s failed (%d)\n", name, (int)status);
    return 0;
}

int main(void)
{
    static uint8_t source_pixels[] = {
        0, 0, 255, 255,  0, 255, 0, 255,
        255, 0, 0, 255,  255, 255, 255, 255
    };
    static const uint8_t black[] = {0, 0, 0, 255};
    vg_lite_buffer_t source = { .width = 2, .height = 2,
                               .format = VG_LITE_BGRA8888 };
    vg_lite_buffer_t target = { .width = 4, .height = 4,
                               .format = VG_LITE_BGRA8888 };
    vg_lite_matrix_t transform;
    vg_lite_uint8_t *planes[3] = {source_pixels, NULL, NULL};
    vg_lite_uint32_t row_bytes[3] = {8, 0, 0};
    vg_lite_uint32_t id;
    int result = 1;

    if (!check("init", vg_lite_init(0, 0)))
        return 1;
    if (!check("read ID", vg_lite_get_register(G2D_CSR_ID, &id)))
        goto done;
    if (id != G2D_CSR_ID_RESET) {
        fprintf(stderr, "unexpected GPU identifier\n");
        goto done;
    }
    if (!check("allocate source", vg_lite_allocate(&source)) ||
        !check("allocate target", vg_lite_allocate(&target)) ||
        !check("upload source", vg_lite_upload_buffer(&source, planes, row_bytes)) ||
        !check("clear", vg_lite_clear(&target, NULL, 0xff000000u)) ||
        !check("identity", vg_lite_identity(&transform)) ||
        !check("translate", vg_lite_translate(1, 1, &transform)) ||
        !check("blit", vg_lite_blit(&target, &source, &transform,
                                    VG_LITE_BLEND_NONE, 0, VG_LITE_FILTER_POINT)) ||
        !check("flush", vg_lite_flush()) ||
        !check("finish", vg_lite_finish()))
        goto done;

    for (int y = 0; y < 4; ++y) {
        for (int x = 0; x < 4; ++x) {
            const uint8_t *actual = (const uint8_t *)target.memory + y * target.stride + 4 * x;
            const uint8_t *expected = black;
            if (x >= 1 && x <= 2 && y >= 1 && y <= 2)
                expected = source_pixels + 8 * (y - 1) + 4 * (x - 1);
            if (memcmp(actual, expected, sizeof black) != 0) {
                fprintf(stderr, "pixel mismatch at (%d, %d)\n", x, y);
                goto done;
            }
        }
    }
    result = 0;

done:
    if (target.handle && !check("free target", vg_lite_free(&target)))
        result = 1;
    if (source.handle && !check("free source", vg_lite_free(&source)))
        result = 1;
    if (!check("close", vg_lite_close()))
        result = 1;
    if (result == 0)
        puts("PASS: clear and translated blit (16 pixels)");
    return result;
}
```

### B.1.2 Direct rectangle command on the host model

[Editable C source](examples/raw_clear_model.c)

```c
// SPDX-License-Identifier: Apache-2.0
/* Model HAL example. Own the command stream exclusively. */
#include <stdint.h>
#include <stdio.h>

#include "g2d_hal.h"
#include "generated/g2d_regs.h"

static uint32_t load_state(unsigned index, unsigned count)
{
    return (G2D_OP_LOAD_STATE << 24) | (count << 16) | index;
}

static uint32_t xy(unsigned x, unsigned y)
{
    return x | (y << 16);
}

static void put_le32(uint8_t *dst, uint32_t word)
{
    for (unsigned i = 0; i < 4; ++i)
        dst[i] = (uint8_t)(word >> (8 * i));
}

int main(void)
{
    const g2d_hal_t *hal = g2d_hal_open();
    enum { WIDTH = 4, HEIGHT = 2, STRIDE = 64 };
    void *cmd = NULL, *target = NULL;
    uint32_t cmd_addr, target_addr;
    int submitted = 0, complete = 0, result = 1;

    if (!hal)
        return 1;
    if (hal->reg_read(hal->ctx, G2D_CSR_ID) != G2D_CSR_ID_RESET ||
        hal->mem_alloc(hal->ctx, 128, 64, &cmd, &cmd_addr) ||
        hal->mem_alloc(hal->ctx, STRIDE * HEIGHT, 64, &target, &target_addr))
        goto done;

    const uint32_t words[] = {
        load_state(G2D_ST_TGT_ADDR, 4), target_addr, STRIDE,
            G2D_FIELD_SET(G2D_ST_TGT_SIZE_W, WIDTH) | G2D_FIELD_SET(G2D_ST_TGT_SIZE_H, HEIGHT),
            G2D_FIELD_SET(G2D_ST_TGT_FMT_FMT, G2D_FMT_BGRA8888),
        load_state(G2D_ST_CLIP_MIN, 2), xy(0, 0), xy(WIDTH, HEIGHT),
        load_state(G2D_ST_BLEND, 4), G2D_ST_BLEND_RESET, G2D_ST_ALPHA_CTRL_RESET,
            G2D_ST_PAINT_CTRL_RESET, 0xff0000ffu,
        G2D_OP_DRAW_RECT << 24, xy(0, 0), xy(WIDTH, HEIGHT),
        (G2D_OP_FENCE << 24) | 1u, 1u
    };
    for (unsigned i = 0; i < sizeof words / sizeof words[0]; ++i)
        put_le32((uint8_t *)cmd + 4 * i, words[i]);

    hal->reg_write(hal->ctx, G2D_CSR_IRQ_STATUS,
                   G2D_FIELD_SET(G2D_CSR_IRQ_STATUS_FENCE, 1));
    hal->reg_write(hal->ctx, G2D_CSR_IRQ_ENABLE,
                   G2D_FIELD_SET(G2D_CSR_IRQ_ENABLE_FENCE, 1));
    if (!G2D_FIELD_GET(G2D_CSR_STATUS_KICK_FREE, hal->reg_read(hal->ctx, G2D_CSR_STATUS)))
        goto done;
    hal->cache_clean(hal->ctx, cmd, sizeof words);
    hal->cache_clean(hal->ctx, target, STRIDE * HEIGHT);
    hal->reg_write(hal->ctx, G2D_CSR_CMD_ADDR, cmd_addr);
    hal->reg_write(hal->ctx, G2D_CSR_CMD_KICK, G2D_FIELD_SET(G2D_CSR_CMD_KICK_SIZE, sizeof words));
    submitted = 1;

    for (unsigned i = 0; i < 1000; ++i) {
        if (hal->reg_read(hal->ctx, G2D_CSR_FENCE_SEQ) == 1u) {
            complete = 1;
            break;
        }
        if (G2D_FIELD_GET(G2D_CSR_STATUS_HALTED, hal->reg_read(hal->ctx, G2D_CSR_STATUS)))
            break;
        hal->wait(hal->ctx, 100);
    }
    if (!complete ||
        !G2D_FIELD_GET(G2D_CSR_IRQ_STATUS_FENCE, hal->reg_read(hal->ctx, G2D_CSR_IRQ_STATUS)))
        goto done;
    hal->reg_write(hal->ctx, G2D_CSR_IRQ_STATUS,
                   G2D_FIELD_SET(G2D_CSR_IRQ_STATUS_FENCE, 1));
    hal->cache_invalidate(hal->ctx, target, STRIDE * HEIGHT);
    for (unsigned y = 0; y < HEIGHT; ++y) {
        for (unsigned x = 0; x < WIDTH; ++x) {
            const uint8_t *p = (const uint8_t *)target + y * STRIDE + 4 * x;
            if (p[0] != 255 || p[1] != 0 || p[2] != 0 || p[3] != 255)
                goto done;
        }
    }
    result = 0;

done:
    if (!submitted || complete) {
        if (target)
            hal->mem_free(hal->ctx, target, target_addr);
        if (cmd)
            hal->mem_free(hal->ctx, cmd, cmd_addr);
    }
    g2d_hal_close(hal);
    if (result)
        fputs("FAIL: raw model command stream\n", stderr);
    else
        puts("PASS: raw DRAW_RECT, fence interrupt status and 8 pixels");
    return result;
}
```

### B.1.3 Linux device information query

[Editable C source](examples/linux_info.c)

```c
// SPDX-License-Identifier: Apache-2.0
/* Query the Linux device without submitting work. */
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "generated/g2d_regs.h"
#include "uapi/g2d_ioctl.h"

int main(int argc, char **argv)
{
    struct g2d_info info = {0};
    const char *device = argc > 1 ? argv[1] : "/dev/g2d";
    int fd = open(device, O_RDWR | O_CLOEXEC);

    if (fd < 0) {
        perror("open G2D");
        return 1;
    }
    if (ioctl(fd, G2D_IOC_INFO, &info) < 0) {
        perror("G2D_IOC_INFO");
        close(fd);
        return 1;
    }
    if (close(fd) < 0) {
        perror("close G2D");
        return 1;
    }
    if (info.ioctl_version != G2D_IOCTL_VERSION || info.id != G2D_CSR_ID_RESET) {
        fputs("G2D identity or ioctl version mismatch\n", stderr);
        return 1;
    }
    printf("G2D ABI %u, IP 0x%06x, HWCFG 0x%08x, pool %" PRIu64 " bytes\n",
           (unsigned)info.ioctl_version, (unsigned)info.version,
           (unsigned)info.hwcfg, (uint64_t)info.pool_size);
    return 0;
}
```

<!-- END EXAMPLE SOURCES -->

# Appendix C. Model HAL test controls

The [model header](../../../sw/hal/model/g2d_hal_model.h) declares additional test functions. The physical-device application should use the common HAL contract in §4.1. The body of these test APIs and their reset/default handling are in the [model backend](../../../sw/hal/model/g2d_hal_model.cpp). [Test exercises](../../../sw/tests/test_robust.c) · [Optional feature tests](../../../sw/tests/test_driver_opts.c) · [Threaded driver tests](../../../sw/tests/test_threads.c)

```c
uint8_t *g2d_hal_model_arena(uint32_t *base, size_t *size);
uint64_t g2d_hal_model_kicks(void);
void g2d_hal_model_stall(int stall, int reset_works);
void g2d_hal_model_fail_alloc(int n);
int g2d_hal_model_live_allocs(void);
void g2d_hal_model_noncoherent(int on);
void g2d_hal_model_features(unsigned mask);
uint64_t g2d_hal_model_waits(void);
void g2d_hal_model_clock(uint32_t us_per_wait);
void g2d_hal_model_base_hi(int on, uint32_t value);
```

*Table 17. Model-only test function behaviour.*

| Function | Contract and example use |
|---|---|
| `g2d_hal_model_arena` | Returns the arena pointer and optional base/size outputs on an open arena-mode model. Returns NULL before open or in identity mode. Use to inspect recorded memory. |
| `g2d_hal_model_kicks`, `g2d_hal_model_waits` | Read the model counters for executed kicks and HAL waits. Use to verify submission and wait behavior in a test. |
| `g2d_hal_model_stall` | With stall set, accept kicks without executing them. Set reset_works to allow a soft reset to clear the stall, or clear it to simulate unconfirmed recovery. Zero stall ends the injected stall. |
| `g2d_hal_model_fail_alloc` | Fail the n-th next allocation, with zero selecting the next allocation and −1 disabling injection. Use to verify init cleanup. |
| `g2d_hal_model_live_allocs` | Count live allocation records to check lifetime behaviour. |
| `g2d_hal_model_noncoherent` | Enable a separate CPU memory view in arena mode before allocating any buffers. Cache callbacks then copy the selected ranges between views. Use to detect missing cache operations. |
| `g2d_hal_model_features` | Set the modelled optional-unit mask. Set it before VG-Lite initialization so the driver discovers it in `HWCFG`. |
| `g2d_hal_model_clock` | Set the number of microseconds the test clock advances during each HAL wait call. Zero removes the test clock hook. |
| `g2d_hal_model_base_hi` | Set a synthetic HAL high-word callback value when enabled. Use to verify propagation of the upper address register setting. |
