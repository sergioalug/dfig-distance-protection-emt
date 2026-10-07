# -*- coding: utf-8 -*-
"""
escenario_red_ninebus.py      (py -3.9; PowerFactory CERRADO; correr desde D:\\Dataset)

Pasa el "Nine-bus System" entre los dos escenarios de red de Bera (Ber23,
Sec. VI.E) y mide el SCR en Bus 9 y en Bus 2'.

  ESCENARIO = "debil"   G2 FUERA de servicio; G3 = 85 MW. Es el estado actual
                        (SCR medido el 30-sep: 3,1 en Bus 9 y 2,3 en Bus 2';
                        Bera, red debil: 2,4).
  ESCENARIO = "fuerte"  G2 EN servicio como N unidades de 120 MVA en paralelo
                        (Bera: 8 x 120 MVA, SCR 12,9). N se elige para que el
                        cortocircuito trifasico en Bus 9 sea el mas cercano a
                        12,9 x 200 MW = 2580 MVA (los datos por unidad de
                        nuestra G2 no son los de Bera, por eso se iguala el SCR
                        y no el numero de unidades). T2 se escala con trafos en
                        paralelo para no limitar la potencia de G2.
                        Despacho (supuesto; Bera no lo da): G2 = 40 MW en total,
                        G3 = 45 MW, para que G1 (slack) quede sobre su minimo
                        de 60 MW con el parque en 180 MW.

  La unidad de 120 MVA es una COPIA del tipo de G2 en la libreria del
  proyecto ("TypSym G2 unidad 120MVA"), con los mismos datos en por unidad y
  solo la potencia nominal cambiada. El tipo original no se toca.

DRY_RUN = True: muestra el estado actual y el plan, sin escribir.
Con DRY_RUN = False guarda antes respaldo_escenario_red.json (o _2, _3...);
RESTAURAR = True deshace todos los respaldos, del mas nuevo al mas viejo.
"""
import sys, os, io, json, math

# =============================================================================
DRY_RUN = True
RESTAURAR = False
ESCENARIO = "fuerte"          # "fuerte" o "debil"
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
S_UNIDAD = 120.0
SCR_OBJ = 12.9
P_PARQUE = 200.0          # MW nominales del parque (base del SCR de Bera)
SK_OBJ = SCR_OBJ * P_PARQUE
N_MAX = 12
P_G2_FUERTE = 40.0
P_G3 = {"fuerte": 45.0, "debil": 85.0}
NOMBRE_TIPO = "TypSym G2 unidad 120MVA"

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "escenario_red_ninebus.txt")
BASE_RESP = os.path.join(DIR, "respaldo_escenario_red")
_f = io.open(SALIDA, "w", encoding="utf-8")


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


def ruta(o):
    try:
        return o.GetFullName()
    except Exception:
        return nombre(o)


def fmt(v):
    if isinstance(v, float):
        return "%.5g" % v
    if hasattr(v, "GetClassName"):
        return nombre(v)
    return str(v)


def respaldos():
    out, k = [], 1
    while True:
        f = BASE_RESP + (".json" if k == 1 else "_%d.json" % k)
        if not os.path.isfile(f):
            return out
        out.append(f)
        k += 1


def buscar_ruta(r):
    for raiz in (app.GetActiveProject(),):
        for o in (raiz.GetContents("*", 1) or []):
            if ruta(o) == r:
                return o
    return None


P("=" * 78)
P("ESCENARIO DE RED  |  %s  |  DRY_RUN = %s  |  RESTAURAR = %s" % (ESCENARIO, DRY_RUN, RESTAURAR))
P("=" * 78)
if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar '%s'" % PROYECTO)
prj = app.GetActiveProject()

if RESTAURAR:
    if DRY_RUN:
        abortar("RESTAURAR = True requiere DRY_RUN = False")
    arch = respaldos()
    if not arch:
        abortar("no hay respaldos junto al script")
    R = []
    for fa in arch:
        R += json.load(io.open(fa, encoding="utf-8"))
    objs = [buscar_ruta(r["ruta"]) for r in R]
    for r, o in reversed(list(zip(R, objs))):
        if o is None:
            P("  !! no encontre %s" % r["ruta"])
            continue
        v = r["antes"]
        if isinstance(v, dict):
            v = buscar_ruta(v["ruta_obj"])
        o.SetAttribute(r["attr"], v)
        P("  %s.%s -> %s" % (nombre(o), r["attr"], fmt(leer(o, r["attr"]))))
    for fa in arch:
        os.replace(fa, fa + ".usado")
    P("FIN RESTAURAR.")
    _f.close()
    sys.exit(0)

gens = {nombre(g): g for g in (app.GetCalcRelevantObjects("*.ElmSym") or [])}
trafos = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
g1, g2, g3, t2 = gens.get("G1"), gens.get("G2"), gens.get("G3"), trafos.get("T2")
b9, b2p = terms.get("Bus 9"), terms.get("Bus 2 prime")
asm = next(iter(app.GetCalcRelevantObjects("*.ElmAsm") or []), None)
if None in (g1, g2, g3, t2, b9, b2p, asm):
    abortar("no encontre G1/G2/G3/T2/Bus 9/Bus 2 prime/DFIG")
ty_g2, ty_t2 = leer(g2, "typ_id"), leer(t2, "typ_id")
ldf = app.GetFromStudyCase("ComLdf")
shc = app.GetFromStudyCase("ComShc")


def pot(o):
    v = leer(o, "m:Psum:bus1")
    return v if v is not None else leer(o, "m:P:bus1")


def estado(titulo):
    P("")
    P(titulo)
    P("  G2: en servicio = %s, tipo %s (%s MVA), unidades = %s, pgini = %s MW"
      % (not int(leer(g2, "outserv", 0) or 0), nombre(leer(g2, "typ_id")), fmt(leer(leer(g2, "typ_id"), "sgn")),
         fmt(leer(g2, "ngnum")), fmt(leer(g2, "pgini"))))
    P("  T2: %s x %s MVA ; G3 pgini = %s MW ; DFIG %s x %s MW"
      % (fmt(leer(t2, "ntnum")), fmt(leer(ty_t2, "strn")), fmt(leer(g3, "pgini")),
         fmt(leer(asm, "ngnum")), fmt(leer(asm, "pgini"))))
    rc = ldf.Execute()
    P("  flujo de carga -> %s (0 = convergio)" % rc)
    if rc == 0:
        for g in (g1, g2, g3):
            if not int(leer(g, "outserv", 0) or 0):
                P("    %s: P = %s MW  Q = %s Mvar" % (nombre(g), fmt(pot(g)), fmt(leer(g, "m:Qsum:bus1", leer(g, "m:Q:bus1")))))
        P("    DFIG: P = %s MW ; U Bus 9 = %s pu ; U Bus 2' = %s pu"
          % (fmt(pot(asm)), fmt(leer(b9, "m:u")), fmt(leer(b2p, "m:u"))))
        pg1 = pot(g1)
        if pg1 is not None and float(pg1) < 60:
            P("    !! G1 = %.1f MW, bajo su minimo de 60 MW" % float(pg1))
    return rc


def scr():
    guard = {a: leer(shc, a) for a in ("iopt_shc", "iopt_allbus")}
    try:
        shc.SetAttribute("iopt_shc", "3psc")
        shc.SetAttribute("iopt_allbus", 1)
        shc.Execute()
        return float(leer(b9, "m:Skss", 0) or 0), float(leer(b2p, "m:Skss", 0) or 0)
    finally:
        for a, v in guard.items():
            try:
                if v is not None:
                    shc.SetAttribute(a, v)
            except Exception:
                pass


rc0 = estado("ESTADO ACTUAL")
sk9, sk2 = scr()
P("  Scc 3F: Bus 9 = %.0f MVA (SCR %.1f) ; Bus 2' = %.0f MVA (SCR %.1f)"
  % (sk9, sk9 / P_PARQUE, sk2, sk2 / P_PARQUE))

P("")
P("PLAN (%s)" % ESCENARIO)
if ESCENARIO == "debil":
    P("  G2 fuera de servicio ; G3 pgini = %.0f MW" % P_G3["debil"])
elif ESCENARIO == "fuerte":
    P("  G2 en servicio con tipo '%s' (copia de %s con sgn = %.0f MVA)" % (NOMBRE_TIPO, nombre(ty_g2), S_UNIDAD))
    P("  N unidades de 1 a %d: se elige la que deja Scc(Bus 9) mas cerca de %.0f MVA" % (N_MAX, SK_OBJ))
    P("  T2 en paralelo = ceil(N x %.0f / %s MVA) ; G2 total = %.0f MW ; G3 = %.0f MW"
      % (S_UNIDAD, fmt(leer(ty_t2, "strn")), P_G2_FUERTE, P_G3["fuerte"]))
else:
    abortar("ESCENARIO debe ser 'fuerte' o 'debil'")
if DRY_RUN:
    P("")
    P("FIN DEL PLAN (no se escribio nada). Si esta bien: DRY_RUN = False.")
    _f.close()
    sys.exit(0)

# ---------------------------------------------------------------- respaldo
R = []
for o, a in ((g2, "outserv"), (g2, "typ_id"), (g2, "ngnum"), (g2, "pgini"), (t2, "ntnum"), (g3, "pgini")):
    v = leer(o, a)
    R.append({"ruta": ruta(o), "attr": a, "antes": {"ruta_obj": ruta(v)} if hasattr(v, "GetClassName") else v})
arch = BASE_RESP + (".json" if not respaldos() else "_%d.json" % (len(respaldos()) + 1))
with io.open(arch, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(R, indent=1, ensure_ascii=False))
P("")
P("RESPALDO: %s" % arch)

if ESCENARIO == "debil":
    g2.SetAttribute("outserv", 1)
    g3.SetAttribute("pgini", P_G3["debil"])
else:
    equip = app.GetProjectFolder("equip")
    ty_u = next((x for x in (equip.GetContents("*.TypSym", 1) or []) if nombre(x) == NOMBRE_TIPO), None)
    if ty_u is None:
        base = ty_g2 if nombre(ty_g2) != NOMBRE_TIPO else None
        ty_u = equip.AddCopy(base, NOMBRE_TIPO)
        ty_u.SetAttribute("sgn", S_UNIDAD)
        P("  tipo creado: %s (sgn = %s MVA)" % (ruta(ty_u), fmt(leer(ty_u, "sgn"))))
    g2.SetAttribute("typ_id", ty_u)
    g2.SetAttribute("outserv", 0)
    g3.SetAttribute("pgini", P_G3["fuerte"])
    s_t2 = float(leer(ty_t2, "strn"))
    P("")
    P("  BUSQUEDA DE N (Scc objetivo en Bus 9 = %.0f MVA)" % SK_OBJ)
    mejor = None
    for n in range(1, N_MAX + 1):
        g2.SetAttribute("ngnum", n)
        g2.SetAttribute("pgini", P_G2_FUERTE / n)
        t2.SetAttribute("ntnum", int(math.ceil(n * S_UNIDAD / s_t2)))
        a9, a2 = scr()
        P("    N = %2d  T2 x %d  ->  Scc Bus 9 = %6.0f MVA (SCR %4.1f) ; Bus 2' = %6.0f MVA (SCR %4.1f)"
          % (n, int(math.ceil(n * S_UNIDAD / s_t2)), a9, a9 / P_PARQUE, a2, a2 / P_PARQUE))
        if mejor is None or abs(a9 - SK_OBJ) < abs(mejor[1] - SK_OBJ):
            mejor = (n, a9)
    n = mejor[0]
    g2.SetAttribute("ngnum", n)
    g2.SetAttribute("pgini", P_G2_FUERTE / n)
    t2.SetAttribute("ntnum", int(math.ceil(n * S_UNIDAD / s_t2)))
    P("  elegido N = %d (Scc Bus 9 = %.0f MVA)" % (n, mejor[1]))
    # pgini de ElmSym con varias maquinas: se verifica en el flujo si es por maquina o total
    if ldf.Execute() == 0:
        pg2 = float(pot(g2) or 0)
        if abs(pg2 - P_G2_FUERTE) > 2 and abs(pg2 - P_G2_FUERTE / n) < 2:
            g2.SetAttribute("pgini", P_G2_FUERTE)
            P("  pgini de G2 resulto ser el TOTAL (no por maquina): corregido a %.0f MW" % P_G2_FUERTE)

estado("ESTADO NUEVO (%s)" % ESCENARIO)
sk9, sk2 = scr()
P("  Scc 3F: Bus 9 = %.0f MVA (SCR %.1f) ; Bus 2' = %.0f MVA (SCR %.1f)   [Bera: %s]"
  % (sk9, sk9 / P_PARQUE, sk2, sk2 / P_PARQUE, "12,9" if ESCENARIO == "fuerte" else "2,4"))
P("")
P("FIN. Corre validar_parque_ninebus.py (DRY_RUN = True) para confirmar condiciones iniciales.")
_f.close()
