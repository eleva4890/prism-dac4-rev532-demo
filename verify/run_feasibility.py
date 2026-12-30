from common import *
m, raw=simulate(circuit())
ok=all(v=='Pass' for v in passed(m).values())
sha=digest(raw)
bounds=[]
for i,(k,lim) in enumerate(sorted(limits.items()),1):
    v=m[k]
    lower=k.startswith('min')
    margin=(v-lim) if lower else (lim-v)
    unit='nA' if k.endswith('_na') else 'µV'
    bounds.append(dict(id='MUST-%02d'%i,block='W_dac',parameter=k,direction='min' if lower else 'max',
        hard_limit_scaled=lim,predicted_worst_scaled=v,scale=1,hard_limit_text=str(lim),predicted_worst_text=str(v),unit=unit,
        worst_condition='TT 1.8 V 27 ℃、全保存点' if k=='max_path_na' else 'TT 1.8 V 27 ℃、各コード40/48 µs',
        margin_ppm=margin*1000000//lim,margin_text=f'{margin:+d} {unit}',passed=(margin>=0)))
def envelope(cap,used,unit):
    return dict(unit=unit,total_cap=cap,estimated_used=used,reserve_amount=cap-used,reserve_permille=(cap-used)*1000//cap)
report=dict(schema='prism.feasibility-study/v1',recipe='dac4-sky130a-nominal/v1',verdict='FEASIBLE_WITH_CONSTRAINTS' if ok else 'INFEASIBLE',
    selected_option_id='R2R' if ok else '',single_option_justification='公開DAC4の再現が目的で、回路方式は指定済み。',
    options_evaluated=[dict(option_id='R2R',title='4ビット R–2R と二段 CMOS バッファ',status='SELECTED' if ok else 'RULED_OUT',
        dag_wave_summary='W_dac 完了後に I_top で DRC、LVS、配線RCを含む再測定',
        key_metrics=f"最小ステップ {m['min_step_uv']} µV、最大出力誤差 {m['max_abs_error_uv']} µV、静止電流 {m['max_static_na']} nA",
        verdict_reason='TT回路シミュレーションのみ。最終GDS、配線寄生、製造ばらつきは未評価。')],
    analytical_bounds=bounds,pdk_probes=[dict(probe_id='DC-TRAN',tool='ngspice',corners=['tt'],passed=ok,
        summary='SKY130A 二段CMOS・高抵抗ポリ。18区間×2点と経路電流の全保存点。',raw_sha256=sha)],
    budget_envelope=dict(area_um2=envelope(36225,14000,'µm²'),idd_ua=envelope(625,math.ceil(m['max_static_na']/1000),'µA')),
    bottlenecks=['面積14,000 µm²は配置前の見積もり。最終GDSで確認する。','ドライバ抵抗、配線RC、ラダーの比誤差。公称条件以外は保証しない。'],raw_sha256=sha)
if not ok:
    b=next(x for x in bounds if not x['passed'])
    report['counterexample']=dict(violated_spec_id=b['id'],summary=b['parameter'],measured_vs_limit=b['predicted_worst_text']+' / '+b['hard_limit_text'],recommended_relaxations=[])
print(json.dumps(report))
