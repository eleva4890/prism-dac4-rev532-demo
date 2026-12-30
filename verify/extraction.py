"""Run two independent reads of the same DAC4 stream. Never write back to GDS."""
import os
from pathlib import Path
import re
import resource
import subprocess
import tempfile

# Integer internal coordinates for the flat DAC4 specimen. Only the RC read
# sees these high-impedance observation points. Connectivity is verified again
# after extraction. A changed layout must still match all of these anchors.
OBSERVE=(('mid0',450,-4200),('mid1',3150,-4200),('mid2',5850,-4200),('mid3',8550,-4200),
         ('tap0',1080,4900),('tap1',3780,5080),('tap2',6480,5260),('term',10350,-4200))


def _magic(gds,top,commands,expected):
    if top not in ('dac4','unit40','unit30'):
        raise ValueError('unsupported extraction top')
    with tempfile.TemporaryDirectory() as t:
        d=Path(t)
        path=d/'input.gds'
        path.write_bytes(gds)
        path.chmod(0o400)
        pdk=Path(os.environ['PRISM_PDK_ROOT'])/'sky130A'
        env=dict(os.environ,PDK_ROOT=str(pdk.parent),PDK='sky130A',PDKPATH=str(pdk),HOME=t)
        env['MAGIC_ULIMIT_NOFILE']=str(min(1024,resource.getrlimit(resource.RLIMIT_NOFILE)[0]))
        source=pdk/'libs.tech/magic/sky130A.magicrc'
        script=f'gds read input.gds\nload {top}\nselect top cell\nexpand\nport makeall\n'
        result=subprocess.run(['magic','-dnull','-noconsole','-rcfile',str(source)],
            input=(script+commands+'\nquit -noprompt\n').encode(), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,timeout=70,env=env,cwd=t)
        log=result.stdout.decode(errors='replace')
        if (result.returncode or path.read_bytes()!=gds or
                re.search(r'(?im)^error:|invalid command name|can.t read |while executing|problems occurred|port index .*used',log)):
            raise ValueError('Magic failed or input stream changed')
        if not (d/expected).is_file():
            raise ValueError('Magic produced no extraction')
        return log,(d/expected).read_text(encoding='ascii')


def extract(gds,top):
    log,lvs=_magic(gds,top,"""drc check
drc catchup
puts "count=[drc list count total]"
extract all
ext2spice lvs
ext2spice -o schematic.spice""",'schematic.spice')
    counts=re.findall(r'^count=(\d+)$',log,re.M)
    if len(counts)!=1:
        raise ValueError('invalid Magic DRC output')
    rc='units internal\nsnap internal\n'
    if top=='dac4':
        for i,(pin,x,y) in enumerate(OBSERVE,8):
            rc+=f'box {x-5} {y-5} {x+5} {y+5}\nlabel {pin.upper()} center metal1\nport make {i}\n'
        rc+='extract all\nextresist threshold 0\nextresist minresist 10\nextresist mindelay 0\nextresist simplify on\n'
    else:
        rc+='extract all\next2sim labels on\next2sim\nextresist tolerance 0\n'
    rc+="""extresist all
ext2spice lvs
ext2spice subcircuit top on
ext2spice cthresh 0
ext2spice extresist on
ext2spice -o extracted.spice"""
    rlog,pex=_magic(gds,top,rc,'extracted.spice')
    nets=re.findall(r'Nets extracted:\s*(\d+)',rlog)
    if len(nets)!=1:
        raise ValueError('invalid Magic network count')
    return int(counts[0]),int(nets[0]),lvs,pex
