from pathlib import Path
import argparse
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from reprocess import load_legacy
from core import directions,runs


def elapsed(mask,fs):
    out=np.zeros(len(mask))
    for a,b in zip(*runs(mask)):out[a:b]=np.arange(1,b-a+1)/fs
    return out


def main():
    ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);a=ap.parse_args()
    base=Path(r'D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9')
    ns=load_legacy(base);folder=base/'matriz_z3_ninebus';idx=pd.read_csv(folder/'indice_matriz.csv')
    idx=idx[idx.perfil!='PRUEBA'].drop_duplicates('archivo',keep='last')
    case='F2_L89_50_bc_R0p01';relay="DR2'9";fs=ns['F']*ns['N_RELE']
    fig,axs=plt.subplots(4,2,figsize=(12,13));summary=[]
    for col,var in enumerate(['DFIG','SYNC_EQ']):
        r=idx[(idx.id==case)&(idx.variante==var)&(idx.viento_ms==11)].iloc[0]
        D=pd.read_csv(folder/r.archivo);nc=int(r.n_ciclo);t=D.t_ciclos.values[::nc//ns['N_RELE']]
        z,z1,lz,angle=ns['lazos_rele'](D,nc,relay,{})
        v,i=lz['BC'];mem=ns['memoria_v'](v,int(np.argmax(t>=0)))
        selected=(t>=0)&(t<60);sec=t/ns['F'];zz=z['BC']
        geom=ns['dentro'](ns['POLY'][relay][3],np.where(np.isfinite(zz),zz,1e9+0j))&np.isfinite(zz)&selected
        block,_,_=ns['bloqueo_psb'](z1,relay,96)
        ax=axs[0,col]
        for zone,color in [(1,'#999999'),(2,'#aaaaaa'),(3,'#333333')]:
            p=ns['POLY'][relay][zone];p=np.vstack([p,p[0]])
            ax.plot(p[:,0],p[:,1],color=color,label=f'Z{zone}',lw=1)
        display=selected&np.isfinite(zz)&(t>=1)
        sc=ax.scatter(zz[display].real,zz[display].imag,c=sec[display],s=3,cmap='viridis',vmin=0,vmax=1.2)
        fig.colorbar(sc,ax=ax,label='s from fault')
        allx=np.r_[zz[display].real,ns['POLY'][relay][3][:,0]]
        ally=np.r_[zz[display].imag,ns['POLY'][relay][3][:,1]]
        lo,hi=np.percentile(allx,[1,99]);ax.set_xlim(min(0,lo)-10,hi+15)
        lo,hi=np.percentile(ally,[1,99]);ax.set_ylim(min(0,lo)-10,hi+15)
        ax.set(title=var+' | R-X (extreme points clipped)',xlabel='Primary R [ohm]',ylabel='Primary X [ohm]');ax.legend(fontsize=7)
        traces=dict(t_s=sec,R=zz.real,X=zz.imag,geometry_z3=geom,psb=block)
        for mode,color,label in [('legacy','#aa3344','Original'),('bounded','#006d77','3-cycle memory + supervision')]:
            forward,valid,score=directions(v,i,mem,angle,t,0,mode)
            active=geom&forward
            axs[1,col].plot(sec[selected],score[selected],color=color,label=label)
            axs[2,col].plot(sec[selected],elapsed(active,fs)[selected],color=color,label=label)
            axs[2,col].plot(sec[selected],elapsed(active&~block,fs)[selected],color=color,ls=':',alpha=.7)
            traces.update({f'{mode}_direction':forward,f'{mode}_valid':valid,f'{mode}_score':score,f'{mode}_timer_s':elapsed(active,fs)})
        axs[1,col].axhline(0,color='black',lw=.7);axs[1,col].set(ylabel='Directional comparator',xlabel='s from fault');axs[1,col].legend(fontsize=8)
        axs[2,col].axhline(1.005,color='black',ls='--',label='1608 samples')
        axs[2,col].set(ylabel='Continuous dwell time [s]',xlabel='s from fault');axs[2,col].legend(fontsize=8)
        # Current flowing from bus9 towards the midpoint fault on line8-9.
        iadj=ns['fasor'](D.I9_89_b.values,nc)-ns['fasor'](D.I9_89_c.values,nc)
        with np.errstate(all='ignore'):
            K=iadj/i;Zc=ns['ZL']["2'-9"][0]+K*0.5*ns['ZL']['8-9'][0]
            Zmag=ns['ZL']["2'-9"][0]+abs(K)*0.5*ns['ZL']['8-9'][0]
        m=selected&(t>=2)&np.isfinite(zz)&np.isfinite(Zc)&(abs(i)>.02)
        axs[3,col].plot(sec[m],abs(zz[m]-Zc[m]),label='Residual with complex K')
        axs[3,col].plot(sec[m],abs(zz[m]-Zmag[m]),label='Residual using |K|')
        axs[3,col].set(ylabel='|Z measured − Z estimated| [ohm]',xlabel='s from fault');axs[3,col].legend(fontsize=8)
        traces.update(K_real=K.real,K_imag=K.imag,Z_K_real=Zc.real,Z_K_imag=Zc.imag)
        pd.DataFrame(traces).to_csv(a.out/f'traza_{var}.csv',index=False)
        summary.append(dict(variante=var,case=case,median_residual_complex_ohm=float(np.median(abs(zz[m]-Zc[m]))),
            median_residual_magnitude_ohm=float(np.median(abs(zz[m]-Zmag[m]))),
            median_K_angle_deg=float(np.median(np.angle(K[m],deg=True)))))
    for ax in axs.flat:ax.grid(alpha=.2)
    fig.suptitle("DR2′9 · BC fault at 50% of L8–9 · 11 m/s · BASE grid\nThe direction policy changes the timing; the signals and the trajectory are the same",fontsize=13)
    fig.tight_layout(rect=[0,0,.99,.95]);fig.savefig(a.out/'diagnostico_trayectoria.png',dpi=150);plt.close(fig)
    pd.DataFrame(summary).to_csv(a.out/'residual_infeed_ejemplo.csv',index=False)
    print(pd.DataFrame(summary).to_string(index=False))


if __name__=='__main__':main()
