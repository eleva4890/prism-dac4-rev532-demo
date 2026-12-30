"""Netlist a bounded, label-connected, flat Xschem subset without interpreting code."""
from collections import Counter
from pathlib import Path
import re
from physical import PORTS, PARTS, primitive, require

LIB=Path('verify/reference')
MODELS={'n':'sky130_fd_pr__nfet_01v8','p':'sky130_fd_pr__pfet_01v8','r':'sky130_fd_pr__res_high_po_1p41'}
SYMBOLS=('dac_n.sym','dac_p.sym','dac_r.sym','dac_pin.sym','dac_label.sym')
HEADER='v {xschem version=3.4.4 file_version=1.2}\nG {}\nK {}\nV {}\nS {}\nE {}\n'
PADS=((-60,-20),(-60,20),(60,-20),(60,20))


def diagram(data):
    # D/G/S/B and P/N/B are ordered exactly like the B 5 records in the protected symbols.
    require(data.startswith(HEADER),'flat Xschem header')
    parts=[]; wires={}; ports=set(); names=set(); boxes=[]
    for line in data[len(HEADER):].splitlines():
        m=re.fullmatch(r'C \{dac_(n|p|r|pin|label)\.sym\} ([0-9]{1,5}) ([0-9]{1,5}) 0 0 \{name=([A-Za-z][A-Za-z0-9_]*) (.*)\}',line)
        require(m,'unexpected schematic record')
        kind,x,y,name,attrs=m.groups()
        x,y=int(x),int(y)
        require(name.lower() not in names,'duplicate schematic instance')
        names.add(name.lower())
        if kind in ('pin','label'):
            label=re.fullmatch('lab=([a-z][a-z0-9_]*)',attrs)
            require(label and (x,y) not in wires,'invalid or stacked label')
            if kind=='pin':
                require(label[1] not in ports,'duplicate port')
                ports.add(label[1])
            wires[x,y]=label[1]
        else:
            require(name.startswith('X') and re.fullmatch(r'L=[0-9.]+ W=[0-9.]+',attrs),'invalid primitive')
            require(all(abs(x-a)>210 or abs(y-b)>90 for a,b in boxes),'overlapping symbols')
            boxes.append((x,y))
            parts.append((MODELS[kind],x,y,name,attrs))
    require(ports==set(PORTS),'schematic interface')
    result=Counter()
    for model,x,y,name,attrs in parts:
        pins=[wires.pop((x+dx,y+dy),None) for dx,dy in PADS[:PARTS[model]]]
        require(all(pins),'unconnected schematic pin')
        result[primitive([name,*pins,model,*attrs.lower().split()])]+=1
    require(not wires and result,'extra labels or empty schematic')
    return result
