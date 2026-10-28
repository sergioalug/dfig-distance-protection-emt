"""Reprocesses existing CSV files, without PowerFactory and without altering the original outputs."""
from pathlib import Path
import argparse, csv, gzip, hashlib, json, platform, sys, time
import numpy as np
import pandas as pd
import scipy
from core import directions, summarize


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def load_legacy(base):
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
    mp=a.out/'manifiesto.json'
    mp.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    networks=[('BASE',a.base/'matriz_z3_ninebus'),('RED_DEBIL',a.base/'matriz_z3_ninebus_red/RED_DEBIL'),('DESPLAZA',a.base/'matriz_z3_ninebus_red/DESPLAZA')]
    start=time.monotonic(); counts={}; filehashes=[]; rowcount=0
    with gzip.open(a.out/'elementos.csv.gz','wt',encoding='utf-8',newline='') as fh:
        writer=None
        for net,folder in networks:
            index=folder/'indice_matriz.csv'
            filehashes.append(dict(red=net,archivo=str(index),sha256=digest(index)))
            idx=pd.read_csv(index)
            idx=idx[idx.perfil!='PRUEBA'].drop_duplicates('archivo',keep='last')
            if a.limit: idx=idx.head(a.limit)
            idx=idx.iloc[a.shard::a.shards]
            counts[net]=0
            for _,r in idx.iterrows():
                p=folder/r.archivo
                filehashes.append(dict(red=net,archivo=r.archivo,sha256=digest(p)))
                wanted={'t_s','t_ciclos','G1_ang','G2_ang','G3_ang','G1_speed','G2_speed','G3_speed','SYNC_speed'}
                for rele in relays:
                    v,i,*_=ns['RELES2'][rele]
                    wanted.update(f'{prefix}_{ph}' for prefix in [v,i] for ph in 'abc')
                D=pd.read_csv(p,usecols=lambda c:c in wanted)
                nc=int(r.n_ciclo)
                if nc%ns['N_RELE']: raise ValueError(f'Invalid decimation {p}')
                t=D.t_ciclos.values[::nc//ns['N_RELE']]
                if not np.allclose(np.diff(t),1/ns['N_RELE'],atol=2e-5): raise ValueError(f'Nonuniform time {p}')
                windows=ns['ventanas_de'](r,float(t[-1])+1e-9)
                state,delta=ns['estabilidad_de'](D)
                cache={}
                meta=dict(red=net,archivo=r.archivo,id=r.id,familia=r.familia,variante=r.variante,viento_ms=r.viento_ms,
                          estabilidad=state,dang_max=delta)
                for rele in relays:
                    if r.variante=='SIN_PARQUE' and rele in ns['SIN_REL_SIN_PARQUE']: continue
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
                                row=dict(meta,rele=rele,ventana=name,window_id=wi,t_ini_ms=ta/ns['F']*1000,t_fin_ms=tb/ns['F']*1000,
                                    zona_geom=ns['zona_geom'](rele,fault) if name in ('falla','falla_ini') else '',
                                    mode=mode,zone=k,**s)
                                if writer is None: writer=csv.DictWriter(fh,fieldnames=list(row));writer.writeheader()
                                writer.writerow(row);rowcount+=1
                counts[net]+=1
                if counts[net]%100==0: print(net,counts[net],'/',len(idx),'elapsed',round(time.monotonic()-start),'s',flush=True)
            print(net,'DONE',counts[net],flush=True)
    pd.DataFrame(filehashes).to_csv(a.out/'huellas_entradas.csv',index=False)
    if any(digest(Path(p))!=h for p,h in hashes.items()): raise RuntimeError('Source changed during run')
    manifest.update(status='complete',cases=counts,rows=rowcount,seconds=time.monotonic()-start,
                    output_sha256=digest(a.out/'elementos.csv.gz'))
    mp.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps(manifest['cases']),rowcount,'rows',flush=True)


if __name__=='__main__': main()
