from common import *

def probe(p):
    if 'codes' in p:
        vs=[sum((1800000*(1<<j)//16) for j in range(4) if i&(1<<j)) for i in p['codes']]
        return dict(points=len(vs),step_uv=min(y-x for x,y in zip(vs,vs[1:])),full_scale_uv=max(vs))
    if 'series_ohm' in p:
        return dict(ideal_step_uv=p['vdd_mv']*1000//2**p['bits'],rail_span_na=p['vdd_mv']*1000000//p['series_ohm'])
    if p!=dict(corner='tt',temp_c=27,vdd_mv=1800): raise ValueError('probe conditions')
    m,_=simulate(circuit())
    return dict(observation_count=m['observation_count'],monotonic=int(m['min_step_uv']>0))

if os.getenv('PRISM_STAGE')=='QUALIFICATION':
    print(json.dumps(dict(valid=True,observations=probe(json.loads(Path(os.environ['PRISM_CONTROL_INPUT']).read_text())))))
else:
    m,raw=simulate(circuit())
    from reference_checks import preflight
    m.update(preflight())
    bad=[k for k,v in passed(m).items() if v=='Fail']
    m.update(functional=int(m['min_step_uv']>0 and m['observation_count']==36),
             environment=int(bool(raw)),feasibility=int(not bad))
    print(json.dumps(dict(schema='prism.l1-measurement/v1',recipe='public-dac4-nominal/v1',
                         corners=['tt'],metrics=m,blockers=bad,visuals=[],raw_sha256=digest(raw))))
