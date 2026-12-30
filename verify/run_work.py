from common import *

if os.getenv('PRISM_STAGE')=='QUALIFICATION':
    p=json.loads(Path(os.environ['PRISM_CONTROL_INPUT']).read_text())
    try:
        m=reduce_samples(p['samples'],p['delta_uv'])
    except ValueError:
        print(json.dumps(dict(valid=False,observations={'missing':36-len(p['samples'])})))
    else:
        # Compare every valid calibration vector against the production comparator.
        m.update({'pass_'+k:int(v=='Pass') for k,v in passed(m).items()})
        print(json.dumps(dict(valid=True,observations=m)))
else:
    m,raw=simulate(circuit())
    checks=passed(m)
    # The full allocation is conservatively charged until geometry is checked at I_top.
    a=review('W_dac',{'dac4.raw':raw},m,checks)
    print(json.dumps(dict(schema='prism.work-measurement/v1',work='W_dac',recipe='dac4-tt/v1',
                          corners=['tt'],metrics=m,checks=checks,artifacts=a,
                          budget_usage=dict(area_um2=30000,idd_ua=math.ceil(m['max_static_na']/1000)))))
