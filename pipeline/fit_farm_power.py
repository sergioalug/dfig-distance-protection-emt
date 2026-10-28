# -*- coding: utf-8 -*-
"""
fit_farm_power.py      (plain python, with numpy and pandas; does NOT use PowerFactory)

Extracts from the Bera dataset the current BEFORE the event at CTw for each
wind speed, and proposes the power per machine (pgini) of the DFIG in the
Nine-bus so that the farm delivers the same as in Bera's PSCAD model.

Reads D:\\Dataset\\reference_consolidated (labels.csv + signals_clean.npy, without
loading it whole into memory). Read only.

WHAT IT COMPUTES
----------------
- Pre-fault window: the first 5 cycles (640 samples at 7680 Hz, from 10.900
  to 10.983 s); all events occur after 11.0 s.
- Per case: RMS value of each phase (kA, likely unit of the dataset) and their
  mean; unbalance between phases.
- Per wind speed x connection (faults) and wind speed x G2 connected/not (switching):
  median, minimum and maximum of the current.
- Equivalent apparent power S = sqrt(3) * 230 kV * I (MVA). Without voltages
  in the dataset P cannot be separated from Q; power factor ~1 at CTw is assumed.
- Proposed pgini per machine: 1.8 MW * I_Bera / I_model, with I_model = the
  current at CTw of the Nine-bus with pgini = 1.8 (constant I_MODELO_18 below,
  from the load flow of 30-Sep: 173.4 MW and 30.0 Mvar at Bus 2' at 0.997 pu).
  It is a first approximation; it is then refined with the load flow.

HOW TO RUN
----------
  python fit_farm_power.py
  Leaves fit_farm_power.txt and fit_farm_power.csv next to the script.
"""
import os, io, sys
import numpy as np
import pandas as pd

CARPETA = r"D:\Dataset\reference_consolidated"
FS = 7680.0
N_PRE = 640                                   # 5 cycles of 60 Hz
U_KV = 230.0
I_MODELO_18 = (173.36 ** 2 + 29.96 ** 2) ** 0.5 / (3 ** 0.5 * U_KV * 0.9973)   # kA with pgini 1.8
PGINI_REF = 1.8

DIR = os.path.dirname(os.path.abspath(__file__))
_f = io.open(os.path.join(DIR, "fit_farm_power.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(str(s) + "\n")


E = pd.read_csv(os.path.join(CARPETA, "labels.csv"))
S = np.load(os.path.join(CARPETA, "signals_clean.npy"), mmap_mode="r")
E = E[(E.conjunto == "clean") & (~E.excluir.astype(bool))].copy()
P("usable clean cases: %d (faults %d, switching %d)"
  % (len(E), (E.clase == "falla").sum(), (E.clase == "maniobra").sum()))
P("I at CTw of the model with pgini = %.1f MW/machine: %.4f kA" % (PGINI_REF, I_MODELO_18))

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
P("pre-fault current at CTw (mean RMS value of the 3 phases)")
P("typical magnitude: %.4f (if kA, S = %.1f MVA)" % (E.i_pre.median(), E.S_MVA.median()))


def tabla(D, por):
    g = D.groupby(por).agg(n=("i_pre", "size"), i_med=("i_pre", "median"), i_min=("i_pre", "min"),
                           i_max=("i_pre", "max"), desb=("desbalance_pct", "median"),
                           S_MVA=("S_MVA", "median"))
    g["pgini_prop"] = PGINI_REF * g.i_med / I_MODELO_18
    return g


P("")
P("FAULTS: per wind speed and transformer connection")
tf = tabla(E[E.clase == "falla"], ["wind_speed_ms", "conexion"])
P(tf.round(4).to_string())
P("")
P("FAULTS: per wind speed (all connections and locations)")
tv = tabla(E[E.clase == "falla"], ["wind_speed_ms"])
P(tv.round(4).to_string())
P("")
P("SWITCHING: per wind speed and G2 (gen_bus2)")
tm = tabla(E[E.clase == "maniobra"], ["wind_speed_ms", "bus2_generator"])
P(tm.round(4).to_string())
P("")
P("spread within each wind speed (faults): if max/min > 1.05 the pre-fault is not the same in all cases")
for v, D in E[E.clase == "falla"].groupby("wind_speed_ms"):
    P("  %s m/s: max/min = %.3f ; per location: %s" % (
        v, D.i_pre.max() / D.i_pre.min(),
        D.groupby("location").i_pre.median().round(4).to_dict()))

P("")
P("PROPOSAL (first approximation; refine later with the Nine-bus load flow)")
P("  Bera slip (Table II): 8 m/s s=+0.2 ; 9 m/s s~0 ; 11 and 22 m/s s=-0.2")
PGN = 1.947      # rated mechanical power per machine of the template (MW)
for v, fila in tv.iterrows():
    aviso = "   <<< exceeds the machine rating (%.3f MW): check units or power factor" % PGN \
        if fila.pgini_prop > PGN else ""
    P("  %5s m/s: I_pre = %.4f  ->  S ~ %.1f MVA  ->  pgini ~ %.3f MW/maq (x100 = %.0f MW)%s"
      % (v, fila.i_med, fila.S_MVA, fila.pgini_prop, 100 * fila.pgini_prop, aviso))
tv.to_csv(os.path.join(DIR, "fit_farm_power.csv"))
P("")
P("CSV: fit_farm_power.csv")
_f.close()
