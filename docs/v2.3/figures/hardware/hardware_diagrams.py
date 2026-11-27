#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Editable sources for G2D-UG diagrams. Run with Python 3 to regenerate SVG."""
from html import escape
from pathlib import Path

INK = '#132d3d'
MUTED = '#486474'
RULE = '#a6bccc'
ACCENT = '#137181'
TINT = '#eaf4f7'
PAPER = '#ffffff'
DESCRIPTIONS = {
    'core': 'Clock-domain selection, command execution, the core memory manager and interrupt output.',
    'pixel': 'Walker fanout, source sampling, destination, mask and path streams joining before writes.',
    'raster': 'Edge preparation, state, events and winding accumulation leading to path coverage.',
    'command': 'Host submission, command and input reads, output writes, responses and fence completion.',
    'bus': 'W accepted before AW and BVALID held after the completed CSR write.',
    'clocks': 'Optional configuration and memory domains across FIFO edges and core reset distribution.',
    'reset': 'Illustrative sampled release of rst_core_n on the second core clock edge.',
    'memory': 'External resource types associated with fixed G2D read and write IDs and local stores.',
    'interrupt': 'Hardware events set sticky status, then enable, mode and polarity select irq_o.',
}


class Diagram:
    def __init__(self, name, title, width, height):
        self.name = name
        self.size = width, height
        self.layers = [[], [], []]
        self.title = title

    def text(self, x, y, value, *, style='body', anchor='middle', layer=2):
        self.layers[layer].append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" class="{style}">{escape(value)}</text>'
        )

    def box(self, x, y, w, h, title, sub=(), focus=False, dashed=False):
        fill, stroke = (TINT, ACCENT) if focus else (PAPER, RULE)
        dash = ' stroke-dasharray="6 4"' if dashed else ''
        self.layers[2].append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" '
            f'fill="{fill}" stroke="{stroke}"{dash}/>'
        )
        rows = (title, *sub)
        baseline = y + h / 2 - 9 * (len(rows) - 1) + 5
        for index, row in enumerate(rows):
            self.text(x + w / 2, baseline + index * 18, row, style='heading' if index == 0 else 'mono')

    def frame(self, x, y, w, h, name):
        self.layers[0].append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{PAPER}" '
            f'stroke="{RULE}" stroke-dasharray="6 4"/>'
        )
        self.text(x + 14, y + 23, name, style='eyebrow', anchor='start', layer=0)

    def route(self, *points, mode='forward', dashed=False, color=MUTED):
        """Draw an orthogonal connector with up to six-unit corner radii."""
        assert len(points) >= 2
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            assert (x1 == x2) != (y1 == y2), points
        path = f'M{points[0][0]},{points[0][1]}'
        for a, b, c in zip(points, points[1:], points[2:]):
            length_in = abs(b[0] - a[0]) + abs(b[1] - a[1])
            length_out = abs(c[0] - b[0]) + abs(c[1] - b[1])
            r = min(6, length_in / 2, length_out / 2)
            i = tuple(b[k] + (a[k] - b[k]) * r / length_in for k in range(2))
            o = tuple(b[k] + (c[k] - b[k]) * r / length_out for k in range(2))
            path += f' L{i[0]:g},{i[1]:g} Q{b[0]},{b[1]} {o[0]:g},{o[1]:g}'
        path += f' L{points[-1][0]},{points[-1][1]}'
        markers = ''
        if mode in ('forward', 'both'):
            markers += ' marker-end="url(#end)"'
        if mode == 'both':
            markers += ' marker-start="url(#start)"'
        dash = ' stroke-dasharray="5 4"' if dashed else ''
        self.layers[1].append(
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.5"{markers}{dash}/>'
        )

    def label(self, x, y, value, anchor='middle'):
        self.text(x, y, value, style='label', anchor=anchor)

    def note(self, x, y, value):
        self.text(x, y, value, style='muted', anchor='start')

    def write(self):
        width, height = self.size
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="{self.name}-title {self.name}-desc">
<title id="{self.name}-title">{escape(self.title)}</title>
<desc id="{self.name}-desc">{escape(DESCRIPTIONS[self.name])}</desc>
<defs>
<marker id="end" viewBox="0 0 8 8" refX="8" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill="{MUTED}"/></marker>
<marker id="start" viewBox="0 0 8 8" refX="0" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M8,0 L0,4 L8,8 Z" fill="{MUTED}"/></marker>
</defs>
<style>
text {{font-family:"DejaVu Sans",sans-serif; font-size:14px; fill:{INK}}}
.heading {{font-size:15px;font-weight:700}}
.mono {{font-family:"DejaVu Sans Mono",monospace;font-size:13px;fill:{MUTED}}}
.eyebrow {{font-size:13px; fill:{MUTED}; font-weight:700; letter-spacing:1px}}
.muted {{font-size:13px; fill:{MUTED}}}
.label {{font-size:13px; fill:{MUTED}}}
</style>
<rect width="{width}" height="{height}" fill="{PAPER}"/>
'''
        svg += '\n'.join(item for layer in self.layers for item in layer)
        Path(__file__).with_name(f'{self.name}.svg').write_text(svg + '\n</svg>\n')


def core():
    d = Diagram('core', 'G2D active top and core connections', 860, 572)
    d.frame(155, 22, 560, 527, 'g2d_top')
    d.frame(284, 62, 298, 482, 'g2d_core  /  clk_i')
    d.box(10, 114, 120, 66, 'Configuration', ('AXI4-Lite',))
    d.box(172, 114, 92, 66, 'Cfg CDC', ('CFG_ASYNC',), dashed=True)
    d.box(305, 105, 120, 84, 'CSR control', ('u_csr', 'kick + IRQ'), focus=True)
    d.box(452, 105, 110, 84, 'Fetch words', ('u_fetch',))
    d.box(452, 218, 110, 68, 'Parse', ('u_parse',))
    d.box(305, 218, 120, 68, 'State / check', ('u_state', 'u_check'))
    d.box(316, 335, 235, 103, 'Dispatch / writer mux', ('g2d_core logic', 'u_fill or u_pix'))
    d.box(333, 482, 204, 49, 'AXI memory manager', ('u_axi',))
    d.box(606, 482, 92, 49, 'Mem CDC', ('MEM_ASYNC',), dashed=True)
    d.box(739, 482, 108, 49, 'Memory bus', ('AXI4 manager',))
    d.box(10, 226, 120, 62, 'Interrupt', ('irq_o',))
    d.route((130, 147), (172, 147), mode='both')
    d.route((264, 147), (305, 147), mode='both')
    d.route((425, 147), (452, 147))
    d.route((507, 189), (507, 218))
    d.route((452, 250), (425, 250), mode='both')
    d.route((507, 286), (507, 335))
    d.route((365, 286), (365, 335))
    d.route((436, 438), (436, 482), mode='both')
    d.route((537, 506), (606, 506), mode='both')
    d.route((698, 506), (739, 506), mode='both')
    d.route((305, 174), (274, 174), (274, 257), (130, 257))
    # Fetch client 0 reaches the AXI block through a separate corridor.
    d.route((562, 134), (594, 134), (594, 495), (537, 495), mode='both', dashed=True)
    d.label(602, 215, 'Client 0', 'start')
    d.label(516, 314, 'Draw', 'start')
    d.label(370, 313, 'State', 'start')
    d.label(447, 470, 'IDs 1–5 + writes', 'start')
    d.note(170, 479, 'Optional CDCs bypassed')
    d.note(170, 497, 'when disabled.')
    d.write()


def pixel():
    d = Diagram('pixel', 'General pixel engine data paths', 860, 510)
    d.frame(10, 12, 840, 480, 'g2d_pix  /  FUNCTIONAL GROUPS')
    d.box(308, 51, 244, 56, 'Coordinate / span walker', ('g2d_walk u_walk',), focus=True)
    d.box(40, 156, 160, 67, 'Destination reader', ('u_dst · client 1',))
    d.box(238, 156, 384, 67, 'Paint coordinates and source samples', ('u_grad → u_xform → u_seq → u_tex_addr', 'u_split → u_cache (client 2) → u_merge'))
    d.box(663, 156, 155, 67, 'Path rasterizer', ('u_raster · client 3',))
    d.box(40, 272, 160, 66, 'Mask reader', ('u_mask · client 5',), dashed=True)
    d.box(238, 272, 384, 66, 'Texel and shared ramp / CLUT stages', ('u_texel · u_ramp (client 4)', 'Order depends on source mode'))
    d.box(238, 395, 384, 62, 'Join, blend and combine writes', ('join logic → u_blend → u_wcomb',), focus=True)
    d.route((348, 107), (348, 128), (120, 128), (120, 156))
    d.route((430, 107), (430, 156))
    d.route((512, 107), (512, 128), (740, 128), (740, 156))
    d.route((308, 77), (24, 77), (24, 305), (40, 305), dashed=True)
    d.route((430, 223), (430, 272))
    d.route((430, 338), (430, 395))
    d.route((120, 223), (120, 244), (216, 244), (216, 414), (238, 414), dashed=True)
    d.route((120, 338), (120, 437), (238, 437), dashed=True)
    d.route((740, 223), (740, 425), (622, 425), dashed=True)
    d.label(80, 120, 'Target spans')
    d.label(430, 145, 'Position')
    d.label(721, 120, 'Path clip')
    d.label(303, 254, 'Texel groups')
    d.label(710, 349, 'Coverage')
    d.label(433, 368, 'Paint colour and tag')
    d.note(629, 475, 'Dashed = conditional flow')
    d.write()


def raster():
    d = Diagram('raster', 'Path edge and winding flow', 860, 320)
    d.box(18, 42, 172, 67, 'AXI edge data', ('16-byte edge records',))
    d.box(230, 42, 172, 67, 'Edge preparation', ('g2d_edge_load u_load',))
    d.box(442, 42, 172, 67, 'Edge constants', ('u_ebuf',))
    d.box(658, 42, 184, 67, 'Band / active list', ('u_sbuf / u_abuf',))
    d.box(658, 182, 184, 69, 'Crossing events', ('g2d_raster',))
    d.box(442, 182, 172, 69, 'Winding update', ('g2d_wind_acc u_acc',), focus=True)
    d.box(230, 182, 172, 69, 'Coverage sweep', ('nonzero / even–odd',))
    d.box(18, 182, 172, 69, 'Pixel join', ('path coverage',))
    for a,b in ((190,230),(402,442),(614,658)):
        d.route((a, 75), (b, 75))
    d.route((750, 109), (750, 182))
    for a,b in ((658,614),(442,402),(230,190)):
        d.route((a, 216), (b, 216))
    d.note(18, 293, 'Left to right at the top, then right to left. Storage and operators are grouped by raster phase.')
    d.write()


def sequence():
    d = Diagram('command', 'GPU command submission sequence', 860, 405)
    for cx, title, sub in ((135,'Host','Software'),(430,'GPU','CSR and execution'),(723,'Memory','AXI4 target')):
        d.box(cx-99, 14, 198, 50, title, (sub,), focus=(cx==430))
        d.route((cx,64),(cx,371),mode='none',dashed=True)
    msgs = [
        (135,723,100,'Publish command buffer and resources'),
        (135,430,145,'CMD_ADDR then CMD_KICK'),
        (430,723,181,'Request commands and draw inputs'),
        (723,430,218,'Return requested data'),
        (430,723,255,'Write target data'),
        (723,430,292,'Complete write responses'),
        (430,135,335,'FENCE_SEQ readable · optional IRQ')]
    for a,b,y,msg in msgs:
        d.route((a,y),(b,y))
        d.label((a+b)/2,y-8,msg)
    d.note(18,392,'Time flows downward. Messages are logical operations rather than cycle offsets.')
    d.write()


def digital(d, x0, y, levels, *, gap=72, rise=19):
    # Values list the signal level in successive intervals between vertical guides.
    points = [(x0,y-rise*levels[0])]
    for i, (before, after) in enumerate(zip(levels, levels[1:]), 1):
        if before != after:
            points.extend(((x0+gap*i,y-rise*before),(x0+gap*i,y-rise*after)))
    points.append((x0+gap*len(levels),y-rise*levels[-1]))
    d.route(*points,mode='none',color=INK)


def bus():
    d = Diagram('bus', 'AXI4-Lite write with independently accepted W and AW', 860, 369)
    x, gap = 253, 78
    # Sampled values in each interval. A handshake takes place at the edge ending its interval.
    for i in range(8):
        d.route((x + i*gap,47),(x+i*gap,306),mode='none',dashed=True,color=RULE)
    lanes = [
        (75,'WVALID',[0,1,0,0,0,0,0]),
        (110,'WREADY',[1,1,0,0,0,1,1]),
        (145,'AWVALID',[0,0,0,1,0,0,0]),
        (180,'AWREADY',[1,1,1,1,0,1,1]),
        (215,'CSR write request',[0,0,0,0,1,0,0]),
        (250,'BVALID',[0,0,0,0,0,1,1]),
        (285,'BREADY',[0,0,0,0,0,0,1]),
    ]
    for yy,name,levels in lanes:
        d.text(16,yy-6,name,style='mono',anchor='start')
        digital(d,x,yy,levels,gap=gap)
    for j,t in ((2,'W taken'),(4,'AW taken'),(5,'B starts'),(7,'B taken')):
        d.label(x+j*gap,35,t)
    d.note(16,340,'Native synchronous path with an idle adapter. CSR decode result is sampled for the response.')
    d.write()


def clocks():
    d = Diagram('clocks', 'Three-clock build with independent asynchronous port pairs', 860, 318)
    d.frame(14,18,258,265,'CONFIG DOMAIN  /  OPTIONAL')
    d.frame(301,18,258,265,'CORE DOMAIN')
    d.frame(588,18,258,265,'MEM DOMAIN  /  OPTIONAL')
    d.box(38,68,210,62,'External clock and reset',('clk_cfg_i / rst_cfg_ni',),dashed=True)
    d.box(320,68,220,62,'External clock and reset',('clk_i / rst_ni',))
    d.box(612,68,210,62,'External clock and reset',('clk_mem_i / rst_mem_ni',),dashed=True)
    d.box(320,156,220,51,'Core reset distributor',('g2d_rst_sync u_rst_core',),focus=True)
    d.box(38,225,210,41,'Config-facing FIFO sides',('g2d_cdc_axil',),dashed=True)
    d.box(320,225,220,41,'Core + core-side FIFOs',('rst_core_n',),focus=True)
    d.box(612,225,210,41,'Memory-facing FIFO sides',('g2d_cdc_axi',),dashed=True)
    d.route((143,130),(143,225))
    d.route((430,130),(430,156))
    d.route((430,207),(430,225))
    d.route((717,130),(717,225))
    d.route((248,245),(320,245),mode='both',dashed=True)
    d.route((540,245),(612,245),mode='both',dashed=True)
    d.note(14,307,'One-sided live reset is outside the CDC contract. Assert coherently, then release in each domain.')
    d.write()


def reset():
    d = Diagram('reset', 'Illustrative two-sample native core reset release', 860, 255)
    x, gap = 244, 70
    for j in (2,4):
        d.route((x+gap*j,30),(x+gap*j,202),mode='none',dashed=True,color=RULE)
        d.label(x+gap*j,20,'Sample 1' if j==2 else 'Sample 2')
    d.text(16,64,'clk_i',style='mono',anchor='start')
    digital(d,x,71,[1,0,1,0,1,0,1,0],gap=gap)
    assertion = x + 6.5 * gap
    for y,name,release in ((127,'rst_ni',x+1.4*gap),(183,'rst_core_n',x+4*gap)):
        d.text(16,y-7,name,style='mono',anchor='start')
        d.route((x,y),(release,y),(release,y-19),(assertion,y-19),(assertion,y),(x+8*gap,y),mode='none',color=INK)
    d.label(assertion,200,'Async assert')
    d.note(16,235,'RST_STAGES=2, test_mode_i=0. Time spacing is illustrative.')
    d.write()


def memory():
    d = Diagram('memory', 'System resources, memory IDs and corresponding local stores', 860, 491)
    d.text(96,32,'SYSTEM MEMORY',style='eyebrow')
    d.text(419,32,'G2D AXI CLIENT',style='eyebrow')
    d.text(739,32,'LOCAL MEMORY / QUEUE',style='eyebrow')
    for i,(source, client, internal) in enumerate((
        ('Command list','Read ID 0','Prefetch beat RAM'),
        ('Target prior pixels','Read ID 1','Destination beat RAM'),
        ('Image / plane data','Read ID 2','Banked line cache'),
        ('Path edge records','Read ID 3','Edge / winding RAMs'),
        ('Ramp / palette','Read ID 4','Shared table RAM'),
        ('A8 mask data','Read ID 5','Mask beat RAM'),
        ('Updated target','Write ID 0','Fill / write combiner'),
    )):
        y=53+i*59
        d.box(15,y,226,41,source)
        d.box(326,y,186,41,client,focus=(i==6))
        d.box(598,y,246,41,internal)
        row=y+20
        if i<6:
            d.route((241,row),(326,row))
            d.route((512,row),(598,row))
        else:
            d.route((598,row),(512,row))
            d.route((326,row),(241,row))
    d.note(15,480,'Arrows show payload direction. The write path selects fill data or write-combiner data.')
    d.write()


def interrupt():
    d = Diagram('interrupt', 'Logical generation of irq_o', 860, 242)
    d.box(12,45,150,132,'Event conditions',('Fence with IRQ', 'Error event', 'Enter idle'))
    d.box(206,45,170,132,'Sticky bits',('IRQ_STATUS', 'W1C acknowledge'),focus=True)
    d.box(420,45,152,132,'Mask sources',('IRQ_ENABLE', 'Enabled pending bits'))
    d.box(615,45,151,132,'Register / select',('Level or pulse', 'Invert if low-active'))
    d.route((162,111),(206,111))
    d.route((376,111),(420,111))
    d.route((572,111),(615,111))
    d.route((766,111),(840,111))
    d.label(804,96,'irq_o')
    d.note(12,213,'All signal generation is on clk_i. The external interrupt-controller crossing is system dependent.')
    d.write()


if __name__ == '__main__':
    for generate in (core, pixel, raster, sequence, bus, clocks, reset, memory, interrupt):
        generate()
