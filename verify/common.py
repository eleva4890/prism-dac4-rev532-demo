"""Shared waveform measurement of the synthetic public DAC4 reference."""
import bisect
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile


base = Path("verify/dac4.spice").read_text(encoding="ascii")
cell = Path("workspace/cells/W_dac")
limits = json.loads(Path("governance/contract.json").read_text())["must"]["W_dac"]
def digest(data):
    return hashlib.sha256(data).hexdigest()

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()

def circuit():
    order=json.loads((cell/'design.json').read_text())['bit_order']
    if sorted(order)!=list(range(4)) or any(type(i)!=int for i in order):
        raise ValueError('invalid gate wiring')
    deck=base
    for i,j in enumerate(order):
        key=f' bar{i} d{i} '
        if deck.count(key)!=2:
            raise ValueError('input pair missing')
        deck=deck.replace(key, f' bar{i} d{j} ')
    return deck

def reduce_samples(samples,delta_uv):
    values={}
    errors=[]
    currents=[]
    for i,d,uv,na in samples:
        if (i,d) in values or not (0<=i<18 and d in (40,48)) or na<0:
            raise ValueError('invalid sample')
        values[i,d]=uv
        errors.append(abs(uv-112500*([*range(16),0,15][i])))
        currents.append(na)
    if len(values)!=36 or not delta_uv:
        raise ValueError('incomplete waveform')
    return dict(observation_count=len(values),
                min_step_uv=min(values[i,d]-values[i-1,d] for i in range(1,16) for d in (40,48)),
                max_abs_error_uv=max(errors),
                max_hold_change_uv=max(abs(values[i,48]-values[i,40]) for i in range(18)),
                max_static_na=max(currents),max_path_na=round(max(map(abs,delta_uv))*1000/500))

def simulate(deck):
    lib = Path(os.environ["PRISM_PDK_ROOT"], os.environ["PRISM_PDK_ID"], "libs.tech/ngspice/sky130.lib.spice")
    if not lib.is_file() or deck.count("@SKY@") != 1:
        raise ValueError("Missing fixed SKY130A library or ambiguous model input")
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        cir = Path(tmp, "dac4.cir")
        raw = Path(tmp, "dac4.raw")
        cir.write_text("* Public DAC4 nominal transient\n" + deck.replace("@SKY@", "'" + str(lib) + "'"))
        proc = subprocess.run(["ngspice", "-b", "-r", str(raw), str(cir)], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=80)
        if proc.returncode or not raw.exists() or b"error:" in proc.stdout.lower():
            raise ValueError("ngspice did not complete a valid transient")
        data = raw.read_bytes()
    header, sep, payload = data.partition(b"Binary:\n")
    if not sep or b"Plotname: Transient Analysis\n" not in header or b"Flags: real\n" not in header:
        raise ValueError("Expected one real transient")
    head, fields = header.decode("ascii").split("Variables:\n")
    keys = [line.split()[1].lower() for line in fields.splitlines() if line.strip()]
    if len(keys) != len(set(keys)) or set(keys) != {"time", "v(vdd)", "v(d0)", "v(d1)", "v(d2)", "v(d3)", "v(ua0)", "v(out)", "i(vrail)"}:
        raise ValueError("Signal mismatch")
    points = int(head.split("No. Points:")[1].splitlines()[0])
    rows = list(struct.iter_unpack("<" + "d"*len(keys), payload))
    if len(rows) != points or not all(math.isfinite(x) for row in rows for x in row):
        raise ValueError("Invalid point count or data")
    wave = dict(zip(keys, zip(*rows)))
    ts = wave["time"]
    if ts[0] != 0 or abs(ts[-1] - 900e-6) > 1e-12 or any(not 0 < b-a <= 5.001e-7 for a,b in zip(ts,ts[1:])):
        raise ValueError("Incomplete time range")
    if any(round(v*1e6) != 1800000 for v in wave["v(vdd)"]):
        raise ValueError("Unexpected supply")

    def sample(net,t):
        i = bisect.bisect_left(ts,t)
        v = wave[net]
        return v[i-1] + (v[i]-v[i-1]) * ((t-ts[i-1]) / (ts[i]-ts[i-1]))

    samples=[]
    for i,code in enumerate([*range(16),0,15]):
        for d in (40,48):
            t=(i*50+d)*1e-6
            if any(round(sample(f"v(d{b})",t)*1e6)!=1800000*((code>>b)&1) for b in range(4)):
                raise ValueError("Input code mismatch")
            samples.append([i,d,round(sample("v(out)",t)*1e6),round(abs(sample("i(vrail)",t))*1e9)])
    deltas=[(x-y)*1e6 for x,y in zip(wave["v(ua0)"],wave["v(out)"])]
    return reduce_samples(samples,deltas),data

def check_limits(rules, bounds):
    directions={'max_abs_error_uv':'max','max_hold_change_uv':'max','max_path_na':'max',
                'max_static_na':'max','min_step_uv':'min'}
    rows=[r for r in rules.values() if r['node']=='W_dac']
    if len(rows)!=len(bounds) or set(bounds)!=set(directions) or {r['metric'] for r in rows}!=set(bounds):
        raise ValueError('inconsistent measured quantities')
    for r in rows:
        k=r['metric']
        if (r['check'],r['direction'],r['limit_scaled'],r['scale'],r['unit'])!=(k,directions[k],bounds[k],1,''):
            raise ValueError('inconsistent threshold or units: '+k)

def passed(m):
    check_limits(json.loads(Path('governance/plan.json').read_text())['design_contract']['requirements'],limits)
    return {k:('Pass' if (m[k]>=v if k.startswith('min') else m[k]<=v) else 'Fail')
            for k,v in limits.items()}

def review(node,files,metrics,checks):
    if not os.getenv('PRISM_ARTIFACTS_DIR'):
        return {}
    doc=dict(schema='prism.review-measurements/v1',node=node,
             frozen_commit=os.environ['PRISM_FROZEN_COMMIT'],candidate_commit=os.environ['PRISM_CANDIDATE_COMMIT'],
             plan_sha256=os.environ['PRISM_EFFECTIVE_PLAN_SHA256'],oracle_tree_sha256=os.environ['PRISM_ORACLE_TREE_SHA256'],
             requirements={},closures=[])
    contract=json.loads(Path('governance/plan.json').read_text())['design_contract']
    for rid,r in contract['requirements'].items():
        if r['node']==node:
            doc['requirements'][rid]={'TT':dict(point={'corner':'tt','mv':1800,'temp_c':27},valid=True,
                 contract_sha256=digest(encode(r)),value=metrics[r['metric']],idealizations=r['idealizations'],
                 file=r['evidence'],sha256=digest(files[r['evidence']]))}
    for item in contract['obligations']:
        if item['node']!=node: continue
        item=dict(item,obligation_id='contract:'+item['id'])
        sha=digest(encode(item))
        key=item['check']
        # Each criterion is evaluated on its own frozen evidence file.
        proof=json.loads(files[item['evidence']])
        if proof['check'] != key or proof['result'] != checks[key] or not proof.get('layout_sha256'):
            raise ValueError('obligation evidence differs from parent check')
        measurements=proof['metrics']
        if (item['id'], key, item['evidence']) == ('POST-drc','drc','drc.json'):
            from physical import fits
            satisfied=measurements['drc_count']==0 and fits(measurements['width_um'],measurements['height_um'])
        elif (item['id'], key, item['evidence']) == ('POST-lvs','lvs','lvs.json'):
            satisfied=bool(proof['schematic_sha256'] and proof['lvs_sha256'] and proof['connection_mapping']
                           and set(proof['physical_ports']) == {'vdd','vgnd','ua0','d0','d1','d2','d3'})
        elif (item['id'], key, item['evidence']) == ('POST-pex_post_sim','pex_post_sim','pex_post_sim.json'):
            satisfied=(proof['post_status']=='evaluated' and proof['extracted_sha256']==digest(files['extracted_netlist.spice'])
                       and proof['post_sha256']==digest(files['post.raw']) and measurements['observation_count']==36
                       and measurements['wire_resistors']>0 and measurements['capacitors']>0
                       and all(state=='Pass' for state in passed(measurements).values()))
        else:
            raise ValueError('unsupported DAC4 verification obligation')
        status='Pass' if satisfied and checks[key]=='Pass' else 'Fail'
        checks['closure:'+sha]=status
        doc['closures'].append(dict(obligation_id=item['obligation_id'],obligation_sha256=sha,check=key,
            plan_sha256=doc['plan_sha256'],oracle_tree_sha256=doc['oracle_tree_sha256'],
            result=status,evidence=item['evidence'],sha256=digest(files[item['evidence']])))
    files['prism_review.json']=encode(doc)
    for name,content in files.items():
        Path(os.environ['PRISM_ARTIFACTS_DIR'],name).write_bytes(content)
    return {k:digest(v) for k,v in files.items()}
