"""Reproducible tables of the reprocessing; comparison with the original dwell times."""
from pathlib import Path
import argparse, json, sys
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import labels


def main():
    ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);a=ap.parse_args()
    manifest=json.loads((a.out/'manifest.json').read_text())
    if manifest['status']!='complete':raise ValueError('Reprocessing not complete')
    base=Path(r'D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9')
    old=[]
    for net,folder in [('BASE',base/'relay_results_base'),('WEAK_GRID',base/'relay_results_networks/WEAK_GRID'),('G1_DISPLACED',base/'relay_results_networks/G1_DISPLACED')]:
        wf = labels.find(folder, 'windows.csv', 'ventanas.csv')
        if not wf.exists():
            # Check legacy folder
            legacy_folder = base / ('rx_matriz_z3' if net == 'BASE' else f'rx_matriz_z3_ninebus_red/{"RED_DEBIL" if "WEAK" in str(folder) else "DESPLAZA"}')
            wf = labels.find(legacy_folder, 'windows.csv', 'ventanas.csv')
        d=pd.read_csv(wf)
        d=labels.normalize(d)
        for o, n in [('archivo', 'file'), ('rele', 'relay'), ('ventana', 'window')]:
            if n in d.columns and o not in d.columns: d[o] = d[n]
            elif o in d.columns and n not in d.columns: d[n] = d[o]
        for col_alt in [('t_max_z3_s', 't_max_Z3_s'), ('t_max_z2_s', 't_max_Z2_s')]:
            if col_alt[0] in d.columns and col_alt[1] not in d.columns: d[col_alt[1]] = d[col_alt[0]]
            elif col_alt[1] in d.columns and col_alt[0] not in d.columns: d[col_alt[0]] = d[col_alt[1]]
        d['red']=net;old.append(d)
    old=pd.concat(old).drop_duplicates(['red','archivo','rele','ventana'],keep='last')
    summaries=[];z3=[];parity=[];first=[]
    groups=['red','rele','source_variant','family','ventana','mode','zone','geometric_zone']
    for d in pd.read_csv(a.out/'elements.csv.gz',chunksize=60000):
        d=labels.normalize(d)
        for o, n in [('red', 'network_variant'), ('archivo', 'file'), ('rele', 'relay'),
                     ('ventana', 'window'), ('id', 'case_id'), ('zona_geom', 'geometric_zone')]:
            if n in d.columns and o not in d.columns: d[o] = d[n]
            elif o in d.columns and n not in d.columns: d[n] = d[o]
        for psb in ('plain','psb'):
            for timer in ('union','loop'):
                col=f'{psb}_{timer}_first_ms';d[f'{psb}_{timer}_vence']=d[col].notna().astype(int)
        d['n']=1
        nums=['n']+[f'{p}_{t}_vence' for p in ('plain','psb') for t in ('union','loop')]
        summaries.append(d.groupby(groups,dropna=False)[nums].sum().reset_index())
        if (d.zone==3).any():z3.append(d[d.zone==3].copy())
        legacy=d[(d['mode']=='legacy') & d.zone.isin([2,3])]
        if len(legacy):
            j=legacy.merge(old,on=['red','archivo','rele','ventana'],how='left',validate='many_to_one',indicator=True)
            j['old_max']=np.where(j.zone==3,j.t_max_Z3_s,j.t_max_Z2_s)
            j['error_s']=j.plain_union_max_s-j.old_max
            parity.append(j[['red','archivo','rele','ventana','zone','plain_union_max_s','old_max','error_s','_merge']])
        # First order per entire record is derived separately; never used as zone expiry.
        cols=['red','archivo','rele','id','source_variant','wind_speed_ms','family','mode','zone','ventana']
        for psb in ('plain','psb'):
            for timer in ('union','loop'):
                col=f'{psb}_{timer}_first_ms'
                g=d[d[col].notna()][cols+[col]].rename(columns={col:'t_ms'})
                g['psb']=psb;g['timer']=timer;first.append(g)
    S=pd.concat(summaries).groupby(groups,dropna=False)[nums].sum().reset_index()
    S.to_csv(a.out/'element_summary.csv',index=False)
    P=pd.concat(parity);P.to_csv(a.out/'dwell_parity.csv.gz',index=False)
    Z=pd.concat(z3);Z.to_csv(a.out/'zone3.csv.gz',index=False)
    F=pd.concat(first);keys=['red','archivo','rele','mode','psb','timer']
    F=F.sort_values(['t_ms','zone'],kind='stable').drop_duplicates(keys)
    F.to_csv(a.out/'global_first_trip.csv.gz',index=False)
    target=Z[(Z.zona_geom==3)&(Z.ventana=='falla')&Z.familia.isin(['F2_SUSTAINED_ZONE3_FAULT','F7_FAULT_DURING_STRESS'])]
    key=['red','id','wind_speed_ms','rele','mode','family']
    pairs=target[target.variante=='DFIG'].merge(target[target.variante=='SYNC_EQ'],on=key,suffixes=('_DFIG','_SYNC'),validate='one_to_one')
    pairs['ambos_estables']=(pairs.estabilidad_DFIG=='stable')&(pairs.estabilidad_SYNC=='stable')
    pairs.to_csv(a.out/'z3_pairs.csv.gz',index=False)
    tables=[]
    for stable in (False,True):
        x=pairs[pairs.ambos_estables] if stable else pairs
        for (net,relay,mode),g in x.groupby(['red','rele','mode']):
            for psb in ('plain','psb'):
                for timer in ('union','loop'):
                    c=f'{psb}_{timer}_vence'
                    tables.append(dict(red=net,rele=relay,mode=mode,solo_ambos_estables=stable,psb=psb,timer=timer,
                        pares=len(g),DFIG=int(g[c+'_DFIG'].sum()),SYNC_EQ=int(g[c+'_SYNC'].sum()),
                        discordantes=int((g[c+'_DFIG']!=g[c+'_SYNC']).sum())))
    T=pd.DataFrame(tables,columns=['red','rele','mode','only_both_stable','psb','timer','pairs','DFIG','SYNC_EQ','discordant']);T.to_csv(a.out/'z3_comparison.csv',index=False)
    checks=dict(rows=manifest['rows'],cases=manifest['cases'],parity_rows=len(P),
        missing_old=int((P['_merge']!='both').sum()),max_abs_error_s=float(P.error_s.abs().max()),
        outside_rounding=int((P.error_s.abs()>0.000501).sum()),
        pairs=len(pairs),first_orders=len(F))
    (a.out/'check.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
    print(json.dumps(checks,indent=2))
    if len(T):print(T[(T.rele=="DR2'9") & ~T.solo_ambos_estables & (T.psb=='plain')].to_string(index=False))


if __name__=='__main__':main()
