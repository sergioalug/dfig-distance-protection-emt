# -*- coding: utf-8 -*-
"""
construir_notebook_revision.py      (python normal: nbformat)

Genera Revision_NineBus_vs_Ber23.ipynb, el cuaderno de revision de resultados del Nine-bus EMT + DFIG
(piloto calibrado contra Ber23, matriz Z3 / oscilaciones, crowbar a 8 m/s y MOV).
    python construir_notebook_revision.py
El cuaderno NO usa PowerFactory: lee los CSV que dejan los scripts del pipeline (ver README.md).
"""
import os
import nbformat as nbf

CELDAS = []


def md(s):
    CELDAS.append(nbf.v4.new_markdown_cell(s.strip("\n")))


def code(s):
    CELDAS.append(nbf.v4.new_code_cell(s.strip("\n")))


# =====================================================================================================
md(r"""
# Revisión de resultados — Nine-bus EMT + parque DFIG vs Ber23

Cuaderno de revisión del modelo **IEEE 9 barras + parque DFIG (100 × 2 MW)** en PowerFactory 2021 SP2 (EMT, 50 Hz),
calibrado contra el dataset público de **Bera et al. (Ber23)**, y de la **matriz Z3 / oscilaciones** con 14 relés de distancia.

**No usa PowerFactory**: lee los CSV que dejan los scripts del pipeline (ver `README.md` del repositorio).

| Sección | Contenido | Fuente |
|---|---|---|
| 0 | Configuración y definiciones (zonas, lazos, relés) | `analizar_matriz_z3_ninebus.py` + `rx_piloto_ninebus.py` |
| 1 | Escenarios de viento y despacho | archivos de la matriz y del piloto |
| 2 | Comparación con Ber23: mapas de calor de errores I1 / I2 / I0 / pico | `comparacion_bera\tabla_casos.csv` |
| 3 | Corrientes en CTw: modelo vs Ber23 (ondas, \|I1\|, \|I2\|, I2/I1) | piloto + dataset de Bera |
| 4 | Trayectorias R-X del piloto (todos los relés, todas las ubicaciones, todos los vientos) | `piloto_ninebus` |
| 5 | Trayectorias R-X de la matriz: DFIG vs SYNC_EQ vs SIN_PARQUE | `matriz_z3_ninebus` |
| 6 | Efecto **infeed** (factor K medido, Z aparente vs Z geométrica) | caché de rasgos |
| 7 | Efecto **I1 / I2** (secuencia negativa del DFIG) | caché + `tabla_casos.csv` |
| 8 | Mapas de calor de zonas: fallas, Z3 de respaldo, seguridad, estabilidad | `rx_matriz_z3` |
| 9 | Impredecibilidad de las trayectorias | `rx_matriz_z3\ventanas.csv` |
| 10 | Oscilaciones de potencia (F3) y PSB | matriz + `disparos.csv` |
| 11 | Crowbar a 8 m/s y sensibilidad del MOV | `crowbar8_ninebus`, `mov_ninebus` |

**Cómo usarlo**
1. Corre antes (una vez) `python analizar_matriz_z3_ninebus.py` y `python comparar_matriz_bera.py` en la carpeta `Python\3.9`
   (las secciones 8-10 y 2 leen sus salidas). Las secciones 6-7 crean una caché (`revision_cache\`) la 1.ª vez (varios minutos).
2. Ajusta `BASE` y `RAIZ_DATASET` en la celda de configuración (o con las variables de entorno `NB9_BASE`, `NB9_DATASET`).
3. Las celdas que muestran un caso tienen variables arriba (`CASO_PILOTO`, `ID_MATRIZ`, `RELE`...): cámbialas y vuelve a correr la celda.

Requisitos: `numpy`, `pandas`, `matplotlib`, `scipy` (Python normal, no el de PowerFactory).
Impedancias en **ohm primarios** (230 kV). Tiempos en **ciclos** (50 Hz en el modelo, 60 Hz en Bera: se comparan ciclo a ciclo).
""")

md("## 0. Configuración")
code(r'''
import os
BASE = os.environ.get("NB9_BASE", r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9")
RAIZ_DATASET = os.environ.get("NB9_DATASET", r"D:\Dataset\wind farm data\wind farm data")
CACHE = os.path.join(BASE, "revision_cache")          # rasgos por caso (se crea sola)
FIGS = os.path.join(BASE, "revision_figuras")         # PNG de las figuras si GUARDAR_FIG
GUARDAR_FIG = True
RECALCULAR_CACHE = False                               # True: rehace la cache de rasgos
FAMILIAS_RASGOS = ["F2_Z3_SOSTENIDA", "F1_FALLA", "F7_FALLA_EN_ESTRES"]   # familias para infeed / I1-I2
MAX_CASOS_RASGOS = None                                # p. ej. 300 para una prueba rapida
''')

code(r'''
import io, re, sys, math, time, warnings
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.lines import Line2D
warnings.filterwarnings("ignore", category=RuntimeWarning)
%matplotlib inline
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_rows", 300)
os.makedirs(CACHE, exist_ok=True)
os.makedirs(FIGS, exist_ok=True)

# --- definiciones del analisis (zonas, lazos, reles, camino geometrico): se ejecuta la parte de
#     definiciones de analizar_matriz_z3_ninebus.py (que a su vez ejecuta la de rx_piloto_ninebus.py)
F_AN = os.path.join(BASE, "analizar_matriz_z3_ninebus.py")
_cod = io.open(F_AN, encoding="utf-8").read()
_MARCA = "# ----------------------------------------------------------------------------- principal"
assert _MARCA in _cod, "no encontre la seccion de definiciones en analizar_matriz_z3_ninebus.py"
G = {"__file__": F_AN, "__name__": "defs_analizar"}
_argv = sys.argv
sys.argv = ["notebook"]
try:
    exec(compile(_cod.split(_MARCA)[0], F_AN, "exec"), G)
finally:
    sys.argv = _argv
for _k in ("F", "N_RELE", "A", "ZL", "TOPO", "RELES2", "POLY", "POLY_INT", "POLY_EXT", "LAZOS", "I_MIN_KA",
           "T_ZONA", "XC_SERIE", "UNIDA", "fasor", "lazos_rele", "z_camino", "zona_geom", "falla_de",
           "falla_de_txt", "dentro", "memoria_v", "estabilidad_de", "ventanas_de"):
    globals()[_k] = G[_k]

I_BASE = 200.0 / (math.sqrt(3) * 230.0)              # kA (200 MVA, 230 kV): base de Bera
TIPOS = ["ag", "bg", "cg", "ab", "bc", "ac", "abg", "bcg", "acg", "abcg"]
UBIC_PILOTO = {1: "Bus 1'", 2: "Bus T33", 3: "Bus 2'", 4: "L2'-9 10%", 5: "L2'-9 50%", 6: "Bus 9C",
               7: "L4-9 50%", 8: "L8-9 50%"}
COL_CTX = {"DFIG 8": "#fdae61", "DFIG 9": "#f46d43", "DFIG 11": "#a50026",
           "SYNC_EQ 8": "#abd9e9", "SYNC_EQ 9": "#4575b4", "SYNC_EQ 11": "#313695", "SIN_PARQUE": "#555555"}
ORDEN_CTX = list(COL_CTX)
COL_VIENTO = {8: "#1b9e77", 9: "#d95f02", 11: "#7570b3", 22: "#e7298a"}
print("reles:", ", ".join(RELES2))
print("BASE:", BASE)
''')

code(r'''
# ----------------------------------------------------------------------------- utilidades
def ctx_de(var, v):
    try:
        return "%s %d" % (var, int(float(v)))
    except Exception:
        return str(var)


def guardar(fig, nombre):
    if GUARDAR_FIG:
        fig.savefig(os.path.join(FIGS, nombre + ".png"), dpi=130, bbox_inches="tight")


def mapa_calor(ax, T, fmt="{:.0f}", cmap="RdYlGn_r", vmin=None, vmax=None, titulo="", cbar=True, fs=8):
    """mapa de calor anotado de un DataFrame (filas x columnas)"""
    T = T.copy()
    M = T.values.astype(float)
    im = ax.imshow(np.ma.masked_invalid(M), cmap=cmap, vmin=vmin, vmax=vmax, aspect="auto")
    ax.set_xticks(range(T.shape[1]))
    ax.set_xticklabels([str(c) for c in T.columns], rotation=40, ha="right", fontsize=fs)
    ax.set_yticks(range(T.shape[0]))
    ax.set_yticklabels([str(i) for i in T.index], fontsize=fs)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if np.isfinite(M[i, j]):
                r, g, b, _ = im.cmap(im.norm(M[i, j]))
                ax.text(j, i, fmt.format(M[i, j]), ha="center", va="center", fontsize=fs,
                        color="white" if 0.299 * r + 0.587 * g + 0.114 * b < 0.5 else "black")
    ax.set_title(titulo, fontsize=10)
    if cbar:
        plt.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    return im


def dibujar_zonas(ax, rele, psb=False):
    for k, c in ((3, "#2c7bb6"), (2, "#fdae61"), (1, "#d7191c")):
        ax.add_patch(Polygon(POLY[rele][k], closed=True, fill=False, ec=c, lw=1.1))
    if psb:
        for p in (POLY_INT[rele], POLY_EXT[rele]):
            ax.add_patch(Polygon(p, closed=True, fill=False, ec="gray", ls=":", lw=0.8))
    ax.axhline(0, color="k", lw=0.4)
    ax.axvline(0, color="k", lw=0.4)


def encuadre(ax, rele, psb=False, margen=1.15, tope=2.0):
    """encuadre: la caracteristica (Z3 o blinder externo) mas la trayectoria dibujada (percentiles 8-92),
    limitado a 'tope' veces la caracteristica"""
    p = POLY_EXT[rele] if psb else POLY[rele][3]
    x0, x1 = min(p[:, 0].min(), -20.0), p[:, 0].max()
    y0, y1 = min(p[:, 1].min(), -20.0), p[:, 1].max()
    xs, ys = [], []
    for ln in ax.lines:
        xd, yd = np.asarray(ln.get_xdata(), float), np.asarray(ln.get_ydata(), float)
        if len(xd) > 2:
            ok = np.isfinite(xd) & np.isfinite(yd)
            xs.append(xd[ok]); ys.append(yd[ok])
    if xs and sum(len(x) for x in xs):
        xa, ya = np.concatenate(xs), np.concatenate(ys)
        x0, x1 = min(x0, np.percentile(xa, 8)), max(x1, np.percentile(xa, 92))
        y0, y1 = min(y0, np.percentile(ya, 8)), max(y1, np.percentile(ya, 92))
    w, h = p[:, 0].max() - min(p[:, 0].min(), 0), p[:, 1].max() - min(p[:, 1].min(), 0)
    x0, x1 = max(x0, -tope * w), min(x1, tope * w)
    y0, y1 = max(y0, -tope * h), min(y1, tope * h)
    ax.set_xlim(x0 * margen if x0 < 0 else x0 - 5, x1 * margen)
    ax.set_ylim(y0 * margen if y0 < 0 else y0 - 5, y1 * margen)
    ax.set_aspect("equal", adjustable="datalim")


def caja(ax, datos, etiquetas, colores=None):
    datos = [d if len(d) else [np.nan] for d in datos]
    bp = ax.boxplot(datos, showfliers=False, patch_artist=True)
    ax.set_xticks(range(1, len(etiquetas) + 1))
    ax.set_xticklabels(etiquetas, rotation=30, ha="right")
    for i, patch in enumerate(bp["boxes"]):
        patch.set_facecolor(colores[i] if colores else "#bbbbbb")
        patch.set_alpha(0.6)
    return bp


def ruta_win(raiz, rel):
    return os.path.join(raiz, *str(rel).replace("/", "\\").split("\\"))


# fasores deslizantes de un ciclo SIN filtro para las comparaciones de corriente (128 muestras/ciclo,
# igual que comparar_matriz_bera.py): |I1|, |I2|, |I0| en cada muestra
E128 = np.exp(-2j * np.pi * np.arange(128) / 128)


def fasor_desl(x):
    out = np.full(len(x), np.nan + 0j)
    out[127:] = np.sqrt(2) / 128 * np.convolve(np.asarray(x, float), E128[::-1], "valid")
    return out


def secuencias_desl(X):
    fa, fb, fc = (fasor_desl(X[:, j]) for j in range(3))
    return (fa + A * fb + A * A * fc) / 3, (fa + A * A * fb + A * fc) / 3, (fa + fb + fc) / 3


def trayectoria(D, rele, n_ciclo, t_falla=0.0):
    """impedancias de los 6 lazos y de secuencia positiva del rele, con direccional de memoria desde t_falla"""
    z, z1, lz, ang = lazos_rele(D, n_ciclo, rele, {})
    t_rel = D["t_ciclos"].values[::n_ciclo // N_RELE]
    k_f = int(np.argmax(t_rel >= t_falla))
    ade = {}
    for e, (v, i) in lz.items():
        vm = memoria_v(v, k_f)
        with np.errstate(all="ignore"):
            ade[e] = np.cos(np.angle(vm) - np.angle(i) - ang) > 0
    return t_rel, z, z1, ade


def reles_en(D):
    return [r for r, v in RELES2.items() if "%s_a" % v[0] in D.columns and "%s_a" % v[1] in D.columns]
''')

code(r'''
# ----------------------------------------------------------------------------- indices
F_IP = os.path.join(BASE, "piloto_ninebus", "indice_piloto.csv")
IDX_P = pd.read_csv(F_IP).drop_duplicates("id", keep="last") if os.path.isfile(F_IP) else pd.DataFrame()
F_IM = os.path.join(BASE, "matriz_z3_ninebus", "indice_matriz.csv")
IDX_M = pd.read_csv(F_IM, dtype=str, keep_default_na=False) if os.path.isfile(F_IM) else pd.DataFrame()
if len(IDX_M):
    IDX_M = IDX_M[IDX_M.perfil != "PRUEBA"].drop_duplicates("archivo", keep="last").reset_index(drop=True)
    IDX_M["ctx"] = [ctx_de(a, b) for a, b in zip(IDX_M.variante, IDX_M.viento_ms)]
    IDX_M["ruta"] = [ruta_win(os.path.join(BASE, "matriz_z3_ninebus"), a) for a in IDX_M.archivo]
    IDX_M["existe"] = [os.path.isfile(r) for r in IDX_M.ruta]
print("piloto: %d casos en el indice" % len(IDX_P))
if len(IDX_M):
    print("matriz: %d casos en el indice, %d con archivo" % (len(IDX_M), IDX_M.existe.sum()))
    T = pd.crosstab(IDX_M.familia, IDX_M.ctx)[[c for c in ORDEN_CTX if c in set(IDX_M.ctx)]]
    fig, ax = plt.subplots(figsize=(9, 4))
    mapa_calor(ax, T, cmap="Blues", titulo="Matriz Z3: casos por familia y variante", cbar=False)
    plt.tight_layout(); guardar(fig, "00_casos_matriz"); plt.show()


def caso_matriz(id_, ctx):
    """fila del indice (str) y DataFrame del caso"""
    r = IDX_M[(IDX_M.id == id_) & (IDX_M.ctx == ctx)]
    if not len(r) or not r.iloc[-1].existe:
        return None, None
    r = r.iloc[-1]
    return r, pd.read_csv(r.ruta)
''')

# =====================================================================================================
md(r"""
## 1. Escenarios de viento y despacho

Viento del dataset de Bera: 8, 9, 11 y 22 m/s. En el modelo, 22 m/s = 11 m/s en potencia (potencia nominal), por eso
la matriz usa **8 / 9 / 11 m/s** y el piloto además 22 m/s. Al bajar el viento, G1 (barra oscilante) toma la diferencia
para que la carga (≈ 315 MW) quede igual. **SYNC_EQ** = máquina síncrona equivalente con el mismo P y Q que el parque en
cada viento (aísla el efecto de la tecnología). **SIN_PARQUE** = sin el parque (G1 lo reemplaza todo).

La tabla se calcula del registro de prefalla (promedio de los ciclos −6 a −0,5) de un caso F1 por variante.
""")
code(r'''
filas = []
for ctx in ORDEN_CTX:
    sel = IDX_M[(IDX_M.ctx == ctx) & (IDX_M.familia == "F1_FALLA") & IDX_M.existe] if len(IDX_M) else []
    if not len(sel):
        continue
    D = pd.read_csv(sel.iloc[0].ruta)
    pre = D[D.t_ciclos < -0.5]
    f = {"variante": ctx}
    for c in ("G1_P", "G2_P", "G3_P"):
        f[c + " (MW)"] = pre[c].mean() if c in pre else np.nan
    if "DFIG_P" in pre:
        f["parque P (MW)"] = pre.DFIG_P.mean()
        f["parque Q (Mvar)"] = pre.DFIG_Q.mean()
        f["velocidad (pu)"] = pre.DFIG_speed.mean()
        f["deslizamiento s"] = 1 - pre.DFIG_speed.mean()
        f["f rotor (1-s) f0 / f0"] = pre.DFIG_speed.mean()
    elif "SYNC_P" in pre:
        f["parque P (MW)"] = pre.SYNC_P.mean()
    carga = sum(pre[c].mean() for c in ("Load4_P", "Load6_P", "Load8_P") if c in pre)
    f["carga (MW)"] = carga
    f["penetracion (% carga)"] = 100 * f.get("parque P (MW)", 0) / carga if carga else np.nan
    filas.append(f)
VIENTO = pd.DataFrame(filas).set_index("variante")
display(VIENTO.round(3))

# piloto: velocidad y potencia por viento (incluye 22 m/s)
if len(IDX_P):
    filas = []
    for v, g in IDX_P.groupby("viento_ms"):
        ruta = os.path.join(BASE, "piloto_ninebus", g.iloc[0].csv)
        if os.path.isfile(ruta):
            pre = pd.read_csv(ruta).query("t_ciclos < -0.5")
            filas.append({"viento (m/s)": v, "P parque (MW)": pre.P.mean(), "velocidad (pu)": pre.speed.mean(),
                          "s": 1 - pre.speed.mean(), "casos piloto": len(g)})
    display(pd.DataFrame(filas).round(3))
''')

# =====================================================================================================
md(r"""
## 2. Comparación con Ber23 — mapas de calor de errores en CTw

Métrica de toda la calibración (`comparar_matriz_bera.py`): DFT de un ciclo (128 muestras) en los ciclos 1 a 6 de la falla,
|I1|, |I2|, |I0| normalizadas por |I1| de prefalla; error = media|modelo − Bera| / max(media Bera, 0,5) en %. Pico: error
relativo del pico del primer ciclo. Si `tabla_casos.csv` no existe, la celda siguiente la recalcula desde los CSV del piloto
y el dataset.
""")
code(r'''
F_TC = os.path.join(BASE, "comparacion_bera", "tabla_casos.csv")
GRUPO = {"ag": "1F-T", "bg": "1F-T", "cg": "1F-T", "ab": "2F", "bc": "2F", "ac": "2F",
         "abg": "2F-T", "bcg": "2F-T", "acg": "2F-T", "abcg": "3F"}


def leer_bera(archivo, k):
    """corrientes ia, ib, ic de Bera (pu, 7680 Hz = 128 muestras por ciclo de 60 Hz) y muestra de la falla"""
    ruta = ruta_win(RAIZ_DATASET, archivo)
    if not os.path.isfile(ruta):
        return None, None
    X = np.loadtxt(ruta, delimiter=",", usecols=(0, 1, 2))
    return X, int(round((100.0 + 3.33333 * int(k)) * 7.68))


def leer_piloto(id_):
    r = IDX_P[IDX_P.id == id_]
    if not len(r):
        return None, None
    r = r.iloc[-1]
    ruta = os.path.join(BASE, "piloto_ninebus", r.csv)
    return r, (pd.read_csv(ruta) if os.path.isfile(ruta) else None)


def metricas_ciclo(X, e):
    """|I1|,|I2|,|I0| de los ciclos 1..6 (normalizadas por |I1| de prefalla) y pico del 1.er ciclo"""
    i1, i2, i0 = secuencias_desl(X)
    pre = abs(i1[e - 1])
    cic = np.array([[abs(s[e + 128 * c - 1]) for s in (i1, i2, i0)] for c in range(1, 7)]) / pre
    return pre, cic, np.abs(X[e:e + 128]).max() / np.abs(X[e - 128:e]).max()


if os.path.isfile(F_TC):
    TC = pd.read_csv(F_TC)
    print("tabla_casos.csv: %d casos" % len(TC))
else:
    filas = []
    for _, r in IDX_P[IDX_P.k == 0].iterrows():
        _, D = leer_piloto(r.id)
        Xb, eb = leer_bera(r.archivo_dataset, r.k)
        if D is None or Xb is None:
            continue
        Xm = D[["Iw_a", "Iw_b", "Iw_c"]].values / I_BASE
        em = int(np.argmax(D.t_ciclos.values >= 0))
        pm, cm, km = metricas_ciclo(Xm, em)
        pb, cb, kb = metricas_ciclo(Xb, eb)
        f = {"id": r.id, "viento": int(r.viento_ms), "ubicacion": int(r.ubicacion), "tipo": r.tipo, "k": 0,
             "grupo": GRUPO[r.tipo], "I1pre_mod_pu": pm, "I1pre_bera_pu": pb}
        for j, n in enumerate(("I1", "I2", "I0")):
            f[n + "_mod"], f[n + "_bera"] = cm[:, j].mean(), cb[:, j].mean()
            f["err_%s_pct" % n] = 100 * np.mean(np.abs(cm[:, j] - cb[:, j])) / max(cb[:, j].mean(), 0.5)
        f["pico_mod"], f["pico_bera"], f["err_pico_pct"] = km, kb, 100 * (km - kb) / kb
        filas.append(f)
    TC = pd.DataFrame(filas)
    print("tabla recalculada: %d casos" % len(TC))
if len(TC):
    TC["I2/I1_mod"] = TC.I2_mod / TC.I1_mod
    TC["I2/I1_bera"] = TC.I2_bera / TC.I1_bera
    TC["dI1_pct"] = 100 * (TC.I1_mod - TC.I1_bera) / TC.I1_bera      # signo: + modelo mayor que Bera
    display(TC.groupby("viento")[["err_I1_pct", "err_I2_pct", "err_I0_pct", "err_pico_pct", "dI1_pct"]].mean().round(1))
''')
code(r'''
def mapas_bera(campo, titulo, cmap="RdYlGn_r", vmin=0, vmax=60, fmt="{:.0f}"):
    vientos = sorted(TC.viento.unique())
    fig, axs = plt.subplots(1, len(vientos), figsize=(4.3 * len(vientos), 4.2), squeeze=False)
    for ax, v in zip(axs[0], vientos):
        T = TC[TC.viento == v].pivot_table(index="ubicacion", columns="tipo", values=campo, aggfunc="mean")
        T = T[[t for t in TIPOS if t in T.columns]]
        T.index = ["%d %s" % (u, UBIC_PILOTO.get(u, "")) for u in T.index]
        mapa_calor(ax, T, fmt=fmt, cmap=cmap, vmin=vmin, vmax=vmax, titulo="%s m/s" % v, cbar=(v == vientos[-1]))
    fig.suptitle(titulo, fontsize=11)
    plt.tight_layout()
    guardar(fig, "02_bera_" + re.sub(r"\W+", "_", campo))
    plt.show()


if len(TC):
    mapas_bera("err_I1_pct", "Error de |I1| en falla contra Ber23 (%), ubicacion x tipo de falla")
    mapas_bera("err_I2_pct", "Error de |I2| en falla contra Ber23 (%)")
    mapas_bera("err_I0_pct", "Error de |I0| en falla contra Ber23 (%)")
    mapas_bera("err_pico_pct", "Error del pico del 1.er ciclo (%; + = modelo mayor)", cmap="RdBu_r", vmin=-50, vmax=50)
    mapas_bera("dI1_pct", "Diferencia de |I1| modelo - Bera (% de Bera; - = modelo menor)", cmap="RdBu_r", vmin=-50, vmax=50)
''')

# =====================================================================================================
md(r"""
## 3. Corrientes en CTw: modelo vs Ber23

Ondas de fase normalizadas por el pico de prefalla, y |I1|, |I2| deslizantes (DFT de un ciclo, sin filtro) normalizadas por
|I1| de prefalla. Eje x en ciclos desde la falla (50 Hz modelo, 60 Hz Bera). Cambia `CASO_PILOTO` para ver otro caso
(formato `v<viento>_loc<u>_<tipo>_k<k>`).
""")
code(r'''
CASO_PILOTO = "v11_loc7_ag_k0"


def comparar_corriente(id_, ax_onda=None, ax_seq=None, leyenda=True):
    r, D = leer_piloto(id_)
    if D is None:
        if ax_onda is not None:
            print("no hay CSV del piloto para", id_)
        return None
    Xm = D[["Iw_a", "Iw_b", "Iw_c"]].values / I_BASE
    em = int(np.argmax(D.t_ciclos.values >= 0))
    tm = (np.arange(len(Xm)) - em) / 128.0
    Xb, eb = leer_bera(r.archivo_dataset, r.k)
    curvas = [("modelo", Xm, em, tm, "-")]
    if Xb is not None:
        curvas.append(("Ber23", Xb, eb, (np.arange(len(Xb)) - eb) / 128.0, "--"))
    out = {}
    for nom, X, e, t, ls in curvas:
        pk = np.abs(X[e - 128:e]).max()
        i1, i2, i0 = secuencias_desl(X)
        pre = abs(i1[e - 1])
        if ax_onda is not None:
            for j, c in enumerate(("#d62728", "#2ca02c", "#1f77b4")):
                ax_onda.plot(t, X[:, j] / pk, ls, color=c, lw=0.9, alpha=0.9 if nom == "modelo" else 0.7)
        if ax_seq is not None:
            ax_seq.plot(t, np.abs(i1) / pre, ls, color="k", lw=1.2, label="|I1| " + nom)
            ax_seq.plot(t, np.abs(i2) / pre, ls, color="#9467bd", lw=1.2, label="|I2| " + nom)
        out[nom] = (t, np.abs(i1) / pre, np.abs(i2) / pre)
    for ax in (ax_onda, ax_seq):
        if ax is not None:
            ax.set_xlim(-2, 7.5)
            ax.axvline(0, color="gray", lw=0.6)
            ax.axvline(6, color="gray", lw=0.6, ls=":")
            ax.grid(alpha=0.3)
    if ax_seq is not None and leyenda:
        ax_seq.legend(fontsize=7, ncol=2)
    return out


if len(IDX_P):
    fig, axs = plt.subplots(2, 1, figsize=(11, 6.5), sharex=True)
    comparar_corriente(CASO_PILOTO, axs[0], axs[1])
    axs[0].set_title("%s: corrientes de fase en CTw (continuo = modelo, discontinuo = Ber23)" % CASO_PILOTO)
    axs[0].set_ylabel("i / pico prefalla")
    axs[1].set_ylabel("|I| / |I1| prefalla")
    axs[1].set_xlabel("ciclos desde la falla")
    plt.tight_layout(); guardar(fig, "03_corriente_" + CASO_PILOTO); plt.show()
''')
code(r'''
# galeria: |I1| e |I2| de las 8 ubicaciones para un viento y un tipo de falla
VIENTO_GAL, TIPO_GAL = 11, "ag"
if len(IDX_P):
    fig, axs = plt.subplots(2, 4, figsize=(16, 6.5), sharex=True, sharey=True)
    for ax, u in zip(axs.flat, range(1, 9)):
        id_ = "v%02d_loc%d_%s_k0" % (VIENTO_GAL, u, TIPO_GAL)
        if (IDX_P.id == id_).any():
            comparar_corriente(id_, None, ax, leyenda=(u == 1))
        ax.set_title("loc %d (%s)" % (u, UBIC_PILOTO[u]), fontsize=9)
    fig.suptitle("|I1| (negro) e |I2| (morado) en CTw, %d m/s, %s: continuo = modelo, discontinuo = Ber23"
                 % (VIENTO_GAL, TIPO_GAL), fontsize=11)
    plt.tight_layout(); guardar(fig, "03_galeria_I1_I2_v%d_%s" % (VIENTO_GAL, TIPO_GAL)); plt.show()
''')
code(r'''
# I2/I1 en falla: modelo vs Bera (mapa por ubicacion x tipo) y dispersion
if len(TC):
    vientos = sorted(TC.viento.unique())
    fig, axs = plt.subplots(1, len(vientos), figsize=(4.3 * len(vientos), 4.2), squeeze=False)
    for ax, v in zip(axs[0], vientos):
        g = TC[TC.viento == v].assign(d=lambda x: x["I2/I1_mod"] - x["I2/I1_bera"])
        T = g.pivot_table(index="ubicacion", columns="tipo", values="d")
        T = T[[t for t in TIPOS if t in T.columns]]
        mapa_calor(ax, T, fmt="{:+.2f}", cmap="RdBu_r", vmin=-0.4, vmax=0.4, titulo="%s m/s" % v, cbar=(v == vientos[-1]))
    fig.suptitle("I2/I1 modelo - I2/I1 Ber23 en CTw (ciclos 1-6)", fontsize=11)
    plt.tight_layout(); guardar(fig, "03_I2_I1_mapa"); plt.show()

    fig, axs = plt.subplots(1, 2, figsize=(11, 4.5))
    for v, g in TC.groupby("viento"):
        axs[0].scatter(g.I1_bera, g.I1_mod, s=18, label="%s m/s" % v, color=COL_VIENTO.get(v))
        axs[1].scatter(g["I2/I1_bera"], g["I2/I1_mod"], s=18, color=COL_VIENTO.get(v))
    for ax, t in zip(axs, ("|I1| en falla / |I1| prefalla", "I2/I1 en falla")):
        lim = [0, max(ax.get_xlim()[1], ax.get_ylim()[1])]
        ax.plot(lim, lim, "k--", lw=0.8)
        ax.set_xlabel("Ber23"); ax.set_ylabel("modelo"); ax.set_title(t); ax.grid(alpha=0.3)
    axs[0].legend()
    plt.tight_layout(); guardar(fig, "03_dispersion_I1_I2"); plt.show()
''')

# =====================================================================================================
md(r"""
## 4. Trayectorias R-X del piloto

Mismo procesamiento que la matriz (Butterworth 400 Hz, 32 muestras/ciclo, DFT de un ciclo, k0 de la línea). Se dibuja el
**lazo de la falla** (`ag` → AG, `bc` → BC, `abcg` → AB) entre 0 y 6 ciclos; círculo = inicio, cuadrado = fin. Cada color
es un viento (k = 0). Bera no publica tensiones, así que no hay R-X de Bera; la curva negra discontinua (si existe en
`reinyeccion_ninebus\`) es el modelo con la corriente de Bera reinyectada en CTw (**solo diagnóstico**).
Relés del piloto: DR2'9 (el de Ber23), R9-2', R4-9, R9C-4, R8-9, R9-8.
""")
code(r'''
RELE_PILOTO = "DR2'9"
UBIC_GAL = [4, 5, 6, 7, 8]
TIPOS_GAL = ["ag", "bc", "abcg"]


def rx_seg(D, rele, tipo, n_ciclo=128, t0=0.0, ciclos=6.0, lazo=None):
    t_rel, z, z1, ade = trayectoria(D, rele, n_ciclo, t0)
    e = lazo or LAZOS[tipo][0]
    m = (t_rel >= t0) & (t_rel <= t0 + ciclos) & np.isfinite(z[e])
    return z[e][m], ade[e][m]


def galeria_rx_piloto(rele, ubics, tipos, vientos=(8, 9, 11, 22)):
    fig, axs = plt.subplots(len(ubics), len(tipos), figsize=(4.2 * len(tipos), 3.9 * len(ubics)), squeeze=False)
    for i, u in enumerate(ubics):
        for j, tp in enumerate(tipos):
            ax = axs[i, j]
            dibujar_zonas(ax, rele)
            for v in vientos:
                _, D = leer_piloto("v%02d_loc%d_%s_k0" % (v, u, tp))
                if D is None or rele not in reles_en(D):
                    continue
                zz, _ = rx_seg(D, rele, tp)
                if len(zz):
                    ax.plot(zz.real, zz.imag, "-", color=COL_VIENTO[v], lw=1.1)
                    ax.plot(zz.real[0], zz.imag[0], "o", color=COL_VIENTO[v], ms=4)
                    ax.plot(zz.real[-1], zz.imag[-1], "s", color=COL_VIENTO[v], ms=4)
            ruta_r = os.path.join(BASE, "reinyeccion_ninebus", "rep_v11_loc%d_%s_k0.csv" % (u, tp))
            if os.path.isfile(ruta_r):
                Dr = pd.read_csv(ruta_r)
                if rele in reles_en(Dr):
                    zz, _ = rx_seg(Dr, rele, tp)
                    ax.plot(zz.real, zz.imag, "--", color="k", lw=0.9)
            encuadre(ax, rele)
            ax.set_title("%s | loc %d (%s) | %s" % (rele, u, UBIC_PILOTO[u], tp), fontsize=9)
            ax.grid(alpha=0.25)
    hand = [Line2D([], [], color=COL_VIENTO[v], label="%d m/s" % v) for v in vientos] + \
           [Line2D([], [], color="k", ls="--", label="Bera reinyectada (diag.)")]
    axs[0, 0].legend(handles=hand, fontsize=7, loc="lower right")
    plt.tight_layout()
    return fig


if len(IDX_P):
    fig = galeria_rx_piloto(RELE_PILOTO, UBIC_GAL, TIPOS_GAL)
    guardar(fig, "04_rx_piloto_" + RELE_PILOTO.replace("'", "p")); plt.show()
''')
code(r'''
# los otros reles del piloto, para la falla en Line 4-9 (loc 7) y en Line 8-9 (loc 8)
if len(IDX_P):
    for rele in ("R9-2'", "R4-9", "R9C-4", "R8-9", "R9-8"):
        fig = galeria_rx_piloto(rele, [6, 7, 8], TIPOS_GAL)
        guardar(fig, "04_rx_piloto_" + rele.replace("'", "p")); plt.show()
''')
code(r'''
# resumen de zonas del piloto (rx_piloto_ninebus.py): veredicto de DR2'9 por ubicacion x tipo y viento
F_RP = os.path.join(BASE, "rx_piloto", "rx_piloto_resumen.csv")
if os.path.isfile(F_RP):
    RP = pd.read_csv(F_RP)
    RP["viento"] = RP.id.str.extract(r"v(\d+)_")[0].astype(int)
    S = RP[(RP.rele == "DR2'9") & (RP.k == 0)]
    vientos = sorted(S.viento.unique())
    fig, axs = plt.subplots(1, len(vientos), figsize=(4.3 * len(vientos), 4.2), squeeze=False)
    for ax, v in zip(axs[0], vientos):
        T = S[S.viento == v].pivot_table(index="ubicacion", columns="tipo", values="zona", aggfunc="first")
        T = T[[t for t in TIPOS if t in T.columns]]
        mapa_calor(ax, T, fmt="Z{:.0f}", cmap="viridis_r", vmin=0, vmax=3, titulo="%d m/s" % v, cbar=False)
    fig.suptitle("Piloto: zona alcanzada por DR2'9 (lazos de la falla; Z0 = no ve). Esperado: loc 1-3 nada, 4-5 Z1, 6-8 Z2/Z3",
                 fontsize=10)
    plt.tight_layout(); guardar(fig, "04_zonas_piloto_DR29"); plt.show()
    display(pd.crosstab([S.viento], S.veredicto))
''')

# =====================================================================================================
md(r"""
## 5. Trayectorias R-X de la matriz: DFIG vs SYNC_EQ vs SIN_PARQUE

Para una misma falla (`ID_MATRIZ`) se superponen las variantes: filas = relés, columnas = viento. SIN_PARQUE (gris) es el
mismo en las tres columnas. Lazo de la falla, primeros `CICLOS_RX` ciclos de la ventana de falla. Zonas Z1 (rojo),
Z2 (naranja), Z3 (azul) y blinders del PSB (punteado). IDs de ejemplo: `F1_loc7_ag_R0p01`, `F2_L89_50_abcg_R0p01`,
`F2_L49_10_bc_R50`, `F2_L89_50_abcg_R0p01`, `F4_c15_d10_loc8_abcg_R0p01`.
""")
code(r'''
ID_MATRIZ = "F2_L49_10_abcg_R0p01"
RELES_RX = ["DR2'9", "R4-9", "R8-9", "R5-4", "R7-8"]
CICLOS_RX = 8.0


def ventana_falla(r, D):
    t_rel = D["t_ciclos"].values[::int(float(r.n_ciclo)) // N_RELE]
    for v in ventanas_de(r, float(t_rel[-1]) + 1e-9):
        if v[0] in ("falla", "falla_ini") and v[3]:
            return v
    return None


def comparar_rx_matriz(id_, reles, ciclos=CICLOS_RX):
    vientos = ["8", "9", "11"]
    fig, axs = plt.subplots(len(reles), 3, figsize=(13, 4.0 * len(reles)), squeeze=False)
    cache = {}
    for ctx in ORDEN_CTX:
        r, D = caso_matriz(id_, ctx)
        if D is None:
            continue
        v = ventana_falla(r, D)
        if v is None:
            continue
        nv, ta, tb, lazos, tmem, fl = v
        n_ciclo = int(float(r.n_ciclo))
        for i, rele in enumerate(reles):
            if rele not in reles_en(D) or (ctx == "SIN_PARQUE" and rele == "DR2'9"):
                continue
            zz, _ = rx_seg(D, rele, None, n_ciclo, ta, min(ciclos, tb - ta), lazo=lazos[0])
            cols = range(3) if ctx == "SIN_PARQUE" else [vientos.index(ctx.split()[1])]
            for j in cols:
                ax = axs[i, j]
                ax.plot(zz.real, zz.imag, "-", color=COL_CTX[ctx], lw=1.2 if ctx != "SIN_PARQUE" else 0.9)
                if len(zz):
                    ax.plot(zz.real[0], zz.imag[0], "o", color=COL_CTX[ctx], ms=4)
                    ax.plot(zz.real[-1], zz.imag[-1], "s", color=COL_CTX[ctx], ms=4)
                cache[(i, j)] = (rele, lazos[0], fl)
    for i, rele in enumerate(reles):
        for j, vv in enumerate(vientos):
            ax = axs[i, j]
            dibujar_zonas(ax, rele, psb=True)
            encuadre(ax, rele, psb=True)
            info = cache.get((i, j))
            zg = zona_geom(rele, info[2]) if info else np.nan
            ax.set_title("%s | %s m/s | lazo %s | zona geom. %s" % (rele, vv, info[1] if info else "-",
                         ("Z%d" % zg) if (info and np.isfinite(zg) and zg) else "fuera"), fontsize=9)
            ax.grid(alpha=0.25)
            if info and info[2] is not None:
                zc = z_camino(rele, info[2])
                if zc is not None:
                    ax.plot(zc.real, zc.imag, "*", color="gold", ms=12, mec="k", label="Z geometrica")
    if not cache:
        print("no encontre archivos de", id_, "(revisa el ID en matriz_z3_ninebus\\indice_matriz.csv)")
    hand = [Line2D([], [], color=COL_CTX[c], label=c) for c in ORDEN_CTX] + \
           [Line2D([], [], marker="*", color="gold", mec="k", ls="", ms=10, label="Z geometrica (sin infeed)")]
    axs[0, 0].legend(handles=hand, fontsize=7, loc="lower right")
    fig.suptitle(id_, fontsize=12)
    plt.tight_layout()
    return fig


if len(IDX_M):
    fig = comparar_rx_matriz(ID_MATRIZ, RELES_RX)
    guardar(fig, "05_rx_matriz_" + ID_MATRIZ); plt.show()
''')
code(r'''
# galeria rapida: DR2'9 en varias fallas F1 (11 m/s; DFIG vs SYNC_EQ vs SIN_PARQUE no aplica a DR2'9)
IDS_GAL = ["F1_loc4_ag_R0p01", "F1_loc5_bc_R0p01", "F1_loc6_abcg_R0p01", "F1_loc7_ag_R0p01", "F1_loc7_bc_R0p01",
           "F1_loc8_abcg_R0p01"]
RELE_GAL = "DR2'9"
if len(IDX_M):
    fig, axs = plt.subplots(2, 3, figsize=(14, 9))
    for ax, id_ in zip(axs.flat, IDS_GAL):
        dibujar_zonas(ax, RELE_GAL, psb=True)
        for ctx in ORDEN_CTX:
            r, D = caso_matriz(id_, ctx)
            if D is None or RELE_GAL not in reles_en(D) or ctx == "SIN_PARQUE":
                continue
            v = ventana_falla(r, D)
            zz, _ = rx_seg(D, RELE_GAL, None, int(float(r.n_ciclo)), v[1], 6.0, lazo=v[3][0])
            ax.plot(zz.real, zz.imag, "-", color=COL_CTX[ctx], lw=1.1, label=ctx)
        encuadre(ax, RELE_GAL)
        ax.set_title(id_, fontsize=9); ax.grid(alpha=0.25)
    axs[0, 0].legend(fontsize=7)
    plt.tight_layout(); guardar(fig, "05_galeria_" + RELE_GAL.replace("'", "p")); plt.show()
''')

# =====================================================================================================
md(r"""
## 6. Efecto infeed

Para una falla en la línea adyacente (más allá de la barra remota *y* del relé), la impedancia aparente es
$Z_{ap} \approx Z_L + K\,Z_{tramo}$ con $K = I_{adyacente\ en\ y} / I_{rele}$ (secuencia positiva). Con $K>1$ (aporte de
otras fuentes en *y*) el relé **subalcanza**; con $K<1$ (corriente que sale por otra rama) **sobrealcanza**.
La caché calcula para cada caso y relé (ciclos 2-5 de la falla):

* `K_medido` = |I lazo adyacente en la barra remota| / |I lazo relé| (corrientes del lazo de la falla, con el k0 de cada
  línea; es la K que entra en la impedancia del lazo) y `K1_medido` = lo mismo con secuencia positiva;
* `K_aparente` = |(Z_ap − Z_L)/(Z_geom − Z_L)| (lo que "ve" el relé) y `ratio_Z` = |Z_ap| / |Z_geom|;
* |I1|, |I2|, |I0| del relé, I2/I1 y la impedancia del lazo de la falla (para la sección 7).

Lectura: si `K_aparente` ≈ `K_medido`, la diferencia entre Z vista y Z geométrica es infeed puro. Si el camino cruza el
capacitor serie de Line 4-9 (DR2'9 y R8-9 con falla en Line 4-9), `K_aparente` ≠ `K_medido` porque el MOV conduce durante la
falla (el capacitor deja de valer −j42,58 Ω); y con `Rf` grande, por la resistencia de falla. `ratio_Z` no sirve cuando la
Z geométrica es casi cero (DR2'9 con falla cerca de 9C: el capacitor compensa la línea).

La 1.ª vez tarda (lee cada CSV.gz de las familias de `FAMILIAS_RASGOS`); después se reutiliza (`revision_cache\rasgos_matriz_v2.csv`;
es incremental por archivo y fecha).
""")
code(r'''
def rasgos_caso(r, D, n_ciclo, variante=""):
    t_rel = D["t_ciclos"].values[::n_ciclo // N_RELE]
    v = None
    for x in ventanas_de(r, float(t_rel[-1]) + 1e-9):
        if x[0] == "falla":
            v = x
            break
    if v is None or v[5] is None:
        return []
    nv, ta, tb, lazos, tmem, fl = v
    m_f = (t_rel >= ta + 2.0) & (t_rel < min(tb, ta + 5.0))
    m_p = (t_rel >= ta - 2.0) & (t_rel < ta - 0.5)
    filas, cache = [], {}
    for rele in reles_en(D):
        if variante == "SIN_PARQUE" and rele == "DR2'9":
            continue
        vv, ii, ln, ady, x, y = RELES2[rele]
        z, z1, lz, ang = lazos_rele(D, n_ciclo, rele, cache)
        I = {f: fasor(D["%s_%s" % (ii, f)].values, n_ciclo) for f in "abc"}
        i1 = (I["a"] + A * I["b"] + A * A * I["c"]) / 3
        i2 = (I["a"] + A * A * I["b"] + A * I["c"]) / 3
        i0 = (I["a"] + I["b"] + I["c"]) / 3
        md_ = lambda s, m: float(np.nanmedian(np.abs(s[m]))) if m.any() else np.nan
        zl = z[lazos[0]][m_f]
        zl = zl[np.isfinite(zl)]
        zap = complex(np.median(zl.real), np.median(zl.imag)) if len(zl) else complex(np.nan, np.nan)
        zg = z_camino(rele, fl)
        f = {"rele": rele, "lazo": lazos[0], "zona_geom": zona_geom(rele, fl),
             "I1_pre_kA": md_(i1, m_p), "I1_kA": md_(i1, m_f), "I2_kA": md_(i2, m_f), "I0_kA": md_(i0, m_f),
             "Zap_R": zap.real, "Zap_X": zap.imag,
             "Zgeo_R": zg.real if zg is not None else np.nan, "Zgeo_X": zg.imag if zg is not None else np.nan,
             "K_medido": np.nan, "K_aparente": np.nan}
        if zg is not None and abs(zg) > 0 and np.isfinite(zap):
            f["ratio_Z"] = abs(zap) / abs(zg)
            # impedancia hasta el punto de infeed (barra remota); R4-9 tiene ademas el capacitor serie 9C-9
            zL = ZL[ln][0] + (-1j * XC_SERIE if rele == "R4-9" else 0)
            if fl[0] == "lin" and fl[1] != ln and abs(zg - zL) > 1:
                f["K_aparente"] = abs((zap - zL) / (zg - zL))
        if fl[0] == "lin" and fl[1] != ln:
            a_, b_ = TOPO[fl[1]][0], TOPO[fl[1]][1]
            yb = UNIDA.get(y, y)
            col = TOPO[fl[1]][4] if UNIDA.get(a_, a_) == yb else (TOPO[fl[1]][5] if UNIDA.get(b_, b_) == yb else None)
            if col and "%s_a" % col in D.columns:
                J = {ff: fasor(D["%s_%s" % (col, ff)].values, n_ciclo) for ff in "abc"}
                j1 = (J["a"] + A * J["b"] + A * A * J["c"]) / 3
                # corriente del LAZO de la falla en la adyacente (k0 de la adyacente) / la del rele
                e = lazos[0]
                if e[1] == "G":
                    za1, za0 = ZL[fl[1]]
                    ja = J[e[0].lower()] + (za0 - za1) / za1 * (J["a"] + J["b"] + J["c"]) / 3
                else:
                    ja = J[e[0].lower()] - J[e[1].lower()]
                with np.errstate(all="ignore"):
                    q = np.abs(ja[m_f] / lz[e][1][m_f])
                    q1 = np.abs(j1[m_f] / i1[m_f])
                f["K_medido"] = float(np.nanmedian(q)) if np.isfinite(q).any() else np.nan
                f["K1_medido"] = float(np.nanmedian(q1)) if np.isfinite(q1).any() else np.nan
        filas.append(f)
    return filas


F_RM = os.path.join(CACHE, "rasgos_matriz_v2.csv")
RM = pd.read_csv(F_RM) if (os.path.isfile(F_RM) and not RECALCULAR_CACHE) else pd.DataFrame()
hechos = set(zip(RM.archivo, RM.mtime)) if len(RM) else set()
pend = IDX_M[IDX_M.existe & IDX_M.familia.isin(FAMILIAS_RASGOS)] if len(IDX_M) else IDX_M
nuevos, t0 = [], time.time()
for n, (_, r) in enumerate(pend.iterrows()):
    if MAX_CASOS_RASGOS and n >= MAX_CASOS_RASGOS:
        break
    mt = int(os.path.getmtime(r.ruta))
    if (r.archivo, mt) in hechos:
        continue
    try:
        D = pd.read_csv(r.ruta)
        est, dang = estabilidad_de(D)
        for f in rasgos_caso(r, D, int(float(r.n_ciclo)), r.variante):
            f.update({"id": r.id, "variante": r.variante, "viento_ms": r.viento_ms, "ctx": r.ctx, "familia": r.familia,
                      "falla_ubic": r.falla_ubic, "falla_tipo": r.falla_tipo, "falla_rf_ohm": r.falla_rf_ohm,
                      "estab": r.osc_estado or est, "archivo": r.archivo, "mtime": mt})
            nuevos.append(f)
    except Exception as exc:
        print("  !!", r.archivo, exc)
    if len(nuevos) and n % 200 == 0:
        print("  %d casos revisados (%.0f s)" % (n, time.time() - t0))
if nuevos:
    N = pd.DataFrame(nuevos)
    RM = pd.concat([RM[~RM.archivo.isin(set(N.archivo))], N], ignore_index=True) if len(RM) else N
    RM.to_csv(F_RM, index=False)
print("rasgos de la matriz: %d filas (caso x rele), %d nuevas (%.0f s)" % (len(RM), len(nuevos), time.time() - t0))
if len(RM):
    RM["I2_I1"] = RM.I2_kA / RM.I1_kA
    RM["I1_rel_pre"] = RM.I1_kA / RM.I1_pre_kA
''')
code(r'''
# K medido por rele y variante (fallas en la linea adyacente, falla solida Rf <= 1 ohm, casos estables)
if len(RM):
    K = RM[RM.K_medido.notna() & (pd.to_numeric(RM.falla_rf_ohm, errors="coerce") <= 1.0) & (RM.estab != "inestable")]
    cols = [c for c in ORDEN_CTX if c in set(K.ctx)]
    fig, axs = plt.subplots(1, 3, figsize=(18, 5.5))
    mapa_calor(axs[0], K.pivot_table(index="rele", columns="ctx", values="K_medido", aggfunc="median").reindex(columns=cols),
               fmt="{:.2f}", cmap="RdBu_r", vmin=0, vmax=2, titulo="K medido (mediana) = |I lazo adyacente| / |I lazo rele|")
    mapa_calor(axs[1], K.pivot_table(index="rele", columns="ctx", values="K_aparente", aggfunc="median").reindex(columns=cols),
               fmt="{:.2f}", cmap="RdBu_r", vmin=0, vmax=2, titulo="K aparente (de la impedancia vista)")
    mapa_calor(axs[2], K.pivot_table(index="rele", columns="ctx", values="ratio_Z", aggfunc="median").reindex(columns=cols),
               fmt="{:.2f}", cmap="RdBu_r", vmin=0, vmax=2, titulo="|Z aparente| / |Z geometrica|")
    plt.tight_layout(); guardar(fig, "06_infeed_mapas"); plt.show()

    fig, axs = plt.subplots(1, 2, figsize=(13, 5))
    for ctx in cols:
        g = K[K.ctx == ctx]
        axs[0].scatter(g.K_medido, g.K_aparente, s=8, alpha=0.5, color=COL_CTX[ctx], label=ctx)
    axs[0].plot([0, 3], [0, 3], "k--", lw=0.8)
    axs[0].set_xlim(0, 3); axs[0].set_ylim(0, 3)
    axs[0].set_xlabel("K medido (corrientes)"); axs[0].set_ylabel("K aparente (impedancia)")
    axs[0].set_title("Validacion: el infeed medido explica la impedancia vista"); axs[0].legend(fontsize=7)
    caja(axs[1], [K[K.ctx == c].K_medido.dropna().values for c in cols], cols, [COL_CTX[c] for c in cols])
    axs[1].axhline(1, color="k", lw=0.6)
    axs[1].set_title("K medido por variante (todos los reles)"); axs[1].grid(alpha=0.3)
    plt.tight_layout(); guardar(fig, "06_infeed_validacion"); plt.show()
''')
code(r'''
# ¿el infeed explica que Z3 no dispare? (F2/F7, zona geometrica Z3, casos estables) -> cruza con disparos.csv
F_D = os.path.join(BASE, "rx_matriz_z3", "disparos.csv")
DD = pd.read_csv(F_D, dtype={"id": str}) if os.path.isfile(F_D) else pd.DataFrame()
if len(RM) and len(DD):
    X3 = RM[RM.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"]) & (RM.zona_geom == 3) & (RM.estab != "inestable")]
    X3 = X3.merge(DD[["archivo", "rele", "zona_disparo"]], on=["archivo", "rele"], how="left")
    X3["dispara"] = X3.zona_disparo.fillna(0) > 0
    fig, ax = plt.subplots(figsize=(8, 5))
    for ok, mk in ((True, "o"), (False, "x")):
        g = X3[X3.dispara == ok]
        ax.scatter(g.K_medido, g.ratio_Z, s=14, marker=mk, c=[COL_CTX.get(c, "k") for c in g.ctx],
                   label="dispara" if ok else "NO dispara")
    ax.axhline(1, color="k", lw=0.6); ax.axvline(1, color="k", lw=0.6)
    ax.set_xlabel("K medido"); ax.set_ylabel("|Z ap| / |Z geom|"); ax.grid(alpha=0.3)
    ax.set_title("Z3 de respaldo: infeed vs disparo (color = variante)"); ax.legend()
    plt.tight_layout(); guardar(fig, "06_infeed_vs_disparo_Z3"); plt.show()
    display(X3.groupby(["rele", "ctx"]).agg(casos=("dispara", "size"), dispara_pct=("dispara", lambda s: 100 * s.mean()),
                                           K_med=("K_medido", "median"), ratioZ_med=("ratio_Z", "median"))
            .round(2).unstack("ctx"))
''')
code(r'''
# infeed en el piloto: DR2'9 para fallas mas alla de Bus 9 (loc 7 -> Line 4-9, loc 8 -> Line 8-9), por viento
UB_PIL = {7: ("Line 4-9", 50.0, "Bus 9C"), 8: ("Line 8-9", 50.0, "Bus 9")}
filas = []
for _, p in IDX_P[(IDX_P.k == 0) & IDX_P.ubicacion.isin(list(UB_PIL))].iterrows() if len(IDX_P) else []:
    _, D = leer_piloto(p.id)
    if D is None:
        continue
    ln, pct, desde = UB_PIL[int(p.ubicacion)]
    r = {"familia": "F1_FALLA", "falla_dur_s": "0.12", "falla_linea_barra": ln, "falla_pct": str(pct),
         "falla_pct_desde": desde, "falla_tipo": p.tipo, "t_falla2_s": "", "t_evento_s": "0"}
    for f in rasgos_caso(r, D, 128):
        f.update({"id": p.id, "viento": int(p.viento_ms), "ubicacion": int(p.ubicacion), "tipo": p.tipo})
        filas.append(f)
RPIL = pd.DataFrame(filas)
if len(RPIL):
    S = RPIL[RPIL.rele == "DR2'9"]
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.2))
    mapa_calor(axs[0], S.pivot_table(index=["ubicacion", "viento"], columns="tipo", values="K_medido")[
        [t for t in TIPOS if t in set(S.tipo)]], fmt="{:.2f}", cmap="RdBu_r", vmin=0, vmax=2,
        titulo="Piloto, DR2'9: K medido (ubicacion, viento)")
    mapa_calor(axs[1], S.pivot_table(index=["ubicacion", "viento"], columns="tipo", values="ratio_Z")[
        [t for t in TIPOS if t in set(S.tipo)]], fmt="{:.2f}", cmap="RdBu_r", vmin=0, vmax=2,
        titulo="Piloto, DR2'9: |Z ap| / |Z geom|")
    plt.tight_layout(); guardar(fig, "06_infeed_piloto"); plt.show()
''')

# =====================================================================================================
md(r"""
## 7. Efecto I1 / I2

El DFIG limita la corriente y su control (y el crowbar) cambia la proporción de secuencia negativa. Una I2/I1 distinta de
la de una máquina síncrona cambia la impedancia de los lazos de tierra y de fase. Aquí: |I1| en falla / |I1| prefalla e
I2/I1 por relé y variante (fallas asimétricas), y la relación entre I2/I1 y el error de impedancia (|Z ap| / |Z geom|).
En CTw la comparación contra Ber23 está en la sección 3 (mapa I2/I1 modelo − Bera).
""")
code(r'''
if len(RM):
    AS = RM[(RM.falla_tipo != "abcg") & RM.zona_geom.isin([1, 2, 3]) & (RM.estab != "inestable")]
    cols = [c for c in ORDEN_CTX if c in set(AS.ctx)]
    fig, axs = plt.subplots(1, 2, figsize=(16, 5.5))
    mapa_calor(axs[0], AS.pivot_table(index="rele", columns="ctx", values="I2_I1", aggfunc="median").reindex(columns=cols),
               fmt="{:.2f}", cmap="magma_r", vmin=0, vmax=1.2, titulo="I2/I1 del rele en fallas asimetricas (mediana)")
    mapa_calor(axs[1], RM[RM.zona_geom.isin([1, 2, 3])].pivot_table(index="rele", columns="ctx", values="I1_rel_pre",
               aggfunc="median").reindex(columns=cols), fmt="{:.1f}", cmap="viridis", titulo="|I1| falla / |I1| prefalla (mediana)")
    plt.tight_layout(); guardar(fig, "07_I1_I2_mapas"); plt.show()

    fig, axs = plt.subplots(1, 3, figsize=(17, 4.8), sharey=True)
    for ax, grp in zip(axs, (["ag", "bg", "cg"], ["ab", "bc", "ac"], ["abg", "bcg", "acg"])):
        g = AS[AS.falla_tipo.isin(grp)]
        for ctx in cols:
            h = g[g.ctx == ctx]
            ax.scatter(h.I2_I1, h.ratio_Z, s=7, alpha=0.5, color=COL_CTX[ctx], label=ctx)
        ax.axhline(1, color="k", lw=0.6); ax.set_xlim(0, 1.5); ax.set_ylim(0, 3)
        ax.set_title("fallas %s" % "/".join(grp)); ax.set_xlabel("I2/I1 en el rele"); ax.grid(alpha=0.3)
    axs[0].set_ylabel("|Z ap| / |Z geom|"); axs[0].legend(fontsize=7)
    plt.tight_layout(); guardar(fig, "07_I2_I1_vs_error_Z"); plt.show()

    # DR2'9: I2/I1 por tipo de falla y variante
    g = RM[(RM.rele == "DR2'9") & (RM.familia == "F1_FALLA")]
    if len(g):
        fig, ax = plt.subplots(figsize=(11, 4))
        mapa_calor(ax, g.pivot_table(index="ctx", columns="falla_tipo", values="I2_I1", aggfunc="median")
                   .reindex([c for c in ORDEN_CTX if c in set(g.ctx)])[[t for t in TIPOS if t in set(g.falla_tipo)]],
                   fmt="{:.2f}", cmap="magma_r", vmin=0, vmax=1.2, titulo="DR2'9 (terminal del parque), F1: I2/I1 mediana")
        plt.tight_layout(); guardar(fig, "07_DR29_I2_I1"); plt.show()
''')

# =====================================================================================================
md(r"""
## 8. Mapas de calor de zonas (salidas de `analizar_matriz_z3_ninebus.py`)

* **Fallas (F1)**: zona alcanzada vs zona geométrica → % OK por relé y variante.
* **Z3 de respaldo (F2 + F7, falla sostenida 1,2 s, zona geométrica Z3, solo casos estables)**: % de casos en que el relé dispara.
* **Seguridad**: disparos sin falla (ventanas osc / estres / post) por familia.
* **Estabilidad**: casos que pierden el sincronismo (Δδ de rotor > 180°).
""")
code(r'''
F_V = os.path.join(BASE, "rx_matriz_z3", "ventanas.csv")
DV = pd.read_csv(F_V, dtype={"id": str}) if os.path.isfile(F_V) else pd.DataFrame()
if len(DD):
    DD["ctx"] = [ctx_de(a, b) for a, b in zip(DD.variante, DD.viento_ms)]
    if "estab_calc" not in DD.columns:
        DD["estab_calc"] = ""
    DD["estab"] = [x if isinstance(x, str) and x.strip() and x != "nan" else
                   (y if isinstance(y, str) and y.strip() and y != "nan" else "-")
                   for x, y in zip(DD.osc_estado, DD.estab_calc)]
if len(DV):
    DV["ctx"] = [ctx_de(a, b) for a, b in zip(DV.variante, DV.viento_ms)]
    for c in ("giro_deg", "recorrido_rel", "cambios_zona", "zR_med", "zX_med", "vel_osc_ohm_s", "zona_geom"):
        if c in DV.columns:
            DV[c] = pd.to_numeric(DV[c], errors="coerce")
print("disparos.csv: %d filas ; ventanas.csv: %d filas" % (len(DD), len(DV)))


def veredicto(zg, za):
    if pd.isna(zg):
        return "?"
    zg, za = int(zg), int(za)
    if zg == 0:
        return "OK" if za == 0 else "sobrealcance"
    if za == zg:
        return "OK"
    if za == 0:
        return "no ve"
    return "subalcance" if za > zg else "sobrealcance"


if len(DV):
    FV = DV[DV.ventana == "falla"].copy()
    FV["ver"] = [veredicto(a, b) for a, b in zip(FV.zona_geom, FV.zona_arranque)]
    cols = [c for c in ORDEN_CTX if c in set(FV.ctx)]
    fams = [f for f in ("F1_FALLA", "F2_Z3_SOSTENIDA", "F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES") if f in set(FV.familia)]
    fig, axs = plt.subplots(1, len(fams), figsize=(6.2 * len(fams), 5.8), squeeze=False)
    for ax, fam in zip(axs[0], fams):
        g = FV[(FV.familia == fam) & (FV.ver != "?")]
        T = g.assign(ok=g.ver == "OK").pivot_table(index="rele", columns="ctx", values="ok", aggfunc="mean") * 100
        mapa_calor(ax, T[[c for c in cols if c in T.columns]], cmap="RdYlGn", vmin=0, vmax=100,
                   titulo="%s: %% zona correcta" % fam, cbar=(fam == fams[-1]))
    plt.tight_layout(); guardar(fig, "08_zonas_correctas"); plt.show()

    g = FV[(FV.familia == "F1_FALLA") & (FV.ver != "?")]
    T = pd.crosstab([g.rele], [g.ver], normalize="index") * 100
    print("F1, todas las variantes: reparto de veredictos por rele (%)")
    display(T.round(1))
''')
code(r'''
# Z3 de respaldo (solo casos estables)
if len(DD) and len(DV):
    dd = DD.merge(FV[["archivo", "rele", "zona_geom"]], on=["archivo", "rele"], how="inner")
    d3 = dd[dd.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"]) & (dd.zona_geom == 3) & (dd.estab != "inestable")]
    if len(d3):
        cols = [c for c in ORDEN_CTX if c in set(d3.ctx)]
        fig, axs = plt.subplots(1, 3, figsize=(19, 5.8))
        for ax, (campo, tit) in zip(axs, (("zona_disparo", "sin PSB: % dispara (cualquier zona)"),
                                          ("zona_disparo_psb", "con PSB: % dispara"),
                                          (None, "casos (n)"))):
            if campo:
                T = d3.assign(x=d3[campo].fillna(0) > 0).pivot_table(index="rele", columns="ctx", values="x", aggfunc="mean") * 100
                mapa_calor(ax, T.reindex(columns=cols), cmap="RdYlGn", vmin=0, vmax=100, titulo="Z3 de respaldo, " + tit)
            else:
                mapa_calor(ax, pd.crosstab(d3.rele, d3.ctx).reindex(columns=cols), cmap="Greys", vmin=0, titulo=tit, cbar=False)
        plt.tight_layout(); guardar(fig, "08_Z3_respaldo"); plt.show()

        T = d3[d3.zona_disparo == 3].pivot_table(index="rele", columns="ctx", values="t_disparo_ms", aggfunc="median")
        print("tiempo de disparo de Z3 (ms desde el evento), mediana:")
        display(T.round(0))
''')
code(r'''
# seguridad (disparos sin falla) y estabilidad
if len(DD):
    seg = DD[DD.ventana_disparo.isin(["osc", "estres", "post"])]
    seg_p = DD[DD.ventana_disparo_psb.isin(["osc", "estres", "post"])]
    cols = [c for c in ORDEN_CTX if c in set(DD.ctx)]
    fig, axs = plt.subplots(1, 3, figsize=(19, 5))
    mapa_calor(axs[0], pd.crosstab(seg.familia, seg.ctx).reindex(columns=cols), cmap="Reds", vmin=0,
               titulo="disparos sin falla (caso x rele), sin PSB")
    mapa_calor(axs[1], pd.crosstab(seg_p.familia, seg_p.ctx).reindex(columns=cols), cmap="Reds", vmin=0,
               titulo="disparos sin falla, con PSB")
    u = DD.drop_duplicates("archivo")
    T = u.assign(x=u.estab == "inestable").pivot_table(index="familia", columns="ctx", values="x", aggfunc="sum")
    mapa_calor(axs[2], T.reindex(columns=cols), cmap="Purples", vmin=0, titulo="casos INESTABLES (delta rotor > 180 grados)")
    plt.tight_layout(); guardar(fig, "08_seguridad_estabilidad"); plt.show()
''')

# =====================================================================================================
md(r"""
## 9. Impredecibilidad de las trayectorias

Ventanas de falla (ciclos 1-6, lazos de la falla), relés con la falla dentro de su alcance geométrico (Z1-Z3):
* **giro** = suma de |Δángulo| de Z (grados); **recorrido** = largo de la trayectoria / |Z| mediana;
* **errática** = la zona cambia 2 o más veces (entra y sale);
* **dispersión entre vientos** = |desv. est. compleja| / |media| de Z (ciclos 2-5) para la misma falla en 8/9/11 m/s.

Literatura: Ber23 (Fig. 3), Yan25 (giro de −180° a 180°), Raj24 (impedancia variable con el punto de operación),
Bah23 (oscilación más rápida).
""")
code(r'''
if len(DV) and "giro_deg" in DV.columns:
    FW = DV[(DV.ventana == "falla") & DV.zona_geom.isin([1, 2, 3])].copy()
    FW["erratica"] = FW.cambios_zona >= 2
    cols = [c for c in ORDEN_CTX if c in set(FW.ctx)]
    f1 = FW[FW.familia == "F1_FALLA"]
    fig, axs = plt.subplots(1, 3, figsize=(20, 5.8))
    mapa_calor(axs[0], f1.pivot_table(index="rele", columns="ctx", values="giro_deg", aggfunc="median").reindex(columns=cols),
               cmap="YlOrRd", vmin=0, vmax=200, titulo="F1: giro mediano (grados)")
    mapa_calor(axs[1], f1.pivot_table(index="rele", columns="ctx", values="erratica", aggfunc="mean").reindex(columns=cols) * 100,
               cmap="YlOrRd", vmin=0, vmax=100, titulo="F1: % trayectorias erraticas")
    mapa_calor(axs[2], f1.pivot_table(index="rele", columns="ctx", values="recorrido_rel", aggfunc="median").reindex(columns=cols),
               fmt="{:.1f}", cmap="YlOrRd", vmin=1, vmax=4, titulo="F1: recorrido relativo mediano")
    plt.tight_layout(); guardar(fig, "09_impredecibilidad_mapas"); plt.show()

    fig, axs = plt.subplots(1, 2, figsize=(15, 4.8))
    for ax, fam in zip(axs, ("F1_FALLA", "F4_FALLA_EN_OSC")):
        g = FW[(FW.familia == fam) & (FW.rele == "DR2'9")]
        datos = [g[g.ctx == c].giro_deg.dropna().values for c in cols]
        caja(ax, datos, cols, [COL_CTX[c] for c in cols])
        ax.set_title("DR2'9 (terminal del parque), %s: giro (grados)" % fam)
        ax.grid(alpha=0.3)
    plt.tight_layout(); guardar(fig, "09_giro_DR29"); plt.show()

    # dispersion entre vientos (misma falla, misma variante)
    g = FW[FW.variante.isin(["DFIG", "SYNC_EQ"]) & FW.zR_med.notna()].copy()
    g["Z"] = g.zR_med + 1j * g.zX_med
    disp = g.groupby(["familia", "variante", "rele", "id"]).Z.agg(
        lambda s: np.abs(np.std(s.values)) / max(abs(np.mean(s.values)), 1e-6) if len(s) >= 2 else np.nan).dropna()
    if len(disp):
        T = disp.reset_index().pivot_table(index="rele", columns=["familia", "variante"], values="Z", aggfunc="median")
        fig, ax = plt.subplots(figsize=(max(8, 1.3 * T.shape[1]), 5.5))
        mapa_calor(ax, T, fmt="{:.2f}", cmap="YlOrRd", vmin=0, vmax=0.5,
                   titulo="dispersion entre vientos de la Z vista (mediana sobre fallas)")
        plt.tight_layout(); guardar(fig, "09_dispersion_vientos"); plt.show()
''')

# =====================================================================================================
md(r"""
## 10. Oscilaciones de potencia (F3) y PSB

Trayectoria de la impedancia de secuencia positiva Z1 durante toda la oscilación, con los blinders del PSB
(interno 1,1 × Z3; externo 1,3 × interno). Cambia `ID_OSC` y `RELE_OSC`.
""")
code(r'''
ID_OSC, RELE_OSC = "F3_L45_50_c15_AL", "R8-7"
if len(IDX_M):
    fig, axs = plt.subplots(1, 2, figsize=(15, 6))
    dibujar_zonas(axs[0], RELE_OSC, psb=True)
    for ctx in ORDEN_CTX:
        r, D = caso_matriz(ID_OSC, ctx)
        if D is None or RELE_OSC not in reles_en(D):
            continue
        t_rel, z, z1, _ = trayectoria(D, RELE_OSC, int(float(r.n_ciclo)))
        dosc = float(r.osc_despeje_ciclos or 0) + 1.5
        m = (t_rel >= dosc) & np.isfinite(z1)
        axs[0].plot(z1[m].real, z1[m].imag, "-", color=COL_CTX[ctx], lw=1.0, label="%s (%s)" % (ctx, r.osc_estado))
        if "G1_ang" in D.columns:
            ang = D[["G1_ang", "G2_ang", "G3_ang"]].values
            axs[1].plot(D.t_ciclos / F, ang.max(axis=1) - ang.min(axis=1), color=COL_CTX[ctx], label=ctx)
    encuadre(axs[0], RELE_OSC, psb=True)
    axs[0].set_title("%s, %s: Z1 durante la oscilacion" % (ID_OSC, RELE_OSC)); axs[0].legend(fontsize=7)
    axs[1].axhline(180, color="k", ls="--", lw=0.8)
    axs[1].set_xlabel("s desde el evento"); axs[1].set_ylabel("max - min angulo de rotor (grados)")
    axs[1].set_title("separacion angular de G1-G3"); axs[1].grid(alpha=0.3)
    plt.tight_layout(); guardar(fig, "10_oscilacion_" + ID_OSC); plt.show()

if len(DD):
    f3 = DD[DD.familia == "F3_OSCILACION"]
    if len(f3):
        f3 = f3.assign(tr=pd.to_numeric(f3.psb_transito_max_ms, errors="coerce"))
        display(f3.groupby(["ctx", "estab"]).agg(casos=("archivo", "nunique"), reles_detectan=("psb_detecta", "sum"),
                                                 transito_max_ms=("tr", "max")))
if len(DV) and "vel_osc_ohm_s" in DV.columns:
    o = DV[(DV.ventana == "osc") & DV.vel_osc_ohm_s.notna()]
    if len(o):
        cols = [c for c in ORDEN_CTX if c in set(o.ctx)]
        fig, ax = plt.subplots(figsize=(10, 4))
        caja(ax, [o[o.ctx == c].vel_osc_ohm_s.values for c in cols], cols, [COL_CTX[c] for c in cols])
        ax.set_ylabel("|dZ1/dt| dentro del blinder (ohm/s)"); ax.set_title("velocidad de la oscilacion (Bah23)")
        ax.grid(alpha=0.3); plt.tight_layout(); guardar(fig, "10_velocidad_osc"); plt.show()
''')

# =====================================================================================================
md(r"""
## 11. Crowbar a 8 m/s y sensibilidad del MOV

* **Crowbar 8 m/s** (`comparar_crowbar8.csv`): componente de la corriente a la velocidad del rotor (1 − s) f0 por ESPRIT;
  `amp` = amplitud (en |i| de prefalla), `amp2` = amplitud medida entre 2 y 6 ciclos (persistencia). En Bera es persistente; en
  el modelo decae en < 1 ciclo con cualquier variante → la regla del crowbar se mantiene (limitación documentada).
* **MOV** (`mov_ninebus\indice_mov.csv`): errores I1/I2 contra Bera por nivel de protección del MOV del capacitor serie.
""")
code(r'''
F_CB = os.path.join(BASE, "crowbar8_ninebus", "comparar_crowbar8.csv")
if os.path.isfile(F_CB):
    CB = pd.read_csv(F_CB)
    var = list(dict.fromkeys(CB.variante))
    fig, axs = plt.subplots(1, 2, figsize=(15, 4.8), sharey=True)
    for ax, (cm, cb, tit) in zip(axs, (("amp_mod", "amp_bera", "amplitud de (1-s) f0"),
                                       ("amp2_mod", "amp2_bera", "amplitud entre 2 y 6 ciclos (persistencia)"))):
        T = CB.pivot_table(index="caso", columns="variante", values=cm, aggfunc="first")[var]
        T.insert(0, "BERA", CB.drop_duplicates("caso").set_index("caso")[cb])
        T.plot.bar(ax=ax, width=0.85, color=["k"] + [plt.cm.tab10(i) for i in range(len(var))])
        ax.set_title(tit); ax.grid(alpha=0.3, axis="y"); ax.legend(fontsize=7)
    plt.tight_layout(); guardar(fig, "11_crowbar8"); plt.show()
    display(CB.pivot_table(index="caso", columns="variante", values=["err_I1", "err_I2", "giro_deg"], aggfunc="first").round(1))

F_MOV = os.path.join(BASE, "mov_ninebus", "indice_mov.csv")
if os.path.isfile(F_MOV):
    MV = pd.read_csv(F_MOV).drop_duplicates(["id", "variante"], keep="last")
    MV["caso"] = "loc" + MV.ubicacion.astype(str) + " " + MV.tipo
    fig, axs = plt.subplots(1, 2, figsize=(15, 4.5))
    for ax, c in zip(axs, ("err_I1", "err_I2")):
        T = MV.pivot_table(index="caso", columns="variante", values=c, aggfunc="first")
        mapa_calor(ax, T, cmap="RdYlGn_r", vmin=0, vmax=60, titulo="MOV: %s contra Bera (%%)" % c)
    plt.tight_layout(); guardar(fig, "11_mov"); plt.show()
    display(MV.pivot_table(index="caso", columns="variante", values=["f_latido_mod", "f_latido_bera", "vC_max_kV"],
                           aggfunc="first").round(2))
''')

md(r"""
---
**Notas**
* Las figuras se guardan en `revision_figuras\` si `GUARDAR_FIG = True`.
* Si cambias zonas o temporizadores en `analizar_matriz_z3_ninebus.py`, corre ese script con `todo` y vuelve a ejecutar
  este cuaderno (las secciones 4-7 toman las zonas directamente del script).
* Limitaciones conocidas del modelo (para leer las comparaciones): MOV de Loc 7; |I1| de Bera 20-40 % mayor (control del
  convertidor no publicado); componente (1 − s) f0 persistente a 8 m/s no reproducible.
""")

nb = nbf.v4.new_notebook()
nb["cells"] = CELDAS
nb["metadata"] = {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                  "language_info": {"name": "python"}}
SAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Revision_NineBus_vs_Ber23.ipynb")
nbf.write(nb, SAL)
print("escrito", SAL, "(%d celdas)" % len(CELDAS))
