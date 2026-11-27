# SPDX-License-Identifier: Apache-2.0
# Sourced by the Cheshire software scripts: sets RV_GCC_BIN to the directory of a riscv64-unknown-elf-gcc that can
# link an RV64GC / LP64D bare-metal program (CVA6), or stops with a message.
#
# Every riscv64-unknown-elf-gcc is tried in this order: $RV_GCC_BIN (if set), then each one on PATH, then
# ~/tools/riscv64-elf/bin. A compiler of another target that carries this name is skipped: Xilinx Vitis 2024.2, put
# on PATH by Vivado's settings64.sh, ships gnu/riscv/lin/riscv64-unknown-elf/bin/riscv64-unknown-elf-gcc, which is a
# riscv32-xilinx-elf toolchain with 32-bit libraries only ("ABI is incompatible ... elf32-littleriscv").
rv_gcc_ok() {   # $1 = bin directory
  local cc=$1/riscv64-unknown-elf-gcc t
  [ -x "$cc" ] || return 1
  t=$(mktemp -d)
  printf 'int main(void) { return 0; }\n' > "$t/a.c"
  if "$cc" -march=rv64gc_zifencei -mabi=lp64d -mcmodel=medany "$t/a.c" -o "$t/a.elf" >/dev/null 2>&1 &&
     [ "$(od -An -tx1 -j4 -N1 "$t/a.elf" | tr -d ' ')" = 02 ]; then   # ELF class 2 = 64-bit
    rm -rf "$t"; return 0
  fi
  rm -rf "$t"; return 1
}

rv_gcc_pick() {
  local cands=() d tried=""
  [ -n "${RV_GCC_BIN:-}" ] && cands+=("$RV_GCC_BIN")
  while IFS= read -r d; do cands+=("$(dirname "$d")"); done < <(type -ap riscv64-unknown-elf-gcc 2>/dev/null)
  cands+=("$HOME/tools/riscv64-elf/bin")
  for d in "${cands[@]}"; do
    if rv_gcc_ok "$d"; then
      [ -n "$tried" ] && echo "rv_gcc: skipped (cannot link RV64GC / LP64D):$tried; using $d" >&2
      RV_GCC_BIN=$d; export RV_GCC_BIN; return 0
    fi
    [ -x "$d/riscv64-unknown-elf-gcc" ] && tried="$tried $d ($("$d/riscv64-unknown-elf-gcc" -dumpmachine 2>/dev/null))"
  done
  echo "rv_gcc: no riscv64-unknown-elf-gcc that links an RV64GC / LP64D program; tried:${tried:- none}" >&2
  echo "rv_gcc: set RV_GCC_BIN to the bin directory of a 64-bit bare-metal RISC-V GCC (docs/TOOLS.md)." >&2
  echo "rv_gcc: Vivado's settings64.sh puts Xilinx Vitis' 32-bit riscv64-unknown-elf-gcc on PATH; it does not work." >&2
  return 1
}
rv_gcc_pick || exit 1

# Cheshire's software objects (libcheshire.a and its objects, crt0, zero-stage loader) are rebuilt by its make only
# when sources change, not when the compiler does. Objects of another compiler fail to link: the ELF class of a
# 32-bit toolchain (Vitis), or the LTO bytecode version of another GCC ("generated with LTO version 13.1 instead of
# the expected 13.0"). On a compiler change, delete them: the library's objects as Cheshire's own make lists them
# (CHS_SW_LIB_SRCS_O, including printf and the LLC / AXI-RT / OpenTitan objects in the bender checkouts), and the
# built files under sw/ (not sw/deps: the cva6-sdk / buildroot tree of `make linux-image` has its own toolchain).
# Stamp: sw/.g2d_rv_gcc in the Cheshire checkout.
rv_gcc_chs_objs() {   # $1 = CHS_ROOT
  local stamp=$1/sw/.g2d_rv_gcc want objs
  [ -f "$1/Makefile" ] && [ -d "$1/sw" ] || return 0
  # "v2": stamps of the first version (2026-11-19) cleaned only sw/ and must not count
  want="v2 $(readlink -f "$RV_GCC_BIN/riscv64-unknown-elf-gcc")"
  [ "$(cat "$stamp" 2>/dev/null)" = "$want" ] && return 0
  if [ -f "$stamp" ] || [ -f "$1/sw/lib/libcheshire.a" ]; then
    echo "rv_gcc: Cheshire's software objects may be from another compiler; deleting them for a rebuild with ${want#v2 }" >&2
  fi
  objs=$(make -s --no-print-directory -C "$1" -f Makefile -f <(printf 'g2d-print-objs:\n\t@echo $(CHS_SW_LIB_SRCS_O)\n') \
           g2d-print-objs CHS_SW_GCC_BINROOT="$RV_GCC_BIN" 2>/dev/null) || objs=""
  [ -n "$objs" ] || echo "rv_gcc: warning: could not list Cheshire's library objects; only sw/ is cleaned" >&2
  # shellcheck disable=SC2086
  rm -f $objs
  find "$1/sw" -path "$1/sw/deps" -prune -o \
    \( -name '*.o' -o -name '*.a' -o -name '*.elf' -o -name '*.rom.bin' \) -type f -print | xargs -r rm -f
  echo "$want" > "$stamp"
}
if [ -n "${CHS_ROOT:-}" ]; then rv_gcc_chs_objs "$CHS_ROOT"; fi
