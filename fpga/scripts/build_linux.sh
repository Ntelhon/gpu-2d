#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Linux SD-card image for Cheshire + G2D on the Genesys2 (`make linux-image`, docs/FPGA.md §6).
#
# Builds Cheshire's Linux (its cva6-sdk submodule: buildroot root file system and Linux v5.10.7, OpenSBI with U-Boot)
# with the G2D additions, and writes one SD-card image in Cheshire's boot layout:
#   - root file system (initramfs inside the kernel image): /root/g2d/g2d.ko (sw/linux), /root/g2d/g2d_linux_test
#     (sw/tests/linux/test_linux_hal.c on the real /dev/g2d), /root/g2d/expected.txt (CRCs of the same drawing
#     sequence on the golden model), /usr/bin/g2d-selftest and /etc/init.d/S99g2d (runs the self-test at boot);
#   - device tree: Cheshire's cheshire.genesys2.dts + sw/linux/dts/g2d-cheshire.dtsi (G2D node, PLIC source count);
#   - zero-stage loader: Cheshire's sw/boot/zsl.rom.bin.
#
# Steps (G2D_LINUX_STEPS, default all, in this order):
#   sdk     cva6-sdk submodules, buildroot toolchain, buildroot configuration (overlay, jobs, kernel URL)
#   kernel  Linux kernel tree (buildroot `linux`), needed to build the module
#   module  g2d.ko against that tree (scripts/build_kmod.py: W=1, export check)
#   app     g2d_linux_test with the buildroot toolchain
#   rootfs  overlay + cva6-sdk `make images` (fw_payload.bin, uImage with the root file system)
#   sd      zero-stage loader, device tree, SD-card image
#
# Inputs (environment):
#   CHS_ROOT        Cheshire checkout after `make fpga-setup` (default ~/tools/src/cheshire)
#   CVA6_SDK        cva6-sdk checkout (default $CHS_ROOT/sw/deps/cva6-sdk, Cheshire's pinned submodule)
#   RV_GCC_BIN      bare-metal RISC-V GCC bin directory for the zero-stage loader (default: riscv64-unknown-elf-gcc
#                   on PATH); peakrdl on PATH for Cheshire's software build (as for `make fpga-sw`)
#   JOBS            parallel jobs (default 8, project limit)
#   G2D_LINUX_REPO  optional kernel git URL instead of git.kernel.org (same tag v5.10.7), e.g. a GitHub mirror
#   LINUX_OUT       output directory (default build/linux/image)
#   SEQ_REF         reference program of `make model` (default build/model/sw/seq_ref)
#   KDIR, TC_PREFIX overrides of the kernel tree and the Linux toolchain prefix (for partial runs)
# Host needs: buildroot's host packages (cva6-sdk README), sgdisk, dtc (or the kernel tree's scripts/dtc/dtc).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
CHS_ROOT=${CHS_ROOT:-$HOME/tools/src/cheshire}
SDK=${CVA6_SDK:-$CHS_ROOT/sw/deps/cva6-sdk}
OUT=${LINUX_OUT:-$ROOT/build/linux/image}
JOBS=${JOBS:-8}
SEQ_REF=${SEQ_REF:-$ROOT/build/model/sw/seq_ref}
STEPS=${G2D_LINUX_STEPS:-sdk kernel module app rootfs sd}
OV=$OUT/overlay
msg() { echo "linux-image: $*"; }
die() { echo "linux-image: error: $*" >&2; exit 1; }
has() { [[ " $STEPS " == *" $1 "* ]]; }

[ -d "$CHS_ROOT/hw" ] || die "no Cheshire checkout at $CHS_ROOT (make fpga-setup)"
grep -q "src: 59" "$CHS_ROOT/hw/rv_plic.cfg.hjson" || die "Cheshire at $CHS_ROOT is not patched for G2D (make fpga-setup)"
mkdir -p "$OUT"
if [ -d "$SDK" ]; then SDK=$(cd "$SDK" && pwd -P); fi    # make's $(abspath) in cva6-sdk uses the physical path
BR=$SDK/buildroot
TC=${TC_PREFIX:-$BR/output/host/bin/riscv64-buildroot-linux-gnu-}

# ---- sdk: submodules, toolchain, buildroot configuration
if has sdk; then
  msg "cva6-sdk submodules ($SDK)"
  git -C "$CHS_ROOT" submodule update --init sw/deps/cva6-sdk
  SDK=$(cd "$SDK" && pwd -P); BR=$SDK/buildroot; TC=${TC_PREFIX:-$BR/output/host/bin/riscv64-buildroot-linux-gnu-}
  git -C "$SDK" submodule update --init --recursive buildroot u-boot opensbi vitetris
  msg "buildroot toolchain (first run: long)"
  make -C "$SDK" NR_CORES="$JOBS" "${TC}gcc"
  # our overlay after cva6-sdk's own (rootfs/), the job limit, the optional kernel URL; kept in buildroot's .config
  # so that cva6-sdk's own `make -C buildroot` calls use them too
  mkdir -p "$OV"
  sed -i -e "s|^BR2_ROOTFS_OVERLAY=.*|BR2_ROOTFS_OVERLAY=\"../rootfs $OV\"|" \
         -e "s|^BR2_JLEVEL=.*|BR2_JLEVEL=$JOBS|" "$BR/.config"
  grep -q "^BR2_JLEVEL=" "$BR/.config" || echo "BR2_JLEVEL=$JOBS" >> "$BR/.config"
  if [ -n "${G2D_LINUX_REPO:-}" ]; then
    sed -i "s|^BR2_LINUX_KERNEL_CUSTOM_REPO_URL=.*|BR2_LINUX_KERNEL_CUSTOM_REPO_URL=\"$G2D_LINUX_REPO\"|" "$BR/.config"
  fi
  make -C "$BR" olddefconfig >/dev/null
  grep -q "^BR2_ROOTFS_OVERLAY=\"../rootfs $OV\"" "$BR/.config" || die "buildroot did not keep the overlay setting"
fi

# ---- kernel: the configured and built kernel tree
kernel_dir() {
  if [ -n "${KDIR:-}" ]; then echo "$KDIR"; return; fi
  local d
  d=$(make -s -C "$BR" printvars VARS=LINUX_DIR 2>/dev/null | sed -n 's/^LINUX_DIR=//p' | tail -n 1)
  [ -n "$d" ] || d=$BR/output/build/linux-custom
  echo "$d"
}
if has kernel; then
  msg "Linux kernel (buildroot linux)"
  make -C "$BR" linux
fi
KD=$(kernel_dir)

# ---- module: g2d.ko against that tree
KO=$OUT/g2d.ko
if has module; then
  [ -f "$KD/Makefile" ] || die "no kernel tree at $KD (step kernel)"
  msg "g2d.ko against $KD"
  python3 "$ROOT/scripts/build_kmod.py" --kdir "$KD" --cross "$TC"
  ver=$(make -s -C "$KD" kernelversion)
  cp "$ROOT/build/linux/v$ver/g2d.ko" "$KO"
fi

# ---- app: g2d_linux_test (Linux HAL + vg_lite driver + the shared drawing sequence)
APP=$OUT/g2d_linux_test
if has app; then
  msg "g2d_linux_test with ${TC}gcc"
  mkdir -p "$OUT/app"
  python3 "$ROOT/scripts/gen_vglite_stubs.py" "$ROOT/sw/include/vg_lite.h" "$OUT/app/vg_lite_stubs.c" \
    "$ROOT"/sw/driver/vg_lite/drv_*.c
  # same language level and floating-point rules as the host build (model/CMakeLists.txt: C99, no FP contraction)
  "${TC}gcc" -std=gnu99 -O2 -Wall -Wextra -ffp-contract=off -pthread \
    -I"$ROOT/sw/include" -I"$ROOT/sw/hal" -I"$ROOT/sw/driver/vg_lite" -I"$ROOT/sw/lib/geom" -I"$ROOT/sw/linux" \
    -I"$ROOT/sw/tests/freertos" \
    "$ROOT/sw/tests/linux/test_linux_hal.c" "$ROOT/sw/hal/linux/g2d_hal_linux.c" \
    "$ROOT/sw/tests/freertos/g2d_seq.c" "$ROOT"/sw/driver/vg_lite/drv_*.c "$OUT/app/vg_lite_stubs.c" \
    "$ROOT/sw/lib/geom/g2d_geom.c" ${G2D_APP_LDFLAGS:-} -lm -o "$APP"
fi

# ---- rootfs: overlay, then cva6-sdk's images
if has rootfs; then
  [ -x "$SEQ_REF" ] || die "no $SEQ_REF (make model)"
  [ -f "$KO" ] && [ -f "$APP" ] || die "g2d.ko or g2d_linux_test missing (steps module, app)"
  rm -rf "$OV"
  mkdir -p "$OV/root/g2d"
  cp -a "$ROOT/fpga/linux/rootfs/." "$OV/"
  cp "$KO" "$APP" "$OV/root/g2d/"
  "$SEQ_REF" 3 3 | tr '\n' ' ' | sed 's/ $/\n/' > "$OV/root/g2d/expected.txt"
  [ "$(wc -w < "$OV/root/g2d/expected.txt")" -eq 3 ] || die "seq_ref did not print 3 CRCs"
  cp "$OV/root/g2d/expected.txt" "$OUT/expected.txt"
  msg "cva6-sdk images (root file system with $OV)"
  # cva6-sdk rebuilds vmlinux only when its configs change: drop the kernel images so the new overlay goes in
  rm -f "$SDK"/install64/{vmlinux,Image,Image.gz,uImage}
  make -C "$SDK" NR_CORES="$JOBS" images
  cp "$SDK/install64/fw_payload.bin" "$SDK/install64/uImage" "$OUT/"
fi

# ---- sd: zero-stage loader, device tree, SD-card image (Cheshire's layout, sw/sw.mk linux.%.gpt.bin)
if has sd; then
  . "$ROOT/fpga/scripts/rv_gcc.sh"   # RV_GCC_BIN: a riscv64-unknown-elf-gcc that links RV64GC / LP64D
  [ -x "$RV_GCC_BIN/riscv64-unknown-elf-gcc" ] || die "no bare-metal riscv64-unknown-elf-gcc (RV_GCC_BIN)"
  command -v sgdisk >/dev/null || die "sgdisk (gdisk package) not found"
  for f in fw_payload.bin uImage; do [ -f "$OUT/$f" ] || die "missing $OUT/$f (step rootfs)"; done
  msg "zero-stage loader"
  make -s -C "$CHS_ROOT" CHS_SW_GCC_BINROOT="$RV_GCC_BIN" "$CHS_ROOT/sw/boot/zsl.rom.bin" \
    || die "Cheshire's zero-stage loader did not build (peakrdl on PATH? SiFive GCC 13.2 rejects zsl.c, xPack GCC 13.2 works: docs/FPGA.md §6)"
  cp "$CHS_ROOT/sw/boot/zsl.rom.bin" "$OUT/"
  msg "device tree"
  DTC=${DTC:-$(command -v dtc || echo "$KD/scripts/dtc/dtc")}
  [ -x "$DTC" ] || die "no dtc (install device-tree-compiler or set DTC)"
  cat "$CHS_ROOT/sw/boot/cheshire.genesys2.dts" "$ROOT/sw/linux/dts/g2d-cheshire.dtsi" > "$OUT/cheshire.genesys2-g2d.dts"
  "$DTC" -q -I dts -O dtb -i "$CHS_ROOT/sw/boot" -o "$OUT/cheshire.genesys2-g2d.dtb" "$OUT/cheshire.genesys2-g2d.dts"

  # Cheshire's layout: ZSL at sector 64 (33 sectors), DTB at 128 (32), firmware at 2048 (6144), kernel at 8192, the
  # rest a spare partition. U-Boot's boot command (pulp-platform_cheshire_defconfig) reads 0x5000 sectors (10 MB)
  # from sector 0x2000 = 8192, so the kernel partition here is those 10 MB (Cheshire's own rule: 8 MB).
  sectors() { echo $(( ($(stat -c %s "$1") + 511) / 512 )); }
  check() { [ "$(sectors "$1")" -le "$2" ] || die "$(basename "$1") is $(sectors "$1") sectors, at most $2 fit"; }
  check "$OUT/zsl.rom.bin" 33
  check "$OUT/cheshire.genesys2-g2d.dtb" 32
  check "$OUT/fw_payload.bin" 6144
  check "$OUT/uImage" 20480
  IMG=$OUT/g2d_linux_sd.img
  rm -f "$IMG"
  truncate -s 16M "$IMG"
  ZSL_TGUID=0269B26A-FD95-4CE4-98CF-941401412C62   # Cheshire sw/sw.mk CHS_SW_ZSL_TGUID
  DTB_TGUID=BA442F61-2AEF-42DE-9233-E4D75D3ACB9D   # CHS_SW_DTB_TGUID
  FW_TGUID=99EC86DA-3F5B-4B0D-8F4B-C4BACFA5F859    # CHS_SW_FW_TGUID
  sgdisk --clear -g --set-alignment=1 \
    --new=1:64:96 --typecode=1:$ZSL_TGUID --change-name=1:zsl \
    --new=2:128:159 --typecode=2:$DTB_TGUID --change-name=2:dtb \
    --new=3:2048:8191 --typecode=3:$FW_TGUID --change-name=3:firmware \
    --new=4:8192:28671 --typecode=4:8300 --change-name=4:kernel \
    --new=5:28672:0 --typecode=5:8200 --change-name=5:spare \
    "$IMG" >/dev/null
  dd if="$OUT/zsl.rom.bin" of="$IMG" bs=512 seek=64 conv=notrunc status=none
  dd if="$OUT/cheshire.genesys2-g2d.dtb" of="$IMG" bs=512 seek=128 conv=notrunc status=none
  dd if="$OUT/fw_payload.bin" of="$IMG" bs=512 seek=2048 conv=notrunc status=none
  dd if="$OUT/uImage" of="$IMG" bs=512 seek=8192 conv=notrunc status=none
  sgdisk -p "$IMG" | tail -n 6
  msg "$IMG ($(( $(stat -c %s "$IMG") >> 20 )) MB)"
  msg "write: sudo dd if=$(basename "$IMG") of=/dev/sdX bs=1M conv=fsync && sudo sgdisk -e /dev/sdX"
  msg "board: SW1..SW0 = 01 (SD boot), UART 115200 8N1; the self-test prints G2D_LINUX_TEST PASS / FAIL at boot"
fi
