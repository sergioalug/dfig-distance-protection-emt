# -*- coding: utf-8 -*-
"""
fallas_bera_ninebus.py  v9      (py -3.9; PowerFactory CERRADO)

Simula en EMT, en el "Nine-bus System", fallas equivalentes a casos del
dataset de Bera y las compara aqui mismo con el caso del dataset (secuencias
por ciclo). v9 VERIFICA loc 6 y 7 (junto al capacitor serie) con el MOV del
capacitor "C" puesto A MANO en su dialogo (pestana Metal Oxide Varistor):
caracteristica I = 10 kA x (V / 138,5 kV)^30 (nivel de proteccion 2,3 pu de
la tension nominal pico del capacitor con 1 kA: 2,3 x raiz(2) x 1 x 42,58):
   0,001 kA 101,9 kV ; 0,1 kA 118,8 kV ; 1 kA 128,3 kV ; 5 kA 135,3 kV ;
   10 kA 138,5 kV ; interpolacion lineal a tramos. Spark gap sin usar.
Bera no publica los datos del MOV: son valores tipicos.
loc 5 y 8 abcg van como control (no deberian cambiar).

RESULTADO v8 (1-oct): con T WF uk 3 % las fallas del lado de la red quedan
bien (loc 1, 2, 3: I1 1-9 %, I2 3-17 %, pico -5 a +10 %). Lo que queda son
fallas directas dominadas por el DFIG (loc 4 y 5 abcg/ab, loc 8 ab: I1 36-56 %)
= control de Bera, no calibrable con los datos publicados.

RESULTADO v7 (1-oct): 3F en loc 2, I1/pre (Bera 5,09): uk 12 % 3,64 ; 8 % 4,10 ;
5 % 4,52 ; 3 % 4,85 (error I1 4 %, pico -1 %). Interpolando haria falta ~1,5 %,
fisicamente dudoso; parte del faltante es la red algo mas debil en 2' (loc 3
3F da 5,4 vs 5,8). Se adopta uk = uk0 = 3 % (equivalente).

HISTORIA v7:

No toca la red de forma permanente: pgini, tbypass, una COPIA del tipo de T2
(uk0 156,1 %) y COPIAS del tipo de T WF con otro uk; todo se restaura al final.

POR QUE (v6, 1-oct)
-------------------
En las fallas del lado del parque (loc 1 = Bus 1', loc 2 = Bus T33) CTw ve la
corriente que llega de la RED por la linea y por T WF, sin control del DFIG de
por medio. El modelo da ~28 % menos que Bera en la 3F de loc 2 (I1 3,64 vs
5,09 x prefalla). Con Z de la red en 2' (validada en loc 3), eso deja a T WF
de Bera en ~7 ohm a 230 kV (uk ~3 % en 250 MVA) frente a 25 ohm (12 %) del
modelo; el 12 % era un SUPUESTO (Bera no lo publica). La diferencia entre loc 1
y loc 2 (el cable) si coincide con Bera (~13-15 ohm).

QUE HACE v7
-----------
ETAPA A: copias del tipo de T WF con uk = 3, 5 y 8 % (uk0 = uk, misma R) en la
  3F de loc 2 (11 m/s); interpola el uk que iguala I1 de Bera (ciclos 2-6).
  Si el tipo esta en modo x1/r1 en p.u. escribe x1pu (NO uktr, que corrompe el
  tipo); verifica en la copia que uk y uk0 queden como se pidio.
ETAPA B: con ese uk, repite loc 1, 2, 3, 4, 5 y 8 (abcg, ag, ab) para ver que
  mejora el lado del parque sin empeorar lo ya calibrado.
loc 6 y 7 (junto al capacitor) quedan para cuando este el MOV: en loc 6 la
tension en Bus 2' llego a 2,2 pu (resonancia serie del capacitor sin MOV).
"""
import sys, os, io, csv, math, bisect, cmath

# =============================================================================
CON, RF, K = "YD", 0.01, 0                # conexion, Rf y k (punto de onda) del dataset
TIPO_T = {"YD": "TypTr2 T 250MVA 230/33 Dyn11", "YY": None}
TB_VIENTO = {8: 0.02, 9: 0.07, 11: 0.07, 22: 0.07}     # crowbar por viento (s), v3
UK0_T2 = 156.1                                          # uk0 de T2 (%), v4
# (etiqueta, cambios en el bloque "PQ Control" del DFIG)
FRT = [("cal", {})]                                      # PQ Control del template
UK_T_BARRIDO = []                                        # etapa A ya hecha en v7
UK_T_FIJO = 3.0                                          # uk = uk0 de T WF (%), ajuste v7
CASO_AJUSTE_T = (11, 2, "abcg")
CASOS_B = [(11, 6, "abcg"), (11, 6, "ag"), (11, 6, "ab"), (11, 7, "abcg"), (11, 7, "ag"), (11, 7, "ab"),
           (11, 5, "abcg"), (11, 8, "abcg")]
TRAFOS_GEN = ("T1", "T2", "T3")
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
DIR_OUT = os.path.join(DIR, "emt_ninebus")
os.makedirs(DIR_OUT, exist_ok=True)
_f = io.open(os.path.join(DIR, "fallas_bera_ninebus_v9.txt"), "w", encoding="utf-8")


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
P("FALLAS EMT EN EL NINE-BUS EQUIVALENTES A CASOS DE BERA")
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


# --- trafo del parque: tipos a usar por conexion (se verifican ANTES de tocar nada)
tw = next((x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or []) if nombre(x) == "T WF"), None)
if tw is None:
    abortar("no encontre el trafo 'T WF'")
tipo_T_orig = leer(tw, "typ_id")
P("  T WF: tipo actual '%s' (%s%s%s)" % (nombre(tipo_T_orig), leer(tipo_T_orig, "tr2cn_h"),
                                         str(leer(tipo_T_orig, "tr2cn_l")).lower(), fmt_n(leer(tipo_T_orig, "nt2ag"))))
equip = app.GetProjectFolder("equip")
todos_tr2 = list(equip.GetContents("*.TypTr2", 1) or []) if equip is not None else []
ATR_IGUALES = ("strn", "utrn_h", "utrn_l", "frnom", "uktr", "pcutr", "uk0tr", "ur0tr", "curmg", "pfe")
tipos_T = {}
for con in (CON,):
    nomT = TIPO_T.get(con)
    if nomT is None:
        tipos_T[con] = tipo_T_orig
        continue
    cand = [x for x in todos_tr2 if nombre(x) == nomT]
    if len(cand) != 1:
        abortar("conexion %s: esperaba 1 tipo '%s' en la libreria del proyecto y hay %d. Crealo a mano "
                "(copia del tipo de T con HV = D, LV = YN, desfase 11)." % (con, nomT, len(cand)))
    tn = cand[0]
    con_ok = str(leer(tn, "tr2cn_h")) == "D" and str(leer(tn, "tr2cn_l")) == "YN" and fmt_n(leer(tn, "nt2ag")) == "11"
    difs = []
    for a in ATR_IGUALES:
        v0, v1 = leer(tipo_T_orig, a), leer(tn, a)
        if v0 is None and v1 is None:
            continue
        try:
            if abs(float(v0) - float(v1)) > 1e-3 * max(1.0, abs(float(v0))):
                difs.append("%s %s vs %s" % (a, v1, v0))
        except Exception:
            difs.append("%s %s vs %s" % (a, v1, v0))
    P("  tipo para %s: '%s' -> %s%s%s ; uk %.4f %% ; uk0 %s %% ; %s"
      % (con, nomT, leer(tn, "tr2cn_h"), str(leer(tn, "tr2cn_l")).lower(), fmt_n(leer(tn, "nt2ag")),
         float(leer(tn, "uktr", 0) or 0), leer(tn, "uk0tr"),
         "mismos datos que el original" if not difs else "DIFIERE: " + "; ".join(difs)))
    if not con_ok:
        abortar("el tipo '%s' debe ser HV = D, LV = YN, desfase 11" % nomT)
    if difs:
        abortar("el tipo '%s' no tiene los mismos datos que '%s'" % (nomT, nombre(tipo_T_orig)))
    tipos_T[con] = tn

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


# --- bloque PQ Control: inyeccion de corriente reactiva en falla
pq = bloque("PQ Control")
if pq is None:
    abortar("no encontre el bloque 'PQ Control' del DFIG")
params_pq_orig = list(leer(pq, "params") or [])
_sp = leer(leer(pq, "typ_id"), "sParams")
_sp = _sp if isinstance(_sp, str) else ",".join(map(str, _sp or []))
nombres_pq = [x.strip() for x in _sp.split(",") if x.strip()]
for _n in set(k for _, cc in FRT for k in cc):
    if _n not in nombres_pq or nombres_pq.index(_n) >= len(params_pq_orig):
        abortar("el bloque '%s' no tiene el parametro %s (tiene %s)" % (nombre(pq), _n, nombres_pq))
P("  PQ Control '%s': %s" % (nombre(pq), ", ".join(
    "%s = %s" % (n, fmt_n(params_pq_orig[i])) for i, n in enumerate(nombres_pq)
    if n in ("deltaU", "K_deltaU", "i_max", "i_EEG", "Tudelay", "Tbackdelay") and i < len(params_pq_orig))))


def poner_pq(cambios):
    lst = list(params_pq_orig)
    for n, v in cambios.items():
        lst[nombres_pq.index(n)] = v
    pq.SetAttribute("params", lst)
    leido = list(leer(pq, "params") or [])
    for n, v in cambios.items():
        if not iguales(v, leido[nombres_pq.index(n)]):
            raise RuntimeError("PQ Control: %s quedo en %s (esperado %s)" % (n, leido[nombres_pq.index(n)], v))
    return ", ".join("%s = %s" % (n, fmt_n(leido[nombres_pq.index(n)])) for n in ("deltaU", "K_deltaU"))


VARS = [("ia", lin, "m:I:%s:A" % lado), ("ib", lin, "m:I:%s:B" % lado), ("ic", lin, "m:I:%s:C" % lado),
        ("ua", b2p, "m:U:A"), ("ub", b2p, "m:U:B"), ("uc", b2p, "m:U:C"),
        ("bypass", bloque("Protection"), "s:bypass"), ("Irot", bloque("Current Meas"), "s:irot"),
        ("P", asm, "m:Psum:bus1"), ("speed", bloque("Shaft"), "s:speed_gen"), ("U2p_1", b2p, "m:u1")]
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



# --- trafos de los generadores (variantes de secuencia cero)
trafos_gen = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or []) if nombre(x) in TRAFOS_GEN}
if len(trafos_gen) != len(TRAFOS_GEN):
    abortar("no encontre %s (hay %s)" % (TRAFOS_GEN, sorted(trafos_gen)))
for n in TRAFOS_GEN:
    ty = leer(trafos_gen[n], "typ_id")
    P("  %s: tipo '%s' %s%s%s ; uk %s %% ; uk0 %s %% ; ntnum %s"
      % (n, nombre(ty), leer(ty, "tr2cn_h"), str(leer(ty, "tr2cn_l")).lower(), fmt_n(leer(ty, "nt2ag")),
         fmt_n(leer(ty, "uktr")), fmt_n(leer(ty, "uk0tr")), leer(trafos_gen[n], "ntnum")))
copias = []          # tipos creados por el script (se borran al final)
cambiados = []       # (elemento, tipo original)


def copia_tipo(tipo, sufijo, cambios):
    nom = "%s %s" % (nombre(tipo), sufijo)
    for x in list(equip.GetContents("*.TypTr2", 1) or []):
        if nombre(x) == nom:
            raise RuntimeError("ya existe un tipo '%s' (de una corrida anterior?): borralo a mano" % nom)
    try:
        nuevo = equip.AddCopy(tipo, nom)
    except Exception as exc:
        raise RuntimeError("AddCopy('%s', '%s') fallo: %s" % (nombre(tipo), nom, exc))
    if nuevo is None:
        raise RuntimeError("AddCopy devolvio None para '%s'" % nombre(tipo))
    copias.append(nuevo)
    if nombre(nuevo) != nom:
        try:
            nuevo.SetAttribute("loc_name", nom)
        except Exception as exc:
            raise RuntimeError("no pude nombrar la copia '%s': %s" % (nom, exc))
    for a, v in cambios.items():
        try:
            nuevo.SetAttribute(a, v)
        except Exception as exc:
            raise RuntimeError("SetAttribute('%s', %s) en la copia fallo: %s" % (a, v, exc))
    difs = []
    for a in ATR_IGUALES + ("tr2cn_h", "tr2cn_l", "nt2ag"):
        esperado = cambios.get(a, leer(tipo, a))
        if not iguales(esperado, leer(nuevo, a)):
            difs.append("%s = %s (esperado %s)" % (a, leer(nuevo, a), esperado))
    if difs:
        raise RuntimeError("la copia '%s' quedo mal: %s" % (nom, "; ".join(difs)))
    return nuevo


def aplicar_red0(modo):
    """cambia temporalmente el tipo de T2 (copia); modo None, ("uk0_T2", valor %) o "T2_sin_tierra" """
    if modo is None:
        return "sin cambios"
    el = trafos_gen["T2"]
    ty = leer(el, "typ_id")
    if isinstance(modo, tuple) and modo[0] == "uk0_T2":
        cambios = {"uk0tr": float(modo[1])}
        suf = "uk0 %d" % int(round(modo[1]))
    elif modo == "T2_sin_tierra":
        if str(leer(ty, "tr2cn_h")) != "YN":
            raise RuntimeError("T2 tiene AT '%s' (esperaba YN)" % leer(ty, "tr2cn_h"))
        cambios = {"tr2cn_h": "Y"}
        suf = "AT sin tierra"
    else:
        raise RuntimeError("modo de secuencia cero desconocido: %s" % (modo,))
    nt = copia_tipo(ty, suf, cambios)
    cambiados.append((el, ty))
    el.SetAttribute("typ_id", nt)
    return "T2 -> '%s' %s%s%s uk %s %% uk0 %s %% (x %s en paralelo)" % (
        nombre(nt), leer(nt, "tr2cn_h"), str(leer(nt, "tr2cn_l")).lower(), fmt_n(leer(nt, "nt2ag")),
        fmt_n(leer(nt, "uktr")), fmt_n(leer(nt, "uk0tr")), leer(el, "ntnum"))


def copia_T_uk(tipo, uk):
    """copia del tipo de T WF con uk (y uk0) = uk %, misma resistencia"""
    nom = "%s uk %s" % (nombre(tipo), ("%g" % uk).replace(".", "p"))
    for x in list(equip.GetContents("*.TypTr2", 1) or []):
        if nombre(x) == nom:
            raise RuntimeError("ya existe un tipo '%s' (de una corrida anterior?): borralo a mano" % nom)
    nuevo = equip.AddCopy(tipo, nom)
    if nuevo is None:
        raise RuntimeError("AddCopy devolvio None")
    copias.append(nuevo)
    if nombre(nuevo) != nom:
        nuevo.SetAttribute("loc_name", nom)
    info = "i_uk=%s x1pu=%s r1pu=%s uktr=%s pcutr=%s uk0tr=%s" % tuple(
        fmt_n(leer(nuevo, a)) for a in ("i_uk", "x1pu", "r1pu", "uktr", "pcutr", "uk0tr"))
    r1 = leer(nuevo, "r1pu")
    if leer(nuevo, "x1pu") is not None and r1 is not None:
        via = "x1pu"
        nuevo.SetAttribute("x1pu", math.sqrt(max((uk / 100.0) ** 2 - float(r1) ** 2, 1e-6)))
    else:
        via = "uktr"
        nuevo.SetAttribute("uktr", uk)
    try:
        nuevo.SetAttribute("uk0tr", uk)
    except Exception as exc:
        P("    (uk0tr no se pudo escribir: %s)" % exc)
    difs = []
    for a in ("strn", "utrn_h", "utrn_l", "frnom", "tr2cn_h", "tr2cn_l", "nt2ag"):
        if not iguales(leer(tipo, a), leer(nuevo, a)):
            difs.append("%s = %s (original %s)" % (a, leer(nuevo, a), leer(tipo, a)))
    def cerca(x):
        try:
            return abs(float(x) - uk) <= 0.01 * uk
        except Exception:
            return False
    if not cerca(leer(nuevo, "uktr")):
        difs.append("uktr = %s (pedido %s)" % (leer(nuevo, "uktr"), uk))
    if not cerca(leer(nuevo, "uk0tr")):
        difs.append("uk0tr = %s (pedido %s)" % (leer(nuevo, "uk0tr"), uk))
    if difs:
        raise RuntimeError("copia '%s' (via %s) quedo mal: %s. Antes: %s" % (nom, via, "; ".join(difs), info))
    return nuevo, "copia '%s' via %s: uk %s %%, uk0 %s %%, Pcu %s kW" % (
        nom, via, fmt_n(leer(nuevo, "uktr")), fmt_n(leer(nuevo, "uk0tr")), fmt_n(leer(nuevo, "pcutr")))


def poner_T(uk):
    """asigna a T WF una copia con uk (o el tipo calibrado si uk es None)"""
    if uk is None:
        tw.SetAttribute("typ_id", tipos_T[CON])
        return "T WF con su tipo '%s'" % nombre(tipos_T[CON])
    nuevo, txt = copia_T_uk(tipos_T[CON], uk)
    tw.SetAttribute("typ_id", nuevo)
    return txt


def deshacer_red0():
    while cambiados:
        el, ty = cambiados.pop()
        try:
            el.SetAttribute("typ_id", ty)
        except Exception as exc:
            P("  !! no pude devolver el tipo de %s: %s" % (nombre(el), exc))
    while copias:
        c = copias.pop()
        try:
            c.Delete()
        except Exception as exc:
            P("  !! no pude borrar la copia %s: %s" % (nombre(c), exc))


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


resumen = []
filas_err = []
fase_ref = {}


def correr_caso(v, loc, tipo, etq, modo0, tb):
    idc = "v%02d_loc%d_%s_%s" % (v, loc, tipo, CON)
    P("")
    P("-" * 78)
    P("CASO %s  variante %s  (Rf %.2f ohm, k %d)" % (idc, etq, RF, K))
    tb_leido = poner_tbypass(tb)
    r = buscar_ds(v, loc, tipo, CON, RF, K)
    if r is None:
        P("  !! no encontre el caso en el dataset; se omite")
        return None
    phi_ds, ruta_txt = fase_dataset(r)
    P("  dataset: %s (fase de ia al fallar %.1f grados) ; tbypass = %s s"
      % (r["ruta_original"], math.degrees(phi_ds), tb_leido))
    pg = round(FRACCION[v] * PGINI_NOM, 4)
    asm.SetAttribute("pgini", pg)
    if (v, etq) not in fase_ref:
        rc_inc, rc_sim, errs = correr(T_REF)
        s = series()
        phi_m, _ = fase_ciclo(s["t"], s["ia"], T_REF, T_CICLO)
        sp = s["speed"][-1] if s["speed"] else None
        fase_ref[(v, etq)] = phi_m
        ipre = fase_ciclo(s["t"], s["ia"], T_REF, T_CICLO)[1]
        P("  viento %d m/s: pgini %.3f MW/maq ; ComInc %s ; errores %d ; velocidad %.3f pu (s = %.1f %%) ; ia prefalla %.4f kA"
          % (v, pg, rc_inc, len(errs), sp or 0, 100 * (1 - (sp or 0)), ipre))
        for mm_ in errs[:10]:
            P("    " + mm_)
    tau = ((phi_ds - fase_ref[(v, etq)]) % (2 * math.pi)) / (2 * math.pi * F)
    t_f = T_REF + tau
    evs, donde, acept = crear_falla(loc, tipo, RF, t_f)
    t_fin = t_f + CICLOS_DESPUES * T_CICLO + 0.002
    rc_inc, rc_sim, errs = correr(t_fin)
    P("  falla en %s ; t_f %.5f s ; ComInc %s ComSim %s errores %d" % (donde, t_f, rc_inc, rc_sim, len(errs)))
    for mm_ in errs[:10]:
        P("    " + mm_)
    s = series()
    t = s["t"]
    n0 = int(round(CICLOS_ANTES * N_CICLO))
    n1 = int(round(CICLOS_DESPUES * N_CICLO))
    filas = []
    for n in range(-n0, n1):
        tk = t_f + n * T_CICLO / N_CICLO
        fila = [n / float(N_CICLO)]
        for e in ("ia", "ib", "ic"):
            fila.append(interp(t, s[e], tk) if s[e] else "")
        for e in ("ia", "ib", "ic"):
            fila.append(interp(t, s[e], tk) / I_BASE if s[e] else "")
        for e in ("ua", "ub", "uc", "bypass", "Irot", "P", "speed"):
            fila.append(interp(t, s[e], tk) if s[e] else "")
        filas.append(fila)
    f_csv = os.path.join(DIR_OUT, "emt_%s_%s.csv" % (idc, etq))
    with io.open(f_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t_ciclos", "ia_kA", "ib_kA", "ic_kA", "ia_pu", "ib_pu", "ic_pu",
                    "ua_kV", "ub_kV", "uc_kV", "bypass", "Irot_pu", "P_MW", "speed_pu"])
        w.writerows(filas)
    for ev in evs:
        ev.Delete()
        creados.remove(ev)
    if UBIC[loc][2] is not None and leer(lineas.get(UBIC[loc][1]), "ishclne") is not None:
        lineas.get(UBIC[loc][1]).SetAttribute("ishclne", 0)
    mm = metricas([f[4] for f in filas], [f[5] for f in filas], [f[6] for f in filas], n0)
    ds = leer_ds3(ruta_txt)
    md = metricas(ds[0], ds[1], ds[2], int(round(float(r["t_evento_ms"]) * 7.68)))
    er = errores_seq(mm, md)
    on = [a for a, b in zip(t, s["bypass"] or []) if b is not None and b > 0.5]
    u2p = interp(t, s["U2p_1"], t_f + 0.5 * CICLOS_FALLA * T_CICLO) if s["U2p_1"] else None
    P("  U(Bus 2') a mitad de la falla %s pu ; crowbar %s"
      % (("%.3f" % u2p) if u2p is not None else "-",
         "no" if not on else "%.1f-%.1f ms" % (1000 * (on[0] - t_f), 1000 * (on[-1] - t_f))))
    P("  ciclo tras la falla        1     2     3     4     5     6   (en |I1| de prefalla)")
    for n in ("I1", "I2", "I0"):
        P("  %s modelo / Bera  %s" % (n, "  ".join("%5.2f/%-5.2f" % (a, b) for a, b in zip(mm[n], md[n]))))
    P("  pico 1.er ciclo / pico prefalla: modelo %.2f ; Bera %.2f" % (mm["pico"], md["pico"]))
    P("  ERROR medio: I1 %.0f %% ; I2 %.0f %% ; I0 %.0f %% ; pico %+.0f %%"
      % (er["I1"], er["I2"], er["I0"], er["pico"]))
    filas_err.append((etq, tb_leido, v, loc, tipo, er))
    resumen.append([idc, etq, str(modo0 or "base"), tb_leido, v, loc, tipo, CON, RF, K, pg, "%.6f" % t_f,
                    "%.2f" % math.degrees(phi_ds), os.path.basename(f_csv), r["ruta_original"], r["id"],
                    "%.1f" % er["I1"], "%.1f" % er["I2"], "%.1f" % er["I0"], "%.1f" % er["pico"]])
    return mm, md, er


def prom(x):
    return sum(x[1:]) / float(len(x) - 1)          # ciclos 2..6


def correr_seguro(v, loc, tipo, etq):
    try:
        return correr_caso(v, loc, tipo, etq, ("uk0_T2", UK0_T2), TB_VIENTO[v])
    except Exception as exc:
        P("  !! caso v%02d loc %d %s fallo: %s" % (v, loc, tipo, exc))
        for ev in list(creados):
            if clase(ev) == "EvtShc":
                try:
                    ev.Delete()
                    creados.remove(ev)
                except Exception:
                    pass
        return None


try:
    cap = next((c for c in (app.GetCalcRelevantObjects("*.ElmScap") or [])), None)
    if cap is not None:
        P("  capacitor '%s': xcap %s ohm ; atributos MOV leidos: %s" % (nombre(cap), fmt_n(leer(cap, "xcap")), ", ".join(
            "%s=%s" % (a, leer(cap, a)) for a in ("imov", "iMOV", "i_mov", "iusemov", "isparkgap", "ispark")
            if leer(cap, a) is not None) or "(ninguno de los nombres probados)"))
    P("  " + poner_T(None))
    P("  " + aplicar_red0(("uk0_T2", UK0_T2)))
    poner_pq({})
    v, loc, tipo = CASO_AJUSTE_T
    puntos, objetivo = [], None
    for uk in ([None] + list(UK_T_BARRIDO) if UK_T_BARRIDO else []):
        try:
            P("")
            P("  " + poner_T(uk))
        except Exception as exc:
            P("  !! uk %s omitido: %s" % (uk, exc))
            continue
        rc = correr_seguro(v, loc, tipo, "A_T12" if uk is None else "A_T%s" % ("%g" % uk).replace(".", "p"))
        if rc:
            mm, md, er = rc
            objetivo = prom(md["I1"])
            puntos.append((12.0 if uk is None else uk, prom(mm["I1"])))
        poner_T(None)
    puntos.sort()
    P("")
    if puntos:
        P("  uk T WF (%%)   I1/pre modelo   (Bera %.3f)" % (objetivo or 0))
    for p_ in puntos:
        P("  %8.1f       %8.3f" % p_)
    uk_opt = UK_T_FIJO if not UK_T_BARRIDO else None
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
        if objetivo is not None and (y0 - objetivo) * (y1 - objetivo) <= 0 and y0 != y1:
            uk_opt = round(x0 + (objetivo - y0) * (x1 - x0) / (y1 - y0), 2)
            break
    if uk_opt is None:
        P("  !! el I1 de Bera no queda dentro del barrido: no se corre la etapa B.")
    else:
        P("  -> uk de T WF: %.2f %%" % uk_opt)
        P("")
        P("=" * 78)
        try:
            P("ETAPA B: " + poner_T(uk_opt))
            for (vb, lb, tb_) in CASOS_B:
                correr_seguro(vb, lb, tb_, "B_T%s" % ("%g" % uk_opt).replace(".", "p"))
        except Exception as exc:
            P("  !! etapa B interrumpida: %s" % exc)
        poner_T(None)

    P("")
    P("=" * 78)
    P("RESUMEN (error medio en %; menor es mejor). Referencia sin MOV (v6, T WF 12 %) I1/I2:")
    P("  loc6 abcg 65/21 ag 20/257 ab 39/30 ; loc7 abcg 61/19 ag 11/16 ab 30/29 ; v8 (T WF 3 %): loc5 abcg 56/7 ; loc8 abcg 20/4")
    P("%-12s %-6s %-16s %6s %6s %6s %7s" % ("variante", "tb", "caso", "I1", "I2", "I0", "pico"))
    for (etq, tb_l, vv, ll, tt, er) in filas_err:
        P("%-12s %-6s %-16s %6.0f %6.0f %6.0f %+7.0f" % (etq, tb_l, "v%02d loc%d %s" % (vv, ll, tt),
                                                       er["I1"], er["I2"], er["I0"], er["pico"]))
except Exception as exc:
    import traceback
    P("")
    P("EXCEPCION: %s" % exc)
    P(traceback.format_exc())
finally:
    deshacer_red0()
    for o in creados:
        try:
            o.Delete()
        except Exception:
            pass
    for accion in ((lambda: asm.SetAttribute("pgini", pgini_orig)),
                   (lambda: inc.SetAttribute("p_resvar", res_orig)),
                   (lambda: sim.SetAttribute("tstop", tstop_orig)),
                   (lambda: tw.SetAttribute("typ_id", tipo_T_orig)),
                   (lambda: prot.SetAttribute("params", params_prot_orig) if prot is not None else None),
                   (lambda: pq.SetAttribute("params", params_pq_orig))):
        try:
            accion()
        except Exception as exc:
            P("  !! no pude restaurar algo: %s" % exc)
    with io.open(os.path.join(DIR_OUT, "casos_emt_ninebus_v9.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["caso", "variante", "sec_cero", "tbypass", "viento", "loc", "tipo", "conexion", "rf", "k",
                    "pgini", "t_falla_s", "fase_ia_dataset_deg", "csv_modelo", "ruta_dataset", "id_dataset",
                    "err_I1_pct", "err_I2_pct", "err_I0_pct", "err_pico_pct"])
        w.writerows(resumen)
    P("")
    P("Limpieza: eventos, resultados y copias de tipos temporales borrados.")
    P("  pgini %s MW/maq ; T WF '%s' ; T1-T3 %s ; tbypass %s"
      % (fmt_n(leer(asm, "pgini")), nombre(leer(tw, "typ_id")),
         ", ".join("%s '%s'" % (n, nombre(leer(trafos_gen[n], "typ_id"))) for n in TRAFOS_GEN),
         (list(leer(prot, "params") or [])[i_tb] if (prot is not None and i_tb is not None) else "-")))
    P("  PQ Control: %s" % ", ".join("%s = %s" % (n, fmt_n(x)) for n, x in zip(nombres_pq, leer(pq, "params") or [])
                                     if n in ("deltaU", "K_deltaU")))
    P("Pegame fallas_bera_ninebus_v9.txt.")
    _f.close()