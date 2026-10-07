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
| 12 | Cuadrilateral vs mho (formas, Rf, zonas, Z3 de respaldo) | caché propia |
| 13 | Comparación porcentual DFIG vs SYNC_EQ vs SIN_PARQUE (tamaño del efecto pareado) | secciones 6, 8, 12 |
| 14 | EMD (latido de la corriente, modelo vs Bera) y WST (rasgos para el modelo de detección) | caché propia |
| M | **Métodos de cálculo**: fasores, lazos, direccional, zonas (cuadrilátero y mho), zona geométrica, infeed, métricas, EMD/WST | — |
| 15 | Caracterización del infeed (K complejo, punto de operación, alcance vs carga) y Z3 con impedancia compensada; 15.3: cuantificación temporal del infeed en un caso (corrientes, tensiones, K(t), X vs techo de Z3, temporizador) | caché de la sección 6 |

**Cómo usarlo**
1. Corre antes (una vez) `python analizar_matriz_z3_ninebus.py` y `python comparar_matriz_bera.py` en la carpeta `Python\3.9`
   (las secciones 8-10 y 2 leen sus salidas). Las secciones 6-7 crean una caché (`revision_cache\`) la 1.ª vez (varios minutos).
2. Ajusta `BASE` y `RAIZ_DATASET` en la celda de configuración (o con las variables de entorno `NB9_BASE`, `NB9_DATASET`).
3. Las celdas que muestran un caso tienen variables arriba (`CASO_PILOTO`, `ID_MATRIZ`, `RELE`...): cámbialas y vuelve a correr la celda.

Requisitos: `numpy`, `pandas`, `matplotlib`, `scipy` (Python normal, no el de PowerFactory); para la sección 14,
`EMD-signal`, `kymatio` y `scikit-learn`.
Impedancias en **ohm primarios** (230 kV). Tiempos en **ciclos** (50 Hz en el modelo, 60 Hz en Bera: se comparan ciclo a ciclo).
""")

md(r"""
## Métodos de cálculo (referencia)

Resumen de **cómo se calcula cada cosa** en el pipeline (`rx_piloto_ninebus.py` → `analizar_matriz_z3_ninebus.py` → este
cuaderno). Impedancias en ohm primarios (230 kV), f0 = 50 Hz.

### M.1 Del registro EMT al fasor (lo que "mide" el relé)

1. Registro EMT: tensiones fase-tierra (kV) y corrientes de fase (kA, positivas **hacia la línea**) a $n_c$ muestras/ciclo
   (128 en el piloto, 64 en la matriz).
2. Filtro antialiasing **Butterworth de 5.º orden, 400 Hz**, y diezmado a $N = 32$ muestras/ciclo (1600 Hz).
3. **DFT de un ciclo** (ventana deslizante, fasor en valor eficaz):
$$\bar X[k] = \frac{\sqrt 2}{N}\sum_{m=0}^{N-1} x[k-N+1+m]\,e^{-j2\pi m/N}$$
   El primer ciclo después de cada evento es la transición de la ventana (mezcla prefalla y falla).
4. Componentes simétricas, con $a = e^{j2\pi/3}$:
$\bar I_1 = (\bar I_a + a\bar I_b + a^2\bar I_c)/3$, $\bar I_2 = (\bar I_a + a^2\bar I_b + a\bar I_c)/3$,
$\bar I_0 = (\bar I_a + \bar I_b + \bar I_c)/3$.

Las comparaciones de corriente con Ber23 (sección 3) usan una DFT de un ciclo **sin filtro** a 128 muestras/ciclo, igual
que `comparar_matriz_bera.py`.

### M.2 Lazos de impedancia

Factor de compensación residual de la línea protegida: $k_0 = (Z_{0L} - Z_{1L}) / (3 Z_{1L})$.

| Lazo | Tensión | Corriente | $Z$ |
|---|---|---|---|
| AG (BG, CG) | $\bar V_a$ | $\bar I_a + 3k_0\bar I_0$ | $\bar V_a / (\bar I_a + 3k_0 \bar I_0)$ |
| AB (BC, CA) | $\bar V_a - \bar V_b$ | $\bar I_a - \bar I_b$ | $(\bar V_a - \bar V_b)/(\bar I_a - \bar I_b)$ |
| Secuencia positiva (PSB) | $\bar V_1$ | $\bar I_1$ | $\bar V_1/\bar I_1$ |

* Supervisión de corriente: el lazo no mide si $|\bar I_{lazo}| \le 0{,}02$ kA.
* Lazos de la falla por tipo: ag → AG, bc → BC, ac → CA, abg → AB, AG, BG (ídem bcg, acg), abcg → AB, BC, CA.
  En las ventanas sin falla (oscilación, estrés, posfalla) se evalúan los 6 lazos.

### M.3 Direccional

Con **tensión de memoria**: $\bar V_{mem}$ es la tensión del lazo de prefalla, repetida ciclo a ciclo (el fasor de
$N, 2N, \dots$ muestras antes, siempre anterior a la falla). El lazo es **hacia adelante** si
$$\cos\left(\angle \bar V_{mem} - \angle \bar I_{lazo} - \theta_L\right) > 0, \qquad \theta_L = \angle Z_{1L}$$
En las ventanas sin falla se usa la tensión actual en lugar de la memoria (el cuadrilátero ya es direccional por su base).

### M.4 Zonas: cuadrilátero y mho

**Puntos de ajuste** sobre el ángulo de la línea $\theta_L$ ($Z_{ady}$ = la línea más larga que sale de la barra remota):

| Zona | Alcance sobre $\theta_L$ | Reactancia de ajuste $X_k$ | Temporizador |
|---|---|---|---|
| Z1 | $0{,}8\,|Z_{1L}|$ | $0{,}8\,|Z_{1L}|\sin\theta_L$ | 0 |
| Z2 | $1{,}2\,|Z_{1L}|$ | $1{,}2\,|Z_{1L}|\sin\theta_L$ | 0,3 s |
| Z3 | $|Z_{1L}| + 1{,}2\,|Z_{ady}|$ | $(|Z_{1L}| + 1{,}2\,|Z_{ady}|)\sin\theta_L$ | 1,0 s |

El punto de ajuste es $(R_k^{set}, X_k)$ con $R_k^{set} = X_k\cot\theta_L$.

**Alcances resistivos** (dónde el lado derecho corta el eje R):
* DR2'9 (los de Ber23 Fig. 3, en secundario con CTR/VTR = 0,24): $R_1 = 15/0{,}24 = 62{,}5\ \Omega$,
  $R_2 = 25/0{,}24 = 104{,}2\ \Omega$.
* Otras líneas: $R_k = \max(R_k^{DR2'9},\ 1{,}5\,X_k)$ para Z1 y Z2.
* Z3: $R_3 = R_2 + 1{,}2\,|Z_{ady}|\cos\theta_L$.

**Forma del cuadrilátero** (la usual de los relés numéricos; Ber23 no publica la geometría):

| Lado | Recta |
|---|---|
| Izquierdo | semirrecta desde el origen a **110°** |
| Techo (alcance reactivo) | $X = X_k + \tan(-10°)\,(R - R_k^{set})$: pasa por el punto de ajuste, inclinado **−10°** (no sobrealcanza con carga exportada) |
| Derecho (blinder resistivo) | paralelo a $\theta_L$, corta el eje R en $R_k$ |
| Base (direccional) | semirrecta desde el origen a **−10°** |

Los vértices son las intersecciones de esas rectas: origen → izquierdo∩techo → techo∩derecho → derecho∩base.
Ejemplo DR2'9 ($Z_{1L} = 0{,}96 + j31{,}18\ \Omega$, $\theta_L = 88{,}2°$, $Z_{ady}$ = Line 4-9):

| Zona | Punto de ajuste | Vértices (R, X) en Ω |
|---|---|---|
| Z1 | 25,0 Ω | (0, 0), (−9,8; 26,8), (62,9; 14,0), (62,2; −11,0) |
| Z2 | 37,4 Ω | (0, 0), (−14,6; 40,2), (104,8; 19,1), (103,6; −18,3) |
| Z3 | 135,4 Ω ($X_3$ = 135,3 Ω) | (0, 0), (−52,9; 145,4), (111,0; 116,5), (106,8; −18,8) |

Ojo con el techo inclinado: la reactancia de Z3 **depende de R**. En R = 111 Ω el techo de Z3 de DR2'9 está en
X = 116,5 Ω, no en 135,3 Ω. Una Z aparente se compara con el techo **en su propia R**.

R4-9: las zonas se ajustan sobre $Z_{1L}$ de Line 4-9 **sin** restar el capacitor serie (ajuste convencional,
`COMPENSAR_R49 = False`); por eso su Z1 sobrealcanza más allá de Bus 9 (efecto real de la compensación serie).

**Mho autopolarizada** (sección 12), con los mismos puntos de ajuste $Z_{r,k}$: $\ |Z - Z_{r,k}/2| \le |Z_{r,k}|/2$.

**Decisión de zona y disparo.**
* Un lazo "está en la zona k" si su Z cae dentro del polígono, la corriente supera la supervisión y el direccional dice
  adelante.
* La zona **arranca** cuando algún lazo de la falla está dentro **N_CONS = 8 muestras seguidas** (¼ de ciclo, 5 ms).
* La zona **dispara** si sigue dentro sin interrupción $N_{CONS} + T_k\,f_0\,N$ muestras ($T_1 = 0$, $T_2 = 0{,}3$ s,
  $T_3 = 1{,}0$ s). Basta con que la impedancia salga una muestra para que el temporizador se reinicie.

**Bloqueo por oscilación (PSB)**: blinders concéntricos sobre $Z_1 = \bar V_1/\bar I_1$, interno = 1,1 × Z3 y externo =
1,3 × interno. Si $Z_1$ tarda **≥ 3 ciclos** en pasar del externo al interno, es oscilación y se bloquean Z1-Z3 mientras
siga dentro del externo.

### M.5 Zona geométrica (la que *debería* ver el relé)

$Z_{geom}$ = impedancia del camino desde el relé hasta la falla, **sin infeed ni Rf**: $Z_{1L}$ de la línea protegida +
el camino más corto (Dijkstra sobre |Z|) desde la barra remota hasta la falla, sin volver por la línea protegida ni por
la barra del relé, + la fracción de la línea en falla. El grafo incluye el capacitor serie 9–9C ($-j42{,}58\ \Omega$),
el T WF y el cable. La **zona geométrica** es el polígono que contiene $Z_{geom}$ (0 = fuera de Z3; vacío = falla detrás
del T WF Dyn11, cuyos lazos de 230 kV no son los de la falla). Ejemplo: DR2'9 con falla a mitad de Line 8-9 →
$Z_{geom} = 0{,}96 + j31{,}18 + 0{,}5\,(4{,}5 + j38{,}09) = 3{,}2 + j50{,}2\ \Omega$ → Z3.

### M.6 Efecto infeed

Falla sólida en la línea adyacente, a una impedancia $Z_{tramo}$ de la barra remota *y*. La tensión del lazo en el relé es
$$\bar V_{lazo} = \bar I_{rel}\,Z_L' + \bar I_{ady,y}\,Z_{tramo} \;\Rightarrow\; Z_{ap} = \frac{\bar V_{lazo}}{\bar I_{rel}} = Z_L' + K\,Z_{tramo},
\qquad K = \frac{\bar I_{ady,y}}{\bar I_{rel}} = 1 + \frac{\bar I_{inf}}{\bar I_{rel}}$$

* $\bar I_{rel}$ = corriente del lazo de la falla en el relé (con el $k_0$ de la línea protegida); $\bar I_{ady,y}$ = la del
  mismo lazo en el extremo *y* de la línea en falla (con el $k_0$ de esa línea); $\bar I_{inf} = \bar I_{ady,y} - \bar I_{rel}$
  es lo que aportan las otras ramas de *y*.
* $Z_L' = Z_{1L}$ hasta la barra remota (R4-9: $Z_{1L} - jX_C$, incluye el capacitor serie).
* **Convención**: aquí $K$ **incluye** la corriente del relé (K = 1 sin infeed). Otros textos usan
  $K_{inf} = \bar I_{inf}/\bar I_{rel} = K - 1$ (0 sin infeed) y $Z_{ap} = Z_L' + (1 + K_{inf})\,Z_{tramo}$; son la misma cosa.
* |K| > 1 → el relé ve la falla **más lejos** (subalcance); arg K ≠ 0 gira el tramo remoto (arg K < 0 lo gira hacia +R,
  hacia el blinder resistivo).

Tres estimaciones (mediana de los ciclos 2 a 5 de la falla):

| Nombre | Fórmula | Uso |
|---|---|---|
| `K_medido` | $\mathrm{med}\,|\bar I_{ady,y}/\bar I_{rel}|$ (corrientes de lazo) | la K física |
| `K1_medido` | ídem con $\bar I_1$ | solo referencia: en fallas asimétricas no es la K del lazo |
| `K_aparente` | $|(Z_{ap} - Z_L')/(Z_{geom} - Z_L')|$ | lo que "ve" el relé; si ≈ `K_medido`, la diferencia es infeed puro |
| `ratio_Z` | $|Z_{ap}| / |Z_{geom}|$ | cuánto más lejos ve la falla |

`K_medido` solo se define si la línea en falla toca la barra remota; `K_aparente` si $|Z_{geom} - Z_L'| > 1\ \Omega$.
Diferencias entre ambas: **Rf** (agrega $R_f\,\bar I_F/\bar I_{rel}$) o el **capacitor serie con MOV** en el camino (si el
MOV conduce, el capacitor deja de valer $-j42{,}58\ \Omega$).

**Compensación** (sección 15.2): $Z_c = Z_L' + (Z_{ap} - Z_L')/\hat K$, con $\hat K$ de una tabla por quintil de la corriente
de prefalla o de un bosque de gradiente sobre rasgos locales; solo para Z3, si el direccional dice adelante y
$|\hat K| > 1{,}5$.

### M.7 Métricas de la trayectoria y del caso

| Métrica | Definición |
|---|---|
| Giro | $\sum |\Delta \angle Z|$ (ángulo desenvuelto) en los ciclos 1 a 6 de la falla; máximo sobre los lazos de la falla |
| Recorrido relativo | $\sum |\Delta Z| \,/\, \mathrm{med}|Z|$ en los mismos ciclos |
| Cambios de zona | veces que cambia la zona más baja ocupada (fuera/Z3/Z2/Z1); **errática** si ≥ 2 (entra y sale) |
| Z mediana | mediana de R y de X del primer lazo de la falla, ciclos 2 a 5 (base de la dispersión entre vientos y de $Z_{ap}$) |
| Velocidad de oscilación | mediana de $|dZ_1/dt|$ mientras $Z_1$ está dentro del blinder externo |
| Estabilidad | máxima diferencia de ángulo de rotor entre G1, G2 y G3; **inestable** si > 180° |
| d de dominancia pareada | $d = \overline{\mathrm{sign}(a_i - b_i)}$ sobre pares (misma falla, relé y viento); IC bootstrap 95 % (500 remuestreos); |d| ≥ 0,47 grande, 0,33-0,47 mediano, 0,15-0,33 pequeño |

### M.8 EMD y WST

* **EMD** (`EMD-signal`) sobre $|i_{sv}|$ normalizado por la prefalla, con $i_{sv} = \tfrac23(i_a + a i_b + a^2 i_c)$
  pasado por un Butterworth de 4.º orden a 4 f0. Frecuencia instantánea por Hilbert; energía entre 0,5 y 6 ciclos de la
  falla. Modo dominante (en fallas asimétricas, el rizo a 2 f0 de $I_2$) y modo de **latido** = el de más energía con
  frecuencia en 0,05-0,6 f0 (componente del rotor a $|s|\,f_0$).
* **WST** (`kymatio`, 1D): $J = 5$, $Q = 8$, $N = 256$ muestras (32/ciclo, de −1 a +7 ciclos) sobre $|i_{sv}|$ y $|v_{sv}|$
  normalizados por la prefalla; rasgo = $\log(1 + \text{media temporal de } |S x|)$ de cada coeficiente de orden 0, 1 y 2.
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
import hashlib
# huella de las zonas: si cambian en rx_piloto_ninebus.py, las caches se rehacen solas (otro nombre de archivo)
ZHASH = hashlib.md5(repr([(r, k, np.round(POLY[r][k], 3).tolist()) for r in sorted(POLY) for k in (1, 2, 3)])
                    .encode()).hexdigest()[:8]
TIPOS = ["ag", "bg", "cg", "ab", "bc", "ac", "abg", "bcg", "acg", "abcg"]
UBIC_PILOTO = {1: "Bus 1'", 2: "Bus T33", 3: "Bus 2'", 4: "L2'-9 10%", 5: "L2'-9 50%", 6: "Bus 9C",
               7: "L4-9 50%", 8: "L8-9 50%"}
COL_CTX = {"DFIG 8": "#fdae61", "DFIG 9": "#f46d43", "DFIG 11": "#a50026",
           "SYNC_EQ 8": "#abd9e9", "SYNC_EQ 9": "#4575b4", "SYNC_EQ 11": "#313695", "SIN_PARQUE": "#555555"}
ORDEN_CTX = list(COL_CTX)
COL_VIENTO = {8: "#1b9e77", 9: "#d95f02", 11: "#7570b3", 22: "#e7298a"}
print("reles:", ", ".join(RELES2), "| huella de zonas:", ZHASH)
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


def alcances_mho(rele):
    """punto de ajuste de cada zona sobre el angulo de la linea (los mismos alcances que el cuadrilatero)"""
    v, i, ln, ady, x, y = RELES2[rele]
    z1l = ZL[ln][0] - (1j * XC_SERIE if (ln == "4-9" and G.get("COMPENSAR_R49", False)) else 0)
    u = z1l / abs(z1l)
    return {1: 0.8 * abs(z1l) * u, 2: 1.2 * abs(z1l) * u, 3: (abs(z1l) + 1.2 * abs(ZL[ady][0])) * u}


MHO = {r: alcances_mho(r) for r in RELES2}


def dentro_mho(zr, z):
    """mho autopolarizada: circulo por el origen con diametro zr"""
    z = np.asarray(z)
    return np.abs(z - zr / 2) <= abs(zr) / 2


def dibujar_zonas(ax, rele, psb=False, mho=False):
    for k, c in ((3, "#2c7bb6"), (2, "#fdae61"), (1, "#d7191c")):
        ax.add_patch(Polygon(POLY[rele][k], closed=True, fill=False, ec=c, lw=1.1))
        if mho:
            zr = MHO[rele][k]
            ax.add_patch(plt.Circle((zr.real / 2, zr.imag / 2), abs(zr) / 2, fill=False, ec=c, lw=1.0, ls="--"))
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
    ax.set_aspect("equal", adjustable="box")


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
es un viento (k = 0; 22 m/s en discontinuo: en el modelo es igual a 11 m/s, misma potencia y velocidad). Bera no publica tensiones, así que no hay R-X de Bera; la curva negra discontinua (si existe en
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


def galeria_rx_piloto(rele, ubics, tipos, vientos=(8, 9, 11, 22), mho=False):
    fig, axs = plt.subplots(len(ubics), len(tipos), figsize=(4.2 * len(tipos), 3.9 * len(ubics)), squeeze=False)
    for i, u in enumerate(ubics):
        for j, tp in enumerate(tipos):
            ax = axs[i, j]
            dibujar_zonas(ax, rele, mho=mho)
            for v in vientos:
                _, D = leer_piloto("v%02d_loc%d_%s_k0" % (v, u, tp))
                if D is None or rele not in reles_en(D):
                    continue
                zz, _ = rx_seg(D, rele, tp)
                if len(zz):
                    ax.plot(zz.real, zz.imag, "--" if v == 22 else "-", color=COL_VIENTO[v],
                            lw=0.9 if v == 22 else 1.2)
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
mismo en las tres columnas. Lazo de la falla, primeros `CICLOS_RX` ciclos de la ventana de falla. Cuadrilateros de `rx_piloto_ninebus.py` (lado izquierdo 110°, techo
−10° por el punto de ajuste, blinder resistivo paralelo a la linea, direccional −10°). Zonas Z1 (rojo),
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

**Cómo leer las figuras de esta sección**
* *Mapa "K medido"*: cuántas veces la corriente que llega a la falla desde la barra remota es mayor que la del relé.
  1 = sin aporte intermedio; 5 = el relé ve el tramo más allá de la barra remota 5 veces más largo (subalcanza). Blanco ≈ 1,
  rojo > 2.
* *Mapa "K aparente"*: la misma K deducida de la impedancia que mide el relé. Si se parece al mapa anterior, la
  diferencia entre la Z vista y la Z real (geométrica) es infeed, no error de medida.
* *Mapa "|Z ap| / |Z geom|"*: cuántas veces más lejos ve el relé la falla. Si supera Z3/Z geométrica (≈ 1,2-1,5 para
  fallas en la adyacente), la Z3 no la alcanza.
* *Validación (log-log)*: cada punto es un caso-relé. Sobre la diagonal = infeed puro; por encima = el camino cruza el
  capacitor serie (MOV) o hay Rf.
* *Infeed vs disparo de Z3*: círculo = dispara, cruz = no dispara. Las cruces a la derecha (K grande) son los respaldos
  perdidos por infeed.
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
        # direccional con tension de memoria (como analizar_matriz) para el lazo de la falla: fraccion "adelante"
        k_f = int(np.argmax(t_rel >= tmem)) if tmem is not None else int(np.argmax(t_rel >= ta))
        vm = memoria_v(lz[lazos[0]][0], k_f)
        with np.errstate(all="ignore"):
            ade = np.cos(np.angle(vm) - np.angle(lz[lazos[0]][1]) - ang) > 0
        f = {"rele": rele, "lazo": lazos[0], "zona_geom": zona_geom(rele, fl),
             "adelante_frac": float(np.mean(ade[m_f])) if m_f.any() else np.nan,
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


F_RM = os.path.join(CACHE, "rasgos_matriz_v3_%s.csv" % ZHASH)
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
    axs[0].plot([0.3, 40], [0.3, 40], "k--", lw=0.8)
    axs[0].set_xscale("log"); axs[0].set_yscale("log")
    axs[0].set_xlim(0.3, 40); axs[0].set_ylim(0.3, 40); axs[0].grid(alpha=0.3, which="both")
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
DD = pd.read_csv(F_D, dtype={"id": str}, low_memory=False) if os.path.isfile(F_D) else pd.DataFrame()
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

**Cómo leer**: I2/I1 ≈ 0 en fallas trifásicas y 0,5-1 en asimétricas; un I2/I1 más alto con DFIG indica que el
convertidor limita I1 pero no la secuencia negativa. |I1| falla / prefalla: una síncrona multiplica su corriente 2-5
veces, un DFIG apenas 1-1,3 (por eso pesa poco como fuente y cambia el K). En los gráficos de dispersión, una tendencia
(puntos que suben con I2/I1) indicaría que la secuencia negativa explica el error de impedancia; una nube sin forma
indica que no.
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

**Cómo leer**: *% zona correcta* = la zona alcanzada coincide con la geométrica (incluye "no ve" cuando la falla está
fuera de alcance); verde ≥ 90 %. *Z3 de respaldo*: solo fallas que caen únicamente en la Z3 geométrica; % que dispara con
el temporizador de 1 s; mira siempre el panel de n (con 10-12 casos un caso son 8-10 puntos). *Seguridad*: casos-relé que
disparan en ventanas sin falla (oscilación, estrés, post-despeje); con PSB deberían bajar. *Inestables*: Δδ de rotor
> 180° (pérdida de sincronismo); un disparo post-despeje en esos casos es el paso por el centro eléctrico.
""")
code(r'''
F_V = os.path.join(BASE, "rx_matriz_z3", "ventanas.csv")
DV = pd.read_csv(F_V, dtype={"id": str}, low_memory=False) if os.path.isfile(F_V) else pd.DataFrame()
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

**Cómo leer**: *giro* = cuánto gira el vector Z en los ciclos 1-6 (una falla "limpia" llega y se queda: giro bajo);
*% erráticas* = la impedancia entra y sale de zona 2 o más veces (riesgo de reiniciar temporizadores); *recorrido* =
largo de la trayectoria / |Z| (≈ 1 = va directo y se queda). *Dispersión entre vientos*: para la misma falla en 8, 9 y
11 m/s, cuánto se mueve el punto final relativo a su magnitud (0,24 = 24 %): mide la dependencia del punto de operación.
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

**Cómo leer**: izquierda, Z1 de secuencia positiva durante la oscilación, con los blinders del PSB punteados: una
oscilación que no cruza el blinder externo no ejercita el PSB ni las zonas. Derecha: separación angular entre G1-G3;
cruzar 180° (línea) es pérdida de sincronismo. La tabla cuenta relés que detectan la oscilación (tránsito ≥ 3 ciclos).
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
            ang = np.degrees(np.unwrap(np.radians(D[["G1_ang", "G2_ang", "G3_ang"]].values), axis=0))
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

**Cómo leer**: barras de amplitud de la componente (1 − s) f0: la barra negra es Bera; si las variantes del modelo no la
alcanzan entre 2 y 6 ciclos, el modelo no sostiene esa componente. MOV: error de I1/I2 por nivel de protección; la
frecuencia del latido compara la oscilación subsíncrona del capacitor modelo vs Bera.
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

# =====================================================================================================
md(r"""
## 12. Cuadrilateral vs mho

**Mho autopolarizada**: por cada zona, un círculo que pasa por el origen y cuyo diámetro es el punto de ajuste sobre el
ángulo de la línea (Z1 0,8 ZL, Z2 1,2 ZL, Z3 ZL + 1,2 |Z adyacente|). Son los **mismos alcances sobre el ángulo de la
línea** que el cuadrilátero; lo que cambia es la forma: el mho es direccional por sí mismo y cubre mucho menos en R
(resistencia de falla), pero también es menos sensible a la carga y a trayectorias que se abren en R.
Simplificación: sin polarización cruzada ni de memoria (que en un relé real agrandan el círculo hacia R durante la falla) y
sin offset en Z3. El cuadrilátero se evalúa igual que en `analizar_matriz_z3_ninebus.py` (lazos de la falla, direccional
con memoria, `N_CONS` muestras seguidas).

Se evalúa la **ventana de falla** (F1, F2, F4, F7) para los 14 relés:
* `zona alcanzada`: la zona más baja con `N_CONS` muestras seguidas dentro (lazos de la falla);
* `disparo`: zona que dispara con su temporizador (Z1 0 s, Z2 0,3 s, Z3 1,0 s) **dentro de la ventana de falla**
  (sin PSB; la Z3 de respaldo solo puede disparar en F2/F7, que duran 1,2 s).

Caché incremental: `revision_cache\zonas_quad_mho_<huella>.csv` (la 1.ª vez, varios minutos).

**Cómo leer**: líneas continuas = cuadrilátero, discontinuas = mho, mismos colores por zona. En los mapas, la tercera
columna es mho − cuadrilátero en puntos porcentuales (azul = la mho es mejor). Las barras por Rf muestran el % de fallas
dentro del alcance que el relé ve en alguna zona: la caída con Rf es la cobertura resistiva.
""")
code(r'''
# caracteristicas: cuadrilatero (continuo) y mho (discontinuo), mismos alcances sobre el angulo de la linea
RELES_MHO = ["DR2'9", "R4-9", "R8-9", "R5-4", "R7-8", "R9C-4"]
fig, axs = plt.subplots(2, 3, figsize=(15, 9.5))
for ax, rele in zip(axs.flat, RELES_MHO):
    dibujar_zonas(ax, rele, mho=True)
    v, i, ln, ady, x, y = RELES2[rele]
    zl = ZL[ln][0]
    ax.plot([0, zl.real * 1.6], [0, zl.imag * 1.6], ":", color="gray", lw=0.8)
    encuadre(ax, rele, margen=1.1)
    ax.set_title("%s (linea %s, adyacente %s)" % (rele, ln, ady), fontsize=9)
    ax.grid(alpha=0.25)
axs[0, 0].legend(handles=[Line2D([], [], color="k", label="cuadrilateral"),
                          Line2D([], [], color="k", ls="--", label="mho (autopolarizada)")], fontsize=8)
plt.tight_layout(); guardar(fig, "12_caracteristicas_quad_mho"); plt.show()
''')
code(r'''
# piloto: DR2'9 con las dos caracteristicas
if len(IDX_P):
    fig = galeria_rx_piloto("DR2'9", [4, 5, 7, 8], ["ag", "bc", "abcg"], mho=True)
    guardar(fig, "12_rx_piloto_DR2p9_quad_mho"); plt.show()
''')
code(r'''
FAMILIAS_MHO = ["F1_FALLA", "F2_Z3_SOSTENIDA", "F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES"]


def zona_geom_mho(rele, falla):
    if falla is None or (falla[0] == "bus" and falla[1] in ("1'", "T33")):
        return np.nan
    z = z_camino(rele, falla)
    if z is None:
        return 0
    for k in (1, 2, 3):
        if dentro_mho(MHO[rele][k], z):
            return k
    return 0


def evaluar_quad_mho(r, D, n_ciclo, variante=""):
    t_rel = D["t_ciclos"].values[::n_ciclo // N_RELE]
    v = next((x for x in ventanas_de(r, float(t_rel[-1]) + 1e-9) if x[0] == "falla"), None)
    if v is None:
        return []
    nv, ta, tb, lazos, tmem, fl = v
    w = (t_rel >= ta) & (t_rel < tb)
    k_f = int(np.argmax(t_rel >= tmem))
    filas, cache = [], {}
    for rele in reles_en(D):
        if variante == "SIN_PARQUE" and rele == "DR2'9":
            continue
        z, z1, lz, ang = lazos_rele(D, n_ciclo, rele, cache)
        f = {"rele": rele, "zona_geom": zona_geom(rele, fl), "zona_geom_mho": zona_geom_mho(rele, fl)}
        for car in ("quad", "mho"):
            dk = {}
            for k in (1, 2, 3):
                acc = np.zeros(len(t_rel), dtype=bool)
                for e in lazos:
                    zz = z[e]
                    fin = np.isfinite(zz)
                    zs = np.where(fin, zz, 1e9 + 0j)
                    if car == "quad":
                        vm = memoria_v(lz[e][0], k_f)
                        with np.errstate(all="ignore"):
                            ade = np.cos(np.angle(vm) - np.angle(lz[e][1]) - ang) > 0
                        acc |= dentro(POLY[rele][k], zs) & fin & ade & w
                    else:
                        acc |= dentro_mho(MHO[rele][k], zs) & fin & w
                dk[k] = acc
            arr = next((k for k in (1, 2, 3) if G["primer_disparo"](dk[k], G["N_CONS"]) is not None), 0)
            best = None
            for k in (1, 2, 3):
                j = G["primer_disparo"](dk[k], G["N_CONS"] + int(round(T_ZONA[k] * F * N_RELE)))
                if j is not None and (best is None or t_rel[j] < best[1]):
                    best = (k, t_rel[j])
            f["zona_" + car] = arr
            f["disparo_" + car] = best[0] if best else 0
            f["t_disparo_%s_ms" % car] = round((best[1] - ta) * 1000.0 / F, 1) if best else np.nan
        filas.append(f)
    return filas


F_QM = os.path.join(CACHE, "zonas_quad_mho_%s.csv" % ZHASH)
QM = pd.read_csv(F_QM) if (os.path.isfile(F_QM) and not RECALCULAR_CACHE) else pd.DataFrame()
hechos = set(zip(QM.archivo, QM.mtime)) if len(QM) else set()
pend = IDX_M[IDX_M.existe & IDX_M.familia.isin(FAMILIAS_MHO)] if len(IDX_M) else IDX_M
nuevos, t0 = [], time.time()
for n, (_, r) in enumerate(pend.iterrows()):
    if MAX_CASOS_RASGOS and n >= MAX_CASOS_RASGOS:
        break
    mt = int(os.path.getmtime(r.ruta))
    if (r.archivo, mt) in hechos:
        continue
    try:
        D = pd.read_csv(r.ruta)
        est, _ = estabilidad_de(D)
        for f in evaluar_quad_mho(r, D, int(float(r.n_ciclo)), r.variante):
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
    QM = pd.concat([QM[~QM.archivo.isin(set(N.archivo))], N], ignore_index=True) if len(QM) else N
    QM.to_csv(F_QM, index=False)
print("cuadrilateral vs mho: %d filas (caso x rele), %d nuevas (%.0f s)" % (len(QM), len(nuevos), time.time() - t0))
if len(QM):
    QM["ver_quad"] = [veredicto(a, b) for a, b in zip(QM.zona_geom, QM.zona_quad)]
    QM["ver_mho"] = [veredicto(a, b) for a, b in zip(QM.zona_geom_mho, QM.zona_mho)]
    # control: el cuadrilatero de aqui debe repetir la zona de arranque de analizar_matriz (ventanas.csv)
    if len(DV):
        c = QM.merge(DV[DV.ventana == "falla"][["archivo", "rele", "zona_arranque"]], on=["archivo", "rele"], how="inner")
        if len(c):
            print("control: zona del cuadrilatero = zona_arranque de ventanas.csv en %.1f %% de %d casos-rele "
                  "(si es bajo, re-corre analizar_matriz_z3_ninebus.py todo con las zonas nuevas)"
                  % (100 * (c.zona_quad == c.zona_arranque).mean(), len(c)))
''')
code(r'''
# % de zona correcta (zona alcanzada vs geometrica de cada caracteristica), F1
if len(QM):
    g = QM[(QM.familia == "F1_FALLA") & (QM.ver_quad != "?")]
    cols = [c for c in ORDEN_CTX if c in set(g.ctx)]
    Tq = g.assign(x=g.ver_quad == "OK").pivot_table(index="rele", columns="ctx", values="x", aggfunc="mean").reindex(columns=cols) * 100
    Tm = g.assign(x=g.ver_mho == "OK").pivot_table(index="rele", columns="ctx", values="x", aggfunc="mean").reindex(columns=cols) * 100
    fig, axs = plt.subplots(1, 3, figsize=(20, 5.8))
    mapa_calor(axs[0], Tq, cmap="RdYlGn", vmin=0, vmax=100, titulo="F1 cuadrilateral: % zona correcta")
    mapa_calor(axs[1], Tm, cmap="RdYlGn", vmin=0, vmax=100, titulo="F1 mho: % zona correcta")
    mapa_calor(axs[2], Tm - Tq, fmt="{:+.0f}", cmap="RdBu", vmin=-40, vmax=40, titulo="mho - cuadrilateral (puntos %)")
    plt.tight_layout(); guardar(fig, "12_zonas_correctas_quad_mho"); plt.show()

    print("F1, todas las variantes: reparto de veredictos (%)")
    R = pd.concat({"cuadrilateral": g.ver_quad.value_counts(normalize=True) * 100,
                   "mho": g.ver_mho.value_counts(normalize=True) * 100}, axis=1).round(1)
    display(R)
''')
code(r'''
# efecto de la resistencia de falla: % de fallas dentro del alcance geometrico (Z1-Z3) que el rele VE, por Rf
if len(QM):
    g = QM[QM.familia.isin(["F1_FALLA", "F2_Z3_SOSTENIDA"]) & QM.zona_geom.isin([1, 2, 3])].copy()
    g["Rf"] = pd.to_numeric(g.falla_rf_ohm, errors="coerce")
    fig, axs = plt.subplots(1, 2, figsize=(15, 4.8), sharey=True)
    for ax, sel, tit in ((axs[0], g.rele == "DR2'9", "DR2'9 (terminal del parque)"), (axs[1], g.rele != "DR2'9", "resto de los reles")):
        h = g[sel]
        T = pd.DataFrame({"cuadrilateral": h.groupby("Rf").apply(lambda x: 100 * (x.zona_quad > 0).mean()),
                          "mho": h.groupby("Rf").apply(lambda x: 100 * (x.zona_mho > 0).mean())})
        T.plot.bar(ax=ax, color=["#2c7bb6", "#d7191c"], width=0.75)
        ax.set_title(tit); ax.set_xlabel("Rf (ohm)"); ax.set_ylabel("% de fallas que el rele ve (alguna zona)")
        ax.grid(alpha=0.3, axis="y"); ax.tick_params(axis="x", rotation=0)
    plt.tight_layout(); guardar(fig, "12_quad_mho_Rf"); plt.show()

    # DFIG vs SYNC_EQ en DR2'9: zona correcta por caracteristica y viento
    h = QM[(QM.rele == "DR2'9") & (QM.familia == "F1_FALLA") & (QM.ver_quad != "?")]
    if len(h):
        T = pd.DataFrame({c: h[h.ctx == c].pipe(lambda x: pd.Series({"cuadrilateral": 100 * (x.ver_quad == "OK").mean(),
                                                                     "mho": 100 * (x.ver_mho == "OK").mean()}))
                          for c in ORDEN_CTX if c in set(h.ctx)}).T
        fig, ax = plt.subplots(figsize=(10, 4))
        T.plot.bar(ax=ax, color=["#2c7bb6", "#d7191c"], width=0.75)
        ax.set_title("DR2'9, F1: % zona correcta por variante"); ax.set_ylim(0, 100); ax.grid(alpha=0.3, axis="y")
        ax.tick_params(axis="x", rotation=30)
        plt.tight_layout(); guardar(fig, "12_DR29_quad_mho_variantes"); plt.show()
''')
code(r'''
# Z3 de respaldo (F2 y F7, zona geometrica Z3 de cada caracteristica, casos estables): % que dispara con temporizador
if len(QM):
    cols = [c for c in ORDEN_CTX if c in set(QM.ctx)]
    base = QM[QM.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"]) & (QM.estab != "inestable")]
    fig, axs = plt.subplots(1, 3, figsize=(20, 5.8))
    for ax, car, zg in ((axs[0], "quad", "zona_geom"), (axs[1], "mho", "zona_geom_mho")):
        h = base[base[zg] == 3]
        T = h.assign(x=h["disparo_" + car] > 0).pivot_table(index="rele", columns="ctx", values="x", aggfunc="mean").reindex(columns=cols) * 100
        mapa_calor(ax, T, cmap="RdYlGn", vmin=0, vmax=100,
                   titulo="Z3 de respaldo, %s: %% dispara (n = %d)" % ("cuadrilateral" if car == "quad" else "mho", len(h)))
    h = base[base.zona_geom == 3]
    T = h.assign(x=(h.disparo_mho > 0).astype(int) - (h.disparo_quad > 0).astype(int)).pivot_table(
        index="rele", columns="ctx", values="x", aggfunc="mean").reindex(columns=cols) * 100
    mapa_calor(axs[2], T, fmt="{:+.0f}", cmap="RdBu", vmin=-40, vmax=40, titulo="mho - cuadrilateral (puntos %, mismos casos)")
    plt.tight_layout(); guardar(fig, "12_Z3_respaldo_quad_mho"); plt.show()

    t = base[(base.disparo_quad == 3) | (base.disparo_mho == 3)]
    if len(t):
        print("tiempo de disparo de Z3 desde la falla (ms), mediana:")
        display(pd.concat({"cuadrilateral": t[t.disparo_quad == 3].groupby("rele").t_disparo_quad_ms.median(),
                           "mho": t[t.disparo_mho == 3].groupby("rele").t_disparo_mho_ms.median()}, axis=1).round(0))
''')

# =====================================================================================================
md(r"""
## 13. Comparación porcentual DFIG vs SYNC_EQ vs SIN_PARQUE: ¿qué efecto es el más fuerte?

Para cada métrica se **emparejan los mismos casos**: misma falla (`id`), mismo viento y mismo relé en las dos variantes
(SIN_PARQUE no tiene viento: se empareja con los tres vientos). Así la diferencia es de la tecnología o de la presencia
del parque, no de qué casos entraron.

* **Tamaño del efecto (d de dominancia pareada)**: proporción de pares donde la variante A es mayor que la B menos la
  proporción donde es menor. Va de −1 a 1, no tiene unidades y permite **ordenar** métricas distintas: |d| ≥ 0,47 grande,
  0,33-0,47 mediano, 0,15-0,33 pequeño (umbrales de Romano et al. para el delta de Cliff). Barra de error = intervalo
  bootstrap 95 %; si no cruza el 0, el efecto es consistente. En las **tasas** (métricas en %) la mayoría de los pares
  empata (0-0 o 1-1), así que d es conservador: ahí manda la diferencia en puntos porcentuales.
* **Magnitud** (etiqueta de cada barra): tasas en **puntos porcentuales** (pp); el resto, **cambio % de la mediana**;
  arg K en grados.
* Grupos: **DR2'9** (terminal del parque, sin SIN_PARQUE) y **remotos** (los otros 13 relés).
""")
code(r'''
# ----------------------------------------------------------------------------- tabla larga de metricas por caso-rele
def _vstr(v):
    try:
        return str(int(float(v)))
    except Exception:
        return ""


def zL_rele(rele):
    v, i, ln, ady, x, y = RELES2[rele]
    return ZL[ln][0] + (-1j * XC_SERIE if rele == "R4-9" else 0)


filas = []
if len(DV):
    f1 = DV[(DV.ventana == "falla") & (DV.familia == "F1_FALLA") & DV.zona_geom.isin([1, 2, 3])]
    for met, col, fn in (("Zona correcta F1 (%)", None, lambda h: [veredicto(a, b) == "OK" for a, b in zip(h.zona_geom, h.zona_arranque)]),
                         ("Trayectorias erraticas F1 (%)", None, lambda h: (h.cambios_zona >= 2).values),
                         ("Giro de Z F1 (grados)", "giro_deg", None),
                         ("Recorrido relativo F1", "recorrido_rel", None)):
        val = fn(f1) if fn else f1[col].values
        filas.append(pd.DataFrame({"metrica": met, "rele": f1.rele.values, "id": f1.id.values,
                                   "viento": [_vstr(v) for v in f1.viento_ms], "variante": f1.variante.values,
                                   "valor": np.asarray(val, dtype=float)}))
if len(QM):
    q = QM[QM.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"]) & (QM.zona_geom == 3) & (QM.estab != "inestable")]
    filas.append(pd.DataFrame({"metrica": "Z3 de respaldo dispara (%)", "rele": q.rele.values, "id": q.id.values,
                               "viento": [_vstr(v) for v in q.viento_ms], "variante": q.variante.values,
                               "valor": (q.disparo_quad > 0).astype(float).values}))
    q = QM[QM.familia.isin(["F1_FALLA", "F2_Z3_SOSTENIDA"]) & QM.zona_geom.isin([1, 2, 3])
           & (pd.to_numeric(QM.falla_rf_ohm, errors="coerce") == 10)]
    filas.append(pd.DataFrame({"metrica": "Ve la falla con Rf 10 ohm (%)", "rele": q.rele.values, "id": q.id.values,
                               "viento": [_vstr(v) for v in q.viento_ms], "variante": q.variante.values,
                               "valor": (q.zona_quad > 0).astype(float).values}))
if len(RM):
    r = RM[RM.K_medido.notna() & (pd.to_numeric(RM.falla_rf_ohm, errors="coerce") <= 1) & (RM.estab != "inestable")].copy()
    zap = r.Zap_R + 1j * r.Zap_X
    zg = r.Zgeo_R + 1j * r.Zgeo_X
    zl = np.array([zL_rele(x) for x in r.rele])
    r["argK"] = np.degrees(np.angle((zap - zl) / (zg - zl)))
    for met, col in (("|K| infeed", "K_medido"), ("arg K (grados)", "argK")):
        filas.append(pd.DataFrame({"metrica": met, "rele": r.rele.values, "id": r.id.values,
                                   "viento": [_vstr(v) for v in r.viento_ms], "variante": r.variante.values,
                                   "valor": r[col].astype(float).values}))
    r = RM[RM.zona_geom.isin([1, 2, 3]) & (RM.familia == "F1_FALLA")]
    filas.append(pd.DataFrame({"metrica": "|I1| falla / prefalla", "rele": r.rele.values, "id": r.id.values,
                               "viento": [_vstr(v) for v in r.viento_ms], "variante": r.variante.values,
                               "valor": r.I1_rel_pre.astype(float).values}))
    r = r[r.falla_tipo != "abcg"]
    filas.append(pd.DataFrame({"metrica": "I2/I1 fallas asimetricas", "rele": r.rele.values, "id": r.id.values,
                               "viento": [_vstr(v) for v in r.viento_ms], "variante": r.variante.values,
                               "valor": r.I2_I1.astype(float).values}))
LARGA = pd.concat(filas, ignore_index=True) if filas else pd.DataFrame()
LARGA = LARGA[np.isfinite(LARGA.valor)] if len(LARGA) else LARGA
LARGA["grupo"] = np.where(LARGA.rele == "DR2'9", "DR2'9", "remotos") if len(LARGA) else []
TASAS = {m for m in set(LARGA.metrica) if m.endswith("(%)")} if len(LARGA) else set()
print("metricas:", sorted(set(LARGA.metrica)) if len(LARGA) else "-", "| filas:", len(LARGA))


def comparar(L, va, vb, viento=None, n_boot=500, semilla=0):
    """pares (id, rele, viento) de las variantes va y vb ; SIN_PARQUE se empareja con todos los vientos"""
    A = L[L.variante == va]
    B = L[L.variante == vb]
    if viento is not None:
        A = A[A.viento == viento]
        if vb != "SIN_PARQUE":
            B = B[B.viento == viento]
    claves = ["metrica", "rele", "id"] + ([] if vb == "SIN_PARQUE" else ["viento"])
    P = A.merge(B[claves + ["valor"]], on=claves, suffixes=("_a", "_b"))
    out = []
    rng = np.random.default_rng(semilla)
    for (met, gr), h in P.groupby(["metrica", "grupo"]):
        a, b = h.valor_a.values, h.valor_b.values
        s = np.sign(a - b)
        d = s.mean()
        bs = [s[rng.integers(0, len(s), len(s))].mean() for _ in range(n_boot)] if len(s) > 5 else [np.nan]
        if met in TASAS:
            mag, txt = 100 * (a.mean() - b.mean()), "%+.0f pp" % (100 * (a.mean() - b.mean()))
        elif met.startswith("arg"):
            mag, txt = np.median(a - b), "%+.0f grados" % np.median(a - b)
        else:
            mb = np.median(b)
            mag = 100 * (np.median(a) - mb) / abs(mb) if mb else np.nan
            txt = "%+.0f %%" % mag
        out.append({"metrica": met, "grupo": gr, "pares": len(h), "d": d, "d_lo": np.nanpercentile(bs, 2.5),
                    "d_hi": np.nanpercentile(bs, 97.5), "magnitud": mag, "texto": txt,
                    "A": a.mean() * 100 if met in TASAS else np.median(a), "B": b.mean() * 100 if met in TASAS else np.median(b)})
    return pd.DataFrame(out)


COMP = [("DFIG", "SYNC_EQ"), ("DFIG", "SIN_PARQUE"), ("SYNC_EQ", "SIN_PARQUE")]
RES = {c: comparar(LARGA, *c) for c in COMP} if len(LARGA) else {}
for c, T in RES.items():
    if len(T):
        print("\n%s vs %s (d > 0: %s mayor)" % (c[0], c[1], c[0]))
        display(T.assign(_o=-T.d.abs()).sort_values(["grupo", "_o"])
                .round({"d": 2, "d_lo": 2, "d_hi": 2, "A": 2, "B": 2})[["grupo", "metrica", "pares", "A", "B", "texto", "d", "d_lo", "d_hi"]])
''')
code(r'''
# tornado: efectos ordenados por |d| (la magnitud legible en la etiqueta)
def tornado(ax, T, titulo):
    T = T.dropna(subset=["d"]).sort_values("d", key=lambda s: s.abs())
    y = np.arange(len(T))
    col = ["#b2182b" if d > 0 else "#2166ac" for d in T.d]
    ax.barh(y, T.d, color=col, alpha=0.85,
            xerr=[T.d - T.d_lo.fillna(T.d), T.d_hi.fillna(T.d) - T.d], ecolor="k", capsize=2)
    for yi, (d, t, n) in enumerate(zip(T.d, T.texto, T.pares)):
        ax.text(d + (0.03 if d >= 0 else -0.03), yi, "%s (n=%d)" % (t, n), va="center", ha="left" if d >= 0 else "right", fontsize=8)
    ax.set_yticks(y)
    ax.set_yticklabels(T.metrica, fontsize=8)
    ax.set_xlim(-1.35, 1.35)
    for v in (-0.47, -0.33, -0.15, 0.15, 0.33, 0.47):
        ax.axvline(v, color="gray", lw=0.5, ls=":")
    ax.axvline(0, color="k", lw=0.8)
    ax.set_xlabel("d de dominancia pareada (rojo: la 1.a variante mayor)")
    ax.set_title(titulo, fontsize=10)


if RES:
    paneles = [(("DFIG", "SYNC_EQ"), "DR2'9"), (("DFIG", "SYNC_EQ"), "remotos"),
               (("DFIG", "SIN_PARQUE"), "remotos"), (("SYNC_EQ", "SIN_PARQUE"), "remotos")]
    fig, axs = plt.subplots(2, 2, figsize=(18, 11))
    for ax, (c, g) in zip(axs.flat, paneles):
        T = RES[c]
        if len(T):
            tornado(ax, T[T.grupo == g], "%s: %s vs %s" % (g, c[0], c[1]))
    plt.tight_layout(); guardar(fig, "13_tornado_efectos"); plt.show()
''')
code(r'''
# resumen en una figura: magnitud (texto) y tamaño del efecto (color) por metrica, grupo y comparacion
if RES:
    cols = [("DR2'9", ("DFIG", "SYNC_EQ")), ("remotos", ("DFIG", "SYNC_EQ")), ("remotos", ("DFIG", "SIN_PARQUE")),
            ("remotos", ("SYNC_EQ", "SIN_PARQUE"))]
    mets = sorted(set(LARGA.metrica))
    M = np.full((len(mets), len(cols)), np.nan)
    TX = [["" for _ in cols] for _ in mets]
    for j, (g, c) in enumerate(cols):
        T = RES[c]
        for i, m in enumerate(mets):
            h = T[(T.grupo == g) & (T.metrica == m)]
            if len(h):
                M[i, j] = h.d.iloc[0]
                TX[i][j] = h.texto.iloc[0] + ("" if (h.d_lo.iloc[0] > 0 or h.d_hi.iloc[0] < 0) else " (ns)")
    fig, ax = plt.subplots(figsize=(13, 0.55 * len(mets) + 2))
    im = ax.imshow(np.ma.masked_invalid(M), cmap="RdBu_r", vmin=-1, vmax=1, aspect="auto")
    for i in range(len(mets)):
        for j in range(len(cols)):
            if TX[i][j]:
                ax.text(j, i, TX[i][j], ha="center", va="center", fontsize=8,
                        color="white" if abs(M[i, j]) > 0.6 else "black")
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(["%s\n%s vs %s" % (g, c[0], c[1]) for g, c in cols], fontsize=9)
    ax.set_yticks(range(len(mets)))
    ax.set_yticklabels(mets, fontsize=9)
    plt.colorbar(im, ax=ax, fraction=0.03, pad=0.02, label="d (pareado)")
    ax.set_title("Efecto de la tecnologia (DFIG vs SYNC_EQ) y de la presencia del parque; (ns) = el IC 95 % cruza 0")
    plt.tight_layout(); guardar(fig, "13_resumen_efectos"); plt.show()

    # DR2'9 por viento: el efecto del DFIG depende del punto de operacion
    vs = [v for v in ("8", "9", "11") if v in set(LARGA.viento)]
    Tv = pd.concat([comparar(LARGA, "DFIG", "SYNC_EQ", viento=v).assign(viento=v + " m/s") for v in vs])
    Tv = Tv[Tv.grupo == "DR2'9"]
    if len(Tv):
        P_ = Tv.pivot_table(index="metrica", columns="viento", values="d")
        X_ = Tv.pivot_table(index="metrica", columns="viento", values="texto", aggfunc="first")
        fig, ax = plt.subplots(figsize=(10, 0.55 * len(P_) + 2))
        im = ax.imshow(P_.values, cmap="RdBu_r", vmin=-1, vmax=1, aspect="auto")
        for i in range(P_.shape[0]):
            for j in range(P_.shape[1]):
                ax.text(j, i, X_.values[i, j], ha="center", va="center", fontsize=8,
                        color="white" if abs(P_.values[i, j]) > 0.6 else "black")
        ax.set_xticks(range(P_.shape[1])); ax.set_xticklabels(P_.columns)
        ax.set_yticks(range(P_.shape[0])); ax.set_yticklabels(P_.index, fontsize=9)
        plt.colorbar(im, ax=ax, fraction=0.04, pad=0.02, label="d (pareado)")
        ax.set_title("DR2'9: DFIG vs SYNC_EQ por viento")
        plt.tight_layout(); guardar(fig, "13_DR29_por_viento"); plt.show()
''')

# =====================================================================================================
md(r"""
## 14. EMD y transformada de dispersión wavelet (WST)

Dos representaciones tiempo-frecuencia para usar después como **rasgos** del modelo de detección (objetivo específico 2).

* **EMD** (descomposición empírica en modos, paquete `EMD-signal`): separa la señal en modos intrínsecos (IMF) adaptativos.
  Ojo: la EMD **no separa** componentes con frecuencias a menos de un factor ~2 (f0 y 0,78 f0 quedan en el mismo modo).
  Por eso se aplica a la **magnitud del vector espacial** de la corriente, |i_sv|(t): ahí la componente del rotor
  aparece como un **latido** a |f0 − (1 − s) f0| = |s| f0 (0,2 f0 a 8 y 11 m/s), que la EMD sí aísla. Se compara modelo vs
  Bera en CTw (piloto) con la frecuencia instantánea (Hilbert) del modo de mayor energía en la falla.
* **WST** (paquete `kymatio`, transformada de dispersión 1D): coeficientes de orden 1 y 2, estables ante pequeñas
  deformaciones y con información de modulación (latidos, transitorios). Se calcula sobre |i_sv| y |v_sv| del relé
  (32 muestras/ciclo, de −1 a +7 ciclos del evento) para DR2'9, R8-9 y R4-9 en toda la matriz, y se guarda en caché. Como
  primera prueba de utilidad se mide la **separabilidad** (validación cruzada agrupada por falla) de *cortocircuito en
  la ventana vs sin cortocircuito* (F3 cuenta como cortocircuito: la ventana incluye la falla que inicia la oscilación) y
  de *DFIG vs SYNC_EQ*.

Requisitos: `pip install EMD-signal kymatio scikit-learn`. (kymatio 0.3 no importa con SciPy reciente por su módulo
3D; aquí se importa directo el frontend 1D, que sí funciona.)
""")
code(r'''
try:
    from PyEMD import EMD
    HAY_EMD = True
except Exception as exc:
    HAY_EMD = False
    print("sin PyEMD (pip install EMD-signal):", exc)
try:
    from kymatio.scattering1d.frontend.numpy_frontend import ScatteringNumPy1D
    HAY_WST = True
except Exception as exc:
    HAY_WST = False
    print("sin kymatio (pip install kymatio):", exc)
from scipy.signal import hilbert, butter, filtfilt


def magnitud_sv(X, n_ciclo):
    """|vector espacial| de una señal trifasica (n, 3), pasa-bajos 4 f0 sobre las partes real e imaginaria"""
    sv = (2.0 / 3.0) * (X[:, 0] + A * X[:, 1] + A * A * X[:, 2])
    b, a = butter(4, 4.0 / (n_ciclo / 2.0))
    sv = filtfilt(b, a, sv.real) + 1j * filtfilt(b, a, sv.imag)
    return np.abs(sv)


BANDA_LATIDO = (0.05, 0.6)      # f / f0: latido |s| f0 de la componente del rotor (|s| = 0,11-0,2)


def emd_latido(m, e, n_ciclo, c0=0.5, c1=6.0):
    """EMD de |i_sv| normalizada por la prefalla. Para cada IMF, frecuencia instantanea mediana (Hilbert, en f0) y
    energia entre c0 y c1 ciclos de la falla. Devuelve las IMFs y dos modos: el de mayor energia (en fallas
    asimetricas suele ser el rizo a 2 f0 que deja I2) y el de mayor energia dentro de BANDA_LATIDO (el latido)"""
    x = m / np.mean(m[e - n_ciclo:e]) - 1.0
    imfs = EMD()(x)
    w = slice(e + int(c0 * n_ciclo), e + int(c1 * n_ciclo))
    tot = max(np.sum(x[w] ** 2), 1e-12)
    modos = []
    for k, f in enumerate(imfs[:-1] if len(imfs) > 1 else imfs):
        fase = np.unwrap(np.angle(hilbert(f)))
        fi = np.diff(fase) / (2 * np.pi) * n_ciclo          # ciclos de f0 por ciclo = f / f0
        fi = fi[w][np.isfinite(fi[w])]
        modos.append((k, float(np.median(fi)) if len(fi) else np.nan, float(np.sum(f[w] ** 2) / tot)))
    dom = max(modos, key=lambda t: t[2])
    en_banda = [t for t in modos if BANDA_LATIDO[0] <= t[1] <= BANDA_LATIDO[1]]
    lat = max(en_banda, key=lambda t: t[2]) if en_banda else (None, np.nan, 0.0)
    return imfs, dom, lat


CASO_EMD = "v08_loc5_abcg_k0"
if HAY_EMD and len(IDX_P):
    r, D = leer_piloto(CASO_EMD)
    if D is not None:
        Xm = D[["Iw_a", "Iw_b", "Iw_c"]].values / I_BASE
        em = int(np.argmax(D.t_ciclos.values >= 0))
        Xb, eb = leer_bera(r.archivo_dataset, r.k)
        series = [("modelo", Xm, em)] + ([("Ber23", Xb, eb)] if Xb is not None else [])
        fig, axs = plt.subplots(6, len(series), figsize=(7 * len(series), 11), sharex=True, squeeze=False)
        for j, (nom, X, e) in enumerate(series):
            m = magnitud_sv(X, 128)
            imfs, (kdom, fdom, edom), (klat, flat, elat) = emd_latido(m, e, 128)
            t = (np.arange(len(m)) - e) / 128.0
            axs[0, j].plot(t, m / np.mean(m[e - 128:e]), "k", lw=1)
            axs[0, j].set_title("%s %s: |i_sv| / prefalla\nIMF dominante %d: %.2f f0 (%.0f %%) ; latido: %s"
                                % (CASO_EMD, nom, kdom + 1, fdom, 100 * edom,
                                   ("IMF %d, %.2f f0 (%.0f %%)" % (klat + 1, flat, 100 * elat)) if klat is not None else "no hay"),
                                fontsize=9)
            for i in range(1, 6):
                if i - 1 < len(imfs):
                    axs[i, j].plot(t, imfs[i - 1], lw=0.9,
                                   color="#d62728" if i - 1 == klat else ("#ff7f0e" if i - 1 == kdom else "#1f77b4"))
                    axs[i, j].set_ylabel("IMF %d" % i, fontsize=8)
                axs[i, j].axvline(0, color="gray", lw=0.5)
        for ax in axs.flat:
            ax.set_xlim(-2, 7.5); ax.grid(alpha=0.3)
        axs[-1, 0].set_xlabel("ciclos desde la falla")
        plt.tight_layout(); guardar(fig, "14_emd_" + CASO_EMD); plt.show()
''')
code(r'''
# EMD en todo el piloto (k = 0, ubicaciones 4-8): frecuencia del latido dominante y su energia, modelo vs Bera
F_EMD = os.path.join(CACHE, "emd_piloto_v2.csv")
if HAY_EMD and len(IDX_P):
    if os.path.isfile(F_EMD) and not RECALCULAR_CACHE:
        EM = pd.read_csv(F_EMD)
    else:
        filas = []
        for _, p in IDX_P[(IDX_P.k == 0) & (IDX_P.ubicacion >= 4)].iterrows():
            r, D = leer_piloto(p.id)
            Xb, eb = leer_bera(p.archivo_dataset, p.k)
            if D is None or Xb is None:
                continue
            em = int(np.argmax(D.t_ciclos.values >= 0))
            try:
                _, dm, lm = emd_latido(magnitud_sv(D[["Iw_a", "Iw_b", "Iw_c"]].values / I_BASE, 128), em, 128)
                _, db, lb = emd_latido(magnitud_sv(Xb, 128), eb, 128)
            except Exception as exc:
                print("  !!", p.id, exc)
                continue
            filas.append({"id": p.id, "viento": int(p.viento_ms), "ubicacion": int(p.ubicacion), "tipo": p.tipo,
                          "fdom_mod": dm[1], "fdom_bera": db[1], "Edom_mod": dm[2], "Edom_bera": db[2],
                          "flat_mod": lm[1], "flat_bera": lb[1], "Elat_mod": lm[2], "Elat_bera": lb[2]})
        EM = pd.DataFrame(filas)
        EM.to_csv(F_EMD, index=False)
    print("EMD piloto: %d casos" % len(EM))
    if len(EM):
        fig, axs = plt.subplots(2, 3, figsize=(18, 10))
        for v, g in EM.groupby("viento"):
            axs[0, 0].scatter(g.fdom_bera, g.fdom_mod, s=16, color=COL_VIENTO.get(v), label="%d m/s" % v)
            axs[1, 0].scatter(g.Elat_bera, g.Elat_mod, s=16, color=COL_VIENTO.get(v))
        axs[0, 0].plot([0, 2.2], [0, 2.2], "k--", lw=0.8)
        axs[0, 0].set_title("Modo dominante (2 f0 = rizo de I2)"); axs[0, 0].legend(); axs[0, 0].grid(alpha=0.3)
        axs[0, 0].set_xlabel("Ber23 (f0)"); axs[0, 0].set_ylabel("modelo (f0)")
        axs[1, 0].plot([0, 1], [0, 1], "k--", lw=0.8)
        axs[1, 0].set_title("Energia del latido (fraccion de la energia en falla)"); axs[1, 0].grid(alpha=0.3)
        axs[1, 0].set_xlabel("Ber23"); axs[1, 0].set_ylabel("modelo")
        for j, (campo, tit, vmax, fmt) in enumerate((("flat", "frecuencia del latido (f0)", BANDA_LATIDO[1], "{:.2f}"),
                                                      ("Elat", "energia del latido", 0.5, "{:.2f}"))):
            for i, src in enumerate(("bera", "mod")):
                T = EM.pivot_table(index="ubicacion", columns="viento", values="%s_%s" % (campo, src))
                mapa_calor(axs[j, 1 + i], T, fmt=fmt, cmap="viridis", vmin=0, vmax=vmax,
                           titulo="%s: %s" % ("Ber23" if src == "bera" else "modelo", tit))
        plt.tight_layout(); guardar(fig, "14_emd_piloto"); plt.show()
''')
code(r'''
# WST de |i_sv| y |v_sv| del rele (32 muestras/ciclo, -1 a +7 ciclos) en toda la matriz; cache por huella de zonas
RELES_WST = ["DR2'9", "R8-9", "R4-9"]
N_WST, J_WST, Q_WST = 256, 5, 8
F_WST = os.path.join(CACHE, "wst_matriz.csv")


def rasgos_wst(D, n_ciclo, rele, S):
    v, i, ln, ady, x, y = RELES2[rele]
    if "%s_a" % i not in D.columns:
        return None
    t = D["t_ciclos"].values
    dec = n_ciclo // 32
    out = []
    for pref in (i, v):
        X = D[["%s_%s" % (pref, f) for f in "abc"]].values
        m = magnitud_sv(X, n_ciclo)[::dec]
        tt = t[::dec]
        k0 = int(np.argmax(tt >= -1.0))
        seg = m[k0:k0 + N_WST]
        if len(seg) < N_WST:
            seg = np.pad(seg, (0, N_WST - len(seg)), mode="edge")
        seg = seg / max(np.mean(m[max(0, k0 - 32):k0 + 1]), 1e-9)       # normalizado por la prefalla
        Sx = S(seg)
        out.append(np.log1p(np.mean(np.abs(Sx), axis=-1)))
    return np.concatenate(out)


if HAY_WST and len(IDX_M):
    S = ScatteringNumPy1D(J=J_WST, shape=(N_WST,), Q=Q_WST)
    W = pd.read_csv(F_WST) if (os.path.isfile(F_WST) and not RECALCULAR_CACHE) else pd.DataFrame()
    hechos = set(zip(W.archivo, W.mtime)) if len(W) else set()
    nuevos, t0 = [], time.time()
    for n, (_, r) in enumerate(IDX_M[IDX_M.existe].iterrows()):
        if MAX_CASOS_RASGOS and n >= MAX_CASOS_RASGOS:
            break
        mt = int(os.path.getmtime(r.ruta))
        if (r.archivo, mt) in hechos:
            continue
        try:
            D = pd.read_csv(r.ruta)
            for rele in RELES_WST:
                if r.variante == "SIN_PARQUE" and rele == "DR2'9":
                    continue
                f = rasgos_wst(D, int(float(r.n_ciclo)), rele, S)
                if f is not None:
                    nuevos.append([r.archivo, mt, r.id, r.variante, r.viento_ms, r.ctx, r.familia, r.clase, rele] + list(f))
        except Exception as exc:
            print("  !!", r.archivo, exc)
        if len(nuevos) and n % 500 == 0:
            print("  %d casos revisados (%.0f s)" % (n, time.time() - t0))
    if nuevos:
        cols = ["archivo", "mtime", "id", "variante", "viento_ms", "ctx", "familia", "clase", "rele"] + \
               ["w%03d" % k for k in range(len(nuevos[0]) - 9)]
        N = pd.DataFrame(nuevos, columns=cols)
        W = pd.concat([W[~W.archivo.isin(set(N.archivo))], N], ignore_index=True) if len(W) else N
        W.to_csv(F_WST, index=False)
    print("WST: %d filas (caso x rele), %d coeficientes por fila, %d nuevas (%.0f s)"
          % (len(W), sum(c.startswith("w") for c in W.columns), len(nuevos), time.time() - t0))
''')
code(r'''
# separabilidad con los rasgos WST (validacion cruzada agrupada por falla: el mismo id nunca esta en entrenamiento y prueba)
try:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from sklearn.decomposition import PCA
    from sklearn.metrics import balanced_accuracy_score
    HAY_SK = True
except Exception as exc:
    HAY_SK = False
    print("sin scikit-learn (pip install scikit-learn):", exc)

if HAY_WST and HAY_SK and len(W):
    wc = [c for c in W.columns if c.startswith("w")]
    filas = []
    fig, axs = plt.subplots(len(RELES_WST), 2, figsize=(14, 5 * len(RELES_WST)), squeeze=False)
    for i, rele in enumerate(RELES_WST):
        h = W[W.rele == rele].reset_index(drop=True)
        if len(h) < 50:
            continue
        X = h[wc].values
        Z = PCA(2).fit_transform((X - X.mean(0)) / (X.std(0) + 1e-9))
        for clase, c in (("no_falla", "#1b9e77"), ("falla", "#d95f02")):
            m = (h.clase == clase).values
            axs[i, 0].scatter(Z[m, 0], Z[m, 1], s=4, alpha=0.4, color=c, label=clase + (" (F3 incluye la falla iniciadora)" if clase == "no_falla" else ""))
        axs[i, 0].set_title("%s: PCA de los rasgos WST (clase)" % rele); axs[i, 0].legend(markerscale=4)
        for var in ("DFIG", "SYNC_EQ", "SIN_PARQUE"):
            m = (h.variante == var).values
            if m.any():
                axs[i, 1].scatter(Z[m, 0], Z[m, 1], s=4, alpha=0.4, color=COL_CTX.get(var + " 11", COL_CTX.get(var)), label=var)
        axs[i, 1].set_title("%s: PCA de los rasgos WST (variante)" % rele); axs[i, 1].legend(markerscale=4)
        corto = ((h.clase == "falla") | h.familia.isin(["F3_OSCILACION", "F4_FALLA_EN_OSC"])).values
        for objetivo, y, sel in (("cortocircuito en la ventana vs sin cortocircuito (F5, F6, F8, F9)", corto.astype(int),
                                  np.ones(len(h), bool)),
                                 ("DFIG vs SYNC_EQ (fallas)", (h.variante == "DFIG").values.astype(int),
                                  (h.variante.isin(["DFIG", "SYNC_EQ"]) & (h.clase == "falla")).values)):
            if sel.sum() < 50 or len(set(y[sel])) < 2:
                continue
            g = h.id.values[sel]
            pred = cross_val_predict(RandomForestClassifier(n_estimators=200, n_jobs=-1, random_state=0),
                                     X[sel], y[sel], groups=g, cv=GroupKFold(n_splits=5))
            filas.append({"rele": rele, "objetivo": objetivo, "casos": int(sel.sum()),
                          "exactitud_balanceada": round(balanced_accuracy_score(y[sel], pred), 3)})
    plt.tight_layout(); guardar(fig, "14_wst_pca"); plt.show()
    print("Separabilidad con WST (bosque aleatorio, CV agrupada por id de falla):")
    display(pd.DataFrame(filas))
''')

# =====================================================================================================
md(r"""
## 15. Caracterización del efecto infeed y cómo usarlo

**Modelo.** Para una falla más allá de la barra remota *y* de la línea protegida, el lazo de la falla ve
$Z_{ap} = Z_{L} + K\,Z_{tramo}$, con $K = I_{lazo,\,adyacente\ en\ y} / I_{lazo,\,relé}$ **complejo**: el módulo estira
el tramo remoto (subalcance si |K| > 1) y el ángulo lo gira (arg K < 0 lo gira hacia +R, por el costado resistivo del
cuadrilátero). Aquí se usa la K aparente $K = (Z_{ap} - Z_L)/(Z_{geom} - Z_L)$ (sección 6 mostró que coincide con la
medida por corrientes), con $Z_L$ hasta la barra remota (R4-9 incluye el capacitor serie).
En el relé del terminal del parque (DR2'9) la corriente del relé **es la del parque**: si el DFIG limita su corriente,
K crece aunque el resto de la red no cambie.

Casos: F1, F2 y F7 en líneas más allá de la barra remota, Rf ≤ 1 Ω, casos estables.

**Cómo leer**
* *Plano de K*: cada punto es un caso; distancia al origen = |K|, ángulo = arg K. El círculo punteado es |K| = 1 (sin infeed).
* *K vs viento*: mediana y rango intercuartílico; el punto de operación (viento → despacho) mueve K. SIN_PARQUE es la línea gris.
* *K por tipo de lazo*: en DR2'9 los lazos de tierra ven sobre todo la secuencia cero del T WF, igual con DFIG o con
  SYNC_EQ; el efecto del convertidor aparece en los lazos de fase.
* *Alcance requerido vs carga*: barras de la Z3 ajustada, de la |Z| que haría falta para ver el 50 % y el 95 % de las
  fallas de respaldo, y de la impedancia de carga mínima vista por el relé. Si la Z requerida supera la de carga, ningún
  ajuste fijo cubre el respaldo sin invadir la carga.
""")
code(r'''
def _zL(rele):
    v, i, ln, ady, x, y = RELES2[rele]
    return ZL[ln][0] + (-1j * XC_SERIE if rele == "R4-9" else 0)


RELES_INF = ["DR2'9", "R4-9", "R8-9", "R6-5", "R5-4", "R7-8"]
INF = pd.DataFrame()
if len(RM):
    INF = RM[RM.K_medido.notna() & (pd.to_numeric(RM.falla_rf_ohm, errors="coerce") <= 1) & (RM.estab != "inestable")
             & RM.rele.isin(RELES_INF)].copy()
    zap = INF.Zap_R + 1j * INF.Zap_X
    zg = INF.Zgeo_R + 1j * INF.Zgeo_X
    zl = np.array([_zL(r) for r in INF.rele])
    INF["Kc"] = (zap - zl) / (zg - zl)
    INF["Kabs"] = np.abs(INF.Kc)
    INF["Kang"] = np.degrees(np.angle(INF.Kc))
    INF["viento"] = [_vstr(v) for v in INF.viento_ms]
    print("casos-rele con infeed: %d" % len(INF))
    display(INF.groupby(["rele", "ctx"]).agg(casos=("Kabs", "size"), K_mediana=("Kabs", "median"),
                                             K_p10=("Kabs", lambda s: s.quantile(.1)), K_p90=("Kabs", lambda s: s.quantile(.9)),
                                             argK_mediana=("Kang", "median"), argK_p10=("Kang", lambda s: s.quantile(.1)),
                                             argK_p90=("Kang", lambda s: s.quantile(.9))).round(2).unstack("ctx").T
            .sort_index())

    fig, axs = plt.subplots(2, 3, figsize=(17, 11))
    for ax, rele in zip(axs.flat, RELES_INF):
        h = INF[INF.rele == rele]
        for ctx in ORDEN_CTX:
            g = h[h.ctx == ctx]
            if len(g):
                ax.scatter(g.Kc.apply(np.real), g.Kc.apply(np.imag), s=10, alpha=0.55, color=COL_CTX[ctx], label=ctx)
        t = np.linspace(0, 2 * np.pi, 200)
        ax.plot(np.cos(t), np.sin(t), ":", color="gray")
        ax.axhline(0, color="k", lw=0.5); ax.axvline(0, color="k", lw=0.5)
        if len(h):
            lim = np.nanpercentile(h.Kabs, 97) * 1.1
            ax.set_xlim(-0.3 * lim, lim); ax.set_ylim(-lim, 0.6 * lim)
        ax.set_aspect("equal", adjustable="box"); ax.grid(alpha=0.3)
        ax.set_title("%s: plano de K (Re, Im)" % rele, fontsize=10)
    axs[0, 0].legend(fontsize=7, markerscale=2)
    plt.tight_layout(); guardar(fig, "15_plano_K"); plt.show()
''')
code(r'''
# K vs punto de operacion (viento) por variante
if len(INF):
    fig, axs = plt.subplots(2, len(RELES_INF), figsize=(3.4 * len(RELES_INF), 7.5), squeeze=False)
    for j, rele in enumerate(RELES_INF):
        h = INF[INF.rele == rele]
        for i, (campo, tit) in enumerate((("Kabs", "|K|"), ("Kang", "arg K (grados)"))):
            ax = axs[i, j]
            for var, mk in (("DFIG", "o-"), ("SYNC_EQ", "s--")):
                g = h[h.variante == var]
                xs, med, lo, hi = [], [], [], []
                for v in ("8", "9", "11"):
                    q = g[g.viento == v][campo]
                    if len(q):
                        xs.append(int(v)); med.append(q.median()); lo.append(q.quantile(.25)); hi.append(q.quantile(.75))
                if xs:
                    med, lo, hi = np.array(med), np.array(lo), np.array(hi)
                    ax.errorbar(xs, med, yerr=[med - lo, hi - med], fmt=mk, capsize=3, label=var,
                                color=COL_CTX[var + " 11"])
            g = h[h.variante == "SIN_PARQUE"][campo]
            if len(g):
                ax.axhline(g.median(), color=COL_CTX["SIN_PARQUE"], ls=":", label="SIN_PARQUE")
            ax.set_xticks([8, 9, 11]); ax.grid(alpha=0.3)
            ax.set_title("%s: %s" % (rele, tit), fontsize=9)
            if i == 1:
                ax.set_xlabel("viento (m/s)")
    axs[0, 0].legend(fontsize=7)
    plt.tight_layout(); guardar(fig, "15_K_vs_viento"); plt.show()

    # DR2'9: K por ubicacion y tipo de falla, DFIG vs SYNC_EQ a 11 m/s
    h = INF[(INF.rele == "DR2'9") & (INF.viento == "11")]
    if len(h):
        tipos = [t for t in TIPOS if t in set(h.falla_tipo)]
        Td = h[h.variante == "DFIG"].pivot_table(index="falla_ubic", columns="falla_tipo", values="Kabs", aggfunc="median").reindex(columns=tipos)
        Ts = h[h.variante == "SYNC_EQ"].pivot_table(index="falla_ubic", columns="falla_tipo", values="Kabs", aggfunc="median").reindex(columns=tipos)
        fig, axs = plt.subplots(1, 3, figsize=(20, 4.8))
        mapa_calor(axs[0], Td, fmt="{:.1f}", cmap="Reds", vmin=0, vmax=12, titulo="DR2'9 DFIG 11: |K|")
        mapa_calor(axs[1], Ts, fmt="{:.1f}", cmap="Reds", vmin=0, vmax=12, titulo="DR2'9 SYNC_EQ 11: |K|")
        mapa_calor(axs[2], (Td / Ts).reindex_like(Td), fmt="{:.2f}", cmap="RdBu_r", vmin=0.5, vmax=1.5,
                   titulo="DFIG / SYNC_EQ")
        plt.tight_layout(); guardar(fig, "15_K_ubicacion_tipo"); plt.show()
''')
code(r'''
# alcance requerido para ver las fallas de respaldo vs impedancia de carga (por rele)
if len(RM):
    filas = []
    for rele in RELES_INF:
        h = RM[(RM.rele == rele) & (RM.zona_geom == 3) & (pd.to_numeric(RM.falla_rf_ohm, errors="coerce") <= 1)
               & (RM.estab != "inestable") & RM.Zap_R.notna()]
        p = RM[(RM.rele == rele) & RM.I1_pre_kA.notna() & (RM.I1_pre_kA > 0.01)]
        if not len(h) or not len(p):
            continue
        zap = np.abs(h.Zap_R + 1j * h.Zap_X)
        zload = (230.0 / np.sqrt(3)) / p.groupby("ctx").I1_pre_kA.median()           # ohm prim, |V| ~ 1 pu
        filas.append({"rele": rele, "Z3 ajustada": abs(MHO[rele][3]), "requerida (p50)": np.median(zap),
                      "requerida (p95)": np.percentile(zap, 95), "carga minima": zload.min(),
                      "ctx carga minima": zload.idxmin()})
    RQ = pd.DataFrame(filas).set_index("rele")
    display(RQ.round(1))
    if len(RQ):
        fig, ax = plt.subplots(figsize=(12, 5))
        RQ[["Z3 ajustada", "requerida (p50)", "requerida (p95)", "carga minima"]].plot.bar(
            ax=ax, color=["#2c7bb6", "#fdae61", "#d7191c", "#555555"], width=0.8, logy=True)
        ax.set_ylabel("|Z| (ohm primarios, escala log)"); ax.grid(alpha=0.3, axis="y")
        ax.set_title("Alcance de Z3 necesario para el respaldo vs impedancia de carga")
        ax.tick_params(axis="x", rotation=0)
        plt.tight_layout(); guardar(fig, "15_alcance_vs_carga"); plt.show()

    # lo mismo POR PUNTO DE OPERACION: la Z3 adaptativa (un grupo de ajustes por viento) solo necesita cubrir las
    # fallas de ese punto y respetar la carga de ese mismo punto
    filas = []
    for rele in ["DR2'9", "R4-9", "R8-9", "R6-5"]:
        h = RM[(RM.rele == rele) & (RM.zona_geom == 3) & (pd.to_numeric(RM.falla_rf_ohm, errors="coerce") <= 1)
               & (RM.estab != "inestable") & RM.Zap_R.notna()]
        p = RM[(RM.rele == rele) & (RM.I1_pre_kA > 0.01)]
        zap = np.abs(h.Zap_R + 1j * h.Zap_X)
        for ctx in [c for c in ORDEN_CTX if c in set(h.ctx)]:
            filas.append({"rele": rele, "ctx": ctx, "requerida (p95)": zap[h.ctx == ctx].quantile(.95),
                          "carga": (230.0 / np.sqrt(3)) / p[p.ctx == ctx].I1_pre_kA.median()})
    RQC = pd.DataFrame(filas)
    if len(RQC):
        RQC["cabe"] = RQC["requerida (p95)"] < RQC["carga"]
        display(RQC.round(0).pivot_table(index="ctx", columns="rele", values=["requerida (p95)", "carga", "cabe"],
                                         aggfunc="first"))
        reles_ = list(dict.fromkeys(RQC.rele))
        fig, axs = plt.subplots(1, len(reles_), figsize=(4.6 * len(reles_), 4.6), squeeze=False)
        for ax, rele in zip(axs[0], reles_):
            h = RQC[RQC.rele == rele].set_index("ctx")[["requerida (p95)", "carga"]]
            h.plot.bar(ax=ax, color=["#d7191c", "#555555"], width=0.75, logy=True, legend=(rele == reles_[0]))
            ax.set_title("%s: Z3 adaptativa por punto de operacion" % rele, fontsize=9)
            ax.tick_params(axis="x", rotation=45); ax.set_xlabel(""); ax.grid(alpha=0.3, axis="y")
        plt.tight_layout(); guardar(fig, "15_alcance_vs_carga_por_viento"); plt.show()

# K de DR2'9 por tipo de lazo: los lazos de tierra ven la secuencia cero del T WF (YN del lado de 230 kV), igual con DFIG
# o con SYNC_EQ; el efecto del convertidor aparece en los lazos de fase (secuencias positiva y negativa)
if len(INF):
    h = INF[INF.rele == "DR2'9"].copy()
    h["lazo_tipo"] = np.where(h.falla_tipo.isin(["ag", "bg", "cg"]), "1F-T (lazo de tierra)",
                              np.where(h.falla_tipo == "abcg", "3F", "2F y 2F-T (lazo de fase)"))
    T = h.pivot_table(index="lazo_tipo", columns="ctx", values="Kabs", aggfunc="median")
    T = T[[c for c in ORDEN_CTX if c in T.columns]]
    display(T.round(2))
    fig, ax = plt.subplots(figsize=(10, 3.2))
    mapa_calor(ax, T, fmt="{:.1f}", cmap="Reds", vmin=0, vmax=12, titulo="DR2'9: |K| mediano por tipo de lazo y variante")
    plt.tight_layout(); guardar(fig, "15_K_por_lazo"); plt.show()
''')
md(r"""
### 15.2 Cómo usarlo: Z3 con impedancia compensada por la K estimada

Idea: Z1 y Z2 quedan **convencionales** (no se tocan, no hay riesgo de sobrealcance instantáneo); solo cuando la
impedancia convencional no está en ninguna zona, la decisión de Z3 se toma con la impedancia **compensada**
$Z_c = Z_L + (Z_{ap} - Z_L)/\hat K$. Dos formas de estimar $\hat K$, ambas solo con lo que el relé conoce:

* **Tabla por punto de operación**: mediana compleja de K en el entrenamiento, por quintil de la corriente de prefalla
  del relé (que refleja el viento y el despacho).
* **Analítica de datos**: bosque de gradiente sobre rasgos locales (I1 prefalla, I1, I2, I0, I1/Ipre, I2/I1, Z del lazo).

Ambas se entrenan con las fallas más allá de la línea protegida y se validan con **ubicaciones de falla no vistas**
(validación cruzada agrupada por ubicación). Resultado por relé y variante:
* *Z3 recuperada*: % de las fallas cuya zona geométrica es Z3 que la Z3 ve (convencional → compensada).
* *Falsas Z3*: % de las fallas fuera del alcance geométrico que entran a Z3 (pérdida de selectividad).
* *Junto al capacitor*: fallas en Bus 9C o al lado, cuyo camino geométrico tiene reactancia negativa por el capacitor
  serie; su zona "geométrica" es ambigua y se informan aparte.

Compuertas: solo se compensa si el direccional de memoria dice **adelante** (como haría el relé) y si |K̂| > 1,5 (hay
infeed que corregir; en relés sin fuente intermedia, como R5-4 y R7-8, K ≈ 1 y sus fallas de Z3 vienen de la Rf, no del
infeed). Sin la compuerta direccional, las fallas inversas (detrás del relé) entraban a Z3 al compensar.

Límite de la prueba: usa la mediana de los ciclos 2-5 (no la decisión con temporizador) y no incluye casos sin falla.
""")
code(r'''
K_MIN_COMP = 1.5      # solo se compensa si la K estimada indica infeed real


def evaluar_compensacion(rele, metodo, n_bins=5, semilla=0):
    d = RM[(RM.rele == rele) & RM.Zgeo_R.notna() & RM.Zap_R.notna() & RM.zona_geom.notna() & (RM.estab != "inestable")
           & RM.familia.isin(["F1_FALLA", "F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"])].reset_index(drop=True)
    if len(d) < 100 or d.falla_ubic.nunique() < 3:
        return None
    zl = _zL(rele)
    ln = RELES2[rele][2]
    zap = (d.Zap_R + 1j * d.Zap_X).values
    zg = (d.Zgeo_R + 1j * d.Zgeo_X).values
    mas_alla = np.array([("Line " + ln) not in u for u in d.falla_ubic]) & (np.abs(zg - zl) > 1)
    Kc = np.where(mas_alla, (zap - zl) / np.where(mas_alla, zg - zl, 1), np.nan)
    X = np.column_stack([d.I1_pre_kA, d.I1_kA, d.I2_kA, d.I0_kA, d.I1_kA / d.I1_pre_kA, d.I2_kA / d.I1_kA,
                         d.Zap_R, d.Zap_X, pd.factorize(d.lazo)[0]])
    grp = d.falla_ubic.values
    Kh = np.full(len(d), np.nan + 0j)
    for tr, te in GroupKFold(n_splits=min(5, len(set(grp)))).split(X, groups=grp):
        trn = tr[mas_alla[tr]]
        if len(trn) < 20:
            continue
        if metodo == "tabla":
            bordes = np.quantile(d.I1_pre_kA.values[trn], np.linspace(0, 1, n_bins + 1))
            bt = np.clip(np.searchsorted(bordes, d.I1_pre_kA.values[trn]) - 1, 0, n_bins - 1)
            bp = np.clip(np.searchsorted(bordes, d.I1_pre_kA.values[te]) - 1, 0, n_bins - 1)
            med = {b: np.median(Kc[trn][bt == b].real) + 1j * np.median(Kc[trn][bt == b].imag)
                   for b in range(n_bins) if (bt == b).any()}
            glob = np.median(Kc[trn].real) + 1j * np.median(Kc[trn].imag)
            Kh[te] = [med.get(b, glob) for b in bp]
        else:
            mr = GradientBoostingRegressor(n_estimators=300, max_depth=3, random_state=semilla).fit(X[trn], Kc.real[trn])
            mi = GradientBoostingRegressor(n_estimators=300, max_depth=3, random_state=semilla).fit(X[trn], Kc.imag[trn])
            Kh[te] = mr.predict(X[te]) + 1j * mi.predict(X[te])
    P = POLY[rele]

    def zona_de(z):
        zz = np.where(np.isfinite(z), z, 1e9 + 0j)
        r = np.zeros(len(z), int)
        for k in (3, 2, 1):
            r = np.where(dentro(P[k], zz), k, r)
        return r

    zc = zona_de(zap)
    zcomp = zl + (zap - zl) / np.where(np.isfinite(Kh) & (np.abs(Kh) > 0.1), Kh, 1)
    z3 = dentro(P[3], np.where(np.isfinite(zcomp), zcomp, 1e9 + 0j))
    # compuertas: el direccional de memoria dice "adelante" y la K estimada indica infeed real (|K| > K_MIN_COMP)
    ade = (d.adelante_frac.values > 0.5) if "adelante_frac" in d.columns else np.ones(len(d), bool)
    hib = np.where(zc > 0, zc, np.where(z3 & ade & (np.abs(Kh) > K_MIN_COMP), 3, 0))
    zg_ = d.zona_geom.values.astype(int)
    cap = (zg_ == 0) & (zg.imag < 0)
    fuera = (zg_ == 0) & ~cap
    filas = []
    for var in ("DFIG", "SYNC_EQ", "SIN_PARQUE"):
        m = (d.variante == var).values
        if not m.any():
            continue
        g3 = m & (zg_ == 3)
        filas.append({"rele": rele, "metodo": metodo, "variante": var,
                      "Z3 recuperada conv (%)": 100 * (zc[g3] == 3).mean() if g3.any() else np.nan,
                      "Z3 recuperada (%)": 100 * (hib[g3] == 3).mean() if g3.any() else np.nan,
                      "falsas Z3 (%)": 100 * (hib[m & fuera] == 3).mean() if (m & fuera).any() else np.nan,
                      "n fuera": int((m & fuera).sum()),
                      "junto al capacitor en Z3 (%)": 100 * (hib[m & cap] == 3).mean() if (m & cap).any() else np.nan,
                      "error |K| mediano (%)": 100 * np.nanmedian(np.abs(Kh[m & mas_alla] - Kc[m & mas_alla]) / np.abs(Kc[m & mas_alla]))})
    return filas


if len(RM) and HAY_SK:
    from sklearn.ensemble import GradientBoostingRegressor
    filas = []
    for rele in RELES_INF:
        for metodo in ("tabla", "datos"):
            r = evaluar_compensacion(rele, metodo)
            if r:
                filas += r
    COMPENS = pd.DataFrame(filas)
    display(COMPENS.round(1))
    if len(COMPENS):
        h = COMPENS[COMPENS.variante.isin(["DFIG", "SYNC_EQ"])]
        fig, axs = plt.subplots(1, 2, figsize=(17, 5.5))
        base = h[h.metodo == "tabla"].set_index(["rele", "variante"])["Z3 recuperada conv (%)"]
        T = pd.DataFrame({"convencional": base,
                          "tabla por punto de operacion": h[h.metodo == "tabla"].set_index(["rele", "variante"])["Z3 recuperada (%)"],
                          "analitica de datos": h[h.metodo == "datos"].set_index(["rele", "variante"])["Z3 recuperada (%)"]})
        T.plot.bar(ax=axs[0], color=["#999999", "#fdae61", "#2c7bb6"], width=0.8)
        axs[0].set_title("Z3 de respaldo: % de fallas de su zona que ve"); axs[0].set_ylim(0, 105)
        F_ = pd.DataFrame({"tabla por punto de operacion": h[h.metodo == "tabla"].set_index(["rele", "variante"])["falsas Z3 (%)"],
                           "analitica de datos": h[h.metodo == "datos"].set_index(["rele", "variante"])["falsas Z3 (%)"]})
        F_.plot.bar(ax=axs[1], color=["#fdae61", "#2c7bb6"], width=0.8)
        axs[1].set_title("Selectividad: % de fallas fuera de alcance que entran a Z3"); axs[1].set_ylim(0, 105)
        for ax in axs:
            ax.grid(alpha=0.3, axis="y"); ax.tick_params(axis="x", rotation=60); ax.set_xlabel("")
        plt.tight_layout(); guardar(fig, "15_compensacion_Z3"); plt.show()
''')
md(r"""
### 15.3 Cuantificación temporal del infeed en un caso (señales del relé)

Las secciones anteriores resumen K con una mediana por caso. Aquí se ve **cómo se forma el error en el tiempo** para una
falla concreta y un relé, superponiendo las variantes (colores de siempre). Seis paneles:

| Panel | Qué muestra | Cómo se calcula |
|---|---|---|
| A | Corrientes de secuencia positiva | relé (—), línea en falla en la barra remota *y* (– –) y corriente total de falla = suma de los dos extremos de la línea en falla (···), $|\bar I_1|$ en kA eficaces |
| B | Tensiones del lazo de la falla | medida en el relé (—), la que mediría **sin infeed** $|\bar I_{rel} Z_{geom}|$ (···) y la de la barra remota (–·) |
| C | Factor de infeed K(t) | medido por corrientes $|\bar I_{ady,y}/\bar I_{rel}|$ (—) y aparente $|(Z_{ap} - Z_L')/(Z_{geom} - Z_L')|$ (– –); la mediana de los ciclos 2-5 va en la leyenda |
| D | Reactancia vista vs techo de Z3 | $X_{ap}(t)$ del lazo (—) y techo de Z3 **en la R medida en ese instante** (– –); en gris, $X_{geom}$ |
| E | Trayectoria R-X | toda la ventana de falla, con las zonas y la Z geométrica (★) |
| F | Tiempo continuo dentro de Z3 | contador que se reinicia si la Z sale de Z3 o el direccional (memoria) deja de decir adelante (—); el mismo contador solo con la impedancia (– –); la línea roja es el disparo ($T_3$ + N_CONS muestras) |

Convención: K incluye la corriente del relé (K = 1 sin infeed). Si se usa $K_{inf} = \bar I_{inf}/\bar I_{rel}$, es K − 1.

**Ojo con el panel F en fallas sostenidas (F2, 1,2 s).** El direccional usa la tensión de memoria de prefalla durante
**toda** la ventana de falla (como `analizar_matriz_z3_ninebus.py`). La memoria es una sinusoide fija de 50 Hz: si la
frecuencia de la red se aparta durante la falla (las máquinas se aceleran), el ángulo entre la memoria y la corriente
deriva y, tras unas décimas de segundo, el direccional pasa a decir "atrás" aunque la impedancia siga dentro de Z3.
Si la curva continua (—) cae a cero mientras la discontinua (– –) sigue subiendo, el que impide el disparo de Z3 es el
direccional, no la impedancia. Los relés reales mantienen la memoria unos pocos ciclos y después polarizan con la
tensión de secuencia positiva actual.

**Ejemplos por defecto** (`EJEMPLOS_INF`): falla trifásica sostenida (F2, 1,2 s) a mitad de Line 8-9, vista por
* **DR2'9** (terminal del parque): el infeed en Bus 9 viene de Line 4-9; la corriente del relé es la del parque, así que
  con DFIG (corriente limitada) K crece respecto de SYNC_EQ;
* **R4-9** (remoto, ve la falla a través del capacitor serie): el infeed en Bus 9 viene de Line 2'-9 (el parque) y la
  compara con SIN_PARQUE.

Cambia `EJEMPLOS_INF` (pares `(id, relé)`) y `CTX_INF` para ver otros casos; la falla tiene que estar más allá de la
barra remota del relé (zona geométrica Z3) para que K tenga sentido.
""")
code(r'''
EJEMPLOS_INF = [("F2_L89_50_abcg_R0p01", "DR2'9"), ("F2_L89_50_abcg_R0p01", "R4-9")]
CTX_INF = ["DFIG 11", "SYNC_EQ 11", "SIN_PARQUE"]
V_BARRA = G["V_BARRA"]
DT_REL = 1.0 / (F * N_RELE)                           # s por muestra del rele
T_DISP_Z3 = T_ZONA[3] + G["N_CONS"] * DT_REL          # tiempo continuo en Z3 para disparar


def _fas3(D, pref, n_ciclo):
    return {f: fasor(D["%s_%s" % (pref, f)].values, n_ciclo) for f in "abc"}


def _sec1(X):
    return (X["a"] + A * X["b"] + A * A * X["c"]) / 3


def _lazo(X, e, k0=None):
    """tension del lazo e (k0=None) o corriente del lazo e con el k0 dado"""
    if e[1] == "G":
        x = X[e[0].lower()]
        return x if k0 is None else x + k0 * (X["a"] + X["b"] + X["c"])
    return X[e[0].lower()] - X[e[1].lower()]


def x_techo_z3(rele, R):
    """reactancia del techo de Z3 en la resistencia R (tramo izquierdo-arriba -> derecho-arriba del cuadrilatero);
    nan fuera de ese tramo (ahi mandan los lados)"""
    p = POLY[rele][3]
    (r0, x0), (r1, x1) = p[1], p[2]
    R = np.asarray(R, float)
    with np.errstate(all="ignore"):
        return np.where((R >= r0) & (R <= r1), x0 + (x1 - x0) * (R - r0) / (r1 - r0), np.nan)


def _med_c(z):
    z = z[np.isfinite(z)]
    return complex(np.median(z.real), np.median(z.imag)) if len(z) else complex(np.nan, np.nan)


def senales_infeed(id_, rele, ctx):
    """senales del rele, de la barra remota y de la linea en falla para un caso; None si no hay archivo"""
    r, D = caso_matriz(id_, ctx)
    if D is None or rele not in reles_en(D):
        return None
    v = ventana_falla(r, D)
    if v is None:
        return None
    nv, ta, tb, lazos, tmem, fl = v
    n_ciclo = int(float(r.n_ciclo))
    vv, ii, ln, ady, x, y = RELES2[rele]
    t_rel = D["t_ciclos"].values[::n_ciclo // N_RELE]
    z, z1, lz, ang = lazos_rele(D, n_ciclo, rele, {})
    e = lazos[0]
    s = {"ubic": r.falla_ubic, "t": t_rel / F, "ta": ta / F, "tb": tb / F, "lazo": e, "fl": fl, "zl": _zL(rele), "z": z[e],
         "zg": z_camino(rele, fl) if fl is not None else None,
         "I1_rel": np.abs(_sec1(_fas3(D, ii, n_ciclo))), "Ilz_rel": lz[e][1], "Vlz_rel": lz[e][0],
         "Ilz_ady": None, "I1_ady": None, "I1_falla": None, "Vlz_y": None}
    if fl is not None and fl[0] == "lin":
        a_, b_, va_, vb_, ia_, ib_ = TOPO[fl[1]]
        if "%s_a" % ia_ in D.columns and "%s_a" % ib_ in D.columns:
            Ja, Jb = _fas3(D, ia_, n_ciclo), _fas3(D, ib_, n_ciclo)
            s["I1_falla"] = np.abs(_sec1({f: Ja[f] + Jb[f] for f in "abc"}))      # aporte de los dos extremos
            yb = UNIDA.get(y, y)
            J = Ja if UNIDA.get(a_, a_) == yb else (Jb if UNIDA.get(b_, b_) == yb else None)
            if J is not None and fl[1] != ln:
                za1, za0 = ZL[fl[1]]
                s["Ilz_ady"] = _lazo(J, e, (za0 - za1) / (3 * za1))
                s["I1_ady"] = np.abs(_sec1(J))
    vy = V_BARRA.get(y)
    if vy and "%s_a" % vy in D.columns:
        s["Vlz_y"] = _lazo(_fas3(D, vy, n_ciclo), e)
    # Z3 con direccional de memoria sobre los lazos de la falla (como analizar_matriz) y contador continuo
    k_f = int(np.argmax(t_rel >= (tmem if tmem is not None else ta)))
    w = (t_rel >= ta) & (t_rel < tb)
    dz3 = np.zeros(len(t_rel), bool)
    dz3_sd = np.zeros(len(t_rel), bool)                  # solo impedancia (sin direccional)
    for el in lazos:
        vm = memoria_v(lz[el][0], k_f)
        with np.errstate(all="ignore"):
            ade = np.cos(np.angle(vm) - np.angle(lz[el][1]) - ang) > 0
        zz = z[el]
        fin = np.isfinite(zz)
        d = dentro(POLY[rele][3], np.where(fin, zz, 1e9 + 0j)) & fin & w
        dz3 |= d & ade
        dz3_sd |= d
    cont, cont_sd = np.zeros(len(t_rel)), np.zeros(len(t_rel))
    for k in range(1, len(t_rel)):
        cont[k] = cont[k - 1] + DT_REL if dz3[k] else 0.0
        cont_sd[k] = cont_sd[k - 1] + DT_REL if dz3_sd[k] else 0.0
    s["t_z3"], s["t_z3_sd"] = cont, cont_sd
    # resumen (ciclos 2 a 5 de la falla, como la cache de la seccion 6)
    m = (t_rel >= ta + 2.0) & (t_rel < min(tb, ta + 5.0))
    zap = _med_c(s["z"][m])
    zg, zl = s["zg"], s["zl"]
    with np.errstate(all="ignore"):
        Kt = s["Ilz_ady"] / s["Ilz_rel"] if s["Ilz_ady"] is not None else None
        Kap = (s["z"] - zl) / (zg - zl) if (zg is not None and abs(zg - zl) > 1) else None
    antes = t_rel < ta                      # antes de la falla K no tiene sentido (es el reparto de carga)
    if Kt is not None:
        Kt = np.where(antes, np.nan + 0j, Kt)
    if Kap is not None:
        Kap = np.where(antes, np.nan + 0j, Kap)
    s["K"], s["Kap"] = Kt, Kap
    s["res"] = {"rele": rele, "ctx": ctx, "lazo": e,
                "|K| medido": float(np.nanmedian(np.abs(Kt[m]))) if Kt is not None else np.nan,
                "arg K (grados)": float(np.degrees(np.angle(_med_c(Kt[m])))) if Kt is not None else np.nan,
                "K_inf = K-1": float(np.nanmedian(np.abs(Kt[m] - 1))) if Kt is not None else np.nan,
                "|K| aparente": float(np.nanmedian(np.abs(Kap[m]))) if Kap is not None else np.nan,
                "|I1| rele (kA)": float(np.nanmedian(s["I1_rel"][m])),
                "|I1| ady en y (kA)": float(np.nanmedian(s["I1_ady"][m])) if s["I1_ady"] is not None else np.nan,
                "|I1| falla (kA)": float(np.nanmedian(s["I1_falla"][m])) if s["I1_falla"] is not None else np.nan,
                "R ap": zap.real, "X ap": zap.imag,
                "X techo Z3 en R ap": float(x_techo_z3(rele, zap.real)),
                "R geom": zg.real if zg is not None else np.nan, "X geom": zg.imag if zg is not None else np.nan,
                "|Zap|/|Zgeom|": abs(zap) / abs(zg) if zg is not None and abs(zg) > 0 else np.nan,
                "max t en Z3 (s)": float(cont.max()), "dispara Z3": bool(cont.max() >= T_DISP_Z3 - 1e-9),
                "max t en Z3 sin direccional (s)": float(cont_sd.max())}
    return s


def figura_infeed_temporal(id_, rele, ctxs=CTX_INF, t_ver=None):
    """6 paneles (A-F) de un caso y un rele, variantes superpuestas. t_ver = (t0, t1) en s para acotar el eje"""
    S = {}
    for c in ctxs:
        if c == "SIN_PARQUE" and rele == "DR2'9":
            continue
        s = senales_infeed(id_, rele, c)
        if s is not None:
            S[c] = s
    if not S:
        print("sin archivos para", id_, rele, "en", ctxs)
        return None, pd.DataFrame()
    fig, axs = plt.subplots(3, 2, figsize=(15, 14))
    (aA, aB), (aC, aD), (aE, aF) = axs
    s0 = next(iter(S.values()))
    t0, t1 = t_ver if t_ver else (s0["ta"] - 0.05, s0["tb"] + 0.05)
    dibujar_zonas(aE, rele)
    for c, s in S.items():
        col, t = COL_CTX[c], s["t"]
        aA.plot(t, s["I1_rel"], color=col, lw=1.4)
        if s["I1_ady"] is not None:
            aA.plot(t, s["I1_ady"], color=col, lw=1.0, ls="--")
        if s["I1_falla"] is not None:
            aA.plot(t, s["I1_falla"], color=col, lw=0.9, ls=":")
        aB.plot(t, np.abs(s["Vlz_rel"]), color=col, lw=1.4)
        if s["zg"] is not None:
            aB.plot(t, np.abs(s["Ilz_rel"] * s["zg"]), color=col, lw=1.0, ls=":")
        if s["Vlz_y"] is not None:
            aB.plot(t, np.abs(s["Vlz_y"]), color=col, lw=0.9, ls="-.")
        rs = s["res"]
        if s["K"] is not None:
            aC.plot(t, np.abs(s["K"]), color=col, lw=1.4, label="%s: K = %.2f (K-1 = %.2f), arg %.0f°"
                    % (c, rs["|K| medido"], rs["K_inf = K-1"], rs["arg K (grados)"]))
        if s["Kap"] is not None:
            aC.plot(t, np.abs(s["Kap"]), color=col, lw=1.0, ls="--", label="%s: K aparente = %.2f" % (c, rs["|K| aparente"]))
        aD.plot(t, s["z"].imag, color=col, lw=1.4, label="%s: X ap = %.1f Ω (techo en R = %.0f: %.1f Ω)"
                % (c, rs["X ap"], rs["R ap"], rs["X techo Z3 en R ap"]))
        aD.plot(t, x_techo_z3(rele, s["z"].real), color=col, lw=1.0, ls="--")
        w = (t >= s["ta"]) & (t < s["tb"]) & np.isfinite(s["z"])
        aE.plot(s["z"].real[w], s["z"].imag[w], "-", color=col, lw=1.0)
        if w.any():
            k = np.where(w)[0]
            aE.plot(s["z"].real[k[-1]], s["z"].imag[k[-1]], "s", color=col, ms=5)
        aF.plot(t, s["t_z3"], color=col, lw=1.4, label="%s: máx %.2f s%s" % (c, rs["max t en Z3 (s)"],
                                                                          " → DISPARA" if rs["dispara Z3"] else ""))
        aF.plot(t, s["t_z3_sd"], color=col, lw=0.9, ls="--",
                label="%s sin direccional: máx %.2f s" % (c, rs["max t en Z3 sin direccional (s)"]))
    if s0["zg"] is not None:
        aD.axhline(s0["zg"].imag, color="gray", lw=1.0, ls=":", label="X geom = %.1f Ω" % s0["zg"].imag)
        aE.plot(s0["zg"].real, s0["zg"].imag, "*", color="gold", mec="k", ms=14, label="Z geom")
    aC.axhline(1.0, color="k", lw=0.6, ls=":")
    aF.axhline(T_DISP_Z3, color="#d7191c", lw=1.0, label="disparo Z3 (%.3f s)" % T_DISP_Z3)
    for ax in (aA, aB, aC, aD, aF):
        ax.set_xlim(t0, t1); ax.grid(alpha=0.3); ax.axvline(s0["ta"], color="gray", lw=0.5)
        ax.set_xlabel("t desde la falla (s)")
    kk = np.concatenate([np.abs(s["K"][(s["t"] > s["ta"] + 1.5 / F) & (s["t"] < s["tb"])]) for s in S.values()
                         if s["K"] is not None] or [np.array([2.0])])
    kk = kk[np.isfinite(kk)]
    aC.set_ylim(0, max(2.0, 1.3 * np.percentile(kk, 98)) if len(kk) else 4)
    xr = POLY[rele][3][:, 1].max()
    aD.set_ylim(-0.3 * xr, 1.6 * xr)
    aE.set_xlim(-0.6 * xr, 1.6 * xr); aE.set_ylim(-0.4 * xr, 1.4 * xr)
    aE.set_aspect("equal", adjustable="box"); aE.grid(alpha=0.3); aE.set_xlabel("R (Ω)"); aE.set_ylabel("X (Ω)")
    aA.set_ylabel("|I1| (kA)"); aB.set_ylabel("|V lazo %s| (kV)" % s0["lazo"]); aC.set_ylabel("|K|")
    aD.set_ylabel("X (Ω)"); aF.set_ylabel("tiempo continuo en Z3 (s)")
    aA.set_title("A. Corrientes: relé (—), línea en falla en la barra remota (– –), falla total (···)", fontsize=9)
    aB.set_title("B. Tensión del lazo: medida (—), sin infeed |I·Zgeom| (···), barra remota (–·)", fontsize=9)
    aC.set_title("C. K = I_ady,y / I_relé (—) y K aparente (– –); K = 1: sin infeed", fontsize=9)
    aD.set_title("D. X aparente (—) vs techo de Z3 en la R de cada instante (– –)", fontsize=9)
    aE.set_title("E. Trayectoria R-X en la ventana de falla (■ = final)", fontsize=9)
    aF.set_title("F. Tiempo continuo en Z3: con direccional de memoria (—) y solo impedancia (– –)", fontsize=9)
    for ax in (aC, aD, aF):
        ax.legend(fontsize=7, loc="best")
    aA.legend(handles=[Line2D([], [], color=COL_CTX[c], label=c) for c in S], fontsize=7, loc="best")
    aE.legend(fontsize=7, loc="lower right")
    fig.suptitle("Cuantificación del infeed en Z3: %s | %s | falla %s | lazo %s"
                 % (rele, id_, s0["ubic"], s0["lazo"]), fontsize=12)
    plt.tight_layout()
    return fig, pd.DataFrame([s["res"] for s in S.values()])


RES_INF = []
if len(IDX_M):
    for id_, rele in EJEMPLOS_INF:
        fig, T = figura_infeed_temporal(id_, rele)
        if fig is not None:
            guardar(fig, "15_infeed_temporal_%s_%s" % (id_, rele.replace("'", "p"))); plt.show()
            RES_INF.append(T.assign(id=id_))
    RES_INF = pd.concat(RES_INF, ignore_index=True) if RES_INF else pd.DataFrame()
    if len(RES_INF):
        display(RES_INF.set_index(["id", "rele", "ctx"]).round(2))
''')
code(r'''
# resumen cuantitativo de los ejemplos: reactancias, K y tiempo en Z3 por variante
def _barras(ax, h, cols, colores):
    """barras agrupadas con el valor encima; NaN se marca como 'fuera' (R aparente fuera del tramo del techo)"""
    n, m = h.shape[0], len(cols)
    ancho = 0.8 / m
    for j, (c, col) in enumerate(zip(cols, colores)):
        xs = np.arange(n) - 0.4 + ancho * (j + 0.5)
        v = h[c].values.astype(float)
        ax.bar(xs, np.nan_to_num(v), width=ancho, color=col, label=c)
        for x_, y_ in zip(xs, v):
            ax.annotate(("%.2f" % y_ if abs(y_) < 10 else "%.0f" % y_) if np.isfinite(y_) else "fuera\n(R)",
                        (x_, y_ if np.isfinite(y_) else 0), ha="center", va="bottom", fontsize=7)
    ax.set_xticks(range(n)); ax.set_xticklabels(h.index)
    ax.legend(fontsize=7); ax.grid(alpha=0.3, axis="y")


if len(RES_INF):
    grupos = list(dict.fromkeys(zip(RES_INF.id, RES_INF.rele)))
    fig, axs = plt.subplots(len(grupos), 3, figsize=(17, 4.4 * len(grupos)), squeeze=False)
    for i, (id_, rele) in enumerate(grupos):
        h = RES_INF[(RES_INF.id == id_) & (RES_INF.rele == rele)].set_index("ctx")
        _barras(axs[i, 0], h, ["X geom", "X ap", "X techo Z3 en R ap"], ["#999999", "#d7191c", "#2c7bb6"])
        axs[i, 0].set_title("%s: X geométrica, X aparente y techo de Z3 en la R aparente (Ω)" % rele, fontsize=9)
        _barras(axs[i, 1], h, ["|K| medido", "|K| aparente"], ["#fdae61", "#abd9e9"])
        axs[i, 1].axhline(1, color="k", lw=0.6, ls=":")
        axs[i, 1].set_title("%s: factor de infeed (K = 1 sin infeed)" % rele, fontsize=9)
        _barras(axs[i, 2], h, ["max t en Z3 (s)", "max t en Z3 sin direccional (s)"], ["#2c7bb6", "#abd9e9"])
        axs[i, 2].axhline(T_DISP_Z3, color="#d7191c", lw=1.0)
        axs[i, 2].set_title("%s: tiempo continuo máximo en Z3 (línea roja = disparo)" % rele, fontsize=9)
    plt.tight_layout(); guardar(fig, "15_infeed_cuantificacion"); plt.show()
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
