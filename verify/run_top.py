"""Flat Magic extraction and nominal transient at the actual physical interface."""
from common import *
import base64
import re
from collections import Counter
from physical import (PORTS, design_devices, fits, geometry, grounded, post_transient,
                      rc_matches, read_subckt, require)
from extraction import extract, OBSERVE
from lvs_map import align, symmetric_model
from schematic import diagram, LIB, SYMBOLS


def coupon_op(netlist,ports,top):
    # The netlist is parsed as inert data before it can reach the simulator.
    net='* coupon\n.lib @SKY@ tt\n.temp 27\n'+netlist+'\nV1 R1 0 1.8\nRload R2 0 10k\nXunit '+' '.join('0' if p=='b' else p for p in ports)+' '+top+'\n.control\nop\nprint v(r2)\n.endc\n.end\n'
    lib=Path(os.environ['PRISM_PDK_ROOT'],'sky130A/libs.tech/ngspice/sky130.lib.spice')
    p=subprocess.run(['ngspice','-b'],input=net.replace('@SKY@',"'"+str(lib)+"'").encode(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
    res=re.search(rb'v\(r2\)\s*=\s*([-+0-9.eE]+)',p.stdout)
    require(p.returncode==0 and res and b'error:' not in p.stdout.lower(),'invalid coupon OP')
    return round(float(res[1])*1e6)


def main():
    probe=Path('.dac4-probe.json')
    control=probe.exists()
    files={}
    if control:
        freeze=os.environ['PRISM_FROZEN_COMMIT']
        require(freeze and freeze==os.environ['PRISM_CANDIDATE_COMMIT'],'no probe on candidate')
        obj=json.loads(probe.read_text())
        top=obj['cell']
        require(top in ('unit40','unit30'),'unknown calibration layout')
        gds=base64.b64decode(obj['gds'],validate=True)
        ref='X0 R1 R2 B sky130_fd_pr__res_high_po_1p41 l=40'
        expected=('r1','r2','b')
    else:
        top='dac4'
        gds=(cell/'dac4.gds').read_bytes()
        ref=circuit()
        expected=PORTS
        files.update({'final_gds.gds':gds,'dac4.gds':gds,'dac4.sch':(cell/'dac4.sch').read_bytes()})
        files.update({key:(LIB/key).read_bytes() for key in SYMBOLS})
    w,h=geometry(gds,top)
    errors,n,lvs,pex=extract(gds,top)
    physical_ports,x,_,_=read_subckt(lvs,top,expected,parasitics=False)
    reference=grounded(design_devices(ref))
    pairing=align(x, reference, expected, symmetric_model() if not control else False)
    match=bool(pairing)
    if not control:
        match=match and diagram(files['dac4.sch'].decode('ascii'))==reference
    metrics=dict(drc_count=errors,extracted_nets=n,width_um=w,height_um=h)
    # A failed LVS is already a physical failure. Never simulate a mismatched circuit.
    ports=[]; valid=False
    if match:
        extra=tuple(name for name,_,_ in OBSERVE) if not control else ()
        extracted=read_subckt(pex,top,expected+extra,parasitics=True)
        ports,_,wire,caps=extracted
        metrics.update(wire_resistors=len(wire),capacitors=len(caps))
    if match and control:
        rc_matches(extracted,Counter(x),None)
        metrics['op_uv']=coupon_op(pex,ports,top)
        valid=n>0 and 0<metrics['op_uv']<1800000
    elif match:
        m,raw,performance=post_transient(pex,reference,n,observed=True)
        files['post.raw']=raw
        metrics.update(m)
        valid=all(v=='Pass' for v in performance.values())
    checks={k:('Pass' if v else 'Fail') for k,v in dict(drc=errors==0 and fits(w,h),
         lvs=match,pex_post_sim=valid and match).items()}
    files.update({'lvs.spice':lvs.encode(),'extracted_netlist.spice':pex.encode()})
    for k,v in checks.items():
        files[k+'.json']=encode(dict(check=k,result=v,top=top,post_status='evaluated' if match else 'not_run_lvs_failed',layout_sha256=digest(gds),physical_ports=physical_ports,metrics=metrics,
            lvs_sha256=digest(lvs.encode()),connection_mapping=pairing[0] if match else None,
            resistors_reversed=pairing[1] if match else None,
            post_sha256=digest(files['post.raw']) if 'post.raw' in files else None,
            extractor_only_pins=[v for v in ports if v not in physical_ports],
            schematic_sha256=digest(files['dac4.sch']) if not control else None,
            extracted_sha256=digest(pex.encode()),reference_sha256=digest(ref.encode())))
    art=review('I_top',files,metrics,checks)
    print(json.dumps(dict(schema='prism.integration-measurement/v1',node='I_top',recipe='dac4-physical/v1',
                          corners=['tt'],checks=checks,metrics=metrics,artifacts=art)))


if __name__=='__main__':
    main()
