#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Update or check G2D-UG reference tables from the baseline RTL and register schema."""
import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / 'docs/v2.3'
GUIDE = PACKAGE / 'user_guide/User-Guide.md'
sys.path.insert(0, str(ROOT / 'scripts'))
from gen_regs import load


def clean(value):
    return ' '.join(str(value).split()).replace('|', r'\|')


def code(value):
    return f'`{value}`'


def bits(msb, lsb):
    return f'{msb}:{lsb}' if msb != lsb else str(msb)


def table(title, columns, rows):
    return '\n'.join([
        f'*{title}*', '',
        '| ' + ' | '.join(columns) + ' |',
        '| ' + ' | '.join('---' for _ in columns) + ' |',
        *('| ' + ' | '.join(clean(cell) for cell in row) + ' |' for row in rows),
        '',
    ])


def ports(path):
    header = path.read_text().split('\n);', 1)[0]
    return re.findall(r'^\s*(input|output)\s+logic\s*(\[[^\]]+\])?\s*(\w+)', header, re.M)


SIDE = {
    'addr': 'Byte address', 'valid': 'Sender marks request or response valid',
    'ready': 'Receiver can accept request or response', 'data': 'Data word or beat',
    'resp': 'Response status encoding', 'strb': 'Active-high byte-lane write enables',
    'id': 'Transaction ID', 'len': 'Number of beats minus one',
    'size': 'Log₂ of bytes per beat', 'burst': 'Burst address progression',
    'lock': 'Exclusive-access indication', 'cache': 'Memory attribute encoding',
    'prot': 'Protection attribute encoding', 'qos': 'Quality-of-service attribute',
    'region': 'Region identifier', 'last': 'Final beat of a burst',
}


def axi(name):
    if name.startswith('s_axil_'):
        scope, signal = 'lite', name[7:-2]
    elif name.startswith('m_axi_'):
        scope, signal = 'master', name[6:-2]
    else:
        scope, signal = 'adapter', name[6:-2]
    channel = next(x for x in ('aw', 'ar', 'b', 'r', 'w') if signal.startswith(x))
    field = signal[len(channel):]
    details = SIDE[field]
    if field == 'prot' and scope != 'master':
        details += ', ignored'
    if scope == 'adapter' and field in ('cache', 'qos', 'region'):
        details += ', ignored'
    if scope == 'adapter' and field == 'lock':
        details += ', processed as an ordinary access'
    if scope == 'master' and field in ('region', 'lock'):
        details += ', tied to zero'
    if scope == 'master' and field == 'burst':
        details += ', INCR'
    if scope == 'master' and field == 'size':
        details += ', full memory beat'
    return channel.upper(), details


SUPPORT = {
    'clk_i': 'Core clock, rising edge',
    'clk_cfg_i': 'Configuration clock. Used with CFG_ASYNC=1',
    'clk_mem_i': 'Memory clock. Used with MEM_ASYNC=1',
    'rst_ni': 'Core reset input, active low',
    'rst_cfg_ni': 'Configuration reset input, active low. Used with CFG_ASYNC=1',
    'rst_mem_ni': 'Memory reset input, active low. Used with MEM_ASYNC=1',
    'test_mode_i': 'Active-high bypass of core reset stages',
    'irq_o': 'Core interrupt. IRQ_ACTIVE_LOW and IRQ_PULSE select polarity and mode',
}

ADAPTERS = {
    'ahb': {
        'hsel': 'Subordinate select', 'haddr': 'Byte address', 'htrans': 'Transfer type',
        'hwrite': 'Write when high', 'hsize': 'Transfer size', 'hburst': 'Burst type, ignored',
        'hprot': 'Protection, ignored', 'hmastlock': 'Lock, ignored', 'hwdata': 'Write data',
        'hready': 'Bus address phase advances when high',
        'hreadyout': 'Subordinate completion / wait', 'hresp': 'High indicates error',
        'hrdata': 'Read data',},
    'apb': {
        'psel': 'Peripheral select', 'penable': 'Access phase', 'pwrite': 'Write when high',
        'paddr': 'Byte address', 'pwdata': 'Write data', 'pstrb': 'Byte enables. Tie all high for APB3',
        'pprot': 'Protection, ignored', 'pready': 'Access completed',
        'prdata': 'Read data', 'pslverr': 'Access error',},
    'obi': {
        'req': 'Access request', 'gnt': 'Request grant', 'addr': 'Byte address',
        'we': 'Write when high', 'be': 'Byte enables', 'wdata': 'Write data',
        'rvalid': 'One-cycle response valid', 'rdata': 'Read data', 'err': 'Response error',},
    'regintf': {
        'valid': 'Request valid', 'write': 'Write when high', 'addr': 'Byte address',
        'wdata': 'Write data', 'wstrb': 'Byte enables', 'ready': 'Response available',
        'rdata': 'Read data', 'error': 'Response error',},
    'wb': {
        'cyc': 'Bus cycle active', 'stb': 'Transfer request', 'we': 'Write when high',
        'adr': 'Byte address', 'dat_w': 'Write data', 'sel': 'Byte selects',
        'stall': 'Request cannot be taken', 'ack': 'Successful response',
        'err': 'Error response', 'dat_r': 'Read data',},
    'tlul': {
        'a_valid': 'A-channel request valid', 'a_ready': 'A-channel request ready',
        'a_opcode': 'A-channel request opcode', 'a_param': 'A-channel parameter, ignored',
        'a_size': 'A-channel transfer-size encoding', 'a_source': 'A-channel source tag',
        'a_address': 'A-channel byte address', 'a_mask': 'A-channel write byte mask',
        'a_data': 'A-channel write data', 'd_valid': 'D-channel response valid',
        'd_ready': 'D-channel response ready', 'd_opcode': 'AccessAck or AccessAckData',
        'd_param': 'Response parameter, zero', 'd_size': 'Echo of request size',
        'd_source': 'Echo of source tag', 'd_sink': 'Response sink, zero',
        'd_data': 'D-channel read data', 'd_error': 'Unsupported operation or internal access error',},
}


def pin_table(number, title, port_rows):
    return table(f'Table {12 + number}. {title}', ('Port', 'Direction', 'Range¹', 'Function'), [
        (code(name), direction, code(width) if width else '1 bit', desc)
        for (direction, width, name), desc in port_rows
    ])


def pin_appendix():
    top = ROOT / 'rtl/top/g2d_top.sv'
    native = ports(top)
    shared = [p for p in native if not p[2].startswith('s_axil_')]
    x = [
        '¹ Ranges are copied from the declaration. `DB = DATA_W/8`.',
        '',
        pin_table(1, 'Common clock, reset and interrupt ports', [(p, SUPPORT[p[2]]) for p in native if p[2] in SUPPORT]),
    ]
    num = 2
    for title, prefix in (('Native AXI4-Lite configuration', 's_axil_'), ('AXI4 memory', 'm_axi_')):
        for channel in ('AW', 'W', 'B', 'AR', 'R'):
            rows = [
                (p, axi(p[2])[1]) for p in native if p[2].startswith(prefix) and axi(p[2])[0] == channel
            ]
            x.append(pin_table(num, f'{title} {channel} channel', rows))
            num += 1
    counts = {'g2d_top': len(native)}
    for path in sorted((ROOT / 'rtl/wrap/generated').glob('g2d_top_*.sv')):
        aports = ports(path)
        assert all(port in aports for port in shared), path
        config = [p for p in aports if p not in shared]
        kind = path.stem.removeprefix('g2d_top_')
        counts[path.stem] = len(aports)
        x.append(f'\n### {path.stem}\n\n[Port declaration](../../../{path.relative_to(ROOT)})\n')
        if kind == 'axi':
            for channel in ('AW', 'W', 'B', 'AR', 'R'):
                rows = [(p, axi(p[2])[1]) for p in config if axi(p[2])[0] == channel]
                x.append(pin_table(num, f'AXI4 configuration {channel} channel', rows))
                num += 1
        else:
            x.append(pin_table(num, f'{kind.upper()} configuration signals', [
                (p, ADAPTERS[kind][p[2].removesuffix('_i').removesuffix('_o').split('_', 2)[2]])
                for p in config
            ]))
            num += 1
    print('Port counts:', counts)
    return '\n'.join(x)


# Power-on values for hardware-driven fields are in the functional RTL, outside g2d_csr_regs.
DRIVEN_RESET = {
    'FENCE_SEQ': 0, 'ERR_ADDR': 0, 'ERR_CMD_ADDR': 0, 'CUR_CMD_ADDR': 0, 'WR_SIG': 0,
}
SCHEMA_CLARIFICATIONS = {
    'CUR_CMD_ADDR': 'Command header address during execution. While the parser awaits a header, the fetch word address is exposed.',
    'ERR_ADDR': 'Captured fault address for the first halting error while the halting status bits are all clear. CMD_DECODE and BAD_STATE use zero.',
    'ERR_CMD_ADDR': 'Captured command context at the first halting error while the halting status bits are all clear.',
    'CMD_KICK': 'An enabled write to the size field queues the current CMD_ADDR and size. Full queue drops the kick and flags KICK_OVF. Soft reset drops kicks without KICK_OVF.',
}


def field_description(reg, f):
    by_word = {
        'VERSION': {'PATCH': 'Patch revision', 'MINOR': 'Minor revision', 'MAJOR': 'Major revision'},
        'IRQ_ENABLE': {name: f'Enable the {name} status source at the interrupt output'
                       for name in ('FENCE', 'ERROR', 'IDLE')},
        'ERR_STATUS': {
            'CMD_DECODE': 'Malformed command stream or command buffer',
            'BAD_STATE': 'Draw uses invalid or unavailable state',
            'ADDR_RANGE': 'A command, resource or burst exceeds the programmed window',
            'AXI_RD': 'Memory read response reported an error',
            'AXI_WR': 'Memory write response reported an error',
            'KICK_OVF': 'Submission attempted while the kick FIFO was full. Non-halting.',
        },
        'ADDR_WIN_HI': {'ONES': 'Always reads all ones',
                        'ADDR': 'Upper bits of the inclusive low-address limit'},
        'MEM_ATTR': {f'{ch}_{name}': f'{direction} address channel {name.lower()} attribute'
                     for ch, direction in (('AR', 'Read'), ('AW', 'Write'))
                     for name in ('CACHE', 'PROT', 'QOS')},
        'MEM_QOS': {
            'RD_MAX': 'Read outstanding-burst cap. Zero uses the build limit.',
            'WR_MAX': 'Write outstanding-burst cap. Zero uses the build limit.',
            'RD_GAP': 'Minimum core cycles without a read-address handshake after accepting AR',
            'WR_GAP': 'Minimum core cycles without a write-address handshake after accepting AW',
        },
        'PERF_CTRL': {'EN': 'Enable performance counting'},
        'BLEND': {'MODE': 'Blend code interpreted within the selected family'},
        'ALPHA_CTRL': {
            'SRC_MODE': 'Source global alpha mode', 'DST_MODE': 'Destination global alpha mode',
            'SRC_VALUE': 'Source global alpha value', 'DST_VALUE': 'Destination global alpha value',
        },
        'MASK_ORIGIN': {'X': 'Signed target X at mask origin', 'Y': 'Signed target Y at mask origin'},
        'SRC_PLANE_STRIDE': {'S1': 'Plane 1 byte stride', 'S2': 'Plane 2 byte stride'},
    }
    if f.desc:
        return f.desc
    if len(reg.fields) == 1:
        return SCHEMA_CLARIFICATIONS.get(reg.name, reg.desc)
    if reg.name in ('TGT_SIZE', 'SRC_SIZE', 'MASK_SIZE'):
        return {'W': 'Width in pixels', 'H': 'Height in pixels'}[f.name]
    if reg.name in ('TGT_FMT', 'SRC_FMT') and f.name == 'FMT':
        return 'Pixel format code'
    if reg.name in ('CLIP_MIN', 'CLIP_MAX', 'SRC_RECT_MIN', 'SRC_RECT_MAX'):
        bound = 'Inclusive minimum' if reg.name.endswith('_MIN') else 'Exclusive maximum'
        return f'{bound} {f.name[0]} coordinate'
    if reg.name.startswith('CKEY'):
        if f.name == 'EN':
            return 'Enable this colour key'
        if f.name == 'ALPHA':
            return 'Alpha selected when the key matches'
        channel = {'R': 'red', 'G': 'green', 'B': 'blue'}[f.name]
        bound = 'lower' if reg.name.endswith('_LO') else 'upper'
        return f'Inclusive {bound} bound for {channel}'
    return by_word.get(reg.name, {}).get(f.name, '')


def register_appendix(kind):
    db = load(ROOT / 'spec/regs.yaml')
    regs = getattr(db, kind)
    first_table, address = (35, 'Byte offset') if kind == 'csr' else (37, 'Word index')
    c_header = (ROOT / 'sw/include/generated/g2d_regs.h').read_text()
    rtl_pkg = (ROOT / ('rtl/pkg/generated/g2d_csr_pkg.sv' if kind == 'csr'
                       else 'rtl/pkg/generated/g2d_state_pkg.sv')).read_text()
    rows = []
    for reg in regs:
        prefix = f'G2D_CSR_{reg.name}' if kind == 'csr' else f'G2D_ST_{reg.name}'
        rtl_symbol = f'{prefix}_OFFSET' if kind == 'csr' else prefix
        c_address = re.search(rf'^#define {prefix} 0x([0-9A-Fa-f]+)u\b', c_header, re.M)
        rtl_address = re.search(rf"\b{rtl_symbol} = \d+'h([0-9A-Fa-f]+);", rtl_pkg)
        assert c_address and rtl_address and reg.addr == int(c_address[1], 16) == int(rtl_address[1], 16), (kind, prefix)

        if kind == 'csr' and reg.name == 'HWCFG':
            reset = code('0xFC042008') + ' (default build)'
        elif kind == 'csr' and reg.name == 'STATUS':
            reset = code('0x00000401') + ' (default, idle)'
        elif kind == 'csr' and reg.has('ro'):
            assert reg.name.startswith('PERF_') or reg.name in DRIVEN_RESET, reg.name
            reset = code(f'0x{DRIVEN_RESET.get(reg.name, 0):08X}')
        else:
            reset = code(f'0x{reg.reset:08X}')
        action = SCHEMA_CLARIFICATIONS.get(reg.name, reg.desc)
        rows.append((code(reg.name), code(f'0x{reg.addr:03X}' if kind == 'csr' else f'0x{reg.addr:02X}'), reset, action or 'See field definitions.'))
    result = [table(f'Table {first_table}. Register word summary (32-bit words)', ('Word', address, 'Reset readback', 'Description'), rows)]
    fields = []
    for reg in regs:
        for f in reg.fields:
            prefix = prefix_name(kind, reg.name, f.name)
            shift = re.search(rf'^#define {prefix}_SHIFT (\d+)u\b', c_header, re.M)
            mask = re.search(rf'^#define {prefix}_MASK 0x([0-9A-Fa-f]+)u\b', c_header, re.M)
            assert shift and mask and f.lsb == int(shift[1]) and f.mask == int(mask[1], 16), prefix
            b = bits(f.msb, f.lsb)
            access = 'state' if kind == 'state' else f.access
            reset = '—' if access in ('ro', 'wo') else code(hex(f.reset).upper().replace('X', 'x'))
            desc = field_description(reg, f)
            assert desc, (reg.name, f.name)
            fields.append((code(reg.name), code(f.name), code(b), code(access), reset, desc))
    result.append(table(f'Table {first_table + 1}. Implemented fields (unlisted bits are reserved)', ('Word', 'Field', 'Bits', 'Access', 'Field reset²', 'Description'), fields))
    print(f'{kind}: {len(regs)} registers, {len(fields)} fields')
    return '\n'.join(result)


def prefix_name(kind, reg, field):
    return f'G2D_{"CSR" if kind == "csr" else "ST"}_{reg}_{field}'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--check', action='store_true', help='fail if generated tables differ')
    args = ap.parse_args()
    original = GUIDE.read_text()
    updated = original
    for tag, value in [('PINOUT', pin_appendix()), ('CSRS', register_appendix('csr')), ('STATE', register_appendix('state'))]:
        start, end = f'<!-- BEGIN {tag} -->', f'<!-- END {tag} -->'
        pattern = re.compile(re.escape(start) + r'.*?' + re.escape(end), re.S)
        updated, count = pattern.subn(lambda _: f'{start}\n\n{value}\n{end}', updated)
        assert count == 1, f'Expected exactly one {tag} marker pair'
    if args.check:
        if updated != original:
            sys.exit('Hardware reference sections are stale')
    else:
        GUIDE.write_text(updated)


if __name__ == '__main__':
    main()
