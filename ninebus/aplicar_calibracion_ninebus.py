# -*- coding: utf-8 -*-
"""
aplicar_calibracion_ninebus.py      (py -3.9; PowerFactory CERRADO)

Deja PERMANENTE en el "Nine-bus System" la calibracion contra el dataset de
Bera (1-oct, fallas_bera_ninebus.py v3-v9):
  - T WF: tipo Dyn11 con uk = uk0 = 3 %  -> copia nueva del tipo actual
    "TypTr2 T 250MVA 230/33 Dyn11", llamada "TypTr2 T WF Dyn11 uk3 cal".
    Se escribe x1pu (el tipo esta en modo x1/r1 en p.u.; escribir uktr lo
    corrompe) y uk0tr; se verifica en la copia antes de asignarla.
  - T2: tipo con uk0 = 156,1 % (equivalente de la secuencia cero de la red de
    Bera detras de Bus 9) -> copia "T2 uk0 156 cal" del tipo actual de T2.
  - MOV del capacitor C: ya lo puso Sergio a mano (138,5 kV a 10 kA); aqui
    solo se informa xcap.
  - El crowbar por viento (20 ms a 8 m/s, 70 ms a 9-22 m/s) NO se fija aqui:
    lo pone cada script de simulacion segun el viento.
Los tipos originales NO se modifican ni se borran (borrar es decision de
Sergio): solo se cambia a que tipo apuntan T WF y T2.

MODOS
-----
  DRY_RUN = True   -> solo informa lo que haria.
  DRY_RUN = False  -> crea las copias (si no existen), las verifica, las asigna,
                      guarda respaldo_calibracion.json y corre un flujo de carga.
  RESTAURAR = True -> vuelve a asignar a T WF y T2 los tipos del respaldo.

COMO SE EJECUTA
---------------
  Cierra PowerFactory.  py -3.9 aplicar_calibracion_ninebus.py
  Pegame aplicar_calibracion_ninebus.txt.
"""
import sys, os, io, json, math

DRY_RUN = False
RESTAURAR = False

PROYECTO = "Nine-bus System"
UK_T = 3.0
UK0_T2 = 156.1
NOM_T = "TypTr2 T WF Dyn11 uk3 cal"
NOM_T2 = "T2 uk0 156 cal"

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

DIR = os.path.dirname(os.path.abspath(__file__))
RESPALDO = os.path.join(DIR, "respaldo_calibracion.json")
_f = io.open(os.path.join(DIR, "aplicar_calibracion_ninebus.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")
    _f.flush()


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


def fmt_n(x):
    try:
        return "%g" % float(x)
    except Exception:
        return str(x)


def iguales(a, b, tol=1e-3):
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)))
    except Exception:
        return str(a) == str(b)


def desc(ty):
    return "'%s' %s%s%s uk %s %% uk0 %s %% (x1pu %s r1pu %s)" % (
        nombre(ty), leer(ty, "tr2cn_h"), str(leer(ty, "tr2cn_l")).lower(), fmt_n(leer(ty, "nt2ag")),
        fmt_n(leer(ty, "uktr")), fmt_n(leer(ty, "uk0tr")), fmt_n(leer(ty, "x1pu")), fmt_n(leer(ty, "r1pu")))


P("=" * 78)
P("CALIBRACION PERMANENTE DEL NINE-BUS (Bera)   DRY_RUN = %s   RESTAURAR = %s" % (DRY_RUN, RESTAURAR))
P("=" * 78)
if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar '%s'" % PROYECTO)
prj = app.GetActiveProject()
equip = app.GetProjectFolder("equip")
ldf = app.GetFromStudyCase("ComLdf")
trafos = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
tw, t2 = trafos.get("T WF"), trafos.get("T2")
if tw is None or t2 is None:
    abortar("no encontre T WF o T2 (hay %s)" % sorted(trafos))
todos = list(equip.GetContents("*.TypTr2", 1) or [])


def buscar_tipo(nom):
    c = [x for x in todos if nombre(x) == nom]
    return c[0] if len(c) == 1 else (None if not c else "varios")


def flujo():
    rc = ldf.Execute()
    P("  flujo de carga: %s" % ("OK" if rc == 0 else "NO CONVERGE (%s)" % rc))
    if rc != 0:
        return
    for n in ("Bus 2 prime", "Bus 9", "Bus 9C", "Bus T33"):
        b = next((x for x in (app.GetCalcRelevantObjects("*.ElmTerm") or []) if nombre(x) == n), None)
        if b is not None:
            P("    %-12s U = %.4f pu" % (n, float(leer(b, "m:u", 0) or 0)))
    asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
    if asm is not None:
        P("    parque: P = %.2f MW ; Q = %.2f Mvar" % (float(leer(asm, "m:Psum:bus1", 0) or 0),
                                                   float(leer(asm, "m:Qsum:bus1", 0) or 0)))


P("  T WF: tipo actual %s" % desc(leer(tw, "typ_id")))
P("  T2  : tipo actual %s ; ntnum %s" % (desc(leer(t2, "typ_id")), leer(t2, "ntnum")))
cap = next((c for c in (app.GetCalcRelevantObjects("*.ElmScap") or [])), None)
P("  capacitor: %s xcap %s ohm (MOV puesto a mano; no se verifica por script)"
  % (nombre(cap), fmt_n(leer(cap, "xcap"))))

# ---------------------------------------------------------------- RESTAURAR
if RESTAURAR:
    if not os.path.isfile(RESPALDO):
        abortar("no hay %s" % RESPALDO)
    with io.open(RESPALDO, encoding="utf-8") as fh:
        rsp = json.load(fh)
    for el, clave in ((tw, "T WF"), (t2, "T2")):
        ruta_t = rsp.get(clave)
        ty = next((x for x in todos if ruta(x) == ruta_t), None)
        if ty is None:
            P("  !! no encontre el tipo original de %s: %s" % (clave, ruta_t))
            continue
        P("  %s -> %s" % (clave, desc(ty)))
        if not DRY_RUN:
            el.SetAttribute("typ_id", ty)
    if not DRY_RUN:
        flujo()
    P("FIN RESTAURAR%s." % (" (DRY_RUN: no se cambio nada)" if DRY_RUN else ""))
    _f.close()
    sys.exit(0)

# ---------------------------------------------------------------- aplicar
plan = []
ty_tw, ty_t2 = leer(tw, "typ_id"), leer(t2, "typ_id")
ya_T = nombre(ty_tw) == NOM_T and iguales(leer(ty_tw, "uktr"), UK_T, 0.01)
ya_T2 = nombre(ty_t2) == NOM_T2 and iguales(leer(ty_t2, "uk0tr"), UK0_T2, 0.01)
if ya_T:
    P("  T WF ya tiene el tipo calibrado.")
else:
    if str(leer(ty_tw, "tr2cn_h")) != "D" or str(leer(ty_tw, "tr2cn_l")) != "YN":
        abortar("el tipo actual de T WF no es Dyn: esperaba partir de 'TypTr2 T 250MVA 230/33 Dyn11'")
    if buscar_tipo(NOM_T) is not None:
        abortar("ya existe un tipo '%s' pero T WF no lo usa: revisalo a mano" % NOM_T)
    plan.append("T WF: copiar %s como '%s' con uk = uk0 = %g %% y asignarlo" % (desc(ty_tw), NOM_T, UK_T))
if ya_T2:
    P("  T2 ya tiene el tipo calibrado.")
else:
    if str(leer(ty_t2, "tr2cn_h")) != "YN":
        abortar("el tipo actual de T2 no tiene AT YN")
    if buscar_tipo(NOM_T2) is not None:
        abortar("ya existe un tipo '%s' pero T2 no lo usa: revisalo a mano" % NOM_T2)
    plan.append("T2: copiar %s como '%s' con uk0 = %g %% y asignarlo" % (desc(ty_t2), NOM_T2, UK0_T2))
P("")
P("PLAN:" if plan else "Nada que hacer: la calibracion ya esta aplicada.")
for x in plan:
    P("  - " + x)
P("")
P("Flujo de carga ANTES:")
flujo()
if DRY_RUN or not plan:
    P("")
    P("FIN (no se escribio nada).%s" % (" Si esta bien: DRY_RUN = False." if plan else ""))
    _f.close()
    sys.exit(0)

with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    json.dump({"T WF": ruta(ty_tw), "T2": ruta(ty_t2)}, fh, indent=1)
P("  respaldo: %s" % RESPALDO)


def copiar(tipo, nom):
    nuevo = equip.AddCopy(tipo, nom)
    if nuevo is None:
        abortar("AddCopy devolvio None para '%s'" % nombre(tipo))
    if nombre(nuevo) != nom:
        nuevo.SetAttribute("loc_name", nom)
    return nuevo


def verificar(tipo, nuevo, esperado):
    difs = []
    for a in ("strn", "utrn_h", "utrn_l", "frnom", "tr2cn_h", "tr2cn_l", "nt2ag"):
        if not iguales(leer(tipo, a), leer(nuevo, a)):
            difs.append("%s = %s (original %s)" % (a, leer(nuevo, a), leer(tipo, a)))
    for a, v in esperado.items():
        if not iguales(leer(nuevo, a), v, 0.01):
            difs.append("%s = %s (pedido %s)" % (a, leer(nuevo, a), v))
    return difs


if not ya_T:
    nt = copiar(ty_tw, NOM_T)
    r1 = leer(nt, "r1pu")
    if leer(nt, "x1pu") is not None and r1 is not None:
        nt.SetAttribute("x1pu", math.sqrt(max((UK_T / 100.0) ** 2 - float(r1) ** 2, 1e-6)))
    else:
        nt.SetAttribute("uktr", UK_T)
    nt.SetAttribute("uk0tr", UK_T)
    d = verificar(ty_tw, nt, {"uktr": UK_T, "uk0tr": UK_T})
    if d:
        abortar("la copia '%s' quedo mal (NO se asigno; puedes borrarla): %s" % (NOM_T, "; ".join(d)))
    tw.SetAttribute("typ_id", nt)
    P("  T WF -> %s" % desc(nt))
if not ya_T2:
    n2 = copiar(ty_t2, NOM_T2)
    n2.SetAttribute("uk0tr", UK0_T2)
    d = verificar(ty_t2, n2, {"uk0tr": UK0_T2, "uktr": leer(ty_t2, "uktr")})
    if d:
        abortar("la copia '%s' quedo mal (NO se asigno; puedes borrarla): %s" % (NOM_T2, "; ".join(d)))
    t2.SetAttribute("typ_id", n2)
    P("  T2   -> %s" % desc(n2))
P("")
P("Flujo de carga DESPUES:")
flujo()
P("")
P("FIN. Los cambios quedan en la base de datos del proyecto (se ven al abrir PowerFactory).")
_f.close()
