# -*- coding: utf-8 -*-
"""
probar_mov_ninebus.py      (py -3.9 ; PowerFactory CERRADO)

Sensibilidad del NIVEL DE PROTECCION del MOV del capacitor serie "C" (Line 4-9,
entre Bus 9 y Bus 9C). Bera no publica el MOV; el nuestro (2,3 pu: 138,5 kV a
10 kA, alfa 30) es un valor tipico supuesto. Hallazgo del 6-oct
(claude/HALLAZGO_MOV_loc7_2026-10-06.md): en las fallas polifasicas de loc 7 ese
MOV conduce toda la falla (C||MOV ~ 13 - j30 ohm), amortigua la oscilacion
subsincrona (~0,6 f0) que si tiene Bera y reduce el I2 del parque a la mitad.

QUE HACE
  Para cada nivel de NIVELES (y "sin MOV") cambia TEMPORALMENTE la tabla V-I del
  MOV del capacitor: escala la columna de tension (Vm) por nivel / NIVEL_BASE
  (misma forma, mismo alfa) o apaga el MOV (i_enter = 0). Corre a 11 m/s, YD,
  Rf 0,01, k = 0 (alineado en fase con el caso del dataset, como el piloto):
     loc 6 (Bus 9C):   ag, bc, abcg
     loc 7 (4-9 50 %): ag, ab, bc, abg, abcg
  y compara con Bera en CTw:
     - error I1 / I2 / I0 por ciclo (1-6) y pico del 1.er ciclo (metrica de siempre)
     - LATIDO: |I1| e |I2| con DFT deslizante (cada 1/16 de ciclo) entre 1,5 y 6
       ciclos: rizo = (max - min) / media y frecuencia del latido (en f0) ; en Bera
       loc 7 polifasica late con periodo ~2,5-3 ciclos
     - MOV: |vC| maxima (V9 - V9C), energia absorbida (Emov) y C||MOV equivalente a
       50 Hz al final del ciclo 4 (fase de mayor tension)
  Criterio (decidir con el resultado, no lo decide el script): un nivel sirve si
  mejora loc 7 SIN empeorar loc 6 (en loc 6 sin MOV el modelo se iba a resonancia).

TODO ES TEMPORAL: al final se restauran la tabla del MOV, i_enter, pgini, MaxIrotor
y tbypass. Antes de tocar nada se guarda respaldo_mov.json; si la corrida se corta,
pon RESTAURAR = True y correlo una vez (solo restaura desde el respaldo).
DRY_RUN = True: solo lee y muestra lo que haria (no simula ni escribe nada en PF).

SALIDAS (junto al script)
  probar_mov_ninebus.txt            reporte (pegamelo)
  mov_ninebus\\<caso>_<variante>.csv mismas columnas que el piloto + Emov_a/b/c
  mov_ninebus\\indice_mov.csv        una fila por caso y variante (errores, latido, MOV)
  Despues: python rx_mov_ninebus.py  (R-X de DR2'9, R4-9 y R8-9 por variante)
"""
import sys, os, io, csv, math, bisect, cmath, time, json

# =============================================================================
DRY_RUN = False                       # 1.a vez: solo lee y muestra; despues False
RESTAURAR = False
NIVEL_BASE = 2.3                     # nivel de la tabla actual (pu de la tension pico nominal del capacitor)
NIVELES = [2.3, 2.8, 3.3, 4.0, None]  # None = sin MOV (i_enter = 0)
CASOS = [(11, 6, "ag"), (11, 6, "bc"), (11, 6, "abcg"),
         (11, 7, "ag"), (11, 7, "ab"), (11, 7, "bc"), (11, 7, "abg"), (11, 7, "abcg")]
CON, RF, K0 = "YD", 0.01, 0
TIPO_T_CAL, TIPO_T2_CAL = "TypTr2 T WF Dyn11 uk3 cal", "T2 uk0 156 cal"
MAXIROT, TBYPASS = 2.5, 0.07          # regla del crowbar (11 m/s supersincrono)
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
UBIC = {6: ("bus", "Bus 9C", None), 7: ("lin", "Line 4-9", 50.0)}
UBIC_REF = {7: "Bus 9C"}                          # el % se mide desde esta barra
TIPOS = {"abcg": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2),
         "abg": (3, 0), "bcg": (3, 1), "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}

DIR = os.path.dirname(os.path.abspath(__file__))
DIR_OUT = os.path.join(DIR, "mov_ninebus")
RESPALDO = os.path.join(DIR, "respaldo_mov.json")
os.makedirs(DIR_OUT, exist_ok=True)
_f = io.open(os.path.join(DIR, "probar_mov_ninebus.txt"), "w", encoding="utf-8")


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


def etq_nivel(n):
    return "sinMOV" if n is None else "mov%02d" % int(round(10 * n))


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


def zeq_cap(vc, il, fin):
    v, i = fasor1(vc, fin), fasor1(il, fin)
    return v / i if abs(i) > 1e-9 else complex("nan")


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
P("SENSIBILIDAD DEL MOV DEL CAPACITOR SERIE (%s)%s%s" % (time.strftime("%Y-%m-%d %H:%M"),
                                                         "  [DRY_RUN]" if DRY_RUN else "",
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

# --- capacitor y su MOV (ElmScap: i_enter = casilla MOV ; Im kA ; Vm kV ; iInterPol)
caps = app.GetCalcRelevantObjects("*.ElmScap") or []
if len(caps) != 1:
    abortar("esperaba 1 capacitor serie (ElmScap) y hay %d" % len(caps))
cap = caps[0]


def estado_mov():
    return {"i_enter": int(leer(cap, "i_enter", 0) or 0), "Im": lista(leer(cap, "Im")), "Vm": lista(leer(cap, "Vm")),
            "iInterPol": leer(cap, "iInterPol")}


def poner_mov(est):
    cap.SetAttribute("Vm", list(est["Vm"]))
    cap.SetAttribute("Im", list(est["Im"]))
    cap.SetAttribute("i_enter", int(est["i_enter"]))
    ahora = estado_mov()
    ok = (ahora["i_enter"] == int(est["i_enter"]) and len(ahora["Vm"]) == len(est["Vm"])
          and all(iguales(a, b) for a, b in zip(ahora["Vm"], est["Vm"]))
          and all(iguales(a, b) for a, b in zip(ahora["Im"], est["Im"])))
    if not ok:
        raise RuntimeError("el MOV no quedo como se pidio: %s" % ahora)
    return ahora


if RESTAURAR:
    if not os.path.isfile(RESPALDO):
        abortar("no hay %s: nada que restaurar" % RESPALDO)
    with io.open(RESPALDO, encoding="utf-8") as fh:
        resp = json.load(fh)
    P("  MOV antes de restaurar: %s" % estado_mov())
    poner_mov(resp["mov"])
    asm0 = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
    if asm0 is not None and resp.get("pgini") is not None:
        asm0.SetAttribute("pgini", resp["pgini"])
    for o in (app.GetCalcRelevantObjects("*.ElmDsl") or []):
        if ruta(o) == resp.get("prot_ruta") and resp.get("prot_params") is not None:
            o.SetAttribute("params", resp["prot_params"])
    P("  restaurado: MOV %s ; pgini %s" % (estado_mov(), resp.get("pgini")))
    os.replace(RESPALDO, RESPALDO + ".usado")
    P("  respaldo renombrado a respaldo_mov.json.usado")
    _f.close()
    sys.exit(0)

if os.path.isfile(RESPALDO):
    abortar("existe respaldo_mov.json de una corrida que no termino: pon RESTAURAR = True, corre una vez y "
            "vuelve a ponerlo en False")

mov0 = estado_mov()
xcap = float(leer(cap, "xcap", 0) or 0)
curn = float(leer(cap, "Curn", 0) or 0)
P("  capacitor '%s': xcap %s ohm ; Curn %s kA ; MOV i_enter %d ; interpolacion %s"
  % (nombre(cap), fmt_n(xcap), fmt_n(curn), mov0["i_enter"], mov0["iInterPol"]))
P("  tabla MOV (kA ; kV): %s" % " ; ".join("%s ; %s" % (fmt_n(i), fmt_n(v)) for i, v in zip(mov0["Im"], mov0["Vm"])))
if mov0["i_enter"] != 1 or len(mov0["Vm"]) < 2 or len(mov0["Vm"]) != len(mov0["Im"]):
    abortar("el MOV del capacitor no esta activo o su tabla esta incompleta (esperaba la de 5 puntos del 1-oct)")
if xcap > 0 and curn > 0:
    v10 = mov0["Vm"][-1]
    P("  nivel implicito del ultimo punto: %.2f pu de sqrt(2)*Curn*xcap (%.1f kV) ; NIVEL_BASE del script %.2f"
      % (v10 / (math.sqrt(2) * curn * xcap), math.sqrt(2) * curn * xcap, NIVEL_BASE))

VARIANTES = []
for n in NIVELES:
    if n is None:
        VARIANTES.append((etq_nivel(n), n, {"i_enter": 0, "Im": mov0["Im"], "Vm": mov0["Vm"]}))
    else:
        VARIANTES.append((etq_nivel(n), n, {"i_enter": 1, "Im": mov0["Im"],
                                            "Vm": [v * n / NIVEL_BASE for v in mov0["Vm"]]}))
for etq, n, est in VARIANTES:
    P("  variante %-7s: %s" % (etq, "MOV apagado" if n is None else
                               "Vm x %.3f -> %s kV" % (n / NIVEL_BASE, ", ".join("%.1f" % v for v in est["Vm"]))))

if str(leer(inc, "iopt_sim")) != "ins":
    abortar("ComInc no esta en EMT")
for e in list(evtfold.GetContents() or []):
    if nombre(e).startswith("MOV_SC") or nombre(e).startswith("MOV_CLR"):
        P("  borro evento sobrante de una corrida anterior: %s" % nombre(e))
        if not DRY_RUN:
            e.Delete()
for o in list(caso.GetContents("*.ElmRes") or []):
    if nombre(o).startswith("Res_mov"):
        P("  borro resultado sobrante de una corrida anterior: %s" % nombre(o))
        if not DRY_RUN:
            o.Delete()
asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
comp = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
             if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)


def es_evento_del_dfig(e):
    if clase(e) != "EvtParam":
        return False
    tgt = leer(e, "p_target")
    ok_tgt = tgt is not None and (ruta(tgt) == ruta(asm) or (comp is not None and any(
        x is not None and ruta(x) == ruta(tgt) for x in (leer(comp, "pelm") or []))))
    return ok_tgt or "crow" in nombre(e).lower()


activos = [e for e in (evtfold.GetContents() or []) if not int(leer(e, "outserv", 0) or 0)]
activos = [e for e in activos if not es_evento_del_dfig(e) and not nombre(e).startswith("MOV_")]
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
if asm is None or comp is None:
    abortar("no encontre el DFIG o su composite")


def bloque(clave):
    return next((d for d in (leer(comp, "pelm") or [])
                 if d is not None and clase(d) == "ElmDsl" and clave.lower() in nombre(d).lower()), None)


trafos = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
for el, esperado in (("T WF", TIPO_T_CAL), ("T2", TIPO_T2_CAL)):
    ty = leer(trafos.get(el), "typ_id")
    P("  %s: tipo '%s'" % (el, nombre(ty)))
    if nombre(ty) != esperado:
        abortar("%s no tiene el tipo calibrado '%s'" % (el, esperado))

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
P("  crowbar: MaxIrotor %s pu, tbypass %s s (se usan %s / %s durante la prueba)"
  % (params_prot_orig[i_mx], params_prot_orig[i_tb], MAXIROT, TBYPASS))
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
    abortar("sin caso en el dataset para %s" % faltan)
P("  casos: %s ; variantes: %s -> %d corridas (~%d min)"
  % (", ".join("loc%d %s" % (l, t) for _, l, t in CASOS), ", ".join(v[0] for v in VARIANTES),
     len(CASOS) * len(VARIANTES), round(len(CASOS) * len(VARIANTES) * 20 / 60.0)))
if DRY_RUN:
    P("")
    P("DRY_RUN: no se toco nada. Pon DRY_RUN = False para correr.")
    _f.close()
    sys.exit(0)

# --- respaldo ANTES de tocar nada
with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    json.dump({"mov": mov0, "pgini": pgini_orig, "prot_ruta": ruta(prot), "prot_params": params_prot_orig,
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
         ("P", asm, "m:Psum:bus1"), ("speed", bloque("Shaft"), "s:speed_gen"),
         ("Emov_a", cap, "s:Emov_a"), ("Emov_b", cap, "s:Emov_b"), ("Emov_c", cap, "s:Emov_c")]
COLS = [v[0] for v in VARS]
creados = []
res = caso.CreateObject("ElmRes", "Res_mov")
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
    e = evtfold.CreateObject("EvtShc", "MOV_SC")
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
    d = evtfold.CreateObject("EvtShc", "MOV_CLR")
    creados.append(d)
    d.SetAttribute("p_target", obj)
    d.SetAttribute("time", t_f + CICLOS_FALLA * T_CICLO)
    d.SetAttribute("i_shc", 4)
    return (e, d)


fase_ref = {}
bera = {}                 # (v, loc, tipo) -> (metricas, latido, fase, ruta)
filas_idx = []
t0 = time.time()
CAMPOS_IDX = ["id", "variante", "nivel_pu", "viento_ms", "ubicacion", "tipo", "csv", "err_I1", "err_I2", "err_I0",
              "err_pico", "rizo_I1_mod", "rizo_I1_bera", "rizo_I2_mod", "rizo_I2_bera", "media_I2_mod",
              "media_I2_bera", "f_latido_mod", "f_latido_bera", "vC_max_kV", "Emov_MWs", "Zeq_R", "Zeq_X",
              "crowbar", "errores_emt"]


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
    bera[(v, loc, tipo)] = (metricas(ds[0], ds[1], ds[2], e), latido(ds[0], ds[1], ds[2], e), cmath.phase(s))
    return bera[(v, loc, tipo)]


def correr_uno(v, loc, tipo, etq, nivel):
    idc = "v%02d_loc%d_%s" % (v, loc, tipo)
    md, ld_, phi_ds = datos_bera(v, loc, tipo)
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
    # MOV: tension del capacitor y C||MOV equivalente al final del ciclo 4 (fase de mayor |vC|)
    vmax, zq, emov = 0.0, complex("nan"), 0.0
    for f_ in "abc":
        vc = [a - b for a, b in zip(col["V9_" + f_], col["V9C_" + f_])]
        vm_f = max(abs(x) for x in vc[n0:n0 + 6 * 128])
        if vm_f > vmax:
            vmax, zq = vm_f, zeq_cap(vc, col["I9C_49_" + f_], n0 + 4 * 128)
        em = col["Emov_" + f_]
        if em and em[-1] == em[-1]:
            emov += em[-1]
    on = [a for a, b in zip(t, s["bypass"] or []) if b is not None and b > 0.5]
    cb = "no" if not on else "%.0f-%.0f ms" % (1000 * (on[0] - t_f), 1000 * (on[-1] - t_f))
    P("  %-15s err I1 %3.0f I2 %3.0f I0 %3.0f pico %+4.0f %% | rizo I1 %.2f (Bera %.2f) I2 %.2f (%.2f) | "
      "f latido %.2f (%.2f) f0 | |vC| %5.1f kV Emov %6.3f MWs C||MOV %5.1f%+6.1fj | crowbar %s | emt err %d | %4.0f s"
      % (idc, er["I1"], er["I2"], er["I0"], er["pico"], lm["rizo_I1"], ld_["rizo_I1"], lm["rizo_I2"], ld_["rizo_I2"],
         lm["f_latido"], ld_["f_latido"], vmax, emov, zq.real, zq.imag, cb, len(errs), time.time() - t0))
    fila = {"id": idc, "variante": etq, "nivel_pu": "" if nivel is None else nivel, "viento_ms": v,
            "ubicacion": loc, "tipo": tipo, "csv": nom_csv, "err_I1": round(er["I1"], 1),
            "err_I2": round(er["I2"], 1), "err_I0": round(er["I0"], 1), "err_pico": round(er["pico"], 1),
            "rizo_I1_mod": round(lm["rizo_I1"], 3), "rizo_I1_bera": round(ld_["rizo_I1"], 3),
            "rizo_I2_mod": round(lm["rizo_I2"], 3), "rizo_I2_bera": round(ld_["rizo_I2"], 3),
            "media_I2_mod": round(lm["media_I2"], 3), "media_I2_bera": round(ld_["media_I2"], 3),
            "f_latido_mod": lm["f_latido"], "f_latido_bera": ld_["f_latido"], "vC_max_kV": round(vmax, 1),
            "Emov_MWs": round(emov, 4), "Zeq_R": round(zq.real, 2), "Zeq_X": round(zq.imag, 2),
            "crowbar": cb, "errores_emt": len(errs)}
    filas_idx.append(fila)
    with io.open(os.path.join(DIR_OUT, "indice_mov.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS_IDX)
        w.writeheader()
        for x in filas_idx:
            w.writerow(x)


def media(xs):
    xs = [x for x in xs if x == x]
    return sum(xs) / len(xs) if xs else float("nan")


try:
    poner_crowbar_lst = list(params_prot_orig)
    poner_crowbar_lst[i_mx], poner_crowbar_lst[i_tb] = MAXIROT, TBYPASS
    prot.SetAttribute("params", poner_crowbar_lst)
    P("  (rizo = (max - min)/media de |I| entre 1,5 y 6 ciclos ; f latido = frecuencia de la oscilacion de |I1|, en f0)")
    for etq, nivel, est in VARIANTES:
        P("")
        P("=" * 78)
        P("VARIANTE %s" % etq)
        try:
            poner_mov(est)
        except Exception as exc:
            P("  !! variante omitida: %s" % exc)
            continue
        for (v, loc, tipo) in CASOS:
            try:
                correr_uno(v, loc, tipo, etq, nivel)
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
    P("RESUMEN por variante (promedios). loc 7 poli = ab, bc, abg, abcg")
    P("  variante | loc6 err I1/I2 | loc7 ag err I1/I2 | loc7 poli err I1/I2 | loc7 poli rizo I1 mod/Bera | "
      "I2 medio mod/Bera | |vC| max loc7 poli")
    for etq, _, _ in VARIANTES:
        L6 = [x for x in filas_idx if x["variante"] == etq and x["ubicacion"] == 6]
        L7a = [x for x in filas_idx if x["variante"] == etq and x["ubicacion"] == 7 and x["tipo"] == "ag"]
        L7p = [x for x in filas_idx if x["variante"] == etq and x["ubicacion"] == 7 and x["tipo"] != "ag"]
        if not (L6 or L7a or L7p):
            continue
        P("  %-8s | %5.0f / %4.0f   | %5.0f / %4.0f      | %5.0f / %4.0f        | %4.2f / %4.2f              | "
          "%4.2f / %4.2f       | %5.1f kV"
          % (etq, media([x["err_I1"] for x in L6]), media([x["err_I2"] for x in L6]),
             media([x["err_I1"] for x in L7a]), media([x["err_I2"] for x in L7a]),
             media([x["err_I1"] for x in L7p]), media([x["err_I2"] for x in L7p]),
             media([x["rizo_I1_mod"] for x in L7p]), media([x["rizo_I1_bera"] for x in L7p]),
             media([x["media_I2_mod"] for x in L7p]), media([x["media_I2_bera"] for x in L7p]),
             max([x["vC_max_kV"] for x in L7p] or [float("nan")])))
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
    for accion in ((lambda: poner_mov(mov0)),
                   (lambda: asm.SetAttribute("pgini", pgini_orig)),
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
    P("FIN (%.0f s). Restaurado: MOV %s ; pgini %s ; MaxIrotor %s ; tbypass %s%s"
      % (time.time() - t0, estado_mov(), fmt_n(leer(asm, "pgini")), lp[i_mx], lp[i_tb],
         "" if restaurado else "  -> ALGO NO SE RESTAURO: corre con RESTAURAR = True"))
    P("Siguiente: python rx_mov_ninebus.py ; pegame probar_mov_ninebus.txt y rx_mov\\rx_mov.txt")
    _f.close()
