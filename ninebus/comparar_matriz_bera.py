# -*- coding: utf-8 -*-
"""
comparar_matriz_bera.py      (python normal: numpy, pandas, matplotlib)

Tabla comparativa y graficas de la matriz del Nine-bus (generar_piloto_ninebus.py)
contra el dataset ORIGINAL de Bera (corriente en CTw, lado del parque).

Para cada caso del indice (por defecto solo k = 0, la matriz reducida) lee:
  - el CSV del modelo (Iw_a,b,c en kA -> pu con 0,502 kA = 200 MVA a 230 kV)
  - el archivo del dataset de Bera (ia, ib, ic en pu), alineado en la muestra de falla
y calcula con DFT de un ciclo (128 muestras) en los ciclos 1 a 6 de falla:
  |I1|, |I2|, |I0| normalizadas por |I1| de prefalla, el pico del primer ciclo
  (normalizado por el pico de prefalla) y el error de cada una (el mismo criterio de
  toda la calibracion: media |modelo - Bera| / max(media Bera, 0,5)).

SALIDAS (carpeta comparacion_bera junto al script)
  tabla_casos.csv            un renglon por caso: valores del modelo, de Bera y errores
  tabla_resumen_ubicacion.csv  por viento y ubicacion (medias)
  tabla_resumen_grupo.csv      por viento, region (inversa/interna/directa) y grupo de falla
  resumen.txt                 las mismas tablas en texto
  fig_error_I1.png            mapa de error de I1 (ubicacion x tipo de falla), un panel por viento
  fig_I1_I2_ubicacion.png     |I1| e |I2| medias en falla, modelo vs Bera, por ubicacion y viento
  fig_ciclos_<viento>.png     |I1| ciclo a ciclo, modelo vs Bera, 8 ubicaciones (3F y 1F-T)
  fig_ondas_<viento>.png      formas de onda (fase a, b, c) modelo vs Bera en 4 casos tipicos

COMO SE EJECUTA
  python comparar_matriz_bera.py            (solo k = 0)
  python comparar_matriz_bera.py todos      (todos los k que haya en el indice)
"""
import os, io, sys, math
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(AQUI, "piloto_ninebus")
RAIZ_DATASET = r"D:\Dataset\wind farm data\wind farm data"
SALIDA = os.path.join(AQUI, "comparacion_bera")
I_BASE = 200.0 / (math.sqrt(3) * 230.0)
SOLO_K0 = not (len(sys.argv) > 1 and sys.argv[1] == "todos")
GRUPO = {"ag": "1F-T", "bg": "1F-T", "cg": "1F-T", "ab": "2F", "bc": "2F", "ac": "2F",
         "abg": "2F-T", "bcg": "2F-T", "acg": "2F-T", "abcg": "3F"}
REGION = {1: "inversa", 2: "inversa", 3: "inversa", 4: "interna", 5: "interna", 6: "directa", 7: "directa",
          8: "directa"}
TIPOS = ["ag", "bg", "cg", "ab", "bc", "ac", "abg", "bcg", "acg", "abcg"]
A = np.exp(2j * np.pi / 3)
E = np.exp(-2j * np.pi * np.arange(128) / 128)

os.makedirs(SALIDA, exist_ok=True)
_f = io.open(os.path.join(SALIDA, "resumen.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


def secuencias(X, fin):
    """|I1|, |I2|, |I0| (pu eficaz) del ciclo que termina en fin; X (n, 3)"""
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


idx = pd.read_csv(os.path.join(CARPETA, "indice_piloto.csv")).drop_duplicates("id", keep="last")
if SOLO_K0:
    idx = idx[idx.k == 0]
P("COMPARACION MODELO (Nine-bus EMT, 50 Hz) vs DATASET ORIGINAL DE BERA (CTw)")
P("casos en el indice: %d (%s)" % (len(idx), "solo k = 0" if SOLO_K0 else "todos los k"))
filas, ondas, ciclos_guard = [], {}, {}
for _, r in idx.iterrows():
    f_mod = os.path.join(CARPETA, r["csv"])
    f_ds = os.path.join(RAIZ_DATASET, str(r["archivo_dataset"]).replace("\\", os.sep))
    if not (os.path.isfile(f_mod) and os.path.isfile(f_ds)):
        continue
    D = pd.read_csv(f_mod)
    Xm = D[["Iw_a", "Iw_b", "Iw_c"]].values / I_BASE
    em = int(np.argmax(D["t_ciclos"].values >= 0))
    Xb = np.loadtxt(f_ds, delimiter=",")
    eb = int(round((100.0 + 3.33333 * int(r["k"])) * 7.68))     # muestra de falla en el dataset (7680 Hz)
    pm, cm, km = metricas(Xm, em)
    pb, cb, kb = metricas(Xb, eb)
    fila = {"id": r["id"], "viento": int(r["viento_ms"]), "ubicacion": int(r["ubicacion"]), "tipo": r["tipo"],
            "k": int(r["k"]), "grupo": GRUPO[r["tipo"]], "region": REGION[int(r["ubicacion"])],
            "crowbar_ms": r.get("crowbar_ms", ""), "I1pre_mod_pu": pm, "I1pre_bera_pu": pb}
    for j, n in enumerate(("I1", "I2", "I0")):
        fila["%s_mod" % n] = cm[:, j].mean()
        fila["%s_bera" % n] = cb[:, j].mean()
        fila["err_%s_pct" % n] = err(cm[:, j], cb[:, j])
    fila["pico_mod"], fila["pico_bera"] = km, kb
    fila["err_pico_pct"] = 100.0 * (km - kb) / kb
    filas.append(fila)
    ciclos_guard[r["id"]] = (cm[:, 0], cb[:, 0])
    ondas[r["id"]] = (Xm[em - 256:em + 128 * 7], Xb[eb - 256:eb + 128 * 7])
T = pd.DataFrame(filas)
if T.empty:
    P("no hay casos con CSV y archivo del dataset")
    sys.exit(0)
T.to_csv(os.path.join(SALIDA, "tabla_casos.csv"), index=False, float_format="%.4f")
P("casos comparados: %d" % len(T))

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
pd.set_option("display.float_format", lambda x: "%.2f" % x)
col = ["I1_mod", "I1_bera", "err_I1_pct", "I2_mod", "I2_bera", "err_I2_pct", "I0_mod", "I0_bera", "err_I0_pct",
       "pico_mod", "pico_bera"]
R1 = T.groupby(["viento", "ubicacion"])[col].mean()
R1.insert(0, "casos", T.groupby(["viento", "ubicacion"]).size())
R1.to_csv(os.path.join(SALIDA, "tabla_resumen_ubicacion.csv"), float_format="%.3f")
R2 = T.groupby(["viento", "region", "grupo"])[col].mean()
R2.insert(0, "casos", T.groupby(["viento", "region", "grupo"]).size())
R2.to_csv(os.path.join(SALIDA, "tabla_resumen_grupo.csv"), float_format="%.3f")
P("")
P("Prefalla |I1| en CTw (pu): modelo %s ; Bera %s" % (
    ", ".join("%d m/s %.3f" % (v, g.I1pre_mod_pu.mean()) for v, g in T.groupby("viento")),
    ", ".join("%d m/s %.3f" % (v, g.I1pre_bera_pu.mean()) for v, g in T.groupby("viento"))))
P("")
P("POR VIENTO Y UBICACION (medias en falla, normalizadas por |I1| de prefalla; errores en %)")
P(R1.to_string())
P("")
P("POR VIENTO, REGION Y GRUPO DE FALLA")
P(R2.to_string())
P("")
P("GLOBAL por region (todas las velocidades): error medio I1 / I2 / I0 (%)")
for reg, g in T.groupby("region"):
    P("  %-8s %5.1f / %5.1f / %5.1f  (%d casos)" % (reg, g.err_I1_pct.mean(), g.err_I2_pct.mean(),
                                                   g.err_I0_pct.mean(), len(g)))

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    vientos = sorted(T.viento.unique())
    # 1. mapa de error de I1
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
        ax.set_title("%d m/s: error de |I1| (%%)" % v, fontsize=9)
    fig.colorbar(im, ax=axs[0].tolist(), shrink=0.8)
    fig.savefig(os.path.join(SALIDA, "fig_error_I1.png"), dpi=130, bbox_inches="tight")
    plt.close(fig)

    # 2. |I1| e |I2| por ubicacion
    fig, axs = plt.subplots(2, len(vientos), figsize=(4.2 * len(vientos), 6.5), squeeze=False)
    for j, v in enumerate(vientos):
        g = T[T.viento == v].groupby("ubicacion")[["I1_mod", "I1_bera", "I2_mod", "I2_bera"]].mean()
        x = np.arange(len(g))
        for i, n in enumerate(("I1", "I2")):
            ax = axs[i][j]
            ax.bar(x - 0.2, g["%s_bera" % n], 0.4, label="Bera", color="#555555")
            ax.bar(x + 0.2, g["%s_mod" % n], 0.4, label="modelo", color="#2b7bba")
            ax.set_xticks(x)
            ax.set_xticklabels(["%d" % u for u in g.index], fontsize=8)
            ax.set_title("%d m/s: |%s| en falla / |I1| prefalla" % (v, n), fontsize=9)
            ax.set_xlabel("ubicacion", fontsize=8)
            if j == 0:
                ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(SALIDA, "fig_I1_I2_ubicacion.png"), dpi=130)
    plt.close(fig)

    # 3. |I1| ciclo a ciclo (3F y ag) por ubicacion
    for v in vientos:
        fig, axs = plt.subplots(2, 8, figsize=(18, 5), sharey="row", squeeze=False)
        for i, tipo in enumerate(("abcg", "ag")):
            for u in range(1, 9):
                ax = axs[i][u - 1]
                sel = T[(T.viento == v) & (T.ubicacion == u) & (T.tipo == tipo) & (T.k == 0)]
                if len(sel):
                    cm, cb = ciclos_guard[sel.iloc[0].id]
                    ax.plot(range(1, 7), cb, "o-", color="#555555", label="Bera")
                    ax.plot(range(1, 7), cm, "s--", color="#2b7bba", label="modelo")
                ax.set_title("loc %d %s" % (u, tipo), fontsize=8)
                ax.tick_params(labelsize=7)
                if u == 1:
                    ax.set_ylabel("|I1| / prefalla", fontsize=8)
        axs[0][0].legend(fontsize=7)
        fig.suptitle("%d m/s: |I1| en CTw por ciclo de falla" % v, fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_ciclos_%02d.png" % v), dpi=120)
        plt.close(fig)

    # 4. formas de onda en 4 casos tipicos
    tipicos = [(3, "abcg"), (5, "ag"), (7, "abcg"), (8, "bc")]
    for v in vientos:
        fig, axs = plt.subplots(len(tipicos), 1, figsize=(11, 9), squeeze=False)
        for ax, (u, tipo) in zip(axs[:, 0], tipicos):
            sel = T[(T.viento == v) & (T.ubicacion == u) & (T.tipo == tipo) & (T.k == 0)]
            if not len(sel):
                ax.set_title("%d m/s loc %d %s: sin caso" % (v, u, tipo), fontsize=8)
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
            ax.set_title("%d m/s, loc %d, %s: gruesa = Bera, fina = modelo (pu) ; err I1 %.0f %%, I2 %.0f %%"
                         % (v, u, tipo, r.err_I1_pct, r.err_I2_pct), fontsize=8)
            ax.tick_params(labelsize=7)
        axs[-1, 0].set_xlabel("ciclos desde la falla")
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_ondas_%02d.png" % v), dpi=120)
        plt.close(fig)
    P("")
    P("figuras en %s" % SALIDA)
except Exception as exc:
    P("sin figuras (%s)" % exc)
_f.close()