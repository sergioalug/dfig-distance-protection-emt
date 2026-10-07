# -*- coding: utf-8 -*-
"""
reinyectar_bera_ninebus.py      (py -3.9; PowerFactory CERRADO)

REINYECCION DE LAS CORRIENTES DE BERA (paso 1 de "Ambos, en ese orden").
Se saca el parque (T WF + DFIG) y en Bus 2' se conecta una fuente que obliga a
que la corriente que entra a Line 2'-9 (CTw) sea la MEDIDA POR BERA en su
dataset. La red calibrada (lineas, C con MOV, T2, generadores) calcula las
tensiones. Con eso las trayectorias R-X de DR2'9 salen con la corriente real
del parque de Bera, que es lo que el modelo del DFIG no reproduce (loc 7 3F).

COMO SE INYECTA (lo que hay en PowerFactory 2021, sondeo del 30-sep)
  No hay fuente de corriente controlable en EMT. Se usa una fuente de tension
  ElmVac (entradas EMT U_A, U_B, U_C) detras de una resistencia interna grande
  R_S: la corriente es i = (E - v)/R_S. La tension E(t) se lee de un archivo
  (ElmFile, salidas y1..y3) conectado a la fuente con un FRAME (composite).
  E se ajusta por pasadas (control iterativo): pasada 0 con la tension de
  prefalla estimada; pasada 1 con la tension medida; luego
  E <- E + R_S (i_Bera - i_medida). Como R_S >> impedancia de la red, el error
  baja ~100 veces por pasada. Las unidades de U_A (kV o pu) se miden en la
  pasada 0 (no hay que saberlas de antemano).

TIEMPO Y FASE
  Bera: 60 Hz, 128 muestras/ciclo. Aqui 50 Hz: cada muestra dura 1/6400 s
  (se estira el tiempo x 1,2, ciclo a ciclo). La corriente de Bera se desplaza
  en el tiempo para que su fasor de prefalla tenga el mismo angulo que la del
  parque del modelo (misma relacion con la tension de Bus 2'); la falla se
  aplica en el instante en que se reproduce la muestra de falla de Bera. El
  signo (+) se verifico: las componentes DC del primer ciclo de falla del
  modelo y de Bera coinciden en signo (loc 3, 5, 7; 30-sep).
  Magnitud: ESCALA = "bera" usa la del dataset (pu x 0,502 kA); "modelo" la
  iguala a la de prefalla del parque del modelo.

ANTES DE CORRER (una sola vez, en la interfaz de PowerFactory)
  Crear el frame FRAME (nombre abajo) en la libreria del proyecto:
   1. Data Manager -> Library del proyecto "Nine-bus System" -> carpeta de
      modelos (p. ej. "User Defined Models") -> clic derecho -> New ->
      Block/Frame - Diagram. Nombre: Frame Reinyeccion Bera. Se abre el
      diagrama.
   2. Dibujar DOS bloques "Slot" (herramienta Slot de la barra de dibujo):
      - Slot "Archivo": Class Name  ElmFile*   ; Output signals  y1;y2;y3
      - Slot "Fuente" : Class Name  ElmVac*    ; Input signals   U_A;U_B;U_C
   3. Unir con una linea de senal la salida de "Archivo" con la entrada de
      "Fuente". Cerrar el diagrama (se guarda solo).
  El script verifica que el frame tenga esos dos slots; si no, aborta y dice
  que falta.

QUE HACE CON EL PROYECTO (todo temporal; se deshace al final)
  - Corrida de referencia CON el parque (prefalla, 0,3 s) para medir el
    angulo de la corriente del parque y la tension de Bus 2'.
  - Pone fuera de servicio T WF, la maquina DFIG y su composite.
  - Crea REPLAY_Vac (ElmVac en Bus 2'), REPLAY_Red (red auxiliar PQ), REPLAY_Comp (composite con el frame)
    y dentro REPLAY_File (ElmFile), eventos REP_* y Res_reinyeccion.
  - Al final borra lo que creo y restaura fuera-de-servicio, pgini, resultados
    y tstop. Si una corrida se corta, la siguiente lo restaura primero
    (reinyeccion_estado.json).

PUNTO DE OPERACION (v2, 30-sep): con la ElmVac el flujo de carga cambiaba de
  referencia y la red arrancaba girada ~26 grados y 4-9 % mas alta que con el
  parque (la corriente de Bera quedaba desfasada respecto de la red). Ahora se
  ajusta el despacho de las maquinas y E0 hasta que el flujo coincide con el del
  parque, y se verifica en el EMT (si la red sigue girada se corrige el desfase
  de la corriente y se repite el caso). Los resultados anteriores se mueven a
  reinyeccion_ninebus\_anterior_<fecha>\.

FLUJO DE CARGA (v4, 30-sep 14:00): el flujo de carga IGNORA la f.e.m. de la ElmVac
  (G1 tomaba 245 MW y Line 2'-9 quedaba sin flujo); el EMT arrancaba sin el parque
  y las maquinas oscilaban (~2,3 grados/ciclo) al entrar la corriente del archivo.
  Ahora una red auxiliar ElmXnet en modo PQ en Bus 2' (REPLAY_Red) inyecta la P
  y Q de prefalla de Bera en el flujo; en el EMT es una fuente detras de su
  impedancia de cortocircuito (SK_AUX = 5 MVA, ~10 kohm: casi fuente de
  corriente constante). La ElmVac aporta la diferencia y el control iterativo
  sigue la corriente de la LINEA (CTw), que es la de Bera. (Una carga negativa
  daba "System-Matrix Inversion failed" en cada cambio de topologia.)

CASOS (v6, 30-sep): MODO = "validacion" -> 40 casos de la matriz reducida (k = 0, YD):
  loc 6, 7, 8 x ag, ab, bc, abg, abcg a 11 y 9 m/s ; loc 8 a 8 m/s (ag, bc, abg, abcg) ;
  loc 4 y 5 ab y abcg a 11 m/s ; loc 3 ag y abcg (control). Una referencia del parque
  (prefalla) por viento, con el mismo pgini que generar_piloto_ninebus.py. Si un caso
  falla se informa y se sigue (3 fallas seguidas detienen la corrida). Loc 7 al 50 % y
  compensacion sin tocar. MODO = "barrido": la prueba anterior de loc 7 (solo 11 m/s).

SALIDAS (carpeta reinyeccion_ninebus junto al script; los rep_*.csv anteriores se
  MUEVEN a _anterior_<fecha>\\)
  rep_<id>.csv : mismas columnas que el piloto (V e I en ambos extremos,
                 -6 a +7,8 ciclos, 128/ciclo) + Iref_a..c (corriente de Bera)
  indice_reinyeccion_<modo>.csv (se escribe caso a caso) ;
  fuente\\rep_<id>_p<k>.txt (archivo de cada pasada, ~0,4 MB c/u)
  reinyectar_bera_ninebus.txt (este registro)
  Luego: python rx_reinyeccion_ninebus.py validacion (zona con I de Bera vs zona del modelo).

COMO SE EJECUTA
  py -3.9 reinyectar_bera_ninebus.py   -> pegame reinyectar_bera_ninebus.txt
"""
import sys, os, io, csv, math, cmath, bisect, time, json

# =============================================================================
# MODO "validacion" (30-sep, v6): la corriente de Bera se reinyecta en ~40 casos que el modelo con
# DFIG ya simulo (matriz reducida, k = 0) y rx_reinyeccion_ninebus.py compara, caso por caso y
# rele por rele, la ZONA con la corriente de Bera contra la zona con el DFIG del modelo.
# Criterio acordado: coincidencia de zona >= 90 % -> matriz completa ; si no -> convertidor.
# MODO "barrido": la prueba anterior de posicion de loc 7 y compensacion (solo 11 m/s).
MODO = "validacion"
CASOS_VALIDACION = (
    [(v, loc, t, 0) for v in (11, 9) for loc in (6, 7, 8) for t in ("ag", "ab", "bc", "abg", "abcg")]  # 30: adelante
    + [(8, 8, t, 0) for t in ("ag", "bc", "abg", "abcg")]                                             # 4: Z3 a 8 m/s
    + [(11, 4, "ab", 0), (11, 4, "abcg", 0), (11, 5, "ab", 0), (11, 5, "abcg", 0)]                    # 4: internas
    + [(11, 3, "ag", 0), (11, 3, "abcg", 0)])                                                         # 2: control inverso
CASOS_BARRIDO = [(11, 7, "abcg", 0), (11, 7, "ag", 0)]   # (viento, loc, tipo, k)
# BARRIDO de lo que Ber23 no declara y supusimos (30-sep): (posicion de loc 7 en % de Line 4-9
# desde Bus 9C, compensacion serie en % de X de Line 4-9). Base: (50, 50). El MOV no se toca.
BARRIDO = [(20, 50), (35, 50), (50, 50), (65, 50), (80, 50), (50, 30), (50, 40), (50, 60), (50, 70)]
CASOS = CASOS_VALIDACION if MODO == "validacion" else CASOS_BARRIDO
X_LINEA_49 = 85.17        # ohm, X1 de Line 4-9 (compensacion 50 % -> 42,58 ohm)
CON, RF = "YD", 0.01
# Ber23: la falla se despeja ABRIENDO el interruptor de la linea fallada, y las marcas de su
# Fig. 3 (11,115-11,14 s) estan despues del despeje. True = al despejar se abre la linea
# fallada (loc 4-8); False = solo se quita la falla (como hasta ahora).
ABRIR_LINEA = False      # 30-sep: abrir la linea no cambio nada (misma zona en los 3 casos)
FRAME = "Frame Reinyeccion Bera"
R_S = 5000.0              # ohm, resistencia interna de la fuente (>> red)
X_S = 1.0                 # ohm, reactancia interna (pequena)
ESCALA = "bera"           # "bera" | "modelo"
N_PASADAS = 5             # maximo de pasadas por caso (incluida la 0)
TOL_PCT = 0.5             # error eficaz de seguimiento (%) para parar
T_LEAD = 0.30             # s minimos de prefalla sintetica antes de la muestra 0 de Bera
SK_AUX = 5.0              # MVA: potencia de cortocircuito de la red auxiliar (~10 kohm: casi fuente de corriente)
TIPO_T_CAL, TIPO_T2_CAL = "TypTr2 T WF Dyn11 uk3 cal", "T2 uk0 156 cal"
# =============================================================================

PF_DIR = r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2"
PF_PY = os.path.join(PF_DIR, "Python", "3.9")
for _d in (PF_PY, PF_DIR):
    if os.path.isdir(_d):
        if _d not in sys.path:
            sys.path.insert(0, _d)
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(_d)
            except Exception:
                pass
os.environ["PATH"] = PF_DIR + os.pathsep + PF_PY + os.pathsep + os.environ.get("PATH", "")

PROYECTO = "Nine-bus System"
ETIQUETAS = r"D:\Dataset\bera_consolidado\etiquetas.csv"
RAIZ_DATASET = r"D:\Dataset\wind farm data\wind farm data"
F = 50.0
T = 1.0 / F
W = 2 * math.pi * F
DT_B = T / 128.0                                 # una muestra de Bera, estirada a 50 Hz
DT_F = T / 256.0                                 # paso del archivo de la fuente
PGINI_NOM = 1.94                                 # MW por maquina a potencia nominal (11 y 22 m/s)
FRACCION = {8: 0.2815 / 1.0044, 9: 0.5991 / 1.0044, 11: 1.0, 22: 1.0}   # igual que generar_piloto_ninebus.py
I_BASE = 200.0 / (math.sqrt(3) * 230.0)          # kA (pu del dataset)
U_NOM = 230.0
S_SUPUESTA = 1.0          # kV por unidad de U_A: medido el 30-sep (U_A esta en kV); se vuelve a medir en la pasada 0
T_REF = 0.30
CICLOS_FALLA = 6
CICLOS_ANTES, CICLOS_DESPUES = 6.0, 7.8
N_CICLO = 128
UBIC = {1: ("bus", "Bus 1 prime", None), 2: ("bus", "Bus T33", None), 3: ("bus", "Bus 2 prime", None),
        4: ("lin", "Line 2'-9", 10.0), 5: ("lin", "Line 2'-9", 50.0), 6: ("bus", "Bus 9C", None),
        7: ("lin", "Line 4-9", 50.0), 8: ("lin", "Line 8-9", 50.0)}
UBIC_REF = {4: "Bus 2 prime", 5: "Bus 2 prime", 7: "Bus 9C", 8: "Bus 9"}
TIPOS = {"abcg": (0, None), "abc": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2),
         "abg": (3, 0), "bcg": (3, 1), "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}
A_ = cmath.exp(2j * math.pi / 3)

DIR = os.path.dirname(os.path.abspath(__file__))
DIR_OUT = os.path.join(DIR, "reinyeccion_ninebus")
DIR_FUE = os.path.join(DIR_OUT, "fuente")
os.makedirs(DIR_FUE, exist_ok=True)
ESTADO = os.path.join(DIR_OUT, "reinyeccion_estado.json")
# resultados de una corrida anterior: se MUEVEN (no se borran) a _anterior_<fecha>\
import re as _re
_viejos = [x for x in os.listdir(DIR_OUT) if _re.match(r"rep_.*\.csv$", x)
           and (MODO == "validacion" or _re.match(r"rep_.*_p\d+_c\d+\.csv$", x))]
if _viejos:
    _d = os.path.join(DIR_OUT, "_anterior_" + time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(_d, exist_ok=True)
    for _x in _viejos:
        os.replace(os.path.join(DIR_OUT, _x), os.path.join(_d, _x))
_f = io.open(os.path.join(DIR, "reinyectar_bera_ninebus.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    try:
        _f.write(s + "\n")
        _f.flush()
    except Exception:
        pass


def abortar(msg):
    P("")
    P("ABORTADO: " + msg)
    _f.close()
    sys.exit(1)


INSTRUCCIONES_FRAME = """
  Falta el frame '%s' (o no tiene los dos slots). Crealo una vez en PowerFactory:
   1. Data Manager -> Library del proyecto -> carpeta de modelos -> clic derecho
      -> New -> Block/Frame - Diagram ; nombre: %s
   2. Dos bloques Slot:
        "Archivo": Class Name ElmFile*  ; Output signals y1;y2;y3
        "Fuente" : Class Name ElmVac*   ; Input signals  U_A;U_B;U_C
   3. Una linea de senal de la salida de Archivo a la entrada de Fuente.
  Cierra PowerFactory y vuelve a correr este script.""" % (FRAME, FRAME)

try:
    import powerfactory
    app = powerfactory.GetApplication()
    if app is None:
        raise RuntimeError("GetApplication() devolvio None")
except Exception as exc:
    abortar("No pude cargar PowerFactory: %s" % exc)


# ------------------------------------------------------------- utilidades
def leer(o, a, d=None):
    try:
        v = o.GetAttribute(a)
        return d if v is None else v
    except Exception:
        return d


def existe(o, a):
    try:
        o.GetAttribute(a)
        return True
    except Exception:
        return False


def nombre(o):
    return "(None)" if o is None else str(leer(o, "loc_name", str(o)))


def clase(o):
    try:
        return o.GetClassName()
    except Exception:
        return "?"


def ruta(o):
    try:
        return o.GetFullName()
    except Exception:
        return nombre(o)


def fmt_n(x):
    try:
        return "%g" % float(x)
    except Exception:
        return str(x)


def texto(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ",".join(str(x) for x in v)
    return str(v)


def senales(v):
    return [x.strip() for x in texto(v).replace(";", ",").split(",") if x.strip()]


def terminal_de(cub):
    t = leer(cub, "cterm")
    if t is None:
        try:
            t = cub.GetParent()
        except Exception:
            t = None
    return t


def ventana(limpiar=False):
    try:
        w = app.GetOutputWindow()
        if limpiar:
            w.Clear()
            return []
        return [str(m) for m in (w.GetContent() or [])]
    except Exception:
        return []


def errores(msgs):
    return [m for m in msgs if m.strip().lower().startswith("err")]


def interp(t, y, tk):
    i = bisect.bisect_left(t, tk)
    if i <= 0:
        return y[0]
    if i >= len(t):
        return y[-1]
    t0, t1 = t[i - 1], t[i]
    if t1 == t0:
        return y[i]
    return y[i - 1] + (y[i] - y[i - 1]) * (tk - t0) / (t1 - t0)


def remuestrear(t, y, grid):
    """interpolacion lineal de (t, y) en grid (ambos crecientes), O(n)"""
    out, i, n = [], 1, len(t)
    for tk in grid:
        while i < n - 1 and t[i] < tk:
            i += 1
        t0, t1 = t[i - 1], t[i]
        if tk <= t0:
            out.append(y[i - 1])
        elif tk >= t1:
            out.append(y[i])
        else:
            out.append(y[i - 1] + (y[i] - y[i - 1]) * (tk - t0) / (t1 - t0))
    return out


def fasor_t(t, y, t_fin):
    """fasor eficaz de un ciclo que termina en t_fin; angulo referido a cos(W t) con t absoluto"""
    s = 0j
    for k in range(128):
        tk = t_fin - T + k * T / 128
        s += interp(t, y, tk) * cmath.exp(-1j * W * tk)
    return s * math.sqrt(2) / 128


def sec_pos(a, b, c):
    return (a + A_ * b + A_ * A_ * c) / 3.0


def fasores_ciclo(ia, ib, ic, fin):
    f = []
    for x in (ia, ib, ic):
        s = 0j
        for j in range(128):
            s += x[fin - 128 + j] * cmath.exp(-2j * math.pi * j / 128)
        f.append(s)
    return (abs(f[0] + A_ * f[1] + A_ * A_ * f[2]), abs(f[0] + A_ * A_ * f[1] + A_ * f[2]),
            abs(f[0] + f[1] + f[2]))


def metricas(ia, ib, ic, e):
    pre = fasores_ciclo(ia, ib, ic, e)[0]
    out = {"I1": [], "I2": [], "I0": []}
    for c in range(1, 7):
        s = fasores_ciclo(ia, ib, ic, e + 128 * c)
        for k, n in enumerate(("I1", "I2", "I0")):
            out[n].append(s[k] / pre)
    return out


def errores_seq(mm, md):
    err = {}
    for n in ("I1", "I2", "I0"):
        d = sum(md[n]) / 6.0
        err[n] = 100.0 * sum(abs(a - b) for a, b in zip(mm[n], md[n])) / 6.0 / max(d, 0.5)
    return err


# ------------------------------------------------------------- dataset
P("=" * 78)
P("REINYECCION DE LAS CORRIENTES DE BERA EN EL NINE-BUS CALIBRADO (%s)" % time.strftime("%Y-%m-%d %H:%M"))
P("=" * 78)
P("  R_S %g ohm, X_S %g ohm ; escala '%s' ; hasta %d pasadas, tolerancia %.2f %% ; despeje %s"
  % (R_S, X_S, ESCALA, N_PASADAS, TOL_PCT, "ABRIENDO la linea fallada" if ABRIR_LINEA else "solo quitando la falla"))
if not os.path.isfile(ETIQUETAS):
    abortar("no encontre %s" % ETIQUETAS)
filas_ds = []
with io.open(ETIQUETAS, encoding="utf-8-sig") as fh:
    for r in csv.DictReader(fh):
        if r.get("conjunto") == "limpio" and r.get("clase") == "falla" and r.get("excluir") in ("False", "false", "0", ""):
            filas_ds.append(r)


def buscar_ds(v, loc, tipo, con, rf, k):
    for r in filas_ds:
        try:
            if (float(r["viento_ms"]) == v and int(float(r["ubicacion"])) == loc and r["tipo"] == tipo
                    and r["conexion"] == con and abs(float(r["rf_ohm"]) - rf) < 1e-6 and int(float(r["k"])) == k):
                return r
        except Exception:
            continue
    return None


def leer_ds3(ruta_txt):
    cols = ([], [], [])
    with io.open(ruta_txt, encoding="utf-8") as fh:
        for linea in fh:
            p = linea.strip().split(",")
            if len(p) >= 3:
                for j in range(3):
                    cols[j].append(float(p[j]))
    return cols


P("  MODO %s" % MODO)
casos = []
for (v, loc, tipo, k) in CASOS:
    r = buscar_ds(v, loc, tipo, CON, RF, k)
    rt = os.path.join(RAIZ_DATASET, r["ruta_original"]) if r is not None else ""
    if r is None or not os.path.isfile(rt):
        if MODO != "validacion":
            abortar("no hay caso en el dataset para %s" % ((v, loc, tipo, k),))
        P("  !! %s: sin caso en el dataset (se salta)" % ((v, loc, tipo, k),))
        continue
    if v not in FRACCION:
        abortar("no se el punto de operacion del parque para %d m/s (FRACCION)" % v)
    casos.append(("v%02d_loc%d_%s_k%d" % (v, loc, tipo, k), v, loc, tipo, k, r, rt))
    P("  caso %-20s <- %s (evento %s ms)" % (casos[-1][0], r["ruta_original"], r["t_evento_ms"]))
if MODO == "validacion":
    casos.sort(key=lambda c: (-c[1], c[2]))     # agrupados por viento (una referencia del parque por viento)
    casos_run = [c + (50, None) for c in casos]
    P("  validacion: %d casos (loc 7 al 50 %%, compensacion sin tocar) ; vientos %s"
      % (len(casos_run), sorted(set(c[1] for c in casos))))
else:
    casos_run = [(c[0] + "_p%02d_c%02d" % (pc, cc),) + c[1:] + (pc, cc) for (pc, cc) in BARRIDO for c in casos]
    P("  barrido: %d variantes (posicion loc 7 %%, compensacion %%) x %d casos = %d corridas"
      % (len(BARRIDO), len(casos), len(casos_run)))
VIENTOS_REF = sorted(set(c[1] for c in casos_run))

# ------------------------------------------------------------- PowerFactory
if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar '%s'" % PROYECTO)
prj = app.GetActiveProject()
caso = app.GetActiveStudyCase()
inc = app.GetFromStudyCase("ComInc")
sim = app.GetFromStudyCase("ComSim")
ldf = app.GetFromStudyCase("ComLdf")
evtfold = leer(inc, "p_event")
if str(leer(inc, "iopt_sim")) != "ins":
    abortar("ComInc no esta en EMT")
P("  paso EMT (ComInc.dtemt) = %s" % fmt_n(leer(inc, "dtemt")))

terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
b2p = terms.get("Bus 2 prime")
if b2p is None:
    abortar("no encontre Bus 2 prime")


def buscar_red(o):
    x = o
    for _ in range(10):
        try:
            x = x.GetParent()
        except Exception:
            return None
        if x is None or clase(x) == "ElmNet":
            return x
    return None


red = buscar_red(b2p)
if red is None:
    abortar("no encontre la red (ElmNet) de Bus 2 prime")


def todos(patron):
    try:
        return list(red.GetContents(patron, 1) or [])
    except Exception:
        return []


# --- restos de una corrida anterior (objetos de ESTE script) y estado a restaurar
def restaurar_estado_previo():
    if not os.path.isfile(ESTADO):
        return
    try:
        with io.open(ESTADO, encoding="utf-8") as fh:
            st = json.load(fh)
    except Exception:
        return
    if not st.get("activo"):
        return
    P("  !! la corrida anterior no termino: restauro su estado guardado")
    cand = todos("*.ElmTr2") + todos("*.ElmAsm") + todos("*.ElmComp")
    for rt_, val in st.get("outserv", {}).items():
        o = next((x for x in cand if ruta(x) == rt_), None)
        if o is not None:
            o.SetAttribute("outserv", val)
            P("     %s outserv = %s" % (rt_, val))
        else:
            P("     !! no encontre %s (revisalo a mano: outserv = %s)" % (rt_, val))
    st["activo"] = False
    with io.open(ESTADO, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


restaurar_estado_previo()
for e in list(evtfold.GetContents() or []):
    if nombre(e).startswith("REP_"):
        P("  borro evento sobrante: %s" % nombre(e))
        e.Delete()
for o in list(caso.GetContents("*.ElmRes") or []):
    if nombre(o).startswith("Res_reinyeccion"):
        o.Delete()
for o in todos("REPLAY_*") + list(b2p.GetContents("REPLAY_*") or []):
    P("  borro objeto sobrante: %s" % ruta(o))
    try:
        o.Delete()
    except Exception:
        pass
terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
lineas = {nombre(l): l for l in (app.GetCalcRelevantObjects("*.ElmLne") or [])}
trafos = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
lin = lineas.get("Line 2'-9")
twf = trafos.get("T WF")
if None in (lin, twf):
    abortar("no encontre Line 2'-9 o T WF en servicio")

# --- parque
asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
comp_p = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
               if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)
if asm is None or comp_p is None:
    abortar("no encontre el DFIG o su composite")


def es_evento_del_dfig(e):
    if clase(e) != "EvtParam":
        return False
    tgt = leer(e, "p_target")
    ok_tgt = tgt is not None and (ruta(tgt) == ruta(asm) or any(
        x is not None and ruta(x) == ruta(tgt) for x in (leer(comp_p, "pelm") or [])))
    return ok_tgt or "crow" in nombre(e).lower()


activos = [e for e in (evtfold.GetContents() or []) if not int(leer(e, "outserv", 0) or 0)]
activos = [e for e in activos if not es_evento_del_dfig(e)]
if activos:
    abortar("el caso tiene eventos activos que no son de este script: %s ; ponlos fuera de servicio"
            % ", ".join("%s (%s)" % (nombre(e), clase(e)) for e in activos))
for el, esperado in (("T WF", TIPO_T_CAL), ("T2", TIPO_T2_CAL)):
    ty = leer(trafos.get(el), "typ_id")
    if nombre(ty) != esperado:
        abortar("%s no tiene el tipo calibrado '%s'" % (el, esperado))
P("  calibracion presente (T WF '%s', T2 '%s')" % (TIPO_T_CAL, TIPO_T2_CAL))

# --- que hay conectado en Bus 2'
otros = []
for cb in (b2p.GetContents("*.StaCubic") or []):
    ob = leer(cb, "obj_id")
    if ob is None:
        continue
    if ruta(ob) in (ruta(lin), ruta(twf)):
        continue
    if int(leer(ob, "outserv", 0) or 0):
        continue
    otros.append("%s (%s)" % (nombre(ob), clase(ob)))
P("  en Bus 2' ademas de Line 2'-9 y T WF: %s" % (", ".join(otros) if otros else "nada"))

# --- frame
frames = list(prj.GetContents(FRAME + ".BlkDef", 1) or [])
if not frames:
    P(INSTRUCCIONES_FRAME)
    abortar("no encontre el frame '%s'" % FRAME)
frame = frames[0]
slots = list(frame.GetContents("*.BlkSlot") or [])
slot_arch = next((s for s in slots if "y1" in senales(leer(s, "sOutput"))), None)
slot_fue = next((s for s in slots if "U_A" in senales(leer(s, "sInput"))), None)
P("  frame %s: %d slots" % (ruta(frame), len(slots)))
for s in slots:
    P("     slot %-10s entradas [%s] salidas [%s]" % (nombre(s), texto(leer(s, "sInput")), texto(leer(s, "sOutput"))))
if slot_arch is None or slot_fue is None:
    P(INSTRUCCIONES_FRAME)
    abortar("el frame no tiene un slot con salida y1 y otro con entrada U_A")

# --- variables a registrar
BARRAS_V = [("V2p", "Bus 2 prime"), ("V9", "Bus 9"), ("V9C", "Bus 9C"), ("V4", "Bus 4"), ("V8", "Bus 8")]
EXTREMOS_I = [("Iw", "Line 2'-9", "Bus 2 prime"), ("Ig", "Line 2'-9", "Bus 9"),
              ("I4_49", "Line 4-9", "Bus 4"), ("I9C_49", "Line 4-9", "Bus 9C"),
              ("I8_89", "Line 8-9", "Bus 8"), ("I9_89", "Line 8-9", "Bus 9")]


def lado_de(linea, barra):
    return "bus1" if nombre(terminal_de(leer(linea, "bus1"))) == barra else "bus2"


VARS = []
for pref, bn in BARRAS_V:
    b = terms.get(bn)
    if b is None:
        abortar("no encontre la barra %s" % bn)
    for f_ in "ABC":
        VARS.append(("%s_%s" % (pref, f_.lower()), b, "m:U:%s" % f_))
for pref, ln, bn in EXTREMOS_I:
    l_ = lineas.get(ln)
    if l_ is None:
        abortar("no encontre la linea %s" % ln)
    ld = lado_de(l_, bn)
    if nombre(terminal_de(leer(l_, ld))) != bn:
        abortar("la linea %s no llega a %s" % (ln, bn))
    for f_ in "ABC":
        VARS.append(("%s_%s" % (pref, f_.lower()), l_, "m:I:%s:%s" % (ld, f_)))
COLS = [v[0] for v in VARS]

creados, cambios = [], []          # objetos creados ; (objeto, atributo, valor original)
res_orig, tstop_orig = leer(inc, "p_resvar"), leer(sim, "tstop")
pgini_orig = leer(asm, "pgini")


def cambiar(o, a, v):
    if not existe(o, a):
        P("   (%s no tiene el atributo %s: no se cambia)" % (nombre(o), a))
        return
    cambios.append((o, a, leer(o, a)))
    o.SetAttribute(a, v)


def guardar_estado(activo):
    st = {"activo": activo, "fecha": time.strftime("%Y-%m-%d %H:%M"),
          "outserv": {ruta(o): val for (o, a, val) in cambios if a == "outserv"}}
    with io.open(ESTADO, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


def nuevo_res(extra):
    for o in list(caso.GetContents("*.ElmRes") or []):
        if nombre(o).startswith("Res_reinyeccion"):
            o.Delete()
    res = caso.CreateObject("ElmRes", "Res_reinyeccion")
    for _, o, v in VARS + extra:
        if o is not None:
            res.AddVariable(o, v)
    inc.SetAttribute("p_resvar", res)
    return res


def series(res, lista):
    res.Load()
    n = res.GetNumberOfRows()
    t = [res.GetValue(i, -1)[1] for i in range(n)]
    out = {"t": t}
    for e, o, v in lista:
        c = res.FindColumn(o, v) if o is not None else -1
        out[e] = [res.GetValue(i, c)[1] for i in range(n)] if c >= 0 else None
    return out


def correr(tstop):
    ventana(limpiar=True)
    rc_ldf = ldf.Execute()
    m0 = ventana()
    ventana(limpiar=True)
    rc_inc = inc.Execute()
    m1 = ventana()
    sim.SetAttribute("tstop", tstop)
    ventana(limpiar=True)
    rc_sim = sim.Execute()
    m2 = ventana()
    return rc_ldf, rc_inc, rc_sim, errores(m0) + errores(m1) + errores(m2), m0 + m1 + m2


def pct_desde_bus1(loc, linea, pct):
    if pct is None or loc not in UBIC_REF:
        return pct
    return pct if nombre(terminal_de(leer(linea, "bus1"))) == UBIC_REF[loc] else 100.0 - pct


def crear_falla(loc, tipo, rf, t_f):
    clase_obj, nom, pct = UBIC[loc]
    obj = terms.get(nom) if clase_obj == "bus" else lineas.get(nom)
    pct = pct_desde_bus1(loc, obj, pct)
    i_shc, fases = TIPOS[tipo]
    e = evtfold.CreateObject("EvtShc", "REP_SC")
    e.SetAttribute("p_target", obj)
    e.SetAttribute("time", t_f)
    e.SetAttribute("i_shc", i_shc)
    e.SetAttribute("R_f", rf)
    e.SetAttribute("X_f", 0.0)
    if fases is not None:
        for a in ("i_pspgf", "i_p2psc", "i_p2pgf"):
            if existe(e, a):
                try:
                    e.SetAttribute(a, fases)
                except Exception:
                    pass
    if pct is not None:
        for o, a in ((e, "shcLocation"), (e, "i_loc"), (obj, "fshcloc")):
            if existe(o, a):
                try:
                    o.SetAttribute(a, pct)
                except Exception:
                    pass
        if existe(obj, "ishclne"):
            obj.SetAttribute("ishclne", 1)
    d = evtfold.CreateObject("EvtShc", "REP_CLR")
    d.SetAttribute("p_target", obj)
    d.SetAttribute("time", t_f + CICLOS_FALLA * T)
    d.SetAttribute("i_shc", 4)
    evs = [e, d]
    if ABRIR_LINEA and clase_obj == "lin":
        sw = evtfold.CreateObject("EvtSwitch", "REP_ABRE")
        sw.SetAttribute("p_target", obj)
        sw.SetAttribute("time", t_f + CICLOS_FALLA * T)
        if existe(sw, "i_switch"):
            sw.SetAttribute("i_switch", 0)
        evs.append(sw)
    return evs, obj, "%s%s" % (nom, (" al %.0f %% desde bus1" % pct) if pct is not None else "")


t_ini = time.time()
resumen, fallidos = [], []
F_IDX = os.path.join(DIR_OUT, "indice_reinyeccion_%s.csv" % MODO)


def guardar_indice():
    if not resumen:
        return
    campos = []
    for fila in resumen:
        campos += [c for c in fila if c not in campos]
    with io.open(F_IDX, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=campos)
        w.writeheader()
        w.writerows(resumen)


try:
    # =========================================================== 1. referencia con el parque
    maquinas = [g for g in (app.GetCalcRelevantObjects("*.ElmSym") or [])]
    REFS = {}
    for v_ref in VIENTOS_REF:
        P("")
        P("1. REFERENCIA CON EL PARQUE (prefalla %.2f s, %d m/s)" % (T_REF, v_ref))
        asm.SetAttribute("pgini", round(FRACCION[v_ref] * PGINI_NOM, 4))
        P("   pgini %s MW por maquina" % fmt_n(leer(asm, "pgini")))
        res = nuevo_res([])
        rc = correr(T_REF)
        P("   ComLdf %s, ComInc %s, ComSim %s, errores %d" % (rc[0], rc[1], rc[2], len(rc[3])))
        for m in rc[3][:8]:
            P("     " + m)
        if rc[1] or rc[2]:
            raise RuntimeError("la corrida de referencia fallo (%d m/s)" % v_ref)
        s = series(res, VARS)
        Vp = [fasor_t(s["t"], s["V2p_%s" % f_], T_REF) for f_ in "abc"]
        Ip = [fasor_t(s["t"], s["Iw_%s" % f_], T_REF) for f_ in "abc"]
        V1M, I1M = sec_pos(*Vp), sec_pos(*Ip)
        V9M = sec_pos(*[fasor_t(s["t"], s["V9_%s" % f_], T_REF) for f_ in "abc"])
        ldf.Execute()
        phiu_lf = leer(b2p, "m:phiu")
        u_lf = leer(b2p, "m:u")
        FLUJO_REF = {nombre(g): (float(leer(g, "m:Psum:bus1", 0.0)), float(leer(g, "m:Qsum:bus1", 0.0))) for g in maquinas}
        BARRAS_REF = {bn: (leer(terms.get(bn), "m:u"), leer(terms.get(bn), "m:phiu")) for bn, _ in
                      (("Bus 2 prime", 0), ("Bus 9", 0), ("Bus 4", 0), ("Bus 8", 0))}
        P("   flujo de referencia: " + " ; ".join("%s P %.1f MW Q %.1f Mvar (pgini %s x %s, ref %s)"
          % (nombre(g), FLUJO_REF[nombre(g)][0], FLUJO_REF[nombre(g)][1], fmt_n(leer(g, "pgini")),
             fmt_n(leer(g, "ngnum")), fmt_n(leer(g, "ip_ctrl"))) for g in maquinas))
        delta = (float(phiu_lf) - math.degrees(cmath.phase(V1M))) if phiu_lf is not None else 0.0
        delta = (delta + 180.0) % 360.0 - 180.0
        P("   V1 Bus 2' %.2f kV /%.1f grados (EMT, ref cos) ; flujo: %s pu /%s grados -> desfase flujo-EMT %.1f grados"
          % (abs(V1M), math.degrees(cmath.phase(V1M)), fmt_n(u_lf), fmt_n(phiu_lf), delta))
        P("   I1 parque %.4f kA (%.3f pu) /%.1f grados ; S = %.1f MW %+.1f Mvar"
          % (abs(I1M), abs(I1M) / I_BASE, math.degrees(cmath.phase(I1M)),
             (3 * V1M * I1M.conjugate()).real, (3 * V1M * I1M.conjugate()).imag))
        REFS[v_ref] = (V1M, I1M, V9M, delta, FLUJO_REF, BARRAS_REF)
    asm.SetAttribute("pgini", pgini_orig)      # pgini se restaura ya (el parque sale de servicio)

    # =========================================================== 2. montaje de la fuente
    P("")
    P("2. MONTAJE: parque fuera de servicio, fuente REPLAY_Vac en Bus 2'")
    for o in (twf, asm, comp_p):
        cambiar(o, "outserv", 1)
    guardar_estado(True)
    cub = b2p.CreateObject("StaCubic", "REPLAY_cub")
    creados.append(cub)
    vac = red.CreateObject("ElmVac", "REPLAY_Vac")
    creados.append(vac)
    vac.SetAttribute("bus1", cub)
    acept, falta = [], []
    for a, v in (("Unom", U_NOM), ("R1", R_S), ("X1", X_S), ("R2", R_S), ("X2", X_S),
                 ("R0", 100 * R_S), ("X0", X_S)):
        if existe(vac, a):
            try:
                vac.SetAttribute(a, v)
                acept.append("%s=%s" % (a, fmt_n(leer(vac, a))))
            except Exception as exc:
                falta.append("%s (%s)" % (a, exc))
        else:
            falta.append(a)
    P("   ElmVac: %s ; no existen o no aceptan: %s" % (", ".join(acept), ", ".join(falta) or "-"))
    if not (existe(vac, "R1") and abs(float(leer(vac, "R1", 0)) - R_S) < 1e-6 * R_S):
        raise RuntimeError("no pude poner la resistencia interna R1 de la ElmVac")
    for a in ("usetp", "phisetp", "itype", "iopt_type", "bustp", "Unom"):
        if existe(vac, a):
            P("     ElmVac.%s = %s" % (a, texto(leer(vac, a))))
    # red auxiliar PQ (inyecta la potencia de prefalla de Bera): el flujo de carga ignora la
    # f.e.m. de la ElmVac (30-sep: G1 tomaba 245 MW y Line 2'-9 quedaba sin flujo), asi que sin esto
    # el EMT arranca sin el parque y las maquinas oscilan al entrar la corriente del archivo.
    # En el EMT es una fuente detras de ~10 kohm (casi corriente constante); la ElmVac aporta la diferencia y el control iterativo
    # sigue la corriente de LA LINEA (CTw), asi que Iw sigue siendo la de Bera.
    cubL = b2p.CreateObject("StaCubic", "REPLAY_cubL")
    creados.append(cubL)
    carga = red.CreateObject("ElmXnet", "REPLAY_Red")
    creados.append(carga)
    carga.SetAttribute("bus1", cubL)
    ok_x, no_x = [], []
    for a, v in (("bustp", "PQ"), ("snss", SK_AUX), ("snssmin", SK_AUX), ("rntxn", 0.1), ("rntxnmin", 0.1),
                 ("z2tz1", 1.0), ("x0tx1", 100.0), ("r0tx0", 0.1), ("usetp", 1.0)):
        if existe(carga, a):
            try:
                carga.SetAttribute(a, v)
                ok_x.append("%s=%s" % (a, texto(leer(carga, a))))
            except Exception as exc:
                no_x.append("%s (%s)" % (a, exc))
        else:
            no_x.append(a)
    P("   red auxiliar REPLAY_Red (ElmXnet PQ en Bus 2'): %s ; no existen o no aceptan: %s"
      % (", ".join(ok_x), ", ".join(no_x) or "-"))
    if str(leer(carga, "bustp")) != "PQ" or not existe(carga, "pgini"):
        raise RuntimeError("no pude poner la red auxiliar como PQ con pgini")
    comp_r = red.CreateObject("ElmComp", "REPLAY_Comp")
    creados.append(comp_r)
    fobj = comp_r.CreateObject("ElmFile", "REPLAY_File")
    comp_r.SetAttribute("typ_id", frame)
    orden = [s_ for s_ in (leer(comp_r, "pblk") or []) if s_ is not None]
    fuente_orden = "pblk del composite"
    if len(orden) < 2:
        orden, fuente_orden = slots, "orden de los slots en el frame"
    pelm = [fobj if ruta(s_) == ruta(slot_arch) else vac if ruta(s_) == ruta(slot_fue) else None for s_ in orden]
    comp_r.SetAttribute("pelm", pelm)
    P("   REPLAY_Comp: frame %s ; slots segun %s: %s"
      % (nombre(frame), fuente_orden, ", ".join("%s<-%s" % (nombre(s_), nombre(o)) for s_, o in zip(orden, pelm))))
    for a in ("f_name", "iopt_imp", "iopt_int", "iopt_interpol", "outserv"):
        if existe(fobj, a):
            P("     ElmFile.%s = %s" % (a, texto(leer(fobj, a))))
    VARS_DIAG = [("y%d" % j, fobj, "s:y%d" % j) for j in (1, 2, 3)] + \
                [("Ivac_%s" % f_.lower(), vac, "m:I:bus1:%s" % f_) for f_ in "ABC"]

    # archivo provisional para el ElmFile (el flujo de carga fallaba con f_name vacio)
    f_prov = os.path.join(DIR_FUE, "provisional.txt")
    with io.open(f_prov, "w", encoding="ascii", newline="\n") as fh:
        fh.write("3\n0.0 0 0 0\n10.0 0 0 0\n")
    fobj.SetAttribute("f_name", f_prov)
    PG_ORIG = {nombre(g): leer(g, "pgini") for g in maquinas}
    for a in ("usetp", "phisetp"):
        cambiar(vac, a, leer(vac, a))

    def v_lf(bn):
        b = terms.get(bn)
        return float(leer(b, "m:u", 0.0)) * U_NOM / math.sqrt(3) * cmath.exp(1j * math.radians(float(leer(b, "m:phiu", 0.0)) - math.radians(delta)))

    def ajustar_flujo(I1base):
        """Flujo de carga con la red auxiliar inyectando la P y Q de prefalla de Bera (a la tension
        del parque) y la fuente sin corriente (E0 = V). Devuelve (0, V del flujo en Bus 2')."""
        s_obj = 3 * V1M * I1base.conjugate()
        carga.SetAttribute("pgini", s_obj.real)
        carga.SetAttribute("qgini", s_obj.imag)
        vac.SetAttribute("usetp", abs(V1M) * math.sqrt(3) / U_NOM)
        vac.SetAttribute("phisetp", math.degrees(cmath.phase(V1M)) + delta)
        ventana(limpiar=True)
        rc_l = ldf.Execute()
        if rc_l:
            P("     el flujo NO converge (ComLdf %s). Mensajes de PowerFactory:" % rc_l)
            for m in ventana()[:15]:
                P("       " + m)
            raise RuntimeError("el flujo de carga con la fuente no converge")
        V = v_lf("Bus 2 prime")
        P("     red auxiliar: P %.1f MW, Q %.1f Mvar en el flujo (inyeccion de Bera %.1f MW %+.1f Mvar) ; V 2' %.2f kV /%.2f (parque %.2f /%.2f) ; angulo V-I %.2f (parque %.2f)"
          % (float(leer(carga, "m:Psum:bus1", 0)), float(leer(carga, "m:Qsum:bus1", 0)), s_obj.real, s_obj.imag, abs(V),
             math.degrees(cmath.phase(V)), abs(V1M), math.degrees(cmath.phase(V1M)),
             math.degrees(cmath.phase(V / I1base)), math.degrees(cmath.phase(V1M / I1M))))
        P("     barras (u pu / angulo) fuente vs parque: " + " ; ".join("%s %.4f/%.2f vs %s/%s" % (
            bn, float(leer(terms.get(bn), "m:u", 0)), float(leer(terms.get(bn), "m:phiu", 0)),
            fmt_n(BARRAS_REF[bn][0]), fmt_n(BARRAS_REF[bn][1])) for bn in BARRAS_REF))
        P("     maquinas: " + " ; ".join("%s P %.1f (parque %.1f) Q %.1f (parque %.1f)" % (
            nombre(g), float(leer(g, "m:Psum:bus1", 0)), FLUJO_REF[nombre(g)][0], float(leer(g, "m:Qsum:bus1", 0)),
            FLUJO_REF[nombre(g)][1]) for g in maquinas))
        return 0.0, V

    # =========================================================== 3. casos
    estado_slots = {"probado": False}
    s_unid = S_SUPUESTA                # U_A en kV (medido el 30-sep); el ajuste de la pasada 0 solo se informa
    cap = next(iter(app.GetCalcRelevantObjects("*.ElmScap") or []), None)
    if cap is None or not existe(cap, "xcap"):
        raise RuntimeError("no encontre el capacitor serie (ElmScap) o su xcap")
    xcap_orig = float(leer(cap, "xcap"))
    cambiar(cap, "xcap", xcap_orig)                      # queda registrado para restaurarlo
    P("   capacitor %s: xcap original %.2f ohm (%.1f %% de X de Line 4-9)%s"
      % (nombre(cap), xcap_orig, 100 * xcap_orig / X_LINEA_49,
         (" ; ccap %s uF" % fmt_n(leer(cap, "ccap"))) if existe(cap, "ccap") else ""))
    variante = None
    v_act = None
    for (idc, v, loc, tipo, k, r, rt, pct7, comp) in casos_run:
        if v != v_act:
            v_act = v
            V1M, I1M, V9M, delta, FLUJO_REF, BARRAS_REF = REFS[v]
            P("")
            P("#" * 78)
            P("VIENTO %d m/s: referencia del parque I1 %.4f kA /%.1f grados, V1 2' %.2f kV"
              % (v, abs(I1M), math.degrees(cmath.phase(I1M)), abs(V1M)))
        if comp is not None and variante != (pct7, comp):
            variante = (pct7, comp)
            UBIC[7] = ("lin", "Line 4-9", float(pct7))
            cap.SetAttribute("xcap", comp / 100.0 * X_LINEA_49)
            P("")
            P("#" * 78)
            P("VARIANTE: loc 7 al %d %% desde Bus 9C ; compensacion %d %% -> xcap %.2f ohm (leido %s)%s"
              % (pct7, comp, comp / 100.0 * X_LINEA_49, fmt_n(leer(cap, "xcap")),
                 (" ; ccap %s uF" % fmt_n(leer(cap, "ccap"))) if existe(cap, "ccap") else ""))
        P("")
        P("=" * 78)
        P("3. CASO %s" % idc)
        try:
            corr_ang = 0.0
            for intento in range(2):
                reintentar = False
                xa, xb, xc = leer_ds3(rt)
                NB = len(xa)
                e_b = int(round(float(r["t_evento_ms"]) * 7.68))
                fb = []
                for x in (xa, xb, xc):
                    sb = 0j
                    for n in range(e_b - 128, e_b):
                        sb += x[n] * cmath.exp(-1j * W * n * DT_B)
                    fb.append(sb * math.sqrt(2) / 128)
                I1B = sec_pos(*fb)                                  # pu, angulo referido a la muestra 0
                esc = I_BASE if ESCALA == "bera" else abs(I1M) / abs(I1B)
                th_b, th_m = cmath.phase(I1B), cmath.phase(I1M)
                I1base = abs(I1B) * esc * cmath.exp(1j * th_m)
                P("   flujo con la fuente (P de Bera %.1f MW ; parque del modelo %.1f MW):"
                  % ((3 * V1M * I1base.conjugate()).real, (3 * V1M * I1M.conjugate()).real))
                corr_ang, V_lf = ajustar_flujo(I1base)
                t0 = ((th_b - th_m - corr_ang) / W) % T
                while t0 < T_LEAD:
                    t0 += T
                t_f = t0 + e_b * DT_B
                t_end = t0 + (NB - 1) * DT_B
                P("   Bera: %d muestras, falla en la muestra %d ; I1 prefalla %.3f pu (%.4f kA) ; modelo %.4f kA -> escala %.4f kA/pu"
                  % (NB, e_b, abs(I1B), abs(I1B) * I_BASE, abs(I1M), esc))
                P("   muestra 0 de Bera en t0 = %.6f s ; falla en t_f = %.6f s ; fin %.4f s" % (t0, t_f, t_end))

                def iref(xs, tk):
                    u = (tk - t0) / DT_B
                    if u < 0:
                        u = u % 128.0
                    if u >= NB - 1:
                        return xs[-1] * esc
                    j = int(u)
                    return (xs[j] + (xs[j + 1] - xs[j]) * (u - j)) * esc

                grid = [j * DT_F for j in range(int(t_end / DT_F) + 3)]
                IR = [[iref(xs, tk) for tk in grid] for xs in (xa, xb, xc)]
                L_S = X_S / W

                def deriv(y):
                    d = [(y[j + 1] - y[j - 1]) / (2 * DT_F) for j in range(1, len(y) - 1)]
                    return [d[0]] + d + [d[-1]]

                dIR = [deriv(y) for y in IR]
                I1T = I1base * cmath.exp(1j * corr_ang)
                # pasada 0: tension de prefalla estimada (sinusoidal)
                Vl = [V_lf, V_lf * A_ * A_, V_lf * A_]           # tension de prefalla del flujo (equilibrada)
                Vt = [[math.sqrt(2) * (Vl[j] * cmath.exp(1j * W * tk)).real for tk in grid] for j in range(3)]
                s_inj = 3 * V_lf * I1T.conjugate()                   # lo que inyecta la red auxiliar
                Il = [(s_inj / (3 * Vl[j])).conjugate() for j in range(3)]
                ILt = [[math.sqrt(2) * (Il[j] * cmath.exp(1j * W * tk)).real for tk in grid]
                       for j in range(3)]
                E = [[Vt[j][i] + R_S * (IR[j][i] - ILt[j][i]) + L_S * dIR[j][i] for i in range(len(grid))]
                     for j in range(3)]
                escala_arch = s_unid if s_unid else S_SUPUESTA
                FARCH = [[x / escala_arch for x in E[j]] for j in range(3)]
                mejor = None
                pas_chequeo = 0 if (s_unid is not None or abs(S_SUPUESTA - 1.0) < 1e-9) else 1
                for pas in range(N_PASADAS):
                    f_arch = os.path.join(DIR_FUE, "rep_%s_p%d.txt" % (idc, pas))
                    with io.open(f_arch, "w", encoding="ascii", newline="\n") as fh:
                        fh.write("3\n")
                        for i, tk in enumerate(grid):
                            fh.write("%.9f %.8e %.8e %.8e\n" % (tk, FARCH[0][i], FARCH[1][i], FARCH[2][i]))
                    fobj.SetAttribute("f_name", f_arch)
                    evs, obj_f, donde = crear_falla(loc, tipo, RF, t_f)
                    creados.extend(evs)
                    res = nuevo_res(VARS_DIAG)
                    rc = correr(t_end)
                    if rc[1] and not estado_slots["probado"]:
                        # el orden de los slots del composite puede no ser el del frame: se prueba al reves una vez
                        estado_slots["probado"] = True
                        P("   ComInc fallo con el primer orden de slots; mensajes:")
                        for m in (rc[3] or rc[4])[:8]:
                            P("     " + m)
                        pelm_r = list(reversed(list(leer(comp_r, "pelm") or [])))
                        comp_r.SetAttribute("pelm", pelm_r)
                        P("   pruebo el orden inverso: %s" % ", ".join(nombre(o) for o in pelm_r))
                        rc = correr(t_end)
                    estado_slots["probado"] = True
                    for ev in evs:
                        ev.Delete()
                        creados.remove(ev)
                    if UBIC[loc][2] is not None and existe(obj_f, "ishclne"):
                        obj_f.SetAttribute("ishclne", 0)
                    if rc[1] or rc[2]:
                        P("   pasada %d: ComLdf %s ComInc %s ComSim %s, errores %d" % (pas, rc[0], rc[1], rc[2], len(rc[3])))
                        for m in (rc[3] or rc[4])[:12]:
                            P("     " + m)
                        raise RuntimeError("la simulacion con la fuente fallo")
                    for m in rc[3][:6]:
                        P("     (mensaje) " + m)
                    s = series(res, VARS + VARS_DIAG)
                    tt = s["t"]
                    if s["Iw_a"] is None or len(tt) < 10:
                        raise RuntimeError("sin resultados de Iw")
                    if True:
                        V1R = sec_pos(*[fasor_t(tt, s["V2p_%s" % f_], t0) for f_ in "abc"])
                        V9R = sec_pos(*[fasor_t(tt, s["V9_%s" % f_], t0) for f_ in "abc"])
                        I1R = sec_pos(*[fasor_t(tt, s["Iw_%s" % f_], t0) for f_ in "abc"])
                        V1a = sec_pos(*[fasor_t(tt, s["V2p_%s" % f_], t0 - 0.10) for f_ in "abc"])
                        deriva = math.degrees(cmath.phase(V1R / V1a)) / 5.0
                        dang = cmath.phase(V1R / V_lf)
                        P("   prefalla EMT con la fuente: V1 2' %.2f kV (flujo %.2f, parque %.2f), V1 9 %.2f kV (parque %.2f) ; "
                          "EMT vs flujo %.2f grados ; deriva %.3f grados/ciclo ; angulo V-I %.1f (parque %.1f)"
                          % (abs(V1R), abs(V_lf), abs(V1M), abs(V9R), abs(V9M), math.degrees(dang), deriva,
                             math.degrees(cmath.phase(V1R / I1R)), math.degrees(cmath.phase(V1M / I1M))))
                        if abs(deriva) > 0.2:
                            P("   !! la red no esta en regimen antes de la falla (deriva > 0,2 grados/ciclo)")

                        if False:
                            corr_ang += dang
                            P("   !! la red quedo girada: se desplaza la corriente de Bera %.2f grados y se repite el caso"
                              % math.degrees(dang))
                            reintentar = True
                            break
                    IW = [remuestrear(tt, s["Iw_%s" % f_], grid) for f_ in "abc"]
                    VW = [remuestrear(tt, s["V2p_%s" % f_], grid) for f_ in "abc"]
                    # --- el archivo se leyo bien?
                    if pas == 0 and s.get("y1"):
                        Y = [remuestrear(tt, s["y%d" % j], grid) for j in (1, 2, 3)]
                        ii = [i for i, tk in enumerate(grid) if 0.02 <= tk <= t_end - 0.002]
                        num = sum((Y[j][i] - FARCH[j][i]) ** 2 for j in range(3) for i in ii)
                        den = sum(FARCH[j][i] ** 2 for j in range(3) for i in ii) or 1.0
                        P("   ElmFile -> y1..y3 vs archivo: error %.3f %% (y1 en t=0,05: %.4g ; archivo %.4g)"
                          % (100 * math.sqrt(num / den), interp(grid, Y[0], 0.05), interp(grid, FARCH[0], 0.05)))
                        if math.sqrt(num / den) > 0.05:
                            P("   !! el ElmFile no entrega lo que hay en el archivo (formato o tiempo)")
                    # --- unidades de U_A: E_real = v + R_S i + L_S di/dt = s * archivo (prefalla)
                    dIW = [deriv(y) for y in IW]
                    ii = [i for i, tk in enumerate(grid) if 0.10 <= tk <= t0 - 0.005]
                    Yr = [[VW[j][i] + R_S * IW[j][i] + L_S * dIW[j][i] for i in range(len(grid))] for j in range(3)]
                    sxy = sum(FARCH[j][i] * Yr[j][i] for j in range(3) for i in ii)
                    sxx = sum(FARCH[j][i] ** 2 for j in range(3) for i in ii) or 1.0
                    s_fit = sxy / sxx
                    resid = math.sqrt(sum((Yr[j][i] - s_fit * FARCH[j][i]) ** 2 for j in range(3) for i in ii)
                                      / (sum(Yr[j][i] ** 2 for j in range(3) for i in ii) or 1.0))
                    if pas == 0:
                        que = ("kV" if abs(s_fit - 1) < 0.05 else
                               "pu de la tension pico fase-tierra (187,8 kV)" if abs(s_fit / 187.79 - 1) < 0.05 else
                               "pu de la tension eficaz fase-tierra (132,8 kV)" if abs(s_fit / 132.79 - 1) < 0.05 else
                               "pu de la tension de linea (230 kV)" if abs(s_fit / 230 - 1) < 0.05 else "?")
                        P("   UNIDADES de U_A: 1 unidad del archivo = %.4g kV (-> %s) ; residuo del ajuste %.2f %%"
                          % (s_fit, que, 100 * resid))
                        P("     (con la red auxiliar, Iw incluye su corriente: el ajuste de unidades es solo indicativo)")
                        if s_unid is None:
                            s_unid = s_fit
                    # --- seguimiento
                    jj = [i for i, tk in enumerate(grid) if t0 <= tk <= t_end]
                    jf = [i for i, tk in enumerate(grid) if t_f <= tk <= t_f + CICLOS_FALLA * T]
                    ref2 = sum(IR[j][i] ** 2 for j in range(3) for i in jj) or 1.0
                    err = 100 * math.sqrt(sum((IR[j][i] - IW[j][i]) ** 2 for j in range(3) for i in jj) / ref2)
                    ref2f = sum(IR[j][i] ** 2 for j in range(3) for i in jf) or 1.0
                    errf = 100 * math.sqrt(sum((IR[j][i] - IW[j][i]) ** 2 for j in range(3) for i in jf) / ref2f)
                    emax = max(abs(IR[j][i] - IW[j][i]) for j in range(3) for i in jj) / (abs(I1T) * math.sqrt(2))
                    # metricas de secuencia contra Bera (las mismas de siempre)
                    n0 = int(round(CICLOS_ANTES * N_CICLO))
                    gi = [t_f + n * DT_B for n in range(-n0, int(round(CICLOS_DESPUES * N_CICLO)))]
                    mw = [[interp(grid, IW[j], tk) / I_BASE for tk in gi] for j in range(3)]
                    mm = metricas(mw[0], mw[1], mw[2], n0)
                    md = metricas(xa, xb, xc, e_b)
                    es = errores_seq(mm, md)
                    P("   pasada %d: error de seguimiento %.2f %% (falla %.2f %%, max %.1f %% del pico) ; "
                      "vs Bera I1 %.1f %% I2 %.1f %% I0 %.1f %% ; %.0f s"
                      % (pas, err, errf, 100 * emax, es["I1"], es["I2"], es["I0"], time.time() - t_ini))
                    if mejor is None or err < mejor[0]:
                        mejor = (err, pas, s, es, errf)
                    if err < TOL_PCT:
                        break
                    # --- siguiente archivo
                    if False:
                        pass
                    else:
                        FARCH = [[FARCH[j][i] + R_S * (IR[j][i] - IW[j][i]) / s_unid for i in range(len(grid))]
                                 for j in range(3)]
                if not reintentar:
                    break
            # --- CSV del mejor
            err, pas, s, es, errf = mejor
            tt = s["t"]
            n0 = int(round(CICLOS_ANTES * N_CICLO))
            n1 = int(round(CICLOS_DESPUES * N_CICLO))
            f_csv = os.path.join(DIR_OUT, "rep_%s.csv" % idc)
            with io.open(f_csv, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["t_ciclos"] + COLS + ["Iref_a", "Iref_b", "Iref_c"])
                for n in range(-n0, n1):
                    tk = t_f + n * T / N_CICLO
                    fila = [n / float(N_CICLO)] + [interp(tt, s[c], tk) if s[c] else float("nan") for c in COLS] + \
                           [interp(grid, IR[j], tk) for j in range(3)]
                    w.writerow(["%.6g" % x for x in fila])
            fila_idx = {"id": idc, "viento_ms": v, "ubicacion": loc, "tipo": tipo, "k": k, "conexion": CON}
            if comp is not None:
                fila_idx.update({"pos_loc7_pct": pct7, "comp_pct": comp})
            fila_idx.update({"rf_ohm": RF, "t_falla_s": "%.6f" % t_f, "t0_s": "%.6f" % t0, "escala_kA_pu": "%.5f" % esc,
                        "pasada": pas, "err_seguimiento_pct": "%.3f" % err, "err_falla_pct": "%.3f" % errf,
                        "err_I1_pct": "%.2f" % es["I1"], "err_I2_pct": "%.2f" % es["I2"], "err_I0_pct": "%.2f" % es["I0"],
                        "unidad_UA_kV": "%.5g" % (s_unid or 0), "archivo_dataset": r["ruta_original"],
                        "csv": os.path.basename(f_csv)})
            resumen.append(fila_idx)
            guardar_indice()                         # se guarda caso a caso (si se corta, no se pierde lo hecho)
            estado_slots["seguidos_mal"] = 0
        except Exception as exc_caso:
            import traceback
            fallidos.append(idc)
            P("   !! CASO %s FALLO: %s" % (idc, exc_caso))
            P("   " + traceback.format_exc().strip().replace("\n", "\n   "))
            creados[:] = [o_ for o_ in creados if not nombre(o_).startswith("REP_")]
            for o_ in list(evtfold.GetContents() or []):
                if nombre(o_).startswith("REP_"):
                    try:
                        o_.Delete()
                    except Exception:
                        pass
            for (tip_, nom_, pct_) in UBIC.values():
                if tip_ == "lin" and lineas.get(nom_) is not None and existe(lineas[nom_], "ishclne"):
                    try:
                        lineas[nom_].SetAttribute("ishclne", 0)
                    except Exception:
                        pass
            estado_slots["seguidos_mal"] = estado_slots.get("seguidos_mal", 0) + 1
            if estado_slots["seguidos_mal"] >= 3:
                raise RuntimeError("3 casos seguidos fallaron: se detiene la corrida")
            continue
        P("   -> %s (pasada %d, error %.2f %%)" % (os.path.basename(f_csv), pas, err))
except Exception as exc:
    import traceback
    P("")
    P("EXCEPCION: %s" % exc)
    P(traceback.format_exc())
finally:
    for g_, pg_ in (globals().get("PG_ORIG") or {}).items():
        for g in (globals().get("maquinas") or []):
            if nombre(g) == g_:
                try:
                    g.SetAttribute("pgini", pg_)
                except Exception:
                    pass
    rutas_creados = set(ruta(o) for o in creados)
    for (o, a, val) in reversed(cambios):
        if ruta(o) in rutas_creados:
            continue
        try:
            o.SetAttribute(a, val)
        except Exception as exc:
            P("  !! no pude restaurar %s.%s: %s" % (nombre(o), a, exc))
    for o in reversed(creados):
        try:
            o.Delete()
        except Exception:
            pass
    for accion in ((lambda: asm.SetAttribute("pgini", pgini_orig)),
                   (lambda: inc.SetAttribute("p_resvar", res_orig)),
                   (lambda: sim.SetAttribute("tstop", tstop_orig))):
        try:
            accion()
        except Exception as exc:
            P("  !! no pude restaurar algo: %s" % exc)
    for o in list(caso.GetContents("*.ElmRes") or []):
        if nombre(o).startswith("Res_reinyeccion"):
            try:
                o.Delete()
            except Exception:
                pass
    try:
        guardar_estado(False)
    except Exception:
        pass
    guardar_indice()
    P("")
    if fallidos:
        P("CASOS QUE FALLARON (%d): %s" % (len(fallidos), ", ".join(fallidos)))
    P("indice: %s" % F_IDX)
    P("FIN: %d casos, %.0f s. Estado restaurado: T WF outserv %s, DFIG outserv %s, pgini %s"
      % (len(resumen), time.time() - t_ini, leer(twf, "outserv"), leer(asm, "outserv"), fmt_n(leer(asm, "pgini"))))
    P("  pgini de las maquinas: " + ", ".join("%s %s" % (nombre(g), fmt_n(leer(g, "pgini")))
                                             for g in (globals().get("maquinas") or [])))
    P("Pegame reinyectar_bera_ninebus.txt.")
    _f.close()
