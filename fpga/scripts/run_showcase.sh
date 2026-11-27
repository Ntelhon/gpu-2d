#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run the G2D feature showcase on the Genesys2 (docs/SHOWCASE.md) from the unpacked showcase package
# (make showcase-package): Cheshire + G2D board bitstream, a VGA monitor on the VGA port. Writes logs to
# ./results_showcase/ (and results_showcase.zip).
#
#   ./run_showcase.sh [--program] [--uart /dev/ttyUSBx] [--jtag-khz 8000] [--kill-hw-server] [--no-term]
#
# Steps: with --program, program the FPGA (Vivado hardware manager; without it the FPGA must already hold the
# package's bitstream), load showcase.board.bin over JTAG with OpenOCD in CRC-checked chunks, start it, compare the
# five check frames' CRCs on the UART with the host's (expected.txt: the same frames on the golden model), then
# attach a terminal to the UART (keys: n / p next / previous page, space pause, s statistics; quit with Ctrl-]).
# The pages then cycle every 8 s on the monitor; the status strip and the UART show frame rate and GPU load.
# Board switches: SW1..SW0 = 0 (passive boot), SW5..SW2 not all 0 (fan), SW7 = 0. If the UART stays silent, press
# CPU_RESET and re-run (without --program).
set -uo pipefail
cd "$(dirname "$0")"

PROGRAM=0; UART=""; JTAG_KHZ=8000; KILL_HWS=0; TERM_ON=1
while [ $# -gt 0 ]; do
  case "$1" in
    --program) PROGRAM=1 ;;
    --no-program) PROGRAM=0 ;;   # the default; accepted as in the other run scripts
    --uart) UART=$2; shift ;;
    --jtag-khz) JTAG_KHZ=$2; shift ;;
    --kill-hw-server) KILL_HWS=1 ;;
    --no-term) TERM_ON=0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
  shift
done
BIT=g2d_chs.genesys2.bit
OPENOCD=${OPENOCD:-openocd}
RES=results_showcase
mkdir -p "$RES"
LOG=$RES/uart.log
: > "$LOG"
step() { echo "== $*" | tee -a $RES/run.txt; }
{ echo "date: $(date -Iseconds)"; echo "host: $(uname -a)"; echo "bitstream: $BIT"; } > $RES/run.txt
for t in $OPENOCD python3 stty; do
  command -v "$t" >/dev/null || { echo "missing tool: $t" | tee -a $RES/run.txt; exit 2; }
done

if [ $PROGRAM = 1 ]; then
  step "program FPGA with $BIT"
  command -v vivado >/dev/null || { echo "vivado not in PATH: program the bitstream yourself and run without --program"; exit 2; }
  hws_before=$(pgrep -x hw_server)
  vivado -mode batch -nojournal -log $RES/program.log -source program.tcl -tclargs "$BIT" >/dev/null 2>&1 || true
  grep -q G2D_PROGRAM_DONE $RES/program.log || { echo "programming failed, see $RES/program.log"; exit 1; }
  sleep 2
fi
if pgrep -x hw_server >/dev/null; then
  if [ -z "${hws_before:-}" ] && [ $PROGRAM = 1 ] || [ $KILL_HWS = 1 ]; then
    step "stop hw_server (holds the USB-JTAG)"; pkill -x hw_server; sleep 2
  else
    step "hw_server is running (not started by this script): OpenOCD may fail; close it or use --kill-hw-server"
  fi
fi
if pgrep -x openocd >/dev/null; then
  echo "an OpenOCD is already running (it holds the USB-JTAG): stop it first, e.g. pkill -x openocd"; exit 2
fi
if [ -z "$UART" ]; then
  ports=$(ls /dev/ttyUSB* 2>/dev/null)
  if [ "$(echo "$ports" | grep -c .)" = 1 ]; then UART=$ports; else
    echo "serial ports: ${ports:-none}; pass --uart /dev/ttyUSBx (the Genesys2 UART port)"; exit 2
  fi
fi
step "UART $UART at 115200 8N1, log $LOG"
stty -F "$UART" 115200 cs8 -cstopb -parenb raw -echo -crtscts || exit 2
cat "$UART" >> "$LOG" &
CAT=$!
trap 'kill $CAT 2>/dev/null' EXIT

ENTRY=$(python3 -c 'import struct,sys; d=open(sys.argv[1],"rb").read(32); print(hex(struct.unpack_from("<Q",d,24)[0]))' showcase.board.elf)
step "load showcase.board.bin at $ENTRY (JTAG $JTAG_KHZ kHz)"
timeout 3600 "$OPENOCD" -c "set JTAG_KHZ $JTAG_KHZ" -f openocd/openocd_g2d.tcl \
  -c "load_verified showcase.board.bin $ENTRY $RES/chunks" -c "reg pc $ENTRY" -c "resume" -c "shutdown" \
  > $RES/openocd.log 2>&1
rc=$?
grep "load_verified:" $RES/openocd.log | tee -a $RES/run.txt
[ $rc = 0 ] && [ "$(grep -c 'load_verified: .* 0 bad' $RES/openocd.log)" = 1 ] || {
  echo "OpenOCD load failed (rc $rc), see $RES/openocd.log; press CPU_RESET and re-run without --program"; exit 1; }

step "check frames (the board's CRC of every page against the golden model's)"
for i in $(seq 1 120); do
  [ "$(grep -c '^SHOWCASE_CHECK' "$LOG")" -ge 5 ] && break
  grep -q '^SHOWCASE_ERROR' "$LOG" && break
  sleep 1
done
python3 - expected.txt "$LOG" <<'PY' | tee -a $RES/run.txt
import sys
exp = [l.strip() for l in open(sys.argv[1]) if l.startswith("SHOWCASE_CHECK")]
got = [l.strip() for l in open(sys.argv[2], errors="replace") if l.startswith("SHOWCASE_CHECK")]
bad = 0
for i, e in enumerate(exp):
    g = got[i] if i < len(got) else "(missing)"
    ok = g == e
    bad += not ok
    print(f"page {i}: {'PASS' if ok else 'FAIL'}  board: {g}" + ("" if ok else f"  expected: {e}"))
print(f"check frames: {'PASS' if bad == 0 else 'FAIL'} ({len(exp) - bad} / {len(exp)} bit-exact)")
PY
kill $CAT 2>/dev/null; wait $CAT 2>/dev/null
(cd "$RES" && rm -rf chunks && python3 -c 'import shutil; shutil.make_archive("../results_showcase", "zip", ".")')
step "showcase running (VGA monitor); results in $RES/ and results_showcase.zip"
if [ $TERM_ON = 1 ]; then
  echo "UART terminal: n / p page, space pause, s statistics. Quit: Ctrl-]"
  python3 doom_term.py "$UART" "$LOG"
fi
