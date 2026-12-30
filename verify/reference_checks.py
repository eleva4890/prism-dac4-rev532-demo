"""Pre-HG1 contrasts only. These never create candidate artifacts or close POST obligations."""
import os
from collections import Counter
from pathlib import Path
import re, resource, subprocess, tempfile
from common import base, check_limits, json, limits
from physical import (PORTS, design_devices, fits, geometry, grounded, post_transient,
                      rc_matches, read_subckt, require)
from schematic import diagram, LIB


def reject(call, message):
    try:
        call()
    except ValueError as e:
        if message not in str(e):
            raise
        return 1
    raise ValueError('undetected: '+message)


def overhang():
    import klayout.db as db
    # Center lines span 160 um. The rightmost PATH extends a further 2 um.
    with tempfile.TemporaryDirectory() as directory:
        gds=Path(directory)/'edge.gds'
        layout=db.Layout()
        layout.dbu=0.001
        traces=layout.create_cell('edge').shapes(layout.layer(68,20))
        traces.insert(db.Box(0,0,6000,186000))
        traces.insert(db.Path([db.Point(160000,0),db.Point(160000,186000)],4000))
        layout.write(str(gds))
        width,height=geometry(gds.read_bytes(),'edge')
        require((width,height)==(162,186) and not fits(width,height),'PATH width not included')
        env=dict(os.environ,PDK_ROOT=os.environ['PRISM_PDK_ROOT'],PDK='sky130A')
        env['MAGIC_ULIMIT_NOFILE']=str(min(1024,resource.getrlimit(resource.RLIMIT_NOFILE)[0]))
        src=Path(env['PDK_ROOT'])/'sky130A/libs.tech/magic/sky130A.magicrc'
        p=subprocess.run(['magic','-dnull','-noconsole','-rcfile',str(src)],cwd=directory,env=env,
                input=b'gds read edge.gds\nload edge\nselect top cell\ndrc check\ndrc catchup\nputs "edge_drc=[drc list count total]"\nquit -noprompt\n',
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=50)
        require(p.returncode==0 and not re.search(rb'(?im)^error:|invalid command name|can.t read |while executing',p.stdout)
                and re.findall(rb'edge_drc=(\d+)',p.stdout)==[b'0'],'metal control did not isolate the area violation')
        return dict(path_width_um=width,path_height_um=height,path_area_um2=width*height,path_drc_count=0)


def split_output(ref,resistance):
    # Known network, not a claim about a physical extraction.
    lines=[]
    for line in ref.splitlines():
        lines.append(line.replace(' ua0 ',' ua0.t0 ') if line.startswith('X') else line)
    return '\n'.join(lines[:-1]+[f'Rwire ua0 ua0.t0 {resistance}','Cwire ua0.t0 vgnd 250f',lines[-1]])+'\n'


def preflight():
    require(os.getenv('PRISM_STAGE')=='L1','calibration only')
    result=overhang()
    rules=json.loads(Path('governance/plan.json').read_text())['design_contract']['requirements']
    check_limits(rules,limits)
    result['one_sided_limit_rejected']=reject(lambda:check_limits(rules,dict(limits,max_path_na=limits['max_path_na']+1)),
                                             'inconsistent threshold')
    # Independent asymmetric two-inverter + four-resistor pin control.
    # The full nominal check below still covers the 29 published devices.
    pin_control=(LIB/'pin_control.sch').read_text()
    pin_reference=design_devices("""XPA a d0 vdd vdd sky130_fd_pr__pfet_01v8 L=0.15 W=2
XNA a d0 vgnd vgnd sky130_fd_pr__nfet_01v8 L=0.15 W=1
XPB b d1 vdd vdd sky130_fd_pr__pfet_01v8 L=0.15 W=4
XNB b d1 vgnd vgnd sky130_fd_pr__nfet_01v8 L=0.15 W=2
XRA a ua0 vgnd sky130_fd_pr__res_high_po_1p41 L=10
XRB b ua0 vgnd sky130_fd_pr__res_high_po_1p41 L=20
XRC d2 ua0 vgnd sky130_fd_pr__res_high_po_1p41 L=30
XRD d3 ua0 vgnd sky130_fd_pr__res_high_po_1p41 L=40""")
    require(diagram(pin_control)==pin_reference,'pin control mismatch')
    pin_fault=pin_control.replace('lab=d2}', 'lab=swap}').replace('lab=d3}', 'lab=d2}').replace('lab=swap}', 'lab=d3}')
    require(diagram(pin_fault)!=pin_reference,'pin control undetected input swap')
    result['pin_control_devices']=sum(pin_reference.values())
    source=(LIB/'nominal.sch').read_text()
    ref=(LIB/'dac4.lvs.spice').read_text()
    original=grounded(design_devices(base))
    _,devices,_,_=read_subckt(ref,'dac4',PORTS,parasitics=False)
    require(diagram(source)==original==Counter(devices) and len(devices)==29,'reference LVS')
    result['reference_devices']=len(devices)
    swapped=source.replace('lab=d0}', 'lab=swap}').replace('lab=d1}', 'lab=d0}').replace('lab=swap}', 'lab=d1}')
    require(diagram(swapped)!=original,'schematic port swap missed')
    result['schematic_swap_rejected']=1
    extra=ref.replace('.ends','Cextra ua0 vgnd 10p\n.ends')
    result['extra_lvs_cap_rejected']=reject(lambda:read_subckt(extra,'dac4',PORTS,parasitics=False),'extra device')
    floating=ref.replace('.ends','Rwire lonely island 5\nCwire island vgnd 250f\n.ends')
    result['disconnected_rc_rejected']=reject(lambda:rc_matches(
            read_subckt(floating,'dac4',PORTS,parasitics=True),original,'ua0'),'floating RC')
    good=split_output(ref,5)
    result['missing_pin_rejected']=reject(lambda:read_subckt(good.replace(' d0 ',' ',1),'dac4',PORTS,parasitics=True),'ports')
    result['missing_r_rejected']=reject(lambda:rc_matches(read_subckt(
            good.replace('Rwire ua0 ua0.t0 5\n',''),'dac4',PORTS,parasitics=True),original,'ua0'),'incomplete RC')
    result['missing_c_rejected']=reject(lambda:rc_matches(read_subckt(
            good.replace('Cwire ua0.t0 vgnd 250f\n',''),'dac4',PORTS,parasitics=True),original,'ua0'),'incomplete RC')
    result['directives_rejected']=sum(reject(lambda:read_subckt(good.replace('.ends',stmt+'\n.ends'),
            'dac4',PORTS,parasitics=True),'unknown command') for stmt in ('.control','.include unexpected','.temp 100','.lib unexpected tt'))
    for kind,resistance in [('nominal',5),('excess',300000)]:
        metrics,_,checks=post_transient(split_output(ref,resistance),original,1)
        failures={k for k,v in checks.items() if v=='Fail'}
        require(not failures if kind=='nominal' else 'max_abs_error_uv' in failures,'output resistance control')
        result['ref_'+kind+'_ohm']=resistance
        result['ref_'+kind+'_violations']=len(failures)
        result.update({'ref_'+kind+'_'+k:v for k,v in metrics.items()})
    return result
