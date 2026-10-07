# -*- coding: utf-8 -*-
"""
calibrar_potencia_bera.py      (python normal, con numpy y pandas; NO usa PowerFactory)

Saca del dataset de Bera la corriente ANTES del evento en CTw para cada
velocidad de viento, y propone la potencia por maquina (pgini) del DFIG en el
Nine-bus para que el parque entregue lo mismo que en el PSCAD de Bera.

Lee D:\\Dataset\\bera_consolidado (etiquetas.csv + senales_limpio.npy, sin
cargarlo entero en memoria). Solo lectura.

QUE CALCULA
-----------
- Ventana de prefalla: las primeras 5 ciclos (640 muestras a 7680 Hz, de 10,900
  a 10,983 s); todos los eventos ocurren despues de 11,0 s.
- Por caso: valor eficaz de cada fase (kA, unidad probable del dataset) y su
  promedio; desbalance entre fases.
- Por viento x conexion (fallas) y viento x G2 conectado/no (maniobras):
  mediana, minimo y maximo de la corriente.
- Potencia aparente equivalente S = sqrt(3) * 230 kV * I (MVA). Sin tensiones
  en el dataset no se separa P de Q; se asume factor de potencia ~1 en CTw.
- pgini propuesto por maquina: 1,8 MW * I_Bera / I_modelo, con I_modelo = la
  corriente en CTw del Nine-bus con pgini = 1,8 (constante I_MODELO_18 abajo,
  del flujo de carga del 30-sep: 173,4 MW y 30,0 Mvar en Bus 2' a 0,997 pu).
  Es una primera aproximacion; luego se ajusta con el flujo de carga.

COMO SE EJECUTA
---------------
  python calibrar_potencia_bera.py
  Deja calibrar_potencia_bera.txt y calibrar_potencia_bera.csv junto al script.
"""
import os, io, sys
import numpy as np
import pandas as pd

CARPETA = r"D:\Dataset\bera_consolidado"
FS = 7680.0
N_PRE = 640                                   # 5 ciclos de 60 Hz
U_KV = 230.0
I_MODELO_18 = (173.36 ** 2 + 29.96 ** 2) ** 0.5 / (3 ** 0.5 * U_KV * 0.9973)   # kA con pgini 1,8
PGINI_REF = 1.8

DIR = os.path.dirname(os.path.abspath(__file__))
_f = io.open(os.path.join(DIR, "calibrar_potencia_bera.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(str(s) + "\n")


E = pd.read_csv(os.path.join(CARPETA, "etiquetas.csv"))
S = np.load(os.path.join(CARPETA, "senales_limpio.npy"), mmap_mode="r")
E = E[(E.conjunto == "limpio") & (~E.excluir.astype(bool))].copy()
P("casos limpios utilizables: %d (fallas %d, maniobras %d)"
  % (len(E), (E.clase == "falla").sum(), (E.clase == "maniobra").sum()))
P("I en CTw del modelo con pgini = %.1f MW/maq: %.4f kA" % (PGINI_REF, I_MODELO_18))

filas = E.fila.to_numpy()
rms = np.empty((len(filas), 3))
for j0 in range(0, len(filas), 2000):
    idx = filas[j0:j0 + 2000]
    orden = np.argsort(idx)
    bloque = np.asarray(S[np.sort(idx), :N_PRE, :], dtype=np.float64)
    r = np.sqrt((bloque ** 2).mean(axis=1))
    rms[j0 + orden] = r
E["i_a"], E["i_b"], E["i_c"] = rms[:, 0], rms[:, 1], rms[:, 2]
E["i_pre"] = rms.mean(axis=1)
E["desbalance_pct"] = 100 * (rms.max(axis=1) - rms.min(axis=1)) / E.i_pre
E["S_MVA"] = 3 ** 0.5 * U_KV * E.i_pre

P("")
P("corriente de prefalla en CTw (valor eficaz promedio de las 3 fases)")
P("magnitud tipica: %.4f (si es kA, S = %.1f MVA)" % (E.i_pre.median(), E.S_MVA.median()))


def tabla(D, por):
    g = D.groupby(por).agg(n=("i_pre", "size"), i_med=("i_pre", "median"), i_min=("i_pre", "min"),
                           i_max=("i_pre", "max"), desb=("desbalance_pct", "median"),
                           S_MVA=("S_MVA", "median"))
    g["pgini_prop"] = PGINI_REF * g.i_med / I_MODELO_18
    return g


P("")
P("FALLAS: por viento y conexion del trafo")
tf = tabla(E[E.clase == "falla"], ["viento_ms", "conexion"])
P(tf.round(4).to_string())
P("")
P("FALLAS: por viento (todas las conexiones y ubicaciones)")
tv = tabla(E[E.clase == "falla"], ["viento_ms"])
P(tv.round(4).to_string())
P("")
P("MANIOBRAS: por viento y G2 (gen_bus2)")
tm = tabla(E[E.clase == "maniobra"], ["viento_ms", "gen_bus2"])
P(tm.round(4).to_string())
P("")
P("dispersion dentro de cada viento (fallas): si max/min > 1,05 la prefalla no es igual en todos los casos")
for v, D in E[E.clase == "falla"].groupby("viento_ms"):
    P("  %s m/s: max/min = %.3f ; por ubicacion: %s" % (
        v, D.i_pre.max() / D.i_pre.min(),
        D.groupby("ubicacion").i_pre.median().round(4).to_dict()))

P("")
P("PROPUESTA (primera aproximacion; ajustar luego con el flujo de carga del Nine-bus)")
P("  deslizamiento de Bera (Tabla II): 8 m/s s=+0,2 ; 9 m/s s~0 ; 11 y 22 m/s s=-0,2")
PGN = 1.947      # potencia mecanica nominal por maquina del template (MW)
for v, fila in tv.iterrows():
    aviso = "   <<< supera la nominal de la maquina (%.3f MW): revisar unidades o factor de potencia" % PGN \
        if fila.pgini_prop > PGN else ""
    P("  %5s m/s: I_pre = %.4f  ->  S ~ %.1f MVA  ->  pgini ~ %.3f MW/maq (x100 = %.0f MW)%s"
      % (v, fila.i_med, fila.S_MVA, fila.pgini_prop, 100 * fila.pgini_prop, aviso))
tv.to_csv(os.path.join(DIR, "calibrar_potencia_bera.csv"))
P("")
P("CSV: calibrar_potencia_bera.csv")
_f.close()
