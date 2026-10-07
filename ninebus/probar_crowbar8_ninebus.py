# -*- coding: utf-8 -*-
"""
probar_crowbar8_ninebus.py      (py -3.9 ; PowerFactory CERRADO)

CROWBAR A 8 m/s. Diagnostico del 6-oct (claude/HALLAZGO_impredecibilidad_DFIG_crowbar_8ms_2026-10-06.md):
en el dataset de Bera, a 8 m/s (s = +0,2) la corriente en CTw trae una componente grande a la
velocidad del rotor, (1 - s) f0 = 0,77-0,78 f0 (2-4,6 veces la prefalla, decae lento), en TODAS
las ubicaciones, tambien las remotas (loc 7, loc 8): su DFIG se comporta como maquina de induccion
con el rotor en corto (crowbar) durante la falla. Es el mecanismo que Ber23 (Fig. 2-3), Yan25 y
Sha25 dan como causa de trayectorias de impedancia erraticas. En nuestro modelo la regla del
30-sep BLOQUEA el crowbar a 8 m/s (se calibro con |I1| de la DFT de un ciclo, que no separa una
componente de 0,78 f0 de la fundamental) y la componente no aparece.

QUE HACE
  A 8 m/s (YD, Rf 0,01, k = 0, alineado en fase con el dataset como el piloto) corre las VARIANTES
  del crowbar del DFIG (MaxIrotor = umbral de corriente de rotor en pu ; tbypass = duracion en s):
     regla     10,0 / 0,07   la actual (bloqueado a 8 m/s)
     u25_t15   2,5 / 0,15    umbral del template, crowbar toda la falla (6 ciclos = 0,12 s)
     u15_t15   1,5 / 0,15    umbral bajo: proxy del disparo por limite de tension del convertidor (Sha25)
     u10_t15   1,0 / 0,15
     u15_t30   1,5 / 0,30    duracion mas alla del despeje
  en loc 4, 5 (Line 2'-9), 7 (Line 4-9) y 8 (Line 8-9) x abcg, bc, ag (los que existan en el dataset).
  Informa por caso: errores I1/I2 por ciclo contra Bera (metrica de siempre), rizo de |I1|, Irot
  maximo y ventana del crowbar. La comparacion que decide (frecuencia, amplitud y decaimiento de la
  componente a (1 - s) f0 contra Bera) la hace despues comparar_crowbar8.py (python normal, numpy).

TODO ES TEMPORAL: se restauran MaxIrotor, tbypass y pgini. Respaldo en respaldo_crowbar8.json; si la
corrida se corta, pon RESTAURAR = True y correlo una vez. DRY_RUN = True: solo lee y muestra.

SALIDAS (junto al script)
  probar_crowbar8_ninebus.txt                 reporte
  crowbar8_ninebus\\<caso>_<variante>.csv      mismas columnas que el piloto
  crowbar8_ninebus\\indice_crowbar8.csv        una fila por caso y variante
  Despues: python comparar_crowbar8.py  -> crowbar8_ninebus\\comparar_crowbar8.txt y figuras
"""
import sys, os, io, csv, math, bisect, cmath, time, json

# =============================================================================
DRY_RUN = False                     # 1.a vez: solo lee y muestra; despues False
RESTAURAR = False
VIENTO = 8
VARIANTES = [("regla", 10.0, 0.07), ("u25_t15", 2.5, 0.15), ("u15_t15", 1.5, 0.15),
             ("u10_t15", 1.0, 0.15), ("u15_t30", 1.5, 0.30)]
CASOS = [(VIENTO, loc, tipo) for loc in (4, 5, 7, 8) for tipo in ("abcg", "bc", "ag")]
CON, RF, K0 = "YD", 0.01, 0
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
T_REF = 0.30
CICLOS_FALLA = 6
CICLOS_ANTES, CICLOS_DESPUES = 6.0, 7.8
N_CICLO = 128
UBIC = {4: ("lin", "Line 2'-9", 10.0), 5: ("lin", "Line 2'-9", 50.0), 7: ("lin", "Line 4-9", 50.0),
        8: ("lin", "Line 8-9", 50.0)}
UBIC_REF = {4: "Bus 2 prime", 5: "Bus 2 prime", 7: "Bus 9C", 8: "Bus 9"}   # el % se mide desde esta barra
TIPOS = {"abcg": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2),
         "abg": (3, 0), "bcg": (3, 1), "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}

DIR = os.path.dirname(os.path.abspath(__file__))
DIR_OUT = os.path.join(DIR, "crowbar8_ninebus")
RESPALDO = os.path.join(DIR, "respaldo_crowbar8.json")
os.makedirs(DIR_OUT, exist_ok=True)
_f = io.open(os.path.join(DIR, "probar_crowbar8_ninebus.txt"), "w", encoding="utf-8")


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


# ======================================================================= metricas (python puro)
A_ = cmath.exp(2j * math.pi / 3)
E_ = [cmath.exp(-2j * math.pi * j / 128) for j in range(128)]


def fasor1(x, fin):
    s = 0j
    for j in range(128):
        s += x[fin - 128 + j] * E_[j]
    return s * math.sqrt(2) / 128           # eficaz


def fasores(ia, ib, ic, fin):
    """|I1|, |I2|, |I0| del ciclo de 128 muestras que termina en fin (excluido)"""
    f = [fasor1(x, fin) for x in (ia, ib, ic)]
    return (abs(f[0] + A_ * f[1] + A_ * A_ * f[2]) / 3, abs(f[0] + A_ * A_ * f[1] + A_ * f[2]) / 3,
            abs(f[0] + f[1] + f[2]) / 3)


def metricas(ia, ib, ic, e):
    """e = indice de la muestra de falla. I1/I2/I0 por ciclo 1..6 en I1 de prefalla y pico"""
    pre = fasores(ia, ib, ic, e)[0]
    out = {"I1": [], "I2": [], "I0": []}
    for c in range(1, 7):
        s = fasores(ia, ib, ic, e + 128 * c)
        for k, n in enumerate(("I1", "I2", "I0")):
            out[n].append(s[k] / pre)
    pk_pre = max(abs(x) for x in ia[e - 128:e] + ib[e - 128:e] + ic[e - 128:e])
    out["pico"] = max(abs(x) for x in ia[e:e + 128] + ib[e:e + 128] + ic[e:e + 128]) / pk_pre
    return out


def errores_seq(mm, md):
    err = {}
    for n in ("I1", "I2", "I0"):
        d = sum(md[n]) / 6.0
        err[n] = 100.0 * sum(abs(a - b) for a, b in zip(mm[n], md[n])) / 6.0 / max(d, 0.5)
    err["pico"] = 100.0 * (mm["pico"] - md["pico"]) / md["pico"]
    return err


def latido(ia, ib, ic, e, c0=1.5, c1=6.0, paso=8):
    """|I1| e |I2| (en I1 de prefalla) con DFT deslizante entre c0 y c1 ciclos desde la falla:
    rizo (max - min)/media y frecuencia dominante de la oscilacion de |I1| (en f0, 0,15-0,85)"""
    pre = fasores(ia, ib, ic, e)[0]
    t, s1, s2 = [], [], []
    for fin in range(e + int(c0 * 128), e + int(c1 * 128) + 1, paso):
        a, b, _ = fasores(ia, ib, ic, fin)
        t.append((fin - e) / 128.0)
        s1.append(a / pre)
        s2.append(b / pre)
    out = {}
    for n, s in (("I1", s1), ("I2", s2)):
        m = sum(s) / len(s)
        out["rizo_" + n] = (max(s) - min(s)) / m if m > 0.1 else float("nan")   # sin sentido si |I| ~ 0 (I2 en 3F)
        out["media_" + n] = m
    # frecuencia del latido de |I1| (serie sin tendencia lineal)
    n = len(t)
    tm, ym = sum(t) / n, sum(s1) / n
    sxx = sum((x - tm) ** 2 for x in t)
    b_ = sum((x - tm) * (y - ym) for x, y in zip(t, s1)) / sxx if sxx > 0 else 0.0
    r = [y - ym - b_ * (x - tm) for x, y in zip(t, s1)]
    mejor, fb = -1.0, float("nan")
    for k in range(15, 86):
        f_ = k / 100.0
        a = abs(sum(y * cmath.exp(-2j * math.pi * f_ * x) for x, y in zip(t, r)))
        if a > mejor:
            mejor, fb = a, f_
    out["f_latido"] = fb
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


def fase_ciclo(t, y, t_fin, periodo, n=128):
    s = 0j
    for k in range(n):
        tk = t_fin - periodo + k * periodo / n
        s += interp(t, y, tk) * cmath.exp(-2j * math.pi * k / n)
    return cmath.phase(s), abs(s) * math.sqrt(2) / n



# ======================================================================= PowerFactory
P("=" * 78)
P("CROWBAR A %d m/s (%s)%s%s" % (VIENTO, time.strftime("%Y-%m-%d %H:%M"), "  [DRY_RUN]" if DRY_RUN else "",
                                "  [RESTAURAR]" if RESTAURAR else ""))
P("=" * 78)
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


def lista(x):
    if x is None:
        return []
    if isinstance(x, (list, tuple)):
        return [float(v) for v in x]
    return [float(x)]


def iguales(a, b):
    try:
        return abs(float(a) - float(b)) <= 1e-3 * max(1.0, abs(float(a)))
    except Exception:
        return str(a) == str(b)


if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar '%s'" % PROYECTO)
caso = app.GetActiveStudyCase()
inc = app.GetFromStudyCase("ComInc")
sim = app.GetFromStudyCase("ComSim")
ldf = app.GetFromStudyCase("ComLdf")
evtfold = leer(inc, "p_event")
asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
comp = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
             if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)
if asm is None or comp is None:
    abortar("no encontre el DFIG o su composite")


def bloque(clave):
    return next((d for d in (leer(comp, "pelm") or [])
                 if d is not None and clase(d) == "ElmDsl" and clave.lower() in nombre(d).lower()), None)


prot = bloque("Protection")
if prot is None:
    abortar("no encontre el bloque de proteccion (crowbar) del DFIG")
params_prot_orig = list(leer(prot, "params") or [])
_sp = leer(leer(prot, "typ_id"), "sParams")
_sp = _sp if isinstance(_sp, str) else ",".join(map(str, _sp or []))
nombres_prot = [x.strip() for x in _sp.split(",") if x.strip()]
if "tbypass" not in nombres_prot or "MaxIrotor" not in nombres_prot:
    abortar("el bloque '%s' no tiene tbypass/MaxIrotor (tiene %s)" % (nombre(prot), nombres_prot))
i_tb, i_mx = nombres_prot.index("tbypass"), nombres_prot.index("MaxIrotor")


def poner_crowbar(mx, tb):
    lst = list(params_prot_orig)
    lst[i_mx], lst[i_tb] = mx, tb
    prot.SetAttribute("params", lst)
    ld = list(leer(prot, "params") or [])
    if not (iguales(ld[i_mx], mx) and iguales(ld[i_tb], tb)):
        raise RuntimeError("no quedaron MaxIrotor/tbypass: %s / %s" % (ld[i_mx], ld[i_tb]))
    return ld[i_mx], ld[i_tb]


if RESTAURAR:
    if not os.path.isfile(RESPALDO):
        abortar("no hay %s: nada que restaurar" % RESPALDO)
    with io.open(RESPALDO, encoding="utf-8") as fh:
        resp = json.load(fh)
    prot.SetAttribute("params", resp["prot_params"])
    if resp.get("pgini") is not None:
        asm.SetAttribute("pgini", resp["pgini"])
    lp = list(leer(prot, "params") or [])
    P("  restaurado: MaxIrotor %s ; tbypass %s ; pgini %s" % (lp[i_mx], lp[i_tb], fmt_n(leer(asm, "pgini"))))
    os.replace(RESPALDO, RESPALDO + ".usado")
    P("  respaldo renombrado a respaldo_crowbar8.json.usado")
    _f.close()
    sys.exit(0)

if os.path.isfile(RESPALDO):
    abortar("existe respaldo_crowbar8.json de una corrida que no termino: pon RESTAURAR = True, corre una vez y "
            "vuelve a ponerlo en False")

P("  crowbar del template: bloque '%s' ; MaxIrotor %s pu ; tbypass %s s"
  % (nombre(prot), params_prot_orig[i_mx], params_prot_orig[i_tb]))
for etq, mx, tb in VARIANTES:
    P("  variante %-8s: MaxIrotor %4.1f pu ; tbypass %.2f s" % (etq, mx, tb))
if str(leer(inc, "iopt_sim")) != "ins":
    abortar("ComInc no esta en EMT")
for e in list(evtfold.GetContents() or []):
    if nombre(e).startswith("CB8_"):
        P("  borro evento sobrante de una corrida anterior: %s" % nombre(e))
        if not DRY_RUN:
            e.Delete()
for o in list(caso.GetContents("*.ElmRes") or []):
    if nombre(o).startswith("Res_cb8"):
        P("  borro resultado sobrante de una corrida anterior: %s" % nombre(o))
        if not DRY_RUN:
            o.Delete()


def es_evento_del_dfig(e):
    if clase(e) != "EvtParam":
        return False
    tgt = leer(e, "p_target")
    ok_tgt = tgt is not None and (ruta(tgt) == ruta(asm) or any(
        x is not None and ruta(x) == ruta(tgt) for x in (leer(comp, "pelm") or [])))
    return ok_tgt or "crow" in nombre(e).lower()


activos = [e for e in (evtfold.GetContents() or []) if not int(leer(e, "outserv", 0) or 0)]
activos = [e for e in activos if not es_evento_del_dfig(e) and not nombre(e).startswith("CB8_")]
if activos:
    abortar("el caso tiene eventos activos que no son de este script: %s ; ponlos fuera de servicio"
            % ", ".join("%s (%s)" % (nombre(e), clase(e)) for e in activos))
terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
lineas = {nombre(l): l for l in (app.GetCalcRelevantObjects("*.ElmLne") or [])}
for _c, _n, _pct in UBIC.values():
    _l = lineas.get(_n) if _c == "lin" else None
    if _l is not None and int(leer(_l, "ishclne", 0) or 0):
        P("  %s tenia ishclne = 1 (resto de una corrida anterior): se pone en 0" % _n)
        if not DRY_RUN:
            _l.SetAttribute("ishclne", 0)
g2 = next((g for g in (app.GetCalcRelevantObjects("*.ElmSym") or []) if nombre(g) == "G2"), None)
P("  G2 en servicio: %s" % (g2 is not None and not int(leer(g2, "outserv", 0) or 0)))
trafos = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
for el, esperado in (("T WF", TIPO_T_CAL), ("T2", TIPO_T2_CAL)):
    ty = leer(trafos.get(el), "typ_id")
    P("  %s: tipo '%s'" % (el, nombre(ty)))
    if nombre(ty) != esperado:
        abortar("%s no tiene el tipo calibrado '%s'" % (el, esperado))
pgini_orig = leer(asm, "pgini")

# --- dataset
if not os.path.isfile(ETIQUETAS):
    abortar("no encontre %s" % ETIQUETAS)
filas_ds = []
with io.open(ETIQUETAS, encoding="utf-8-sig") as fh:
    for r in csv.DictReader(fh):
        if r.get("conjunto") == "limpio" and r.get("clase") == "falla" and r.get("excluir") in ("False", "false", "0", ""):
            filas_ds.append(r)


def buscar_ds(v, loc, tipo):
    for r in filas_ds:
        try:
            if (float(r["viento_ms"]) == v and int(float(r["ubicacion"])) == loc and r["tipo"] == tipo
                    and r["conexion"] == CON and abs(float(r["rf_ohm"]) - RF) < 1e-6 and int(float(r["k"])) == K0):
                return r
        except Exception:
            continue
    return None


faltan = [c for c in CASOS if buscar_ds(*c) is None]
if faltan:
    P("  sin caso limpio en el dataset (se omiten): %s" % ", ".join("loc%d %s" % (l, t) for _, l, t in faltan))
CASOS = [c for c in CASOS if c not in faltan]
P("  casos: %s ; %d variantes -> %d corridas (~%d min)"
  % (", ".join("loc%d %s" % (l, t) for _, l, t in CASOS), len(VARIANTES), len(CASOS) * len(VARIANTES),
     round(len(CASOS) * len(VARIANTES) * 15 / 60.0)))
if DRY_RUN:
    P("")
    P("DRY_RUN: no se toco nada. Pon DRY_RUN = False para correr.")
    _f.close()
    sys.exit(0)

with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    json.dump({"pgini": pgini_orig, "prot_ruta": ruta(prot), "prot_params": params_prot_orig,
               "fecha": time.strftime("%Y-%m-%d %H:%M")}, fh, indent=1)
P("  respaldo: %s" % RESPALDO)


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
res = caso.CreateObject("ElmRes", "Res_cb8")
creados.append(res)
for _, o, v in VARS:
    if o is not None:
        try:
            res.AddVariable(o, v)
        except Exception as exc:
            P("  !! no pude registrar %s de %s: %s" % (v, nombre(o), exc))
res_orig, tstop_orig = leer(inc, "p_resvar"), leer(sim, "tstop")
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


def crear_falla(loc, tipo, t_f):
    clase_obj, nom, pct = UBIC[loc]
    obj = terms.get(nom) if clase_obj == "bus" else lineas.get(nom)
    if obj is None:
        raise RuntimeError("no encontre %s para loc %d" % (nom, loc))
    if pct is not None and loc in UBIC_REF and nombre(terminal_de(leer(obj, "bus1"))) != UBIC_REF[loc]:
        pct = 100.0 - pct                       # PowerFactory mide el % desde bus1
    i_shc, fases = TIPOS[tipo]
    e = evtfold.CreateObject("EvtShc", "CB8_SC")
    creados.append(e)
    e.SetAttribute("p_target", obj)
    e.SetAttribute("time", t_f)
    e.SetAttribute("i_shc", i_shc)
    e.SetAttribute("R_f", RF)
    e.SetAttribute("X_f", 0.0)
    if fases is not None:
        for a in ("i_pspgf", "i_p2psc", "i_p2pgf"):
            if leer(e, a) is not None:
                try:
                    e.SetAttribute(a, fases)
                except Exception:
                    pass
    if pct is not None:
        for o, a in ((e, "shcLocation"), (e, "i_loc"), (obj, "fshcloc")):
            if leer(o, a) is not None:
                try:
                    o.SetAttribute(a, pct)
                except Exception:
                    pass
        if leer(obj, "ishclne") is not None:
            obj.SetAttribute("ishclne", 1)
    d = evtfold.CreateObject("EvtShc", "CB8_CLR")
    creados.append(d)
    d.SetAttribute("p_target", obj)
    d.SetAttribute("time", t_f + CICLOS_FALLA * T_CICLO)
    d.SetAttribute("i_shc", 4)
    return (e, d)


fase_ref = {}
bera = {}
filas_idx = []
t0 = time.time()
CAMPOS_IDX = ["id", "variante", "maxirotor", "tbypass", "viento_ms", "ubicacion", "tipo", "csv", "archivo_bera",
              "t_evento_ms_bera", "err_I1", "err_I2", "err_I0", "err_pico", "rizo_I1_mod", "rizo_I1_bera",
              "irot_max_pu", "crowbar", "errores_emt"]


def datos_bera(v, loc, tipo):
    if (v, loc, tipo) in bera:
        return bera[(v, loc, tipo)]
    r = buscar_ds(v, loc, tipo)
    ruta_txt = os.path.join(RAIZ_DATASET, r["ruta_original"])
    ds = leer_ds3(ruta_txt)
    e = int(round(float(r["t_evento_ms"]) * 7.68))
    s = 0j
    for n in range(128):
        s += ds[0][e - 128 + n] * cmath.exp(-2j * math.pi * n / 128)
    bera[(v, loc, tipo)] = (metricas(ds[0], ds[1], ds[2], e), latido(ds[0], ds[1], ds[2], e), cmath.phase(s),
                            r["ruta_original"], r["t_evento_ms"])
    return bera[(v, loc, tipo)]


def correr_uno(v, loc, tipo, etq, mx, tb):
    idc = "v%02d_loc%d_%s" % (v, loc, tipo)
    md, ld_, phi_ds, arch, tev = datos_bera(v, loc, tipo)
    asm.SetAttribute("pgini", round(FRACCION[v] * PGINI_NOM, 4))
    if v not in fase_ref:
        correr(T_REF)
        s = series()
        fase_ref[v] = fase_ciclo(s["t"], s["Iw_a"], T_REF, T_CICLO)[0]
    t_f = T_REF + ((phi_ds - fase_ref[v]) % (2 * math.pi)) / (2 * math.pi * F)
    evs = crear_falla(loc, tipo, t_f)
    rc_inc, rc_sim, errs = correr(t_f + CICLOS_DESPUES * T_CICLO + 0.002)
    s = series()
    t = s["t"]
    for ev in evs:
        ev.Delete()
        creados.remove(ev)
    if UBIC[loc][2] is not None and leer(lineas.get(UBIC[loc][1]), "ishclne") is not None:
        lineas.get(UBIC[loc][1]).SetAttribute("ishclne", 0)
    if not t or t[-1] < t_f + CICLOS_DESPUES * T_CICLO - 1e-3:
        raise RuntimeError("simulacion incompleta (ComInc %s ComSim %s ; t final %s)" % (rc_inc, rc_sim, t[-1] if t else "-"))
    n0 = int(round(CICLOS_ANTES * N_CICLO))
    n1 = int(round(CICLOS_DESPUES * N_CICLO))
    filas = []
    for n in range(-n0, n1):
        tk = t_f + n * T_CICLO / N_CICLO
        filas.append([n / float(N_CICLO)] + [interp(t, s[c], tk) if s[c] else float("nan") for c in COLS])
    nom_csv = "%s_%s.csv" % (idc, etq)
    with io.open(os.path.join(DIR_OUT, nom_csv), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t_ciclos"] + COLS)
        for fila in filas:
            w.writerow(["%.6g" % x for x in fila])
    col = {c: [f[COLS.index(c) + 1] for f in filas] for c in COLS}
    ia, ib, ic = ([x / I_BASE for x in col["Iw_%s" % f_]] for f_ in "abc")
    mm = metricas(ia, ib, ic, n0)
    lm = latido(ia, ib, ic, n0)
    er = errores_seq(mm, md)
    irot = max(x for a, x in zip(t, s["Irot"]) if t_f <= a <= t_f + CICLOS_FALLA * T_CICLO) if s["Irot"] else float("nan")
    on = [a for a, b in zip(t, s["bypass"] or []) if b is not None and b > 0.5]
    cb = "no" if not on else "%.0f-%.0f ms" % (1000 * (on[0] - t_f), 1000 * (on[-1] - t_f))
    P("  %-15s err I1 %3.0f I2 %3.0f I0 %3.0f pico %+4.0f %% | rizo |I1| %.2f (Bera %.2f) | Irot max %.2f pu | "
      "crowbar %-12s | emt err %d | %4.0f s"
      % (idc, er["I1"], er["I2"], er["I0"], er["pico"], lm["rizo_I1"], ld_["rizo_I1"], irot, cb, len(errs),
         time.time() - t0))
    filas_idx.append({"id": idc, "variante": etq, "maxirotor": mx, "tbypass": tb, "viento_ms": v, "ubicacion": loc,
                      "tipo": tipo, "csv": nom_csv, "archivo_bera": arch, "t_evento_ms_bera": tev,
                      "err_I1": round(er["I1"], 1), "err_I2": round(er["I2"], 1), "err_I0": round(er["I0"], 1),
                      "err_pico": round(er["pico"], 1), "rizo_I1_mod": round(lm["rizo_I1"], 3),
                      "rizo_I1_bera": round(ld_["rizo_I1"], 3), "irot_max_pu": round(irot, 3), "crowbar": cb,
                      "errores_emt": len(errs)})
    with io.open(os.path.join(DIR_OUT, "indice_crowbar8.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS_IDX)
        w.writeheader()
        for x in filas_idx:
            w.writerow(x)


def media(xs):
    xs = [x for x in xs if x == x]
    return sum(xs) / len(xs) if xs else float("nan")


try:
    P("  (rizo = (max - min)/media de |I1| entre 1,5 y 6 ciclos ; Irot max durante la falla)")
    for etq, mx, tb in VARIANTES:
        P("")
        P("=" * 78)
        P("VARIANTE %s (MaxIrotor %.1f pu ; tbypass %.2f s)" % (etq, mx, tb))
        try:
            poner_crowbar(mx, tb)
        except Exception as exc:
            P("  !! variante omitida: %s" % exc)
            continue
        for (v, loc, tipo) in CASOS:
            try:
                correr_uno(v, loc, tipo, etq, mx, tb)
            except Exception as exc:
                P("  v%02d loc%d %s !! fallo: %s" % (v, loc, tipo, exc))
                for ev in list(creados):
                    if clase(ev) == "EvtShc":
                        try:
                            ev.Delete()
                            creados.remove(ev)
                        except Exception:
                            pass
    P("")
    P("=" * 78)
    P("RESUMEN por variante y ubicacion: err I1 / err I2 (%) ; rizo |I1| modelo / Bera ; casos con crowbar")
    for etq, _, _ in VARIANTES:
        partes = []
        for loc in sorted(set(c[1] for c in CASOS)):
            L = [x for x in filas_idx if x["variante"] == etq and x["ubicacion"] == loc]
            if L:
                partes.append("loc%d %3.0f/%3.0f ; %.2f/%.2f ; %d/%d" % (
                    loc, media([x["err_I1"] for x in L]), media([x["err_I2"] for x in L]),
                    media([x["rizo_I1_mod"] for x in L]), media([x["rizo_I1_bera"] for x in L]),
                    sum(1 for x in L if x["crowbar"] != "no"), len(L)))
        P("  %-8s | %s" % (etq, " | ".join(partes)))
except Exception as exc:
    import traceback
    P("")
    P("EXCEPCION: %s" % exc)
    P(traceback.format_exc())
finally:
    for o in creados:
        try:
            o.Delete()
        except Exception:
            pass
    restaurado = True
    for accion in ((lambda: asm.SetAttribute("pgini", pgini_orig)),
                   (lambda: inc.SetAttribute("p_resvar", res_orig)),
                   (lambda: sim.SetAttribute("tstop", tstop_orig)),
                   (lambda: prot.SetAttribute("params", params_prot_orig))):
        try:
            accion()
        except Exception as exc:
            restaurado = False
            P("  !! no pude restaurar algo: %s" % exc)
    if restaurado and os.path.isfile(RESPALDO):
        os.replace(RESPALDO, RESPALDO + ".usado")
    lp = list(leer(prot, "params") or [])
    P("")
    P("FIN (%.0f s). Restaurado: pgini %s ; MaxIrotor %s ; tbypass %s%s"
      % (time.time() - t0, fmt_n(leer(asm, "pgini")), lp[i_mx], lp[i_tb],
         "" if restaurado else "  -> ALGO NO SE RESTAURO: corre con RESTAURAR = True"))
    P("Siguiente: python comparar_crowbar8.py ; pegame probar_crowbar8_ninebus.txt y crowbar8_ninebus\\comparar_crowbar8.txt")
    _f.close()
