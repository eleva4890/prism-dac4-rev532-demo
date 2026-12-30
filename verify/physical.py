"""Flat, named SKY130A DAC4 extraction. Only passive parasitics and the fixed X devices."""
from collections import Counter
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
import re
import tempfile

from common import base, passed, simulate
from lvs_map import align, symmetric_model
from extraction import OBSERVE

PORTS = ('vdd','vgnd','d0','d1','d2','d3','ua0')
PARTS = {'sky130_fd_pr__pfet_01v8':4,'sky130_fd_pr__nfet_01v8':4,'sky130_fd_pr__res_high_po_1p41':3}
NUMBER = r'(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?'
NODE = r'[a-z0-9_][a-z0-9_#.]*'
def require(condition, why):
    if not condition:
        raise ValueError(why)


def geometry(raw, top):
    import klayout.db as db
    require(raw[:4] == b'\x00\x06\x00\x02', 'GDSII header')
    with tempfile.TemporaryDirectory() as root:
        path=Path(root)/'review.gds'
        path.write_bytes(raw)
        layout=db.Layout()
        layout.read(str(path))
    require(layout.cells()==1 and layout.top_cell().name==top,'single flat top with matching name required')
    cell=layout.top_cell()
    require(any(s.is_box() or s.is_path() or s.is_polygon() or s.is_simple_polygon()
                for i in layout.layer_indexes() for s in cell.shapes(i).each()),'no physical geometry')
    box=cell.bbox()
    require(not box.empty() and layout.dbu>0,'invalid GDS bounds')
    return tuple(int((Decimal(n)*Decimal(str(layout.dbu))).to_integral_value(rounding=ROUND_CEILING))
                 for n in (box.width(),box.height()))


def fits(width,height):
    return 0 < width <= 161 and 0 < height <= 186 and width*height <= 30000


def primitive(parts):
    positions=[i for i,s in enumerate(parts) if s in PARTS]
    require(len(positions)==1,'unrecognized device')
    j=positions[0]
    model=parts[j]
    pins=tuple(parts[1:j])
    require(len(pins)==PARTS[model] and all(re.fullmatch(NODE,p) for p in pins),'device terminal')
    attrs={}
    for pair in parts[j+1:]:
        k,eq,value=pair.partition('=')
        require(eq and k in {'l','w','ad','as','pd','ps','nf','m','mult','nrd','nrs','sa','sb','sd'}
                and k not in attrs and re.fullmatch(NUMBER,value),'device attribute')
        attrs[k]=Decimal(value)
    require(all(attrs.get(k,1)==1 for k in ('m','mult','nf')),'device multiplicity')
    l=attrs.get('l',0)
    w=attrs.get('w',Decimal('1.41') if len(pins)==3 else 0)
    require(l>0 and w>0,'missing device geometry')
    return pins,model,l,w


def design_devices(deck):
    # The protected deck also contains stimulus, loads and measurements. Only its X instances form the DUT.
    return Counter(primitive(s.lower().split()) for s in deck.replace('\n+',' ').splitlines()
                   if s.lower().startswith('x'))


def grounded(devices):
    out=Counter()
    for (pins,model,l,w),count in devices.items():
        out[tuple('vgnd' if p=='0' else p for p in pins),model,l,w]+=count
    return out


def read_subckt(net, top, expected, *, parasitics):
    """Accept an inert subcircuit, never a standalone SPICE program. Reject before invoking ngspice."""
    require(net.isascii() and '\x00' not in net and '\r' not in net, 'invalid netlist encoding')
    lines=[]
    for line in net.split('\n'):
        if not line.strip() or line.startswith('*'):
            continue
        if line.startswith('+'):
            require(lines and lines[-1].lower().startswith('x'),'invalid continuation')
            lines[-1]+=' '+line[1:]
        else:
            lines.append(line.strip())
    rows=[s.lower().split() for s in lines]
    require(len(rows)>=3 and rows[0][:2]==['.subckt',top] and rows[-1] in (['.ends'],['.ends',top]),'subcircuit scope')
    ports=rows[0][2:]
    require(len(ports)==len(expected) and set(ports)==set(expected),'missing, duplicate or unexpected ports')
    devices=[]; wires=[]; caps=[]; names=set()
    for row in rows[1:-1]:
        key=row[0]
        require(re.fullmatch(r'[xrc][a-z0-9_#.]+',key) and key not in names, 'unknown command or duplicate component')
        names.add(key)
        if key.startswith('x'):
            devices.append(primitive(row))
            continue
        require(parasitics and len(row)==4 and all(re.fullmatch(NODE,p) for p in row[1:3]),'extra device in LVS or unsupported parasitic')
        value=re.fullmatch('('+NUMBER+r')(?:meg|[tgkmunpf])?',row[3])
        require(value and Decimal(value[1])>0 and row[1]!=row[2],'invalid parasitic')
        (wires if key.startswith('r') else caps).append(tuple(row[1:3]))
    require(devices,'empty extraction')
    return ports,devices,wires,caps


def rc_matches(pex, reference, output):
    ports,devices,wires,caps=pex
    require(wires and caps,'incomplete RC')
    # Only the DAC4 instance connects vgnd to SPICE ground. A wire to
    # raw node 0 must be detected exactly like a wire to the vgnd pin.
    parent={'0':'vgnd','vgnd':'vgnd'} if output=='ua0' and 'vgnd' in ports else {}
    def group(pin):
        root=parent.setdefault(pin,pin)
        while root!=parent[root]:
            root=parent[root]
        while pin!=root:
            nxt=parent[pin]
            parent[pin]=root
            pin=nxt
        return root
    for a,b in wires:
        parent[group(a)]=group(b)
    # Trace connectivity on a copy. Do not short the extraction used for simulation.
    fixed = set(ports)
    labels = {group(p): p for p in fixed}
    require(len(labels)==len(fixed),'short between named nets')
    attached = {group(n) for pins, *_ in devices for n in pins}
    require(all(group(a) in attached and group(b) in attached for a,b in wires+caps),'floating RC or unresolved node')
    def resolve(n):
        root=group(n)
        return labels.get(root,root)
    reduced=[(tuple(map(resolve,pins)),model,l,w) for pins,model,l,w in devices]
    matched=align(reduced,reference,fixed,symmetric_model() if output else False)
    require(matched,'PEX device connectivity or size differs from LVS')
    if output:
        require(any(p!=output and resolve(p)==output for pins,_,_,_ in devices for p in pins),
                'output does not traverse an extracted wire')
        require(any((resolve(a)==output)!=(resolve(b)==output) for a,b in caps),'missing output capacitance')
    return matched


def post_transient(net, reference, extracted_nets, *, observed=False):
    extra=tuple(name for name,_,_ in OBSERVE) if observed else ()
    parsed=read_subckt(net,'dac4',PORTS+extra,parasitics=True)
    require(extracted_nets>0,'no extracted nets')
    rc_matches(parsed,reference,'ua0')
    instance='Xfull '+' '.join('0' if p=='vgnd' else p for p in parsed[0])+' dac4'
    tb='\n'.join(s for s in base.splitlines() if not s.startswith(('X','+')))
    require(not any(re.search(r'\b'+n+r'\b',tb,re.I) for n in extra),'observation terminal driven by testbench')
    metrics,raw=simulate(net+'\n'+instance+'\n'+tb+'\n')
    return metrics,raw,passed(metrics)
