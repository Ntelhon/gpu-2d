#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Extract elaborated port, instance and memory facts for documentation review.

Requires PyYAML and a Verilator release providing --json-only (checked with
5.052). Runs in a temporary directory and does not regenerate RTL or change
test artifacts. This is an elaboration cross-check, not functional testing.
"""
import argparse
import collections
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import yaml


ROOT = Path(__file__).resolve().parents[3]
BASELINE = json.loads((ROOT / "docs/v2.3/shared/baseline.json").read_text())["commit"]
# Only the sources whose facts this audit checks: RTL, the register schema and the package manifests.
PROTECTED = ("rtl", "spec/regs.yaml", "g2d.core", "Bender.yml")
WRAPPERS = ("axi", "apb", "ahb", "obi", "regintf", "wb", "tlul")
VARIANTS = {
    "native_default": ("g2d_top", (), "ram_behav"),
    "native_dual_cdc": ("g2d_top", ("-GCFG_ASYNC=1", "-GMEM_ASYNC=1"), "ram_behav"),
    "native_tuned_ports": ("g2d_top", ("-GDATA_W=128", "-GADDR_W=48", "-GFEATURES=0"), "ram_behav"),
    "native_xilinx": ("g2d_top", (), "ram_xilinx"),
    "native_compiler_macros": ("g2d_top", (), "ram_asic"),
    "native_ihp_stubs": ("g2d_top", (), "ram_ihp"),
    **{f"wrapper_{bus}": (f"g2d_top_{bus}", (), "ram_behav") for bus in WRAPPERS},
}
GUIDE = ROOT / "docs/v2.3/user_guide/User-Guide.md"
GEOMETRIES = {
    "g2d_ram_1r1w": ("WIDTH", "DEPTH", "BE_W"),
    "g2d_ram_sp": ("WIDTH", "DEPTH", "BE_W"),
    "g2d_fifo": ("WIDTH", "DEPTH"),
    "g2d_fifo_ram": ("WIDTH", "DEPTH"),
    "g2d_cdc_fifo": ("WIDTH", "LOG_DEPTH"),
}


def constant_int(value):
    match = re.fullmatch(r"\d+'s?([bhd])([0-9a-f_]+)", value, re.I)
    if not match:
        raise ValueError(f"Unsupported constant {value!r}")
    radix = {"b": 2, "h": 16, "d": 10}[match[1].lower()]
    return int(match[2], radix)


def cells(statements, scope=""):
    for node in statements:
        if node["type"] == "CELL":
            yield scope + node["origName"], node
        elif node["type"] in {"GENBLOCK", "BEGIN"}:
            children = node["itemsp"] if node["type"] == "GENBLOCK" else node["stmtsp"]
            yield from cells(children, scope + node["name"] + ".")


def instance_records(modules, module, scope):
    for name, node in cells(module["stmtsp"]):
        child = modules[node["modp"]]
        path = f"{scope}.{name}"
        module_type = child["origName"]
        params = {}
        for parameter in GEOMETRIES.get(module_type, ()):
            decl = next(d for d in child["stmtsp"] if d.get("isGParam") and d["name"] == parameter)
            params[parameter] = constant_int(decl["valuep"][0]["name"])
        yield {"path": path, "module": module_type, **({"parameters": params} if params else {})}
        yield from instance_records(modules, child, path)


def width(datatype):
    packed = datatype.get("range")
    if packed is None:
        return 1
    left, right = map(int, packed.split(":"))
    return abs(left - right) + 1


def variant_sources(filesets, memory):
    common = [*filesets["pkgs"]["files"], *filesets["rtl"]["files"], *filesets["wrappers"]["files"]]
    if memory == "ram_ihp":
        ihp = (
            "rtl/ram/ihp/g2d_ram_1r1w.sv",
            "rtl/ram/ihp/g2d_ram_sp.sv",
            "rtl/ram/ihp/g2d_ihp_2p.sv",
            "rtl/ram/ihp/g2d_ihp_1p.sv",
            "rtl/ram/ihp/stubs/g2d_ihp_sram_stubs.sv",
        )
        return [*common, *ihp]
    return [*common, *filesets[memory]["files"]]


def elaborate(verilator, filesets, top, overrides, memory):
    with tempfile.TemporaryDirectory(prefix="g2d-doc-elab-") as temporary:
        tree = Path(temporary) / "elaboration.json"
        meta = Path(temporary) / "metadata.json"
        subprocess.run(
            [verilator, "--json-only", "--top-module", top, "--Mdir", temporary,
             "--json-only-output", str(tree), "--json-only-meta-output", str(meta),
             "rtl/lint.vlt", *overrides, *variant_sources(filesets, memory)],
            cwd=ROOT, stdout=subprocess.DEVNULL, check=True,
        )
        ast = json.loads(tree.read_text())
    modules = {node["addr"]: node for node in ast["modulesp"] if node["type"] == "MODULE"}
    types = {node["addr"]: node for node in ast["miscsp"][0]["typesp"]}
    main = next(node for node in modules.values() if node["name"] == top)
    ports = {
        node["name"]: {"direction": node["direction"].lower(), "bits": width(types[node["dtypep"]])}
        for node in main["stmtsp"] if node.get("isPrimaryIO")
    }
    parameters = {
        node["name"]: constant_int(node["valuep"][0]["name"])
        for node in main["stmtsp"]
        if node.get("isGParam") and node["name"] in {
            "ADDR_W", "DATA_W", "ID_W", "CFG_ADDR_W", "CFG_DATA_W", "CFG_ID_W", "CFG_SRC_W", "CFG_SIZE_W"
        }
    }
    components = list(instance_records(modules, main, top))
    macro_counts = collections.Counter(
        node["module"] for node in components
        if node["module"].startswith(("RM_IHPSG13_", "g2d_sram_"))
    )
    return {
        "top": top, "overrides": overrides, "fileset": memory, "ports": ports, "parameters": parameters,
        "instances": components, "macro_counts": dict(sorted(macro_counts.items())),
    }


def check_relationships(variants):
    native = variants["native_default"]
    native_ports = native["ports"]
    common = {name: spec for name, spec in native_ports.items() if not name.startswith("s_axil_")}
    assert len(native_ports) == 66 and len(common) == 47
    for bus in WRAPPERS:
        wrapper = variants[f"wrapper_{bus}"]
        inherited = {name: spec for name, spec in wrapper["ports"].items() if name in common}
        assert inherited == common, bus
        assert any(node["module"] == "g2d_top" for node in wrapper["instances"]), bus
    native_modules = collections.Counter(node["module"] for node in native["instances"])
    async_modules = collections.Counter(node["module"] for node in variants["native_dual_cdc"]["instances"])
    assert native_modules["g2d_cdc_fifo"] == 0 and async_modules["g2d_cdc_fifo"] == 10
    assert native_modules["g2d_ram_1r1w"] == 48 and native_modules["g2d_ram_sp"] == 0
    tuned = variants["native_tuned_ports"]["ports"]
    assert tuned["m_axi_awaddr_o"]["bits"] == 48 and tuned["m_axi_wdata_o"]["bits"] == 128
    assert tuned["m_axi_wstrb_o"]["bits"] == 16
    assert sum(variants["native_ihp_stubs"]["macro_counts"].values()) == 131


def section(text, name):
    return text.split(f"<!-- BEGIN {name} -->", 1)[1].split(f"<!-- END {name} -->", 1)[0]


def documented_width(expression, parameters):
    if expression == "1 bit":
        return 1
    expression = expression.strip("`[]")
    if match := re.fullmatch(r"(\d+):(\d+)", expression):
        return abs(int(match[1]) - int(match[2])) + 1
    if match := re.fullmatch(r"(\w+)-1:0", expression):
        return parameters[match[1]]
    if expression == "(CFG_DATA_W/8)-1:0":
        return parameters["CFG_DATA_W"] // 8
    raise ValueError(f"Unrecognized documented width {expression}")


def check_manual(variants):
    text = GUIDE.read_text()
    native, *wrapper_blocks = re.split(r"\n### g2d_top_(\w+)\n", section(text, "PINOUT"))
    listed_blocks = {"native_default": native}
    listed_blocks.update(
        (f"wrapper_{bus}", block) for bus, block in zip(wrapper_blocks[::2], wrapper_blocks[1::2], strict=True)
    )
    assert set(listed_blocks) == {"native_default", *(f"wrapper_{bus}" for bus in WRAPPERS)}
    common = {name for name in variants["native_default"]["ports"] if not name.startswith("s_axil_")}
    for name, block in listed_blocks.items():
        variant = variants[name]
        declared = variant["ports"]
        params = {**variant["parameters"], "DB": variant["parameters"]["DATA_W"] // 8}
        rows = re.findall(r"^\| `(\w+)` \| (input|output) \| ([^|]+?) \|", block, re.M)
        documented = {
            pin: {"direction": direction, "bits": documented_width(size, params)}
            for pin, direction, size in rows
        }
        expected = {pin: desc for pin, desc in declared.items() if name == "native_default" or pin not in common}
        assert len(documented) == len(rows), f"{name}: duplicate pins"
        assert documented == expected, f"{name}: port appendix differs from elaboration"

    sys.path.insert(0, str(ROOT / "scripts"))
    from gen_regs import load

    regmap = load(ROOT / "spec/regs.yaml")
    for name, registers in (("CSRS", regmap.csr), ("STATE", regmap.state)):
        register_block = section(text, name)
        addresses = re.findall(r"^\| `(\w+)` \| `(0x[0-9a-fA-F]+)` \|", register_block, re.M)
        assert [(word, int(offset, 16)) for word, offset in addresses] == [
            (register.name, register.addr) for register in registers
        ], f"{name}: wrong register offsets or indices"
        fields = re.findall(
            r"^\| `(\w+)` \| `(\w+)` \| `(\d+(?::\d+)?)` \| "
            r"`(const|ro|rw|wo|w1c|state)` \| (`0x[0-9a-fA-F]+`|—) \|", register_block, re.M
        )
        expected_fields = [
            (
                register.name, field.name,
                str(field.msb) if field.msb == field.lsb else f"{field.msb}:{field.lsb}",
                field.access if name == "CSRS" else "state",
                None if field.access in {"ro", "wo"} else field.reset,
            )
            for register in registers for field in register.fields
        ]
        observed_fields = [
            (word, field, bits, access, None if reset == "—" else int(reset.strip("`"), 16))
            for word, field, bits, access, reset in fields
        ]
        assert observed_fields == expected_fields, f"{name}: register fields differ from schema"
    return {"csr_words": len(regmap.csr), "state_words": len(regmap.state)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verilator", default="verilator")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if subprocess.run(["git", "diff", "--quiet", BASELINE, "--", *PROTECTED], cwd=ROOT).returncode:
        parser.error(f"RTL, register schema or package manifests differ from the documentation baseline {BASELINE} "
                     "(docs/v2.3/shared/baseline.json): update the manuals for the change, then the baseline")
    filesets = yaml.safe_load((ROOT / "g2d.core").read_text().split("\n", 1)[1])["filesets"]
    variants = {name: elaborate(args.verilator, filesets, *spec) for name, spec in VARIANTS.items()}
    check_relationships(variants)
    manual_counts = check_manual(variants)
    report = {
        "baseline": BASELINE,
        "verilator": subprocess.check_output([args.verilator, "--version"], text=True).strip(),
        "variants": variants,
        "manual_counts": manual_counts,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {len(variants)} elaborations. Port inheritance, memory geometry and CDC checks passed.")
    print(
        f"PASS: User Guide pin appendix, {manual_counts['csr_words']} CSR words, "
        f"{manual_counts['state_words']} state words and their field descriptions' numerical data."
    )


if __name__ == "__main__":
    main()
