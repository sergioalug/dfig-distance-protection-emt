"""Reprocesses existing CSV files, without PowerFactory and without altering the original outputs."""
from pathlib import Path
import argparse, csv, gzip, hashlib, json, platform, sys, time
import numpy as np
import pandas as pd
import scipy
from core import directions, summarize

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import labels


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def load_legacy(base):
    base = Path(base)
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))
    p=base/'analyze_event_matrix.py'
    ns={'__file__':str(p),'__name__':'validacion_definiciones'}
    argv=sys.argv
    try:
        sys.argv=[str(p)]
        source=p.read_text(encoding='utf-8')
        marker='# ----------------------------------------------------------------------------- principal'
        if marker not in source: raise ValueError('Missing safe import marker')
        exec(compile(source.split(marker)[0],str(p),'exec'),ns)
    finally: sys.argv=argv
    return ns


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--base',type=Path,default=Path(r'D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9'))
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--limit',type=int,default=0,help='cases per network; 0=all')
    ap.add_argument('--relays',nargs='*',default=None)
    ap.add_argument('--shard',type=int,default=0)
    ap.add_argument('--shards',type=int,default=1)
    a=ap.parse_args()
    if a.shards<1 or not 0<=a.shard<a.shards:raise ValueError('Invalid shard')
    a.out.mkdir(parents=True,exist_ok=False)
    ns=load_legacy(a.base)
    relays=a.relays or list(ns['RELES2'])
    fs=ns['F']*ns['N_RELE']; modes=['legacy','bounded','instant']
    sources=[a.base/'analyze_event_matrix.py',a.base/'reference_relay.py',Path(__file__),Path(__file__).with_name('core.py')]
    hashes={str(p):digest(p) for p in sources}
    snap=a.out/'codigo';snap.mkdir()
    for p in sources: (snap/p.name).write_bytes(p.read_bytes())
    manifest=dict(status='running',python=sys.version,numpy=np.__version__,pandas=pd.__version__,scipy=scipy.__version__,
        platform=platform.platform(),source_sha256=hashes,relays=relays,modes=modes,
        configuration=dict(fs=fs,timers=ns['T_ZONA'],qualify=ns['N_CONS'],memory_cycles=3,
          voltage_floor_relative=0.10,current_floor_kA=ns['I_MIN_KA'],
          loop_selection='fault label oracle; all loops outside fault',
          window_reset=True,psb='unchanged legacy; no fault unblocking',
          bounded_and_instant='diagnostic only, not validated commercial relay'),limit=a.limit,shard=a.shard,shards=a.shards)
    mp=a.out/'manifest.json'
    mp.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    networks=[('BASE',a.base/'campaign_base'),('WEAK_GRID',a.base/'campaign_networks/WEAK_GRID'),('G1_DISPLACED',a.base/'campaign_networks/G1_DISPLACED')]
    start=time.monotonic(); counts={}; filehashes=[]; rowcount=0
    with gzip.open(a.out/'elements.csv.gz','wt',encoding='utf-8',newline='') as fh:
        writer=None
        for net,folder in networks:
            has_index = any((folder / name).is_file() for name in ('case_index.csv', 'indice_matriz.csv'))
            if not has_index:
                legacy_net = 'matriz_z3_ninebus' if net == 'BASE' else f'matriz_z3_ninebus_red/{"RED_DEBIL" if net == "WEAK_GRID" else "DESPLAZA"}'
                if (a.base / legacy_net).exists():
                    folder = a.base / legacy_net
            index=labels.find(folder, 'case_index.csv', 'indice_matriz.csv')
            filehashes.append(dict(red=net,archivo=str(index),sha256=digest(index)))
            idx=labels.read_index(folder)
            prof_col = 'profile' if 'profile' in idx.columns else ('perfil' if 'perfil' in idx.columns else None)
            if prof_col: idx=idx[idx[prof_col]!='TEST']
            fcol = 'file' if 'file' in idx.columns else 'archivo'
            idx=idx.drop_duplicates(fcol,keep='last')
            for o, n in [('archivo', 'file'), ('id', 'case_id'), ('familia', 'family'),
                         ('variante', 'source_variant'), ('viento_ms', 'wind_speed_ms'),
                         ('n_ciclo', 'samples_per_cycle')]:
                if n in idx.columns and o not in idx.columns: idx[o] = idx[n]
                elif o in idx.columns and n not in idx.columns: idx[n] = idx[o]
            if a.limit: idx=idx.head(a.limit)
            idx=idx.iloc[a.shard::a.shards]
            counts[net]=0
            for _,r in idx.iterrows():
                p=folder/r['file']
                if not p.exists():
                    p=folder/labels.translate_path(r['file'], target="es")
                filehashes.append(dict(red=net,archivo=r['file'],sha256=digest(p)))
                wanted={'t_s','t_cycles','t_ciclos','G1_ang','G2_ang','G3_ang','G1_speed','G2_speed','G3_speed','SYNC_speed'}
                for rele in relays:
                    v,i,*_=ns['RELES2'][rele]
                    wanted.update(f'{prefix}_{ph}' for prefix in [v,i] for ph in 'abc')
                D=pd.read_csv(p,usecols=lambda c:c in wanted)
                nc=int(r['samples_per_cycle'])
                if nc%ns['N_RELE']: raise ValueError(f'Invalid decimation {p}')
                tcol = labels.waveform_time_column(D)
                t=D[tcol].values[::nc//ns['N_RELE']]
                if not np.allclose(np.diff(t),1/ns['N_RELE'],atol=2e-5): raise ValueError(f'Nonuniform time {p}')
                windows=ns['ventanas_de'](r,float(t[-1])+1e-9)
                state,delta=ns['estabilidad_de'](D)
                cache={}
                meta=dict(network_variant=net,file=r['file'],case_id=r['case_id'],family=r['family'],source_variant=r['source_variant'],wind_speed_ms=r['wind_speed_ms'],
                          stability=state,max_rotor_angle_separation_deg=delta)
                for rele in relays:
                    if (r['source_variant']=='NO_FARM' or r['source_variant']=='SIN_PARQUE') and rele in ns['SIN_REL_SIN_PARQUE']: continue
                    z,z1,lz,angle=ns['lazos_rele'](D,nc,rele,cache)
                    block,_,_=ns['bloqueo_psb'](z1,rele,round(ns['PSB_DT_CICLOS']*ns['N_RELE']))
                    for wi,(name,ta,tb,loops,onset,fault) in enumerate(windows):
                        if ta is None or tb is None or tb<=ta: continue
                        sel=np.flatnonzero((t>=ta)&(t<tb))
                        if not len(sel):continue
                        loops=loops or list(z)
                        memories={e:ns['memoria_v'](lz[e][0],int(np.argmax(t>=onset))) if onset is not None else lz[e][0] for e in loops}
                        geom={k:np.array([ns['dentro'](ns['POLY'][rele][k],np.where(np.isfinite(z[e][sel]),z[e][sel],1e9+0j)) & np.isfinite(z[e][sel]) for e in loops]) for k in (1,2,3)}
                        for mode in modes:
                            flags=[directions(*lz[e],memories[e],angle,t,onset,mode,current_floor=ns['I_MIN_KA'],samples_per_cycle=ns['N_RELE']) for e in loops]
                            forward=np.array([x[0][sel] for x in flags]); valid=np.array([x[1][sel] for x in flags])
                            for k in (1,2,3):
                                s=summarize(geom[k],forward,valid,block[sel] if k in ns['PSB_BLOQUEA'] else np.zeros(len(sel),bool),fs,ns['T_ZONA'][k],ns['N_CONS'])
                                for suffix in ('plain','psb'):
                                    for timer in ('union','loop'):
                                        key=f'{suffix}_{timer}_first';j=s.pop(key)
                                        s[f'{key}_ms']=float(t[sel[j]]/ns['F']*1000) if j is not None else ''
                                row=dict(meta,relay=rele,window=name,window_id=wi,t_start_ms=ta/ns['F']*1000,t_end_ms=tb/ns['F']*1000,
                                    geometric_zone=ns.get('geometric_zone', ns.get('zona_geom'))(rele,fault) if name in ('fault','fault_initiator','falla','falla_ini') else '',
                                    mode=mode,zone=k,**s)
                                if writer is None: writer=csv.DictWriter(fh,fieldnames=list(row));writer.writeheader()
                                writer.writerow(row);rowcount+=1
                counts[net]+=1
                if counts[net]%100==0: print(net,counts[net],'/',len(idx),'elapsed',round(time.monotonic()-start),'s',flush=True)
            print(net,'DONE',counts[net],flush=True)
    pd.DataFrame(filehashes).to_csv(a.out/'input_fingerprints.csv',index=False)
    if any(digest(Path(p))!=h for p,h in hashes.items()): raise RuntimeError('Source changed during run')
    manifest.update(status='complete',cases=counts,rows=rowcount,seconds=time.monotonic()-start,
                    output_sha256=digest(a.out/'elements.csv.gz'))
    mp.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps(manifest['cases']),rowcount,'rows',flush=True)


if __name__=='__main__': main()
