# -*- coding: utf-8 -*-
"""
probar_crowbar_unico_ninebus.py      (py -3.9; PowerFactory CERRADO)

Prueba si UNA sola logica de crowbar (igual para todos los vientos) reproduce
lo que se ve en el dataset de Bera, en vez de fijar tbypass segun el viento:
  - a 9 y 11 m/s Bera muestra el hueco de I1 de ~70 ms en la 3F directa
    (loc 4 y 5) -> su crowbar entra;
  - a 8 m/s no hay hueco -> su crowbar probablemente NO entra (a 8 m/s la
    maquina esta subsincrona y con poca potencia: menos corriente de rotor).
Hipotesis: tbypass = 70 ms para todos y un umbral de disparo MaxIrotor mayor que
el 2,5 pu del template, tal que a 8 m/s no se supere y a 9-11 m/s si.

CORRIDA 1 (30-sep, 08:13; version anterior sin loc 7): ningun umbral unico sirve.
  El pico natural de Irot es MAYOR a 8 m/s (3,5-3,8 pu) que a 9 (3,1-3,4) y 11
  (3,0-3,3): un umbral de corriente no puede dejar fuera el crowbar a 8 m/s y
  dentro a 9-11. Mejor por viento: 8 m/s SIN crowbar (u40: 32 %), 9 y 11 m/s
  con 70 ms (26 y 25 %). Hipotesis fisica: el crowbar de Bera (PSCAD con enlace
  de continua de 7500 uF) se dispara por SOBRETENSION DEL ENLACE DC, que depende
  del sentido de la potencia del rotor: supersincrono (s < 0, 9-22 m/s) el rotor
  entrega potencia al enlace -> sobretension -> crowbar; subsincrono (s > 0,
  8 m/s) el rotor toma potencia del enlace -> no hay sobretension -> no entra.
  El template de PowerFactory no modela el enlace DC; se emula con la variante
  "desliz": crowbar de 70 ms si s < 0 y bloqueado (MaxIrotor 10) si s > 0.

VARIANTES (parametros del bloque "Protection & synch", temporales):
  ref_viento : lo usado hasta ahora (MaxIrotor 2,5; tbypass 20 ms a 8 m/s y
               70 ms a 9-11 m/s)
  desliz  : regla por deslizamiento (ver arriba)
  u15, u20 : tbypass 70 ms para todos; MaxIrotor 1,5 / 2,0 pu
  (1,5 y 2,0: en la 3F de loc 7 la corriente de Bera en CTw cae a 0,1-0,25 x
  prefalla en los ciclos 3-5, como si su crowbar entrara; en el modelo no entra
  y DR2'9 no ve la falla en Z1 como en la Fig. 3d de Ber23)
CASOS: 3F directa en loc 4 y loc 5 a 8, 9 y 11 m/s + 2F-T directa (loc 5 abg)
  a 11 m/s + loc 7 (abcg y ag) a 11 m/s (caso de la Fig. 3 de Ber23). Modelo calibrado (T WF uk 3 %, T2 uk0 156,1 %, MOV); se alinean con
  el dataset y se comparan en CTw como antes. Se informa ademas el pico de la
  corriente de rotor (Irot) y si entro el crowbar, para ver el margen del umbral.

SALIDAS: probar_crowbar_unico_ninebus.txt ; crowbar_ninebus\<caso>_<variante>.csv
"""
import sys, os, io, csv, math, bisect, cmath, time

# =============================================================================
CON, RF, K0 = "YD", 0.01, 0
# (etiqueta, MaxIrotor: valor o dict por viento, tbypass: valor o dict por viento)
VARIANTES = [("ref_viento", 2.5, {8: 0.02, 9: 0.07, 11: 0.07}),
             ("desliz", {8: 10.0, 9: 2.5, 11: 2.5}, 0.07),
             ("u15", 1.5, 0.07), ("u20", 2.0, 0.07)]
CASOS = [(8, 4, "abcg"), (8, 5, "abcg"), (9, 4, "abcg"), (9, 5, "abcg"), (11, 4, "abcg"), (11, 5, "abcg"),
         (11, 5, "abg"), (11, 7, "abcg"), (11, 7, "ag")]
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
UBIC = {1: ("bus", "Bus 1 prime", None), 2: ("bus", "Bus T33", None), 3: ("bus", "Bus 2 prime", None),
        4: ("lin", "Line 2'-9", 10.0), 5: ("lin", "Line 2'-9", 50.0), 6: ("bus", "Bus 9C", None),
        7: ("lin", "Line 4-9", 50.0), 8: ("lin", "Line 8-9", 50.0)}
TIPOS = {"abcg": (0, None), "abc": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2),
         "abg": (3, 0), "bcg": (3, 1), "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}

DIR = os.path.dirname(os.path.abspath(__file__))
DIR_OUT = os.path.join(DIR, "crowbar_ninebus")
os.makedirs(DIR_OUT, exist_ok=True)
_f = io.open(os.path.join(DIR, "probar_crowbar_unico_ninebus.txt"), "w", encoding="utf-8")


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
P("PRUEBA DE CROWBAR UNICO (%s)" % time.strftime("%Y-%m-%d %H:%M"))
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
    if nombre(e).startswith("BERA_"):
        P("  borro evento sobrante de una corrida anterior: %s" % nombre(e))
        e.Delete()
for o in list(caso.GetContents("*.ElmRes") or []):
    if nombre(o).startswith("Res_fallas_bera"):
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
    abortar("el bloque '%s' no tiene MaxIrotor (tiene %s)" % (nombre(prot), nombres_prot))
i_mx = nombres_prot.index("MaxIrotor")
P("  MaxIrotor actual = %s pu" % params_prot_orig[i_mx])


def poner_crowbar(maxirot, tb):
    lst = list(params_prot_orig)
    lst[i_mx], lst[i_tb] = maxirot, tb
    prot.SetAttribute("params", lst)
    leido = list(leer(prot, "params") or [])
    if not (iguales(leido[i_mx], maxirot) and iguales(leido[i_tb], tb)):
        raise RuntimeError("no quedaron MaxIrotor/tbypass: %s / %s" % (leido[i_mx], leido[i_tb]))
    return leido[i_mx], leido[i_tb]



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
res = caso.CreateObject("ElmRes", "Res_fallas_bera")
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


def crear_falla(loc, tipo, rf, t_f):
    clase_obj, nom, pct = UBIC[loc]
    obj = terms.get(nom) if clase_obj == "bus" else lineas.get(nom)
    if obj is None:
        raise RuntimeError("no encontre %s para loc %d" % (nom, loc))
    i_shc, fases = TIPOS[tipo]
    e = evtfold.CreateObject("EvtShc", "BERA_SC")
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
    d = evtfold.CreateObject("EvtShc", "BERA_CLR")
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



# ------------------------------------------------------------- casos
FRACCION_V = FRACCION
fase_ref = {}
filas_res = []
t0 = time.time()


def correr_uno(v, loc, tipo, etq, mx, tb):
    idc = "v%02d_loc%d_%s" % (v, loc, tipo)
    r = buscar_ds(v, loc, tipo, CON, RF, K0)
    if r is None:
        P("  %-18s !! sin caso en el dataset" % idc)
        return
    asm.SetAttribute("pgini", round(FRACCION_V[v] * PGINI_NOM, 4))
    mx_l, tb_l = poner_crowbar(mx, tb)
    phi_ds, ruta_txt = fase_dataset(r)
    if v not in fase_ref:
        correr(T_REF)
        s = series()
        fase_ref[v] = fase_ciclo(s["t"], s["Iw_a"], T_REF, T_CICLO)[0]
    t_f = T_REF + ((phi_ds - fase_ref[v]) % (2 * math.pi)) / (2 * math.pi * F)
    evs, donde, acept = crear_falla(loc, tipo, RF, t_f)
    rc_inc, rc_sim, errs = correr(t_f + CICLOS_DESPUES * T_CICLO + 0.002)
    s = series()
    t = s["t"]
    for ev in evs:
        ev.Delete()
        creados.remove(ev)
    if UBIC[loc][2] is not None and leer(lineas.get(UBIC[loc][1]), "ishclne") is not None:
        lineas.get(UBIC[loc][1]).SetAttribute("ishclne", 0)
    n0 = int(round(CICLOS_ANTES * N_CICLO))
    n1 = int(round(CICLOS_DESPUES * N_CICLO))
    filas = []
    for n in range(-n0, n1):
        tk = t_f + n * T_CICLO / N_CICLO
        filas.append([n / float(N_CICLO)] + [interp(t, s[c], tk) if s[c] else float("nan") for c in COLS])
    with io.open(os.path.join(DIR_OUT, "%s_%s.csv" % (idc, etq)), "w", newline="", encoding="utf-8") as fh:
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
    irot = max(x for a, x in zip(t, s["Irot"]) if t_f <= a <= t_f + CICLOS_FALLA * T_CICLO) if s["Irot"] else float("nan")
    cb = "no" if not on else "%.1f-%.1f ms" % (1000 * (on[0] - t_f), 1000 * (on[-1] - t_f))
    P("  %-18s MaxIrot %.1f tb %2.0f ms | Irot max %.2f pu | crowbar %-15s | I1 %s" % (
        idc, mx_l, 1000 * tb_l, irot, cb, " ".join("%.2f/%.2f" % (a, b) for a, b in zip(mm["I1"], md["I1"]))))
    P("  %-18s err I1 %3.0f %% I2 %3.0f %% pico %+4.0f %% ; emt err %d ; %4.0f s"
      % ("", er["I1"], er["I2"], er["pico"], len(errs), time.time() - t0))
    filas_res.append((etq, v, loc, tipo, er, irot, bool(on)))


try:
    P("  (columnas I1: modelo/Bera por ciclo 1-6, en I1 de prefalla)")
    for (etq, mx, tb_def) in VARIANTES:
        P("")
        P("=" * 78)
        P("VARIANTE %s: MaxIrotor %s pu ; tbypass %s" % (etq, mx, tb_def))
        for (v, loc, tipo) in CASOS:
            tb = tb_def.get(v, 0.07) if isinstance(tb_def, dict) else tb_def
            mxv = mx.get(v, 2.5) if isinstance(mx, dict) else mx
            try:
                correr_uno(v, loc, tipo, etq, mxv, tb)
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
    P("RESUMEN: error medio (I1 + I2)/2 en % por viento; crowbar entro? (s/n por caso)")
    P("%-11s %14s %14s %14s %10s" % ("variante", "8 m/s", "9 m/s", "11 m/s", "promedio"))
    for (etq, _, _) in VARIANTES:
        celdas, tot = [], []
        for v in (8, 9, 11):
            xs = [((er["I1"] + er["I2"]) / 2.0, on) for (e_, vv, l_, t_, er, ir, on) in filas_res if e_ == etq and vv == v]
            if xs:
                m = sum(x[0] for x in xs) / len(xs)
                tot += [x[0] for x in xs]
                celdas.append("%5.1f %s" % (m, "".join("s" if x[1] else "n" for x in xs)))
            else:
                celdas.append("-")
        P("%-11s %14s %14s %14s %10s" % (etq, celdas[0], celdas[1], celdas[2],
                                          ("%.1f" % (sum(tot) / len(tot))) if tot else "-"))
    P("Casos de loc 7 (11 m/s), I1 por ciclo en la tabla de arriba; los CSV quedan en crowbar_ninebus\\")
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
    for accion in ((lambda: asm.SetAttribute("pgini", pgini_orig)),
                   (lambda: inc.SetAttribute("p_resvar", res_orig)),
                   (lambda: sim.SetAttribute("tstop", tstop_orig)),
                   (lambda: prot.SetAttribute("params", params_prot_orig))):
        try:
            accion()
        except Exception as exc:
            P("  !! no pude restaurar algo: %s" % exc)
    lp = list(leer(prot, "params") or [])
    P("")
    P("FIN (%.0f s). Restaurado: pgini %s ; MaxIrotor %s ; tbypass %s" % (
        time.time() - t0, fmt_n(leer(asm, "pgini")), lp[i_mx], lp[i_tb]))
    P("Pegame probar_crowbar_unico_ninebus.txt.")
    _f.close()