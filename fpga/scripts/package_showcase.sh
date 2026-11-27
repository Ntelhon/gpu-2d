#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Collect what the board machine needs to run the G2D feature showcase (docs/SHOWCASE.md) into
# build/fpga/showcase_pkg/ and build/fpga/showcase_pkg.tar.gz. Inputs (built before): the board bitstream
# (make fpga FPGA_TRIM_MASK=<mask>, default 6; VGA must be in it) and the program (make showcase-sw). The board
# machine runs ./run_showcase.sh in the unpacked directory.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
PKG=$ROOT/build/fpga/showcase_pkg
SW=$ROOT/build/fpga/showcase
MASK=${G2D_FPGA_TRIM_MASK:-6}
IMPL=$ROOT/build/fpga/impl$([ "$MASK" = 0 ] || echo "_tm$MASK")
BIT=$IMPL/g2d_chs.genesys2.bit
[ -f "$BIT" ] || { echo "package_showcase: no bitstream $BIT (make fpga FPGA_TRIM_MASK=$MASK)" >&2; exit 1; }
grep -q G2D_IMPL_DONE "$IMPL/vivado.log" 2>/dev/null ||
  { echo "package_showcase: $IMPL did not finish (no G2D_IMPL_DONE in vivado.log)" >&2; exit 1; }
for f in "$SW/showcase.board.elf" "$SW/showcase.board.bin" "$SW/expected.txt"; do
  [ -f "$f" ] || { echo "package_showcase: missing $f (make showcase-sw)" >&2; exit 1; }
done
rm -rf "$PKG"
mkdir -p "$PKG/openocd"
cp "$BIT" "$SW/showcase.board.elf" "$SW/showcase.board.bin" "$SW/expected.txt" "$PKG/"
cp "$ROOT/fpga/scripts/run_showcase.sh" "$ROOT/fpga/scripts/doom_term.py" "$ROOT/fpga/genesys2/program.tcl" "$PKG/"
cp "$ROOT/fpga/genesys2/openocd_g2d.tcl" "$PKG/openocd/"
python3 - "$PKG/showcase.board.elf" "$PKG/showcase.board.bin" <<'PY'
import os, struct, sys
d = open(sys.argv[1], "rb").read()
entry, phoff = struct.unpack_from("<QQ", d, 24)
phentsize, phnum = struct.unpack_from("<HH", d, 54)
loads = [struct.unpack_from("<IIQQQQ", d, phoff + i * phentsize) for i in range(phnum)]
loads = [p for p in loads if p[0] == 1 and p[5]]
if len(loads) != 1 or loads[0][4] != entry or loads[0][5] != os.path.getsize(sys.argv[2]):
    sys.exit("package_showcase: the ELF must have one LOAD segment starting at the entry point (loaded flat)")
PY
{
  echo "G2D showcase package"
  echo "built:    $(date -Iseconds)"
  echo "git:      $(git -C "$ROOT" rev-parse HEAD)$(git -C "$ROOT" diff --quiet || echo ' (dirty)')"
  echo
  sha256sum "$PKG"/*.bit "$PKG"/*.elf "$PKG"/*.bin "$PKG"/expected.txt | sed "s#$PKG/##"
} > "$PKG/MANIFEST.txt"
tar -C "$ROOT/build/fpga" -czf "$ROOT/build/fpga/showcase_pkg.tar.gz" showcase_pkg
echo "package_showcase: $ROOT/build/fpga/showcase_pkg.tar.gz"
cat "$PKG/MANIFEST.txt"
