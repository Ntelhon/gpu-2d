# SPDX-License-Identifier: Apache-2.0
"""`make linux-image` (fpga/scripts/build_linux.sh, docs/FPGA.md §6) without buildroot: the root-file-system and
SD-card steps against a stub cva6-sdk whose `make images` copies fixed files, and dummy module / test binaries.
Checks the overlay contents, the expected CRCs (golden model), the partition table, the bytes at each partition
and the device tree (G2D node, PLIC source count covering source 58).

Skipped without what the steps need: the Cheshire checkout patched for G2D (make fpga-setup), a bare-metal RISC-V
GCC and peakrdl (Cheshire's zero-stage loader), sgdisk, a dtc, and seq_ref from `make model`."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHS = Path(os.environ.get("CHS_ROOT", Path.home() / "tools/src/cheshire"))
SEQ_REF = ROOT / "build/model/sw/seq_ref"


def _dtc():
    d = shutil.which("dtc")
    if d:
        return d
    c = sorted(Path.home().glob("tools/src/linux-*/scripts/dtc/dtc"))
    return str(c[-1]) if c else None


def _missing():
    if not (CHS / "hw/rv_plic.cfg.hjson").exists() or "src: 59" not in (CHS / "hw/rv_plic.cfg.hjson").read_text():
        return "no Cheshire checkout patched for G2D (make fpga-setup)"
    for t in ("riscv64-unknown-elf-gcc", "peakrdl", "sgdisk"):
        if not shutil.which(t):
            return f"{t} not on PATH"
    if not _dtc():
        return "no dtc"
    if not SEQ_REF.exists():
        return "no seq_ref (make model)"
    return None


@pytest.mark.skipif(_missing() is not None, reason=str(_missing()))
def test_rootfs_and_sd_steps(tmp_path):
    sdk = tmp_path / "sdk"
    (sdk / "src").mkdir(parents=True)
    (sdk / "install64").mkdir()
    fw = os.urandom(1_500_000)
    kern = os.urandom(9_000_000)          # > Cheshire's 8 MB kernel partition, < the 10 MB U-Boot reads
    (sdk / "src/fw_payload.bin").write_bytes(fw)
    (sdk / "src/uImage").write_bytes(kern)
    (sdk / "Makefile").write_text("images:\n\tcp src/fw_payload.bin src/uImage install64/\n")
    out = tmp_path / "out"
    out.mkdir()
    (out / "g2d.ko").write_bytes(b"ko")
    (out / "g2d_linux_test").write_bytes(b"app")
    env = dict(os.environ, CHS_ROOT=str(CHS), CVA6_SDK=str(sdk), LINUX_OUT=str(out), G2D_LINUX_STEPS="rootfs sd",
               KDIR=str(tmp_path / "nokernel"), DTC=_dtc())
    p = subprocess.run([str(ROOT / "fpga/scripts/build_linux.sh")], env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-3000:]

    ov = out / "overlay"
    for f in ("root/g2d/g2d.ko", "root/g2d/g2d_linux_test", "root/g2d/expected.txt", "usr/bin/g2d-selftest",
              "etc/init.d/S99g2d"):
        assert (ov / f).is_file(), f
    for f in ("usr/bin/g2d-selftest", "etc/init.d/S99g2d"):
        assert os.access(ov / f, os.X_OK), f
    ref = subprocess.run([str(SEQ_REF), "3", "3"], capture_output=True, text=True, check=True).stdout.split()
    assert (ov / "root/g2d/expected.txt").read_text().split() == ref

    img = (out / "g2d_linux_sd.img").read_bytes()
    assert len(img) == 16 << 20
    zsl = (out / "zsl.rom.bin").read_bytes()
    dtb = (out / "cheshire.genesys2-g2d.dtb").read_bytes()
    for data, sector in ((zsl, 64), (dtb, 128), (fw, 2048), (kern, 8192)):
        assert img[sector * 512: sector * 512 + len(data)] == data
    table = subprocess.run(["sgdisk", "-p", str(out / "g2d_linux_sd.img")], capture_output=True, text=True).stdout
    rows = [l.split()[:3] for l in table.splitlines() if l.strip()[:1].isdigit() and len(l.split()) > 5]
    assert [r[:3] for r in rows[-5:]] == [["1", "64", "96"], ["2", "128", "159"], ["3", "2048", "8191"],
                                         ["4", "8192", "28671"], ["5", "28672", "32734"]]
    dts = subprocess.run([_dtc(), "-q", "-I", "dtb", "-O", "dts", str(out / "cheshire.genesys2-g2d.dtb")],
                         capture_output=True, text=True, check=True).stdout
    assert 'compatible = "g2d,g2d";' in dts
    assert "interrupts = <0x3a>;" in dts                   # PLIC source 58
    assert "riscv,ndev = <0x3a>;" in dts                   # Linux maps IDs 1..ndev: must reach 58


@pytest.mark.skipif(_missing() is not None, reason=str(_missing()))
def test_kernel_too_large_is_refused(tmp_path):
    sdk = tmp_path / "sdk"
    (sdk / "src").mkdir(parents=True)
    (sdk / "install64").mkdir()
    (sdk / "src/fw_payload.bin").write_bytes(b"\0" * 1000)
    (sdk / "src/uImage").write_bytes(b"\0" * (20480 * 512 + 1))   # one byte more than U-Boot reads
    (sdk / "Makefile").write_text("images:\n\tcp src/fw_payload.bin src/uImage install64/\n")
    out = tmp_path / "out"
    out.mkdir()
    (out / "g2d.ko").write_bytes(b"ko")
    (out / "g2d_linux_test").write_bytes(b"app")
    env = dict(os.environ, CHS_ROOT=str(CHS), CVA6_SDK=str(sdk), LINUX_OUT=str(out), G2D_LINUX_STEPS="rootfs sd",
               KDIR=str(tmp_path / "nokernel"), DTC=_dtc())
    p = subprocess.run([str(ROOT / "fpga/scripts/build_linux.sh")], env=env, capture_output=True, text=True)
    assert p.returncode != 0 and "uImage is 20481 sectors, at most 20480 fit" in p.stderr
