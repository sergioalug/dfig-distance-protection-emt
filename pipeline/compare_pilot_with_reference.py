# -*- coding: utf-8 -*-
"""
compare_pilot_with_reference.py      (standard Python: numpy, pandas, matplotlib)

Comparison table and plots of the Nine-bus pilot (generate_reference_pilot.py)
against the ORIGINAL dataset of Bera (current at CTw, farm side).

For each case of the index (by default only k = 0, the reduced matrix) it reads:
  - the CSV of the model (Iw_a,b,c in kA -> pu with 0.502 kA = 200 MVA at 230 kV)
  - the file of the Bera dataset (ia, ib, ic in pu), aligned at the fault sample
and computes with a one-cycle DFT (128 samples) over fault cycles 1 to 6:
  |I1|, |I2|, |I0| normalized by the pre-fault |I1|, the peak of the first cycle
  (normalized by the pre-fault peak) and the error of each one (the same criterion as
  the whole fitting: mean |model - Bera| / max(mean Bera, 0.5)).

OUTPUTS (folder reference_comparison next to the script)
  tabla_casos.csv            one row per case: values of the model, of Bera and errors
  tabla_resumen_ubicacion.csv  by wind speed and location (means)
  tabla_resumen_grupo.csv      by wind speed, region (inversa/interna/directa) and fault group
  resumen.txt                 the same tables as text
  fig_error_I1.png            I1 error map (location x fault type), one panel per wind speed
  fig_I1_I2_ubicacion.png     mean |I1| and |I2| during the fault, model vs Bera, by location and wind speed
  fig_ciclos_<wind>.png       |I1| cycle by cycle, model vs Bera, 8 locations (3F and 1F-G)
  fig_ondas_<wind>.png        waveforms (phases a, b, c) model vs Bera in 4 typical cases

HOW TO RUN
  python compare_pilot_with_reference.py            (only k = 0)
  python compare_pilot_with_reference.py todos      (all the k values in the index)
"""
import os, io, sys, math
import numpy as np
import pandas as pd
import labels

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(AQUI, "reference_pilot")
RAIZ_DATASET = r"D:\Dataset\wind farm data\wind farm data"
SALIDA = os.path.join(AQUI, "reference_comparison")
I_BASE = 200.0 / (math.sqrt(3) * 230.0)
SOLO_K0 = not (len(sys.argv) > 1 and sys.argv[1] == "todos")
GRUPO = {"ag": "1F-T", "bg": "1F-T", "cg": "1F-T", "ab": "2F", "bc": "2F", "ac": "2F",
         "abg": "2F-T", "bcg": "2F-T", "acg": "2F-T", "abcg": "3F"}
REGION = {1: "reverse", 2: "reverse", 3: "reverse", 4: "internal", 5: "internal", 6: "forward", 7: "forward",
          8: "forward"}
TIPOS = ["ag", "bg", "cg", "ab", "bc", "ac", "abg", "bcg", "acg", "abcg"]
A = np.exp(2j * np.pi / 3)
E = np.exp(-2j * np.pi * np.arange(128) / 128)

os.makedirs(SALIDA, exist_ok=True)
_f = io.open(os.path.join(SALIDA, "resumen.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


def secuencias(X, fin):
    """|I1|, |I2|, |I0| (pu RMS) of the cycle ending at fin; X (n, 3)"""
    f = [np.sqrt(2) / 128 * np.dot(X[fin - 128:fin, j], E) for j in range(3)]
    return (abs(f[0] + A * f[1] + A * A * f[2]) / 3, abs(f[0] + A * A * f[1] + A * f[2]) / 3,
            abs(f[0] + f[1] + f[2]) / 3)


def metricas(X, e):
    pre = secuencias(X, e)[0]
    ciclos = np.array([secuencias(X, e + 128 * c) for c in range(1, 7)]) / pre
    pico = np.abs(X[e:e + 128]).max() / np.abs(X[e - 128:e]).max()
    return pre, ciclos, pico


def err(m, b):
    return 100.0 * np.mean(np.abs(m - b)) / max(np.mean(b), 0.5)


idx = pd.read_csv(os.path.join(CARPETA, "pilot_index.csv")).drop_duplicates("id", keep="last")
if SOLO_K0:
    idx = idx[idx.k == 0]
P("COMPARISON MODEL (Nine-bus EMT, 50 Hz) vs ORIGINAL BERA DATASET (CTw)")
P("cases in the index: %d (%s)" % (len(idx), "only k = 0" if SOLO_K0 else "all k values"))
filas, ondas, ciclos_guard = [], {}, {}
for _, r in idx.iterrows():
    f_mod = os.path.join(CARPETA, r["csv"])
    f_ds = os.path.join(RAIZ_DATASET, str(r["reference_file"]).replace("\\", os.sep))
    if not (os.path.isfile(f_mod) and os.path.isfile(f_ds)):
        continue
    D = pd.read_csv(f_mod)
    Xm = D[["Iw_a", "Iw_b", "Iw_c"]].values / I_BASE
    em = int(np.argmax(D[labels.waveform_time_column(D)].values >= 0))
    Xb = np.loadtxt(f_ds, delimiter=",")
    eb = int(round((100.0 + 3.33333 * int(r["k"])) * 7.68))     # fault sample in the dataset (7680 Hz)
    pm, cm, km = metricas(Xm, em)
    pb, cb, kb = metricas(Xb, eb)
    fila = {"id": r["id"], "viento": int(r["wind_speed_ms"]), "location": int(r["location"]), "tipo": r["tipo"],
            "k": int(r["k"]), "grupo": GRUPO[r["tipo"]], "region": REGION[int(r["location"])],
            "crowbar_active_ms": r.get("crowbar_active_ms", ""), "I1pre_mod_pu": pm, "I1pre_bera_pu": pb}
    for j, n in enumerate(("I1", "I2", "I0")):
        fila["%s_mod" % n] = cm[:, j].mean()
        fila["%s_bera" % n] = cb[:, j].mean()
        fila["err_%s_pct" % n] = err(cm[:, j], cb[:, j])
    fila["pico_mod"], fila["pico_bera"] = km, kb
    fila["err_peak_pct"] = 100.0 * (km - kb) / kb
    filas.append(fila)
    ciclos_guard[r["id"]] = (cm[:, 0], cb[:, 0])
    ondas[r["id"]] = (Xm[em - 256:em + 128 * 7], Xb[eb - 256:eb + 128 * 7])
T = pd.DataFrame(filas)
if T.empty:
    P("there are no cases with a CSV and a dataset file")
    sys.exit(0)
T.to_csv(os.path.join(SALIDA, "tabla_casos.csv"), index=False, float_format="%.4f")
P("cases compared: %d" % len(T))

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
pd.set_option("display.float_format", lambda x: "%.2f" % x)
col = ["I1_mod", "I1_bera", "err_I1_pct", "I2_mod", "I2_bera", "err_I2_pct", "I0_mod", "I0_bera", "err_I0_pct",
       "pico_mod", "pico_bera"]
R1 = T.groupby(["viento", "location"])[col].mean()
R1.insert(0, "cases", T.groupby(["viento", "location"]).size())
R1.to_csv(os.path.join(SALIDA, "tabla_resumen_ubicacion.csv"), float_format="%.3f")
R2 = T.groupby(["viento", "region", "grupo"])[col].mean()
R2.insert(0, "cases", T.groupby(["viento", "region", "grupo"]).size())
R2.to_csv(os.path.join(SALIDA, "tabla_resumen_grupo.csv"), float_format="%.3f")
P("")
P("Pre-fault |I1| at CTw (pu): model %s ; Bera %s" % (
    ", ".join("%d m/s %.3f" % (v, g.I1pre_mod_pu.mean()) for v, g in T.groupby("viento")),
    ", ".join("%d m/s %.3f" % (v, g.I1pre_bera_pu.mean()) for v, g in T.groupby("viento"))))
P("")
P("BY WIND SPEED AND LOCATION (means during the fault, normalized by the pre-fault |I1|; errors in %)")
P(R1.to_string())
P("")
P("BY WIND SPEED, REGION AND FAULT GROUP")
P(R2.to_string())
P("")
P("GLOBAL by region (all wind speeds): mean error I1 / I2 / I0 (%)")
for reg, g in T.groupby("region"):
    P("  %-8s %5.1f / %5.1f / %5.1f  (%d cases)" % (reg, g.err_I1_pct.mean(), g.err_I2_pct.mean(),
                                                   g.err_I0_pct.mean(), len(g)))

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    vientos = sorted(T.viento.unique())
    # 1. I1 error map
    fig, axs = plt.subplots(1, len(vientos), figsize=(4.2 * len(vientos), 4.2), squeeze=False)
    for ax, v in zip(axs[0], vientos):
        M = np.full((8, len(TIPOS)), np.nan)
        for _, r in T[T.viento == v].iterrows():
            M[r.ubicacion - 1, TIPOS.index(r.tipo)] = r.err_I1_pct
        im = ax.imshow(M, cmap="RdYlGn_r", vmin=0, vmax=60, aspect="auto")
        for i in range(8):
            for j in range(len(TIPOS)):
                if np.isfinite(M[i, j]):
                    ax.text(j, i, "%.0f" % M[i, j], ha="center", va="center", fontsize=6)
        ax.set_xticks(range(len(TIPOS)))
        ax.set_xticklabels(TIPOS, rotation=90, fontsize=7)
        ax.set_yticks(range(8))
        ax.set_yticklabels(["loc %d" % (i + 1) for i in range(8)], fontsize=7)
        ax.set_title("%d m/s: error of |I1| (%%)" % v, fontsize=9)
    fig.colorbar(im, ax=axs[0].tolist(), shrink=0.8)
    fig.savefig(os.path.join(SALIDA, "fig_error_I1.png"), dpi=130, bbox_inches="tight")
    plt.close(fig)

    # 2. |I1| and |I2| by location
    fig, axs = plt.subplots(2, len(vientos), figsize=(4.2 * len(vientos), 6.5), squeeze=False)
    for j, v in enumerate(vientos):
        g = T[T.viento == v].groupby("location")[["I1_mod", "I1_bera", "I2_mod", "I2_bera"]].mean()
        x = np.arange(len(g))
        for i, n in enumerate(("I1", "I2")):
            ax = axs[i][j]
            ax.bar(x - 0.2, g["%s_bera" % n], 0.4, label="Bera", color="#555555")
            ax.bar(x + 0.2, g["%s_mod" % n], 0.4, label="model", color="#2b7bba")
            ax.set_xticks(x)
            ax.set_xticklabels(["%d" % u for u in g.index], fontsize=8)
            ax.set_title("%d m/s: |%s| during fault / pre-fault |I1|" % (v, n), fontsize=9)
            ax.set_xlabel("location", fontsize=8)
            if j == 0:
                ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(SALIDA, "fig_I1_I2_ubicacion.png"), dpi=130)
    plt.close(fig)

    # 3. |I1| cycle by cycle (3F and ag) by location
    for v in vientos:
        fig, axs = plt.subplots(2, 8, figsize=(18, 5), sharey="row", squeeze=False)
        for i, tipo in enumerate(("abcg", "ag")):
            for u in range(1, 9):
                ax = axs[i][u - 1]
                sel = T[(T.viento == v) & (T.ubicacion == u) & (T.tipo == tipo) & (T.k == 0)]
                if len(sel):
                    cm, cb = ciclos_guard[sel.iloc[0].id]
                    ax.plot(range(1, 7), cb, "o-", color="#555555", label="Bera")
                    ax.plot(range(1, 7), cm, "s--", color="#2b7bba", label="model")
                ax.set_title("loc %d %s" % (u, tipo), fontsize=8)
                ax.tick_params(labelsize=7)
                if u == 1:
                    ax.set_ylabel("|I1| / pre-fault", fontsize=8)
        axs[0][0].legend(fontsize=7)
        fig.suptitle("%d m/s: |I1| at CTw per fault cycle" % v, fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_ciclos_%02d.png" % v), dpi=120)
        plt.close(fig)

    # 4. waveforms in 4 typical cases
    tipicos = [(3, "abcg"), (5, "ag"), (7, "abcg"), (8, "bc")]
    for v in vientos:
        fig, axs = plt.subplots(len(tipicos), 1, figsize=(11, 9), squeeze=False)
        for ax, (u, tipo) in zip(axs[:, 0], tipicos):
            sel = T[(T.viento == v) & (T.ubicacion == u) & (T.tipo == tipo) & (T.k == 0)]
            if not len(sel):
                ax.set_title("%d m/s loc %d %s: no case" % (v, u, tipo), fontsize=8)
                continue
            Xm, Xb = ondas[sel.iloc[0].id]
            n = min(len(Xm), len(Xb))
            t = (np.arange(n) - 256) / 128.0
            for j, c in enumerate(("r", "g", "b")):
                ax.plot(t, Xb[:n, j], color=c, lw=2.2, alpha=0.3)
                ax.plot(t, Xm[:n, j], color=c, lw=0.8)
            ax.axvline(0, color="0.5", lw=0.5)
            ax.axvline(6, color="0.5", lw=0.5)
            r = sel.iloc[0]
            ax.set_title("%d m/s, loc %d, %s: thick = Bera, thin = model (pu) ; err I1 %.0f %%, I2 %.0f %%"
                         % (v, u, tipo, r.err_I1_pct, r.err_I2_pct), fontsize=8)
            ax.tick_params(labelsize=7)
        axs[-1, 0].set_xlabel("cycles from the fault")
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_ondas_%02d.png" % v), dpi=120)
        plt.close(fig)
    P("")
    P("figures in %s" % SALIDA)
except Exception as exc:
    P("no figures (%s)" % exc)
_f.close()