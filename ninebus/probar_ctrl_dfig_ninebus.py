# -*- coding: utf-8 -*-
"""
probar_ctrl_dfig_ninebus.py      (py -3.9; PowerFactory CERRADO)

PRUEBA ACOTADA DEL CONTROL DEL DFIG (1-oct). La validacion de zonas dio 81,6 % de
coincidencia (DR2'9 55 %): con la corriente REAL de Bera el rele alcanza mas en
fallas desbalanceadas hacia adelante, y el discriminante es |I2| del parque (modelo
~0,67 del de Bera). El control de corriente del rotor del template (Irot-Ctrl: PI en
un solo marco dq de secuencia positiva) combate la secuencia negativa. Aqui se
prueban parametros que Ber23 NO declara:
  base      template sin cambios (debe repetir la matriz reducida)
  irot_g05  Irot-Ctrl Kd y Kq x 0,5      irot_g025  x 0,25
  irot_T2   Irot-Ctrl Td y Tq x 2        irot_T4    x 4
  imax16    PQ Control i_max 1,31 -> 1,6
CASOS: los mismos de la validacion (reinyeccion_ninebus\\indice_reinyeccion_validacion.csv
  con seguimiento <= 1 %: 38 casos), con el MISMO procedimiento que generar_piloto_ninebus.py
  (calibracion, crowbar por deslizamiento, alineacion de fase con el dataset, falla 6 ciclos,
  mismas senales). Todo se restaura al final (params de Irot-Ctrl, PQ Control y Protection).
REANUDABLE: si el CSV de un caso/variante existe, se salta.

SALIDAS (carpeta ctrl_dfig_ninebus junto al script)
  <variante>\\<id>.csv ; indice_ctrl.csv (variante, caso, errores en CTw vs Bera, |I1| e |I2|
  medios modelo/Bera, prefalla) ; probar_ctrl_dfig_ninebus.txt
  Luego: python analizar_ctrl_dfig.py  (zonas por variante vs zonas con la corriente de Bera)

COMO SE EJECUTA
  py -3.9 probar_ctrl_dfig_ninebus.py      (~38 casos x 6 variantes x ~15 s = ~1 h)
"""
import sys, os, io, csv, math, bisect, cmath, time

# =============================================================================
VARIANTES = [
    ("base", {}),
    ("irot_g05", {"Irot": {"Kd": 0.5, "Kq": 0.5}}),
    ("irot_g025", {"Irot": {"Kd": 0.25, "Kq": 0.25}}),
    ("irot_T2", {"Irot": {"Td": 2.0, "Tq": 2.0}}),
    ("irot_T4", {"Irot": {"Td": 4.0, "Tq": 4.0}}),
    ("imax16", {"PQ Control": {"i_max": ("=", 1.6)}}),
]                                   # factor multiplicativo, o ("=", valor) para fijar
SOLO_VARIANTES = None               # p. ej. ["base", "irot_g05"] para correr solo esas
SOLO_N = None                       # n = solo los primeros n casos (prueba)
TOL_SEGUIMIENTO = 1.0               # % ; casos de la reinyeccion con mas error no se usan (loc 3)
CON, RF = "YD", 0.01
CROWBAR_SUPER = (2.5, 0.07)
CROWBAR_SUB = (10.0, 0.07)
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
T_CICLO = 1.0 / F
FRACCION = {8: 0.2815 / 1.0044, 9: 0.5991 / 1.0044, 11: 1.0, 22: 1.0}
PGINI_NOM = 1.94
I_BASE = 200.0 / (math.sqrt(3) * 230.0)          # kA
T_REF = 0.30                                     # fin de la prefalla de referencia
CICLOS_FALLA = 6
CICLOS_ANTES, CICLOS_DESPUES = 6.0, 7.8
N_CICLO = 128
UBIC = {1: ("bus", "Bus 1 prime", None), 2: ("bus", "Bus T33", None), 3: ("bus", "Bus 2 prime", None),
        4: ("lin", "Line 2'-9", 10.0), 5: ("lin", "Line 2'-9", 50.0), 6: ("bus", "Bus 9C", None),
        7: ("lin", "Line 4-9", 50.0), 8: ("lin", "Line 8-9", 50.0)}
TIPOS = {"abcg": (0, None), "abc": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2),
         "abg": (3, 0), "bcg": (3, 1), "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}


DIR = os.path.dirname(os.path.abspath(__file__))
DIR_OUT = os.path.join(DIR, "ctrl_dfig_ninebus")
os.makedirs(DIR_OUT, exist_ok=True)
_f = io.open(os.path.join(DIR, "probar_ctrl_dfig_ninebus.txt"), "w", encoding="utf-8")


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


try:
    import powerfactory
    app = powerfactory.GetApplication()
    if app is None:
        raise RuntimeError("GetApplication() devolvio None")
except Exception as exc:
    abortar("No pude cargar PowerFactory: %s" % exc)


def leer(o, a, d=None):
    try:
        v = o.GetAttribute(a)
        return d if v is None else v
    except Exception:
        return d


def nombre(o):
    return "(None)" if o is None else str(leer(o, "loc_name", str(o)))


def fmt_n(x):
    try:
        return "%g" % float(x)
    except Exception:
        return str(x)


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


def fase_ciclo(t, y, t_fin, periodo, n=128):
    """fase (rad) y valor eficaz del fasor de un ciclo que termina en t_fin; la
    fase esta referida al inicio de la ventana (= al final, un ciclo despues)"""
    s = 0j
    for k in range(n):
        tk = t_fin - periodo + k * periodo / n
        s += interp(t, y, tk) * cmath.exp(-2j * math.pi * k / n)
    return cmath.phase(s), abs(s) * math.sqrt(2) / n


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


# ------------------------------------------------------------- dataset
P("=" * 78)
P("PRUEBA DEL CONTROL DEL DFIG CONTRA LAS ZONAS CON LA CORRIENTE DE BERA (%s)" % time.strftime("%Y-%m-%d %H:%M"))
P("=" * 78)
if not os.path.isfile(ETIQUETAS):
    abortar("no encontre %s" % ETIQUETAS)
filas_ds = []
with io.open(ETIQUETAS, encoding="utf-8-sig") as fh:
    for r in csv.DictReader(fh):
        if r.get("conjunto") == "limpio" and r.get("clase") == "falla" and r.get("excluir") in ("False", "false", "0", ""):
            filas_ds.append(r)
P("  casos de falla limpios en etiquetas.csv: %d" % len(filas_ds))


def buscar_ds(v, loc, tipo, con, rf, k):
    for r in filas_ds:
        try:
            if (float(r["viento_ms"]) == v and int(float(r["ubicacion"])) == loc and r["tipo"] == tipo
                    and r["conexion"] == con and abs(float(r["rf_ohm"]) - rf) < 1e-6 and int(float(r["k"])) == k):
                return r
        except Exception:
            continue
    return None


def fase_dataset(r):
    ruta_txt = os.path.join(RAIZ_DATASET, r["ruta_original"])
    datos = []
    with io.open(ruta_txt, encoding="utf-8") as fh:
        for linea in fh:
            p = linea.strip().split(",")
            if len(p) >= 3:
                datos.append(float(p[0]))
    e = int(round(float(r["t_evento_ms"]) * 7.68))          # muestra del evento (7680 Hz)
    s = 0j
    for n in range(128):
        s += datos[e - 128 + n] * cmath.exp(-2j * math.pi * n / 128)
    return cmath.phase(s), ruta_txt


# ------------------------------------------------------------- PowerFactory
if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar '%s'" % PROYECTO)
caso = app.GetActiveStudyCase()
inc = app.GetFromStudyCase("ComInc")
sim = app.GetFromStudyCase("ComSim")
ldf = app.GetFromStudyCase("ComLdf")
evtfold = leer(inc, "p_event")
if str(leer(inc, "iopt_sim")) != "ins":
    abortar("ComInc no esta en EMT")
# restos de una corrida anterior interrumpida (objetos que crea ESTE script): se borran
for e in list(evtfold.GetContents() or []):
    if nombre(e).startswith("CTRL_"):
        P("  borro evento sobrante de una corrida anterior: %s" % nombre(e))
        e.Delete()
for o in list(caso.GetContents("*.ElmRes") or []):
    if nombre(o).startswith("Res_ctrl_dfig"):
        P("  borro resultado sobrante de una corrida anterior: %s" % nombre(o))
        o.Delete()
asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
comp = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
             if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)


def es_evento_del_dfig(e):
    """eventos de parametro que crea el DSL del crowbar del DFIG durante la simulacion
    (ConnectCrowR/X, DisconnectCrowR/X): quedan en la carpeta de eventos cuando la
    ultima simulacion tuvo crowbar y PowerFactory los rehace en cada ComInc."""
    if clase(e) != "EvtParam":
        return False
    tgt = leer(e, "p_target")
    ok_tgt = tgt is not None and (ruta(tgt) == ruta(asm) or (comp is not None and any(
        x is not None and ruta(x) == ruta(tgt) for x in (leer(comp, "pelm") or []))))
    return ok_tgt or "crow" in nombre(e).lower()


activos = [e for e in (evtfold.GetContents() or []) if not int(leer(e, "outserv", 0) or 0)]
del_dfig = [e for e in activos if es_evento_del_dfig(e)]
if del_dfig:
    P("  eventos del crowbar del DFIG (los crea su DSL; se dejan como estan): %s"
      % ", ".join("%s -> %s" % (nombre(e), nombre(leer(e, "p_target"))) for e in del_dfig))
activos = [e for e in activos if not es_evento_del_dfig(e)]
if activos:
    abortar("el caso tiene eventos activos que no son de este script: %s ; ponlos fuera de servicio"
            % ", ".join("%s (%s)" % (nombre(e), clase(e)) for e in activos))
terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
lineas = {nombre(l): l for l in (app.GetCalcRelevantObjects("*.ElmLne") or [])}
g2 = next((g for g in (app.GetCalcRelevantObjects("*.ElmSym") or []) if nombre(g) == "G2"), None)
lin = lineas.get("Line 2'-9")
for _c, _n, _pct in UBIC.values():
    _l = lineas.get(_n) if _c == "lin" else None
    if _l is not None and int(leer(_l, "ishclne", 0) or 0):
        P("  %s tenia ishclne = 1 (resto de una corrida anterior): se pone en 0" % _n)
        _l.SetAttribute("ishclne", 0)
b2p = terms.get("Bus 2 prime")
if None in (asm, comp, lin, b2p):
    abortar("no encontre DFIG, composite, Line 2'-9 o Bus 2 prime")
lado = "bus1" if nombre(terminal_de(leer(lin, "bus1"))) == "Bus 2 prime" else "bus2"
P("  G2 en servicio: %s (%s unidades)  -> %s"
  % (not int(leer(g2, "outserv", 0) or 0), leer(g2, "ngnum"),
     "red FUERTE (como el dataset principal)" if not int(leer(g2, "outserv", 0) or 0) else "red DEBIL: el dataset principal es red fuerte"))


def bloque(clave):
    return next((d for d in (leer(comp, "pelm") or [])
                 if d is not None and clase(d) == "ElmDsl" and clave.lower() in nombre(d).lower()), None)



# --- calibracion presente
trafos = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
for el, esperado in (("T WF", TIPO_T_CAL), ("T2", TIPO_T2_CAL)):
    ty = leer(trafos.get(el), "typ_id")
    P("  %s: tipo '%s' uk %s %% uk0 %s %%" % (el, nombre(ty), fmt_n(leer(ty, "uktr")), fmt_n(leer(ty, "uk0tr"))))
    if nombre(ty) != esperado:
        abortar("%s no tiene el tipo calibrado '%s': corre antes aplicar_calibracion_ninebus.py" % (el, esperado))
cap = next((c for c in (app.GetCalcRelevantObjects("*.ElmScap") or [])), None)
P("  capacitor %s: xcap %s ohm (MOV puesto a mano)" % (nombre(cap), fmt_n(leer(cap, "xcap"))))

# --- crowbar: parametro tbypass del bloque de proteccion
prot = bloque("Protection")
params_prot_orig = list(leer(prot, "params") or []) if prot is not None else []
_sp = leer(leer(prot, "typ_id"), "sParams") if prot is not None else None
_sp = _sp if isinstance(_sp, str) else ",".join(map(str, _sp or []))
nombres_prot = [x.strip() for x in _sp.split(",") if x.strip()]
i_tb = nombres_prot.index("tbypass") if "tbypass" in nombres_prot else None
if True:
    if i_tb is None or i_tb >= len(params_prot_orig):
        abortar("no encontre el parametro tbypass en el bloque '%s'" % nombre(prot))
    P("  crowbar: bloque '%s', tbypass = %s s (template 0,02)" % (nombre(prot), params_prot_orig[i_tb]))


def iguales(a, b):
    if a is None and b is None:
        return True
    try:
        return abs(float(a) - float(b)) <= 1e-3 * max(1.0, abs(float(a)))
    except Exception:
        return str(a) == str(b)


def poner_tbypass(val):
    lst = list(params_prot_orig)
    if val is not None:
        lst[i_tb] = val
    prot.SetAttribute("params", lst)
    return list(leer(prot, "params") or [])[i_tb] if i_tb is not None else None


if "MaxIrotor" not in nombres_prot:
    abortar("el bloque '%s' no tiene MaxIrotor" % nombre(prot))
i_mx = nombres_prot.index("MaxIrotor")


def poner_crowbar(mx, tb):
    lst = list(params_prot_orig)
    lst[i_mx], lst[i_tb] = mx, tb
    prot.SetAttribute("params", lst)
    ld = list(leer(prot, "params") or [])
    if not (iguales(ld[i_mx], mx) and iguales(ld[i_tb], tb)):
        raise RuntimeError("no quedaron MaxIrotor/tbypass: %s / %s" % (ld[i_mx], ld[i_tb]))
    return ld[i_mx], ld[i_tb]



def lado_de(linea, barra):
    return "bus1" if nombre(terminal_de(leer(linea, "bus1"))) == barra else "bus2"


BARRAS_V = [("V2p", "Bus 2 prime"), ("V9", "Bus 9"), ("V9C", "Bus 9C"), ("V4", "Bus 4"), ("V8", "Bus 8")]
EXTREMOS_I = [("Iw", "Line 2'-9", "Bus 2 prime"), ("Ig", "Line 2'-9", "Bus 9"),
              ("I4_49", "Line 4-9", "Bus 4"), ("I9C_49", "Line 4-9", "Bus 9C"),
              ("I8_89", "Line 8-9", "Bus 8"), ("I9_89", "Line 8-9", "Bus 9")]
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
VARS += [("bypass", bloque("Protection"), "s:bypass"), ("Irot", bloque("Current Meas"), "s:irot"),
         ("P", asm, "m:Psum:bus1"), ("speed", bloque("Shaft"), "s:speed_gen")]
COLS = [v[0] for v in VARS]
creados = []
res = caso.CreateObject("ElmRes", "Res_ctrl_dfig")
creados.append(res)
for _, o, v in VARS:
    if o is not None:
        res.AddVariable(o, v)
res_orig, tstop_orig = leer(inc, "p_resvar"), leer(sim, "tstop")
pgini_orig = leer(asm, "pgini")
inc.SetAttribute("p_resvar", res)


def series():
    res.Load()
    n = res.GetNumberOfRows()
    t = [res.GetValue(i, -1)[1] for i in range(n)]
    out = {"t": t}
    for e, o, v in VARS:
        c = res.FindColumn(o, v) if o is not None else -1
        out[e] = [res.GetValue(i, c)[1] for i in range(n)] if c >= 0 else None
    return out


def correr(tstop):
    ventana(limpiar=True)
    ldf.Execute()
    rc_inc = inc.Execute()
    m1 = ventana()
    sim.SetAttribute("tstop", tstop)
    ventana(limpiar=True)
    rc_sim = sim.Execute()
    m2 = ventana()
    return rc_inc, rc_sim, errores(m1) + errores(m2)


# El % de la falla en una linea (fshcloc) PowerFactory lo mide desde el extremo bus1.
# UBIC da el % desde la barra de referencia de Bera (loc 4 "cerca de 2'"): si bus1 no es
# esa barra se usa 100 - %. (Error hasta el 1-oct: Line 2'-9 tiene bus1 = Bus 9, y loc 4
# quedo al 90 % desde 2'.)
UBIC_REF = {4: "Bus 2 prime", 5: "Bus 2 prime", 7: "Bus 9C", 8: "Bus 9"}


def pct_desde_bus1(loc, linea, pct):
    if pct is None or loc not in UBIC_REF:
        return pct
    return pct if nombre(terminal_de(leer(linea, "bus1"))) == UBIC_REF[loc] else 100.0 - pct


def crear_falla(loc, tipo, rf, t_f):
    clase_obj, nom, pct = UBIC[loc]
    obj = terms.get(nom) if clase_obj == "bus" else lineas.get(nom)
    if obj is None:
        raise RuntimeError("no encontre %s para loc %d" % (nom, loc))
    pct = pct_desde_bus1(loc, obj, pct)
    i_shc, fases = TIPOS[tipo]
    e = evtfold.CreateObject("EvtShc", "CTRL_SC")
    creados.append(e)
    e.SetAttribute("p_target", obj)
    e.SetAttribute("time", t_f)
    e.SetAttribute("i_shc", i_shc)
    e.SetAttribute("R_f", rf)
    e.SetAttribute("X_f", 0.0)
    aceptados = []
    if fases is not None:
        for a in ("i_pspgf", "i_p2psc", "i_p2pgf"):
            if leer(e, a) is not None:
                try:
                    e.SetAttribute(a, fases)
                    aceptados.append("%s=%s" % (a, fases))
                except Exception:
                    pass
    if pct is not None:
        for o, a in ((e, "shcLocation"), (e, "i_loc"), (obj, "fshcloc")):
            if leer(o, a) is not None:
                try:
                    o.SetAttribute(a, pct)
                    aceptados.append("%s.%s=%s" % (clase(o), a, leer(o, a)))
                except Exception:
                    pass
        if leer(obj, "ishclne") is not None:
            obj.SetAttribute("ishclne", 1)
            aceptados.append("ElmLne.ishclne=1")
    d = evtfold.CreateObject("EvtShc", "CTRL_CLR")
    creados.append(d)
    d.SetAttribute("p_target", obj)
    d.SetAttribute("time", t_f + CICLOS_FALLA * T_CICLO)
    d.SetAttribute("i_shc", 4)
    return (e, d), "%s %s" % (nom, ("al %.0f %%" % pct) if pct is not None else ""), aceptados



# --- metricas de secuencias
A_ = cmath.exp(2j * math.pi / 3)
E_ = [cmath.exp(-2j * math.pi * j / 128) for j in range(128)]


def fasores(ia, ib, ic, fin):
    """|I1|, |I2|, |I0| del ciclo de 128 muestras que termina en el indice fin (excluido)"""
    f = []
    for x in (ia, ib, ic):
        s = 0j
        for j in range(128):
            s += x[fin - 128 + j] * E_[j]
        f.append(s)
    return (abs(f[0] + A_ * f[1] + A_ * A_ * f[2]), abs(f[0] + A_ * A_ * f[1] + A_ * f[2]),
            abs(f[0] + f[1] + f[2]))


def metricas(ia, ib, ic, e):
    """e = indice de la muestra de falla. Devuelve dict con listas por ciclo 1..6"""
    pre = fasores(ia, ib, ic, e)[0]
    out = {"I1": [], "I2": [], "I0": []}
    for c in range(1, 7):
        s = fasores(ia, ib, ic, e + 128 * c)
        for k, n in enumerate(("I1", "I2", "I0")):
            out[n].append(s[k] / pre)
    pk_pre = max(abs(x) for x in ia[e - 128:e] + ib[e - 128:e] + ic[e - 128:e])
    out["pico"] = max(abs(x) for x in ia[e:e + 128] + ib[e:e + 128] + ic[e:e + 128]) / pk_pre
    return out


def leer_ds3(ruta_txt):
    cols = ([], [], [])
    with io.open(ruta_txt, encoding="utf-8") as fh:
        for linea in fh:
            p = linea.strip().split(",")
            if len(p) >= 3:
                for j in range(3):
                    cols[j].append(float(p[j]))
    return cols


def errores_seq(mm, md):
    err = {}
    for n in ("I1", "I2", "I0"):
        d = sum(md[n]) / 6.0
        err[n] = 100.0 * sum(abs(a - b) for a, b in zip(mm[n], md[n])) / 6.0 / max(d, 0.5)
    err["pico"] = 100.0 * (mm["pico"] - md["pico"]) / md["pico"]
    return err



# ------------------------------------------------------------- parametros de control
def params_de(blk):
    """(nombres, valores) de un ElmDsl: sParams + limites (sUpLimPar/sLowLimPar), en el orden de params"""
    ty = leer(blk, "typ_id")
    nom = []
    for a in ("sParams", "sUpLimPar", "sLowLimPar"):
        v = leer(ty, a)
        v = v if isinstance(v, str) else ",".join(map(str, v or []))
        nom += [x.strip() for x in v.split(",") if x.strip()]
    return nom, list(leer(blk, "params") or [])


BLOQUES = {}
for clave in ("Irot", "PQ Control"):
    b = bloque(clave)
    if b is None:
        abortar("no encontre el bloque DSL '%s' en el composite del DFIG" % clave)
    nom, val = params_de(b)
    BLOQUES[clave] = (b, nom, list(val))
    P("  bloque %-11s %-22s params: %s" % (clave, nombre(b), ", ".join("%s=%s" % (n, fmt_n(x)) for n, x in zip(nom, val))))
for nv, cambios in VARIANTES:
    for clave, ch in cambios.items():
        for pn in ch:
            if pn not in BLOQUES[clave][1]:
                abortar("la variante %s pide %s.%s, que no existe" % (nv, clave, pn))


def aplicar_variante(cambios):
    txt = []
    for clave, (b, nom, orig) in BLOQUES.items():
        val = list(orig)
        for pn, f in cambios.get(clave, {}).items():
            j = nom.index(pn)
            val[j] = f[1] if isinstance(f, tuple) else orig[j] * f
            txt.append("%s.%s %s -> %s" % (clave, pn, fmt_n(orig[j]), fmt_n(val[j])))
        b.SetAttribute("params", val)
        leido = list(leer(b, "params") or [])
        if any(not iguales(a, c) for a, c in zip(leido, val)):
            raise RuntimeError("no quedaron los params de %s: %s" % (clave, leido))
    return "; ".join(txt) or "template sin cambios"


def restaurar_control():
    for clave, (b, nom, orig) in BLOQUES.items():
        try:
            b.SetAttribute("params", orig)
        except Exception as exc:
            P("  !! no pude restaurar %s: %s" % (clave, exc))


# ------------------------------------------------------------- casos
F_VAL = os.path.join(DIR, "reinyeccion_ninebus", "indice_reinyeccion_validacion.csv")
if not os.path.isfile(F_VAL):
    abortar("no encontre %s (corre antes reinyectar_bera_ninebus.py en modo validacion)" % F_VAL)
with io.open(F_VAL, encoding="utf-8") as fh:
    filas_val = [r for r in csv.DictReader(fh) if float(r["err_seguimiento_pct"]) <= TOL_SEGUIMIENTO]
casos = sorted(set((int(float(r["viento_ms"])), int(float(r["ubicacion"])), r["tipo"], int(float(r["k"]))) for r in filas_val),
               key=lambda c: (-c[0], c[1], c[2]))
if SOLO_N:
    casos = casos[:SOLO_N]
vars_run = [v for v in VARIANTES if not SOLO_VARIANTES or v[0] in SOLO_VARIANTES]
P("  %d casos de la validacion (seguimiento <= %.1f %%) x %d variantes = %d corridas"
  % (len(casos), TOL_SEGUIMIENTO, len(vars_run), len(casos) * len(vars_run)))
IDX = os.path.join(DIR_OUT, "indice_ctrl.csv")
hechos = set()
if os.path.isfile(IDX):
    with io.open(IDX, encoding="utf-8") as fh:
        hechos = set((r["variante"], r["id"]) for r in csv.DictReader(fh))
nuevo_idx = not os.path.isfile(IDX)
t0 = time.time()
n_ok = n_err = 0
resumen = {}
try:
    for nv, cambios in vars_run:
        d_var = os.path.join(DIR_OUT, nv)
        os.makedirs(d_var, exist_ok=True)
        P("")
        P("#" * 78)
        P("VARIANTE %s: %s" % (nv, aplicar_variante(cambios)))
        v_act = None
        for (VIENTO, loc, tipo, k) in casos:
            idc = "v%02d_loc%d_%s_k%d" % (VIENTO, loc, tipo, k)
            f_csv = os.path.join(d_var, idc + ".csv")
            if (nv, idc) in hechos and os.path.isfile(f_csv):
                continue
            if VIENTO != v_act:
                v_act = VIENTO
                asm.SetAttribute("pgini", round(FRACCION[VIENTO] * PGINI_NOM, 4))
                poner_crowbar(*CROWBAR_SUPER)
                rc_inc, rc_sim, errs = correr(T_REF)
                s = series()
                vel = s["speed"][-1]
                fase_ref, i_pre = fase_ciclo(s["t"], s["Iw_a"], T_REF, T_CICLO)
                regla = CROWBAR_SUPER if vel > 1.0 else CROWBAR_SUB
                mx_l, tb_l = poner_crowbar(*regla)
                P("  %d m/s: pgini %s ; velocidad %.3f pu -> MaxIrotor %s, tbypass %s ; Iw prefalla %.4f kA ; ComInc %s ComSim %s, errores %d"
                  % (VIENTO, fmt_n(leer(asm, "pgini")), vel, mx_l, tb_l, i_pre, rc_inc, rc_sim, len(errs)))
                if rc_inc or rc_sim:
                    P("  !! la prefalla con esta variante no corre; se saltan sus casos de %d m/s" % VIENTO)
            r = buscar_ds(VIENTO, loc, tipo, CON, RF, k)
            if r is None:
                P("  %-24s !! sin caso en el dataset" % idc)
                n_err += 1
                continue
            try:
                phi_ds, ruta_txt = fase_dataset(r)
                tau = ((phi_ds - fase_ref) % (2 * math.pi)) / (2 * math.pi * F)
                t_f = T_REF + tau
                evs, donde, acept = crear_falla(loc, tipo, RF, t_f)
                rc_inc, rc_sim, errs = correr(t_f + CICLOS_DESPUES * T_CICLO + 0.002)
                s = series()
                t = s["t"]
                for ev in evs:
                    ev.Delete()
                    creados.remove(ev)
                if UBIC[loc][2] is not None and leer(lineas.get(UBIC[loc][1]), "ishclne") is not None:
                    lineas.get(UBIC[loc][1]).SetAttribute("ishclne", 0)
                if rc_inc or rc_sim or not t or t[-1] < t_f + CICLOS_DESPUES * T_CICLO:
                    raise RuntimeError("la simulacion no llego al final (ComInc %s, ComSim %s)" % (rc_inc, rc_sim))
                n0 = int(round(CICLOS_ANTES * N_CICLO))
                n1 = int(round(CICLOS_DESPUES * N_CICLO))
                filas = []
                for n in range(-n0, n1):
                    tk = t_f + n * T_CICLO / N_CICLO
                    filas.append([n / float(N_CICLO)] + [interp(t, s[c], tk) if s[c] else float("nan") for c in COLS])
                with io.open(f_csv, "w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    w.writerow(["t_ciclos"] + COLS)
                    for fila in filas:
                        w.writerow(["%.6g" % x for x in fila])
                ic = [COLS.index("Iw_%s" % f_) + 1 for f_ in "abc"]
                mm = metricas([f[ic[0]] / I_BASE for f in filas], [f[ic[1]] / I_BASE for f in filas],
                              [f[ic[2]] / I_BASE for f in filas], n0)
                ds = leer_ds3(ruta_txt)
                md = metricas(ds[0], ds[1], ds[2], int(round(float(r["t_evento_ms"]) * 7.68)))
                er = errores_seq(mm, md)
                on = [a for a, b in zip(t, s["bypass"] or []) if b is not None and b > 0.5]
                mI1, bI1 = sum(mm["I1"]) / 6, sum(md["I1"]) / 6
                mI2, bI2 = sum(mm["I2"]) / 6, sum(md["I2"]) / 6
                fila_idx = {"variante": nv, "id": idc, "viento_ms": VIENTO, "ubicacion": loc, "tipo": tipo, "k": k,
                            "t_falla_s": "%.6f" % t_f, "crowbar_ms": "" if not on else "%.1f-%.1f" % (1000 * (on[0] - t_f), 1000 * (on[-1] - t_f)),
                            "errores_emt": len(errs), "err_I1_pct": "%.1f" % er["I1"], "err_I2_pct": "%.1f" % er["I2"],
                            "err_I0_pct": "%.1f" % er["I0"], "err_pico_pct": "%.1f" % er["pico"],
                            "I1_mod": "%.3f" % mI1, "I1_bera": "%.3f" % bI1, "I2_mod": "%.3f" % mI2, "I2_bera": "%.3f" % bI2,
                            "Iw_pre_kA": "%.4f" % i_pre, "csv": os.path.join(nv, idc + ".csv")}
                with io.open(IDX, "a", newline="", encoding="utf-8") as fh:
                    w = csv.DictWriter(fh, fieldnames=list(fila_idx))
                    if nuevo_idx:
                        w.writeheader()
                        nuevo_idx = False
                    w.writerow(fila_idx)
                n_ok += 1
                resumen.setdefault(nv, []).append((er["I1"], er["I2"], mI2 / bI2 if bI2 > 1e-6 else float("nan")))
                P("  %-9s %-22s crowbar %-11s ; err I1 %3.0f %% I2 %3.0f %% ; I2 mod/Bera %.2f ; emt err %d ; %4.0f s"
                  % (nv, idc, fila_idx["crowbar_ms"] or "no", er["I1"], er["I2"],
                     mI2 / bI2 if bI2 > 1e-6 else float("nan"), len(errs), time.time() - t0))
            except Exception as exc:
                n_err += 1
                P("  %-9s %-22s !! fallo: %s" % (nv, idc, exc))
                for ev in list(creados):
                    if clase(ev) == "EvtShc":
                        try:
                            ev.Delete()
                            creados.remove(ev)
                        except Exception:
                            pass
                for _c, _n, _pct in UBIC.values():
                    _l = lineas.get(_n) if _c == "lin" else None
                    if _l is not None and int(leer(_l, "ishclne", 0) or 0):
                        _l.SetAttribute("ishclne", 0)
except Exception as exc:
    import traceback
    P("")
    P("EXCEPCION: %s" % exc)
    P(traceback.format_exc())
finally:
    restaurar_control()
    for o in creados:
        try:
            o.Delete()
        except Exception:
            pass
    for accion in ((lambda: asm.SetAttribute("pgini", pgini_orig)),
                   (lambda: inc.SetAttribute("p_resvar", res_orig)),
                   (lambda: sim.SetAttribute("tstop", tstop_orig)),
                   (lambda: prot.SetAttribute("params", params_prot_orig))):
        try:
            accion()
        except Exception as exc:
            P("  !! no pude restaurar algo: %s" % exc)
    P("")
    P("RESUMEN DE ESTA CORRIDA (media sobre los casos corridos): err I1 / err I2 / I2 modelo/Bera")
    for nv, l in resumen.items():
        P("  %-10s %5.1f %%  %5.1f %%  %.2f   (%d casos)" % (nv, sum(x[0] for x in l) / len(l), sum(x[1] for x in l) / len(l),
                                                     sum(x[2] for x in l if x[2] == x[2]) / max(1, sum(1 for x in l if x[2] == x[2])), len(l)))
    P("FIN: %d corridas nuevas, %d con problemas, %.0f s." % (n_ok, n_err, time.time() - t0))
    P("Restaurado: pgini %s ; Irot-Ctrl %s ; PQ Control %s"
      % (fmt_n(leer(asm, "pgini")), list(leer(BLOQUES["Irot"][0], "params") or []),
         list(leer(BLOQUES["PQ Control"][0], "params") or [])))
    P("Luego: python analizar_ctrl_dfig.py ; pegame probar_ctrl_dfig_ninebus.txt y analizar_ctrl_dfig.txt")
    _f.close()
