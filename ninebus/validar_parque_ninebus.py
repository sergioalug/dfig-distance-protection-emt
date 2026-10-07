# -*- coding: utf-8 -*-
"""
validar_parque_ninebus.py      (py -3.9; PowerFactory CERRADO; correr desde D:\\Dataset)

Valida lo que se monto a mano en el "Nine-bus System" (parque DFIG + capacitor
serie) contra la especificacion de Bera (Ber23) y corrige lo que haga falta.

DRY_RUN = True por defecto: solo LEE y reporta OK / !! por punto, con la lista
de correcciones que haria. No escribe nada.
DRY_RUN = False: aplica esas correcciones (guarda antes los valores viejos en
respaldo_validar_parque.json; RESTAURAR = True los repone).

QUE REVISA (los elementos se encuentran por TOPOLOGIA, partiendo del DFIG, no
por nombre)
------------------------------------------------------------------------------
 A. Cadena del parque:
    DFIG (ElmAsm) -> LV 0,69 kV -> Trf de turbina -> Bus 1' 33 kV -> cable
    -> Bus T33 33 kV -> T -> Bus 2' 230 kV -> linea 2'-9 -> Bus 9
    Para cada elemento: que exista, que este en servicio, que conecte las
    barras correctas y que las tensiones nominales coincidan.
 B. Datos contra la especificacion (se corrigen si difieren):
    DFIG ....... 100 maquinas en paralelo, 1,8 MW por maquina, tipo a 50 Hz
    Trf turbina  tipo 2,5 MVA 33/0,69 kV, uk 6 %, YNyn0, 50 Hz; 100 en paralelo
    Cable ...... tipo cable 33 kV, 4 kA, 1 km; R1/X1 0,19/0,24; R0/X0 0,24/0,16 ohm/km; B = 0
    T .......... 250 MVA 230/33 kV, uk 12 %, Pcu 1000 kW (ur 0,4 %), uk0 12 %, ur0 0,4 %, YNd1
    Linea 2'-9 . 100 km, 230 kV; r1 0,0096, x1 0,3118, r0 0,336, x0 1,129 ohm/km;
                 b1 3,3 uS/km, b0 = 0,6 b1 (B supuesta: Bera no la da)
    Si un tipo lo usa otro elemento o esta fuera del proyecto, NO se modifica:
    se crea una copia en la libreria del proyecto y se asigna la copia.
 C. Control del DFIG (composite): slots llenos; PLL y "V grid side" en la
    barra LV; PQ_tot y "V generator side" en el cubiculo del DFIG. Se corrigen
    si apuntan a otra cosa.
 D. Capacitor serie (ElmScap) entre Bus 9 y la barra intermedia (Bus 9C, 230 kV,
    en servicio, sin otros elementos); Line 4-9 de Bus 9C a Bus 4; un solo
    bypass (ElmCoup) en paralelo, ABIERTO (se abre si esta cerrado). La
    reactancia se MIDE en el flujo (|dV|/I) contra 42,58 ohm +-5 %.
 C2. DFIG contra el template original de la libreria global: tipo de maquina
    (22 parametros), elemento (qgini, modo de control...), enlace c_pmod,
    parametros de CADA bloque DSL, medidas y PLL. Los parametros de los
    bloques DSL SOLO se reportan (con su nombre): no se corrigen solos. La medida PQ_tot debe tener Snom = 100 x 2 MVA (en Mod(7) ese
    error impedia inicializar la turbina).
 G. Red base: frecuencias de red y tipos, longitudes/Z1/Z0/B de las 6 lineas
    (scripts 1 y 2), despacho de G1-G3 y cargas del ejemplo (solo informa).
 E. Nombres: renombra a "Cable 1'-T33", "T WF" y "Line 2'-9" (si no chocan).
 F. Flujo de carga (potencias trifasicas m:Psum), reactancia del capacitor
    medida en el flujo (|dV|/I), cortocircuito 3F / 1F-T en Bus 9 y Bus 2'
    (SCR) y condiciones iniciales de simulacion (ComInc sin lineas 'err').
"""
import sys, os, io, json, math

# =============================================================================
DRY_RUN = True
RESTAURAR = False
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
F_RED = 50.0
N_MAQ = 100
PGINI = 1.8

ESPEC_TRF = dict(strn=2.5, utrn_h=33.0, utrn_l=0.69, uktr=6.0, tr2cn_h="YN", tr2cn_l="YN",
                 nt2ag=0.0, frnom=F_RED)
ESPEC_T = dict(strn=250.0, utrn_h=230.0, utrn_l=33.0, uktr=12.0, pcutr=1000.0, uk0tr=12.0,
               ur0tr=0.4, tr2cn_h="YN", tr2cn_l="D", nt2ag=1.0, frnom=F_RED)
ESPEC_CABLE = dict(cohl_=0, uline=33.0, sline=4.0, frnom=F_RED, rline=0.19, xline=0.24,
                   rline0=0.24, xline0=0.16, bline=0.0, bline0=0.0)
LONG_CABLE = 1.0
ESPEC_LIN = dict(cohl_=1, uline=230.0, frnom=F_RED, rline=0.0096, xline=0.3118,
                 rline0=0.336, xline0=1.129, bline=3.3, bline0=1.98)
LONG_LIN = 100.0
NOMBRES = {"cable": "Cable 1'-T33", "T": "T WF", "lin": "Line 2'-9"}
SOLO_A_MANO = ("uktr", "pcutr")      # en TypTr2, via Python quedan en 0 o 4e9 (visto el 30-sep)
# condiciones iniciales para EMT desbalanceado (el flujo del caso es desbalanceado)
INC_EMT = {"iopt_sim": "ins", "iopt_net": "rst", "dtemt": 1.0 / 6400 / 2}   # 78,125 us
XC_OBJ = 42.58          # ohm (50 % de X1 de Line 4-9)

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "validar_parque_ninebus.txt")
RESPALDO_BASE = os.path.join(DIR, "respaldo_validar_parque")


def respaldos_existentes():
    """respaldo_validar_parque.json, _2.json, _3.json ... en orden de creacion"""
    out, k = [], 1
    while True:
        f = RESPALDO_BASE + (".json" if k == 1 else "_%d.json" % k)
        if not os.path.isfile(f):
            return out
        out.append(f)
        k += 1


# cada corrida con escritura deja su propio respaldo (no pisa los anteriores)
RESPALDO = RESPALDO_BASE + (".json" if not respaldos_existentes() else "_%d.json" % (len(respaldos_existentes()) + 1))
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
    return "(ninguno)" if o is None else str(leer(o, "loc_name", str(o)))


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


def mismo(a, b):
    return a is not None and b is not None and ruta(a) == ruta(b)


def fmt(v):
    if isinstance(v, (list, tuple)):
        return "[%d valores]" % len(v)
    if isinstance(v, float):
        return "%.6g" % v
    if hasattr(v, "GetClassName"):
        return "%s (%s)" % (nombre(v), clase(v))
    return str(v)


def terminal_de(cub):
    if cub is None:
        return None
    if clase(cub) == "ElmTerm":
        return cub
    t = leer(cub, "cterm")
    if t is None:
        try:
            t = cub.GetParent()
        except Exception:
            t = None
    return t


def igual(a, b, rel=1e-4):
    if isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):
        a, b = list(a or []), list(b or [])
        return len(a) == len(b) and all(igual(x, y, rel) for x, y in zip(a, b))
    if isinstance(b, str) or isinstance(a, str):
        return str(a).strip().upper() == str(b).strip().upper()
    try:
        a, b = float(a), float(b)
        return abs(a - b) <= max(1e-6, rel * max(abs(a), abs(b)))
    except Exception:
        return a == b


def unom(t):
    return float(leer(t, "uknom", 0) or 0)


N_OK = [0]
N_MAL = [0]


def ok(txt):
    N_OK[0] += 1
    P("  OK  " + txt)


def mal(txt):
    N_MAL[0] += 1
    P("  !!  " + txt)


# ------------------------------------------------------------ correcciones
CAMBIOS = []            # (objeto, attr, valor_nuevo, descripcion)
COPIAS_TIPO = []        # (elemento, tipo_viejo, nombre_copia, espec)


def plan(o, a, v, desc=""):
    CAMBIOS.append((o, a, v, desc))


# =============================================================================
P("=" * 78)
P("VALIDACION DEL PARQUE Y CAPACITOR EN NINE-BUS  |  DRY_RUN = %s  |  RESTAURAR = %s"
  % (DRY_RUN, RESTAURAR))
P("=" * 78)
if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar '%s'" % PROYECTO)
prj = app.GetActiveProject()
P("  proyecto : %s" % ruta(prj))
P("  caso     : %s" % nombre(app.GetActiveStudyCase()))
try:
    if app.GetActiveNetworkVariations():
        abortar("hay variaciones de red activas; desactivalas primero")
except Exception:
    pass


def buscar_ruta(r):
    raices = [prj]
    try:
        raices.append(app.GetGlobalLibrary())
    except Exception:
        pass
    for raiz in raices:
        if raiz is None:
            continue
        for o in (raiz.GetContents("*", 1) or []):
            if ruta(o) == r:
                return o
    return None


if RESTAURAR:
    if DRY_RUN:
        abortar("RESTAURAR = True requiere DRY_RUN = False")
    archivos = respaldos_existentes()
    if not archivos:
        abortar("no hay respaldos respaldo_validar_parque*.json junto al script")
    P("  respaldos (se deshacen del mas nuevo al mas viejo): %s" % [os.path.basename(x) for x in archivos])
    R = []
    for fa in archivos:                    # orden cronologico; se recorre al reves abajo
        R += json.load(io.open(fa, encoding="utf-8"))
    objs = [buscar_ruta(r["ruta"]) for r in R]      # se resuelven ANTES de renombrar nada
    for r, o in reversed(list(zip(R, objs))):
        if o is None:
            P("  !! no encontre %s" % r["ruta"])
            continue
        v = r["antes"]
        if isinstance(v, dict) and "ruta_obj" in v:
            v = buscar_ruta(v["ruta_obj"])
            if v is None:
                P("  !! no encontre el objeto original %s: %s.%s se deja como esta"
                  % (r["antes"]["ruta_obj"], nombre(o), r["attr"]))
                continue
        o.SetAttribute(r["attr"], v)
        P("  %s.%s -> %s" % (nombre(o), r["attr"], fmt(leer(o, r["attr"]))))
    for fa in archivos:
        os.replace(fa, fa + ".usado")
    P("FIN RESTAURAR (las copias de tipo creadas quedan en la libreria, sin usar;")
    P("los respaldos usados se renombraron a *.json.usado).")
    _f.close()
    sys.exit(0)

terms = app.GetCalcRelevantObjects("*.ElmTerm") or []
lineas = app.GetCalcRelevantObjects("*.ElmLne") or []
trafos = app.GetCalcRelevantObjects("*.ElmTr2") or []
asms = app.GetCalcRelevantObjects("*.ElmAsm") or []
comps = app.GetCalcRelevantObjects("*.ElmComp") or []
scaps = app.GetCalcRelevantObjects("*.ElmScap") or []
coups = app.GetCalcRelevantObjects("*.ElmCoup") or []
shnts = app.GetCalcRelevantObjects("*.ElmShnt") or []
por_nombre = {}
for t in terms:
    por_nombre.setdefault(nombre(t), []).append(t)


def barra(n):
    l = por_nombre.get(n, [])
    return l[0] if len(l) == 1 else None


def extremos(o):
    if clase(o) == "ElmTr2":
        return terminal_de(leer(o, "bushv")), terminal_de(leer(o, "buslv"))
    return terminal_de(leer(o, "bus1")), terminal_de(leer(o, "bus2"))


def ramas_en(t, excluir=()):
    out = []
    for o in list(lineas) + list(trafos) + list(scaps) + list(coups):
        a, b = extremos(o)
        if (mismo(a, t) or mismo(b, t)) and not any(mismo(o, x) for x in excluir):
            out.append(o)
    return out


def otro_extremo(o, t):
    a, b = extremos(o)
    return b if mismo(a, t) else a


def en_servicio(o, etq):
    if int(leer(o, "outserv", 0) or 0):
        mal("%s (%s) esta FUERA DE SERVICIO" % (etq, nombre(o)))
        plan(o, "outserv", 0, "poner en servicio")
    else:
        ok("%s en servicio: %s" % (etq, nombre(o)))


def revisar_tension(t, u, etq):
    if t is None:
        mal("%s: no encontrada" % etq)
        return
    if igual(unom(t), u, 1e-3):
        ok("%s = %s, %.2f kV" % (etq, nombre(t), unom(t)))
    else:
        mal("%s = %s tiene %.3f kV (esperado %.2f kV)" % (etq, nombre(t), unom(t), u))
        plan(t, "uknom", u, "tension nominal de %s" % nombre(t))


def usuarios_tipo(ty):
    n = 0
    for o in list(lineas) + list(trafos) + list(asms):
        if mismo(leer(o, "typ_id"), ty):
            n += 1
    return n


def revisar_tipo(elem, espec, etq, nombre_copia):
    ty = leer(elem, "typ_id")
    if ty is None:
        mal("%s (%s) no tiene tipo: se creara el tipo '%s' con la especificacion"
            % (etq, nombre(elem), nombre_copia))
        COPIAS_TIPO.append((elem, None, nombre_copia, espec))
        return
    faltan = [a for a in espec if leer(ty, a) is None]
    if faltan:
        P("      (atributos que este PowerFactory no expone en el tipo, no se revisan: %s)" % faltan)
    difs = [(a, leer(ty, a), v) for a, v in espec.items()
            if a not in faltan and not igual(leer(ty, a), v)]
    P("      tipo %s: %s" % (nombre(ty), ", ".join("%s=%s" % (a, fmt(leer(ty, a))) for a in espec)))
    if not difs:
        ok("tipo de %s coincide con la especificacion" % etq)
        return
    for a, v0, v in difs:
        mal("tipo de %s: %s = %s (esperado %s)" % (etq, a, fmt(v0), fmt(v)))
    propio = ruta(ty).startswith(ruta(prj)) and usuarios_tipo(ty) == 1
    if propio:
        for a, v0, v in difs:
            if clase(ty) == "TypTr2" and a in SOLO_A_MANO:
                P("      -> %s: se pone A MANO en el dialogo del tipo (escribirlo por script lo deja "
                  "inconsistente en PowerFactory)" % a)
                continue
            plan(ty, a, v, "tipo %s" % nombre(ty))
    else:
        P("      -> el tipo %s: se creara la copia '%s' en la libreria del proyecto"
          % ("esta fuera del proyecto (libreria global o del template)" if not ruta(ty).startswith(ruta(prj))
             else "lo usan %d elementos" % usuarios_tipo(ty), nombre_copia))
        COPIAS_TIPO.append((elem, ty, nombre_copia, espec))


# =============================================================================
# A. CADENA DEL PARQUE
# =============================================================================
P("")
P("A. CADENA DEL PARQUE (por topologia)")
if len(asms) != 1:
    abortar("encontre %d maquinas ElmAsm (esperado 1: DFIG_2MW)" % len(asms))
asm = asms[0]
en_servicio(asm, "DFIG")
cub_asm = leer(asm, "bus1")
lv = terminal_de(cub_asm)
revisar_tension(lv, 0.69, "barra LV del DFIG")

trf = None
for o in ramas_en(lv):
    if clase(o) == "ElmTr2":
        trf = o
if trf is None:
    abortar("no hay transformador conectado a la barra LV del DFIG")
en_servicio(trf, "Trf de turbina")
b1p = otro_extremo(trf, lv)
revisar_tension(b1p, 33.0, "Bus 1' (alta del Trf)")
if b1p is not None and mismo(terminal_de(leer(trf, "bushv")), b1p):
    ok("Trf: alta en %s, baja en %s" % (nombre(b1p), nombre(lv)))
else:
    mal("Trf: el lado de alta (bushv) no esta en la barra de 33 kV (alta=%s, baja=%s)"
        % (nombre(terminal_de(leer(trf, 'bushv'))), nombre(terminal_de(leer(trf, 'buslv')))))

cables = [o for o in ramas_en(b1p, (trf,)) if clase(o) == "ElmLne"] if b1p else []
if len(cables) != 1:
    abortar("en %s hay %d lineas/cables (esperado 1: el cable)" % (nombre(b1p), len(cables)))
cable = cables[0]
en_servicio(cable, "Cable")
bt33 = otro_extremo(cable, b1p)
revisar_tension(bt33, 33.0, "Bus T33 (otro extremo del cable)")

tws = [o for o in ramas_en(bt33, (cable,)) if clase(o) == "ElmTr2"] if bt33 else []
if len(tws) != 1:
    abortar("en %s hay %d transformadores (esperado 1: T)" % (nombre(bt33), len(tws)))
tw = tws[0]
en_servicio(tw, "T")
b2p = otro_extremo(tw, bt33)
revisar_tension(b2p, 230.0, "Bus 2' (alta de T)")
if mismo(terminal_de(leer(tw, "bushv")), b2p):
    ok("T: alta en %s, baja en %s" % (nombre(b2p), nombre(bt33)))
else:
    mal("T: el lado de alta (bushv) no esta en la barra de 230 kV")

lins = [o for o in ramas_en(b2p, (tw,)) if clase(o) == "ElmLne"] if b2p else []
if len(lins) != 1:
    abortar("en %s hay %d lineas (esperado 1: la 2'-9)" % (nombre(b2p), len(lins)))
lin = lins[0]
en_servicio(lin, "Linea 2'-9")
b9 = otro_extremo(lin, b2p)
if nombre(b9) == "Bus 9":
    ok("Linea 2'-9 llega a Bus 9")
else:
    mal("la linea que sale de %s llega a %s (esperado Bus 9)" % (nombre(b2p), nombre(b9)))
otras = [o for o in ramas_en(b2p, (tw, lin))] + [o for o in ramas_en(b1p, (trf, cable))] + \
        [o for o in ramas_en(bt33, (cable, tw))]
for o in otras:
    mal("elemento extra conectado a la cadena: %s (%s) - revisar si sobra" % (nombre(o), clase(o)))
for t in (lv, b1p, bt33, b2p):
    en_servicio(t, "barra %s" % nombre(t))

# =============================================================================
# B. DATOS
# =============================================================================
P("")
P("B. DATOS CONTRA LA ESPECIFICACION")
P("  DFIG %s: tipo %s, frequ %s Hz, sgn %s kVA, ngnum %s, pgini %s MW/maq, qgini %s"
  % (nombre(asm), nombre(leer(asm, "typ_id")), fmt(leer(leer(asm, "typ_id"), "frequ")),
     fmt(leer(leer(asm, "typ_id"), "sgn")), fmt(leer(asm, "ngnum")), fmt(leer(asm, "pgini")),
     fmt(leer(asm, "qgini"))))
if igual(leer(leer(asm, "typ_id"), "frequ"), F_RED):
    ok("tipo del DFIG a %.0f Hz" % F_RED)
else:
    mal("tipo del DFIG no es de %.0f Hz (no se corrige: revisar a mano)" % F_RED)
for a, v in (("ngnum", N_MAQ), ("pgini", PGINI)):
    if igual(leer(asm, a), v):
        ok("DFIG %s = %s" % (a, fmt(v)))
    else:
        mal("DFIG %s = %s (esperado %s)" % (a, fmt(leer(asm, a)), fmt(v)))
        plan(asm, a, v, "DFIG")
if igual(leer(trf, "ntnum", 1), N_MAQ):
    ok("Trf de turbina: %d en paralelo" % N_MAQ)
else:
    mal("Trf de turbina: ntnum = %s (esperado %d)" % (fmt(leer(trf, "ntnum")), N_MAQ))
    plan(trf, "ntnum", N_MAQ, "Trf")
revisar_tipo(trf, ESPEC_TRF, "Trf de turbina", "TypTr2 WT 2.5MVA 33/0.69 YNyn0")
_ty = leer(trf, "typ_id")
if _ty is not None and ruta(_ty).startswith(ruta(prj)) and usuarios_tipo(_ty) == 1 \
        and nombre(_ty) != "TypTr2 WT 2.5MVA 33/0.69 YNyn0" and not any(x[0] is trf for x in COPIAS_TIPO):
    P("  ->  el tipo del Trf se llama '%s' pero ya es de 33/0,69 kV: se renombra" % nombre(_ty))
    plan(_ty, "loc_name", "TypTr2 WT 2.5MVA 33/0.69 YNyn0", "nombre del tipo")
revisar_tipo(tw, ESPEC_T, "T", "TypTr2 T 250MVA 230/33 YNd1")
for o, n in ((tw, "T"),):
    if int(leer(o, "ntnum", 1) or 1) != 1:
        mal("%s: ntnum = %s (esperado 1)" % (n, leer(o, "ntnum")))
        plan(o, "ntnum", 1, n)
P("      puesta a tierra de T (solo informa): %s" % ", ".join(
    "%s=%s" % (a, fmt(leer(tw, a))) for a in ("cgnd_h", "cgnd_l", "re0tr_h", "xe0tr_h", "cpeter_h")
    if leer(tw, a) is not None))
revisar_tipo(cable, ESPEC_CABLE, "Cable", "TypLne Cable 33kV Bera")
revisar_tipo(lin, ESPEC_LIN, "Linea 2'-9", "TypLne Line 2'-9 Bera")
for o, L, n in ((cable, LONG_CABLE, "Cable"), (lin, LONG_LIN, "Linea 2'-9")):
    if igual(leer(o, "dline"), L):
        ok("%s: longitud %.1f km" % (n, L))
    else:
        mal("%s: longitud %s km (esperado %.1f)" % (n, fmt(leer(o, "dline")), L))
        plan(o, "dline", L, n)
    if int(leer(o, "nlnum", 1) or 1) != 1:
        mal("%s: %s circuitos en paralelo (esperado 1)" % (n, leer(o, "nlnum")))
        plan(o, "nlnum", 1, n)
P("      modelo EMT del cable (solo informa): %s" % ", ".join(
    "%s=%s" % (a, fmt(leer(cable, a))) for a in ("i_dist", "i_model", "imodel") if leer(cable, a) is not None))

# =============================================================================
# C. CONTROL DEL DFIG
# =============================================================================
P("")
P("C. CONTROL DEL DFIG (composite)")
TPL_NOMBRE = "DIgSILENT DFIG WTG 2.0MW 50Hz"
_tpl = [None]


def estado_en_template(nb):
    if _tpl[0] is None:
        try:
            for o in (app.GetGlobalLibrary().GetContents("*.IntTemplate", 1) or []):
                if nombre(o) == TPL_NOMBRE:
                    _tpl[0] = o
                    break
        except Exception:
            pass
    if _tpl[0] is None or nb == "__cargar__":
        return None
    for c in (_tpl[0].GetContents("*.ElmComp", 1) or []):
        for o in (leer(c, "pelm") or []):
            if o is not None and clase(o) == "ElmDsl" and nombre(o) == nb:
                return int(leer(o, "outserv", 0) or 0)
    return None


comp = next((c for c in comps if any(mismo(e, asm) for e in (leer(c, "pelm") or []) if e is not None)), None)
if comp is None:
    mal("ningun composite (ElmComp) contiene al DFIG en sus slots: el control NO esta conectado")
else:
    pelm = list(leer(comp, "pelm") or [])
    vacios = [i for i, e in enumerate(pelm) if e is None]
    P("  composite %s: %d slots, %d vacios" % (nombre(comp), len(pelm), len(vacios)))
    if vacios:
        mal("slots vacios en %s: %s" % (nombre(comp), vacios))
    else:
        ok("todos los slots llenos")
    en_servicio(comp, "composite")
    for e in pelm:
        if e is None:
            continue
        c, n = clase(e), nombre(e)
        if c == "ElmDsl" and int(leer(e, "outserv", 0) or 0):
            en_tpl = estado_en_template(n)
            if en_tpl == 1:
                ok("bloque %s fuera de servicio, IGUAL que en el template original (asi viene de fabrica)" % n)
            else:
                mal("bloque %s fuera de servicio (en el template original: %s)"
                    % (n, {0: "EN servicio", None: "no encontrado"}.get(en_tpl, en_tpl)))
        if c == "ElmPhi__pll" or (c == "StaVmea" and "grid" in n.lower()):
            ref = leer(e, "pbusbar")
            if mismo(terminal_de(ref), lv):
                ok("%s mide en %s" % (n, nombre(lv)))
            else:
                mal("%s apunta a %s (esperado la barra %s)" % (n, fmt(ref), nombre(lv)))
                plan(e, "pbusbar", lv, n)
        if c == "StaPqmea" or (c == "StaVmea" and "generator" in n.lower()):
            at = "pcubic" if c == "StaPqmea" else "pbusbar"
            ref = leer(e, at)
            if mismo(ref, cub_asm):
                ok("%s mide en el cubiculo del DFIG" % n)
            else:
                mal("%s.%s apunta a %s (esperado el cubiculo del DFIG en %s)" % (n, at, fmt(ref), nombre(lv)))
                plan(e, at, cub_asm, n)

# =============================================================================
# C2. DFIG CONTRA EL TEMPLATE ORIGINAL (tipo, maquina, bloques, medidas)
# =============================================================================
P("")
P("C2. DFIG CONTRA EL TEMPLATE ORIGINAL '%s'" % TPL_NOMBRE)
estado_en_template("__cargar__")
tpl = _tpl[0]
ATR_TIPO_ASM = ["sgn", "ugn", "cosn", "nppol", "i_mode", "i_cage", "rstr", "xstr", "xm", "xmrtr",
                "rrtrA", "xrtrA", "rrtrB", "xrtrB", "rtox", "anend", "aiazn", "amazn", "amkzn", "J",
                "pgn", "frequ"]
ATR_ASM = ["qgini", "av_mode", "usetp", "i_mot", "mode_inp", "pf_recap"]
if tpl is None:
    mal("no encontre el template en la libreria global: no puedo comparar parametros")
else:
    t_asm = (tpl.GetContents("*.ElmAsm", 1) or [None])[0]
    t_ty = leer(t_asm, "typ_id")
    ty_asm = leer(asm, "typ_id")
    # tipo de maquina
    d_ty = [(a, leer(ty_asm, a), leer(t_ty, a)) for a in ATR_TIPO_ASM
            if leer(t_ty, a) is not None and not igual(leer(ty_asm, a), leer(t_ty, a))]
    if not d_ty:
        ok("tipo de maquina %s = tipo del template (%d parametros)" % (nombre(ty_asm), len(ATR_TIPO_ASM)))
    for a, v, vt in d_ty:
        mal("tipo de maquina: %s = %s (template %s)" % (a, fmt(v), fmt(vt)))
        if ruta(ty_asm).startswith(ruta(prj)) and usuarios_tipo(ty_asm) == 1:
            plan(ty_asm, a, vt, "tipo DFIG = template")
    # elemento maquina (salvo ngnum, pgini, conexion)
    d_asm = [(a, leer(asm, a), leer(t_asm, a)) for a in ATR_ASM
             if leer(t_asm, a) is not None and not igual(leer(asm, a), leer(t_asm, a))]
    if not d_asm:
        ok("elemento DFIG = template en %s" % ", ".join(ATR_ASM))
    for a, v, vt in d_asm:
        mal("elemento DFIG: %s = %s (template %s)" % (a, fmt(v), fmt(vt)))
        plan(asm, a, vt, "DFIG = template")
    cpm = leer(asm, "c_pmod")
    if comp is not None:
        if mismo(cpm, comp):
            ok("el DFIG apunta a su composite (c_pmod = %s)" % nombre(comp))
        else:
            mal("c_pmod del DFIG = %s (esperado %s)" % (fmt(cpm), nombre(comp)))
            plan(asm, "c_pmod", comp, "enlace al composite")
    # bloques y medidas: SOLO los elementos del composite del template (su pelm), no
    # cualquier objeto con el mismo nombre dentro de la carpeta del template
    t_comps = [c for c in (tpl.GetContents("*.ElmComp", 1) or [])
               if any(e is not None and clase(e) == "ElmAsm" for e in (leer(c, "pelm") or []))]
    P("  template usado: %s" % ruta(tpl))
    P("  composites del template con maquina en sus slots: %d %s"
      % (len(t_comps), [nombre(c) for c in t_comps]))
    t_elems = {}
    duplicados = set()
    if t_comps:
        for e in (leer(t_comps[0], "pelm") or []):
            if e is None:
                continue
            k = (clase(e), nombre(e))
            if k in t_elems:
                duplicados.add(k)
            t_elems[k] = e
    otros_tpl = [o for o in (app.GetGlobalLibrary().GetContents("*.IntTemplate", 1) or [])
                 if nombre(o) == TPL_NOMBRE]
    if len(otros_tpl) > 1:
        mal("hay %d templates con el nombre '%s' en la libreria global: %s"
            % (len(otros_tpl), TPL_NOMBRE, [ruta(o) for o in otros_tpl]))
    if len(t_comps) != 1 or duplicados:
        mal("la referencia del template es ambigua (composites %d, nombres repetidos %s): "
            "las diferencias se reportan pero NO se corrigen" % (len(t_comps), sorted(duplicados)))
    ambiguo = len(t_comps) != 1 or bool(duplicados) or len(otros_tpl) > 1
    ATR_MED = {"StaPqmea": ["i_mode", "i_orient"], "StaVmea": ["i_mode", "Unom"],
               "ElmPhi__pll": ["Kp", "Ki"]}

    def nombres_param(dsl):
        blk = leer(dsl, "typ_id")
        sp = leer(blk, "sParams") if blk is not None else None
        txt = sp if isinstance(sp, str) else ",".join(map(str, sp or []))
        return [s.strip() for s in txt.split(",") if s.strip()]

    for e in (list(leer(comp, "pelm") or []) if comp is not None else []):
        if e is None or clase(e) not in ("ElmDsl", "StaPqmea", "StaVmea", "ElmPhi__pll"):
            continue
        te = t_elems.get((clase(e), nombre(e)))
        if te is None:
            mal("%s (%s) no existe en el composite del template: no se compara" % (nombre(e), clase(e)))
            continue
        if clase(e) == "ElmDsl":
            if nombre(leer(e, "typ_id")) != nombre(leer(te, "typ_id")):
                mal("bloque %s usa la definicion %s (template %s)"
                    % (nombre(e), nombre(leer(e, "typ_id")), nombre(leer(te, "typ_id"))))
            pv, pt = list(leer(e, "params") or []), list(leer(te, "params") or [])
            nom_p = nombres_param(e)
            if igual(pv, pt):
                ok("bloque %-24s %2d parametros = template" % (nombre(e), len(pt)))
            else:
                dif = [(i, a, b) for i, (a, b) in enumerate(zip(pv, pt)) if not igual(a, b)]
                mal("bloque %s difiere del template (NO se corrige; decidir a mano):" % nombre(e))
                for i, a, b in dif:
                    P("          %-14s proyecto = %-8s template = %s"
                      % (nom_p[i] if i < len(nom_p) else "param[%d]" % i, fmt(a), fmt(b)))
                if len(pv) != len(pt):
                    P("          longitud %d (proyecto) vs %d (template)" % (len(pv), len(pt)))
        else:
            for a in ATR_MED[clase(e)]:
                if leer(te, a) is None:
                    continue
                if igual(leer(e, a), leer(te, a)):
                    ok("%s.%s = %s (template)" % (nombre(e), a, fmt(leer(e, a))))
                else:
                    mal("%s.%s = %s (template %s)" % (nombre(e), a, fmt(leer(e, a)), fmt(leer(te, a))))
                    if not ambiguo:
                        plan(e, a, leer(te, a), "%s = template" % nombre(e))
            if clase(e) == "StaPqmea" and leer(te, "Snom") is not None:
                esperado = N_MAQ * float(leer(te, "Snom"))
                if igual(leer(e, "Snom"), esperado):
                    ok("%s.Snom = %s MVA (= %d maquinas x %s MVA)" % (nombre(e), fmt(esperado), N_MAQ,
                                                                    fmt(leer(te, "Snom"))))
                else:
                    mal("%s.Snom = %s MVA; con %d maquinas debe ser %s MVA (en Mod(7) este error "
                        "impedia inicializar la turbina)" % (nombre(e), fmt(leer(e, "Snom")), N_MAQ, fmt(esperado)))
                    plan(e, "Snom", esperado, "base de la medida PQ del parque agregado")

# =============================================================================
# G. RED BASE (9 barras): frecuencias, lineas, despacho y cargas (solo informa)
# =============================================================================
P("")
P("G. RED BASE DEL 9 BARRAS (solo informa)")
for n in (prj.GetContents("*.ElmNet", 1) or []):
    if nombre(n) == PROYECTO:
        (ok if igual(leer(n, "frnom"), F_RED) else mal)("red %s a %s Hz" % (nombre(n), fmt(leer(n, "frnom"))))
tipos_vistos = {}
for o in list(lineas) + list(trafos) + list(asms):
    ty = leer(o, "typ_id")
    if ty is not None:
        tipos_vistos[ruta(ty)] = ty
malf = [(nombre(t), fmt(leer(t, "frnom", leer(t, "frequ")))) for t in tipos_vistos.values()
        if not igual(leer(t, "frnom", leer(t, "frequ")), F_RED)]
if malf:
    mal("tipos que no estan a %.0f Hz: %s" % (F_RED, malf))
else:
    ok("los %d tipos en uso estan a %.0f Hz" % (len(tipos_vistos), F_RED))
LIN9 = {"Line 4-5": (5.29, 44.965, 332.70, 100.0), "Line 4-9": (16.928, 85.169, 578.45, 189.4),
        "Line 5-6": (8.993, 48.668, 298.69, 108.2), "Line 6-7": (20.631, 89.93, 676.75, 200.0),
        "Line 7-8": (6.2951, 53.3232, 395.08, 118.6), "Line 8-9": (4.4965, 38.088, 281.66, 84.7)}
for nl, (R1, X1, B1, L) in LIN9.items():
    l = next((x for x in lineas if nombre(x) == nl), None)
    ty = leer(l, "typ_id") if l is not None else None
    if ty is None:
        mal("%s no encontrada o sin tipo" % nl)
        continue
    Lr = float(leer(l, "dline"))
    tot = {a: float(leer(ty, a, 0) or 0) * Lr for a in ("rline", "xline", "bline", "rline0", "xline0", "bline0")}
    bien = (igual(Lr, L, 2e-3) and igual(tot["rline"], R1, 1e-3) and igual(tot["xline"], X1, 1e-3)
            and igual(tot["bline"], B1, 1e-3) and igual(tot["xline0"] / X1, 2.817, 2e-3)
            and igual(tot["bline0"] / B1, 0.6, 1e-3))
    (ok if bien else mal)("%s: %.1f km, Z1 = %.3f + j%.3f, B1 = %.2f uS, X0/X1 = %.3f, B0/B1 = %.2f"
                          % (nl, Lr, tot["rline"], tot["xline"], tot["bline"], tot["xline0"] / X1,
                             tot["bline0"] / B1 if B1 else 0))
GENS = {"G1": None, "G2": 163.0, "G3": 85.0}
for g in (app.GetCalcRelevantObjects("*.ElmSym") or []):
    esperado = GENS.get(nombre(g))
    pg = float(leer(g, "pgini", 0) or 0) * float(leer(g, "ngnum", 1) or 1)
    txt = "%s: pgini x ngnum = %.1f MW, en servicio = %s" % (nombre(g), pg, not int(leer(g, "outserv", 0) or 0))
    if esperado is None:
        P("  ..  %s (slack)" % txt)
    else:
        (ok if igual(pg, esperado, 1e-3) else mal)(txt + " (ejemplo: %.1f)" % esperado)
CARGAS = {"Load 4": (125.0, 50.0), "Load 6": (90.0, 30.0), "Load 8": (100.0, 35.0)}
for c in (app.GetCalcRelevantObjects("*.ElmLod") or []):
    e = CARGAS.get(nombre(c))
    pq = (float(leer(c, "plini", 0) or 0), float(leer(c, "qlini", 0) or 0))
    if e is None:
        mal("carga no esperada: %s = %.1f MW / %.1f Mvar" % (nombre(c), pq[0], pq[1]))
    else:
        (ok if igual(pq[0], e[0], 1e-3) and igual(pq[1], e[1], 1e-3) else mal)(
            "%s = %.1f MW / %.1f Mvar (ejemplo %.0f / %.0f)" % (nombre(c), pq[0], pq[1], e[0], e[1]))

# =============================================================================
# D. CAPACITOR SERIE
# =============================================================================
P("")
P("D. CAPACITOR SERIE EN LINE 4-9")
l49 = next((l for l in lineas if nombre(l) == "Line 4-9"), None)
c9 = None
if l49 is None:
    mal("no encontre Line 4-9")
else:
    a, b = extremos(l49)
    P("  Line 4-9 conecta %s - %s" % (nombre(a), nombre(b)))
    en_servicio(l49, "Line 4-9")
if not scaps:
    mal("no hay ningun capacitor serie (ElmScap)")
    for s in shnts:
        P("      (hay un elemento en derivacion %s en %s: un capacitor shunt NO sirve)"
          % (nombre(s), nombre(terminal_de(leer(s, "bus1")))))
elif len(scaps) > 1:
    mal("hay %d capacitores serie: %s (esperado 1)" % (len(scaps), [nombre(s) for s in scaps]))
for s in scaps:
    a, b = extremos(s)
    en_servicio(s, "capacitor serie")
    P("      datos leidos: %s" % ", ".join("%s=%s" % (x, fmt(leer(s, x))) for x in
          ("ucn", "Ucn", "curn", "Curn", "xcap", "xrea", "capa", "bcap", "tandc", "g0g1", "b0b1",
           "i_sym", "iopt_bal") if leer(s, x) is not None))
    c9 = b if nombre(a) == "Bus 9" else a if nombre(b) == "Bus 9" else None
    if c9 is None:
        mal("%s conecta %s - %s: no esta conectado a Bus 9" % (nombre(s), nombre(a), nombre(b)))
        continue
    ok("%s entre Bus 9 y %s" % (nombre(s), nombre(c9)))
    revisar_tension(c9, 230.0, "barra intermedia del capacitor")
    en_servicio(c9, "barra %s" % nombre(c9))
    # que hay conectado a la barra intermedia: solo capacitor, bypass y Line 4-9
    en_c9 = ramas_en(c9)
    extras = [o for o in en_c9 if not (mismo(o, s) or mismo(o, l49) or
                                        (clase(o) == "ElmCoup" and
                                         set(nombre(x) for x in extremos(o)) == {"Bus 9", nombre(c9)}))]
    for o in extras:
        mal("elemento extra en %s: %s (%s)" % (nombre(c9), nombre(o), clase(o)))
    otros_c9 = [o for o in list(app.GetCalcRelevantObjects("*.ElmLod") or []) +
                list(app.GetCalcRelevantObjects("*.ElmSym") or []) + list(shnts)
                if mismo(terminal_de(leer(o, "bus1")), c9)]
    for o in otros_c9:
        mal("hay %s (%s) conectado a %s" % (nombre(o), clase(o), nombre(c9)))
    if not extras and not otros_c9:
        ok("en %s solo estan el capacitor, el bypass y Line 4-9" % nombre(c9))
    if l49 is not None:
        e49 = extremos(l49)
        if any(mismo(x, c9) for x in e49) and any(nombre(x) == "Bus 4" for x in e49):
            ok("Line 4-9 va de %s a Bus 4 (en serie con el capacitor)" % nombre(c9))
        else:
            mal("Line 4-9 no va de %s a Bus 4: el capacitor no queda en serie con la linea" % nombre(c9))
    byp = [o for o in coups if set(nombre(x) for x in extremos(o)) == {"Bus 9", nombre(c9)}]
    if not byp:
        mal("no hay interruptor de bypass (ElmCoup) entre Bus 9 y %s" % nombre(c9))
    elif len(byp) > 1:
        mal("hay %d interruptores entre Bus 9 y %s" % (len(byp), nombre(c9)))
    for o in byp:
        P("      bypass %s: tipo de interruptor %s, on_off = %s" % (nombre(o), leer(o, "aUsage"), leer(o, "on_off")))
        if int(leer(o, "on_off", 0) or 0) == 0:
            ok("bypass %s ABIERTO (capacitor en servicio)" % nombre(o))
        else:
            mal("bypass %s CERRADO: el capacitor queda puenteado" % nombre(o))
            plan(o, "on_off", 0, "abrir bypass del capacitor")
    P("      objetivo: Xc = %.2f ohm (50 %% de X1 de Line 4-9; a 50 Hz C = %.2f uF); se mide en el flujo (F)"
      % (XC_OBJ, 1e6 / (2 * math.pi * F_RED * XC_OBJ)))
    P("      MOV (varistor) en paralelo: pendiente, no se revisa todavia")

# =============================================================================
# E. NOMBRES
# =============================================================================
P("")
P("E. NOMBRES")
todos = {(clase(o), nombre(o)) for o in list(lineas) + list(trafos)}
for o, clave in ((cable, "cable"), (tw, "T"), (lin, "lin")):
    nn = NOMBRES[clave]
    if nombre(o) == nn:
        ok("%s ya se llama %s" % (clase(o), nn))
    elif (clase(o), nn) in todos:
        mal("no renombro %s a '%s': ya existe otro con ese nombre" % (nombre(o), nn))
    else:
        P("  ->  %s -> %s" % (nombre(o), nn))
        plan(o, "loc_name", nn, "nombre")

# =============================================================================
# F. FLUJO Y CORTOCIRCUITO
# =============================================================================
ldf = app.GetFromStudyCase("ComLdf")


def cmath_rect(mod, ang_deg):
    return complex(mod * math.cos(math.radians(ang_deg)), mod * math.sin(math.radians(ang_deg)))


def pot(o, pq, lado):
    """potencia trifasica: m:Psum si existe (flujo desbalanceado da m:P por fase)"""
    v = leer(o, "m:%ssum:%s" % (pq, lado))
    return v if v is not None else leer(o, "m:%s:%s" % (pq, lado))


def inicializar(titulo):
    P("")
    P(titulo)
    inc = app.GetFromStudyCase("ComInc")
    if inc is None:
        P("  (sin ComInc)")
        return
    w = app.GetOutputWindow()
    try:
        if w:
            w.Clear()
    except Exception:
        pass
    P("  ComInc: tipo %s, red %s, paso RMS %s s, paso EMT %s s" % (
        leer(inc, "iopt_sim"), leer(inc, "iopt_net"), fmt(leer(inc, "dtgrd")), fmt(leer(inc, "dtemt"))))
    rc = inc.Execute()
    errores = []
    try:
        errores = [str(m) for m in (w.GetContent() or []) if str(m).strip().lower().startswith("err")] if w else []
    except Exception:
        pass
    if rc == 0 and not errores:
        ok("condiciones iniciales sin errores (ComInc = 0 y ninguna linea 'err')")
    else:
        mal("ComInc = %s con %d lineas de error" % (rc, len(errores)))
        for m in errores[:20]:
            P("        " + m)
    for a in ("s:speed", "s:psie", "c:slip"):
        if leer(asm, a) is not None:
            P("      DFIG %s = %s" % (a, fmt(leer(asm, a))))


def flujo(titulo):
    P("")
    P(titulo)
    rc = ldf.Execute()
    P("  ComLdf -> %s (0 = convergio)" % rc)
    if rc != 0:
        return
    P("  DFIG (%d maquinas): P = %s MW, Q = %s Mvar (trifasico)" % (
        int(leer(asm, "ngnum", 1) or 1), fmt(pot(asm, "P", "bus1")), fmt(pot(asm, "Q", "bus1"))))
    for t in (lv, b1p, bt33, b2p, b9):
        P("  %-12s U = %s pu  ang = %s deg" % (nombre(t), fmt(leer(t, "m:u")), fmt(leer(t, "m:phiu"))))
    for o in (trf, cable, tw, lin):
        P("  %-14s P = %s MW  Q = %s Mvar  carga = %s %%" % (
            nombre(o), fmt(pot(o, "P", "bus1" if clase(o) == "ElmLne" else "bushv")),
            fmt(pot(o, "Q", "bus1" if clase(o) == "ElmLne" else "bushv")),
            fmt(leer(o, "c:loading"))))
    for g in (app.GetCalcRelevantObjects("*.ElmSym") or []):
        P("  %-14s P = %s MW  Q = %s Mvar" % (nombre(g), fmt(pot(g, "P", "bus1")), fmt(pot(g, "Q", "bus1"))))
        pg = pot(g, "P", "bus1")
        if pg is not None and float(pg) < 0:
            mal("%s absorbe %.1f MW (funciona como motor): falta decidir el despacho con el parque"
                % (nombre(g), -float(pg)))
    try:
        du = abs(float(leer(bt33, "m:u")) - float(leer(b2p, "m:u")))
        pt = abs(float(pot(tw, "P", "bushv") or 0))
        if pt > 10 and du < 1e-4:
            mal("T WF lleva %.0f MW sin caida de tension (%.1e pu): su impedancia es cero" % (pt, du))
    except Exception:
        pass
    for s in scaps:
        a, b = extremos(s)
        try:
            def fasor(t):
                ul = leer(t, "m:Ul")
                if ul is None:
                    ul = float(leer(t, "m:u", leer(t, "m:u1"))) * unom(t)
                ang = leer(t, "m:phiu")
                if ang is None:
                    ang = leer(t, "m:phiu1")
                return cmath_rect(float(ul) / math.sqrt(3), float(ang))
            va, vb = fasor(a), fasor(b)
            i = leer(s, "m:I:bus1")
            if i is None:
                i = leer(s, "m:I1:bus1")
            i = float(i)
            P("  capacitor %s: I = %.3f kA, |dV| = %.2f kV fase, carga = %s %%"
              % (nombre(s), i, abs(va - vb), fmt(leer(s, "c:loading"))))
            if i < 1e-3:
                mal("por el capacitor no pasa corriente (bypass cerrado o linea abierta)")
                continue
            xc = abs(va - vb) / i
            (ok if igual(xc, XC_OBJ, 0.05) else mal)(
                "capacitor %s: |dV|/I = %.2f ohm medido en el flujo (objetivo %.1f ohm, tolerancia 5 %%)"
                % (nombre(s), xc, XC_OBJ))
        except Exception as exc:
            P("  (no pude medir la reactancia del capacitor desde el flujo: %s)" % exc)


def cortocircuito(titulo):
    P("")
    P(titulo)
    shc = app.GetFromStudyCase("ComShc")
    guard = {a: leer(shc, a) for a in ("iopt_shc", "iopt_allbus")}
    try:
        for tipo, etq in (("3psc", "3F"), ("spgf", "1F-T")):
            shc.SetAttribute("iopt_shc", tipo)
            shc.SetAttribute("iopt_allbus", 1)
            rc = shc.Execute()
            for t in (b9, b2p):
                sk = leer(t, "m:Skss")
                extra = ("   SCR (200 MW) = %.1f" % (float(sk) / 200.0)) if (etq == "3F" and sk) else ""
                P("  %-5s %-12s Ik'' = %s kA   Sk'' = %s MVA%s   (rc %s)"
                  % (etq, nombre(t), fmt(leer(t, "m:Ikss")), fmt(sk), extra, rc))
    except Exception as exc:
        P("  (no pude correr el cortocircuito: %s)" % exc)
    finally:
        for a, v in guard.items():
            try:
                if v is not None:
                    shc.SetAttribute(a, v)
            except Exception:
                pass


P("")
P("H. CASO DE ESTUDIO: CONDICIONES INICIALES PARA EMT")
_inc = app.GetFromStudyCase("ComInc")
if _inc is not None:
    for a_, v_ in INC_EMT.items():
        if leer(_inc, a_) is None:
            P("  ..  ComInc.%s no existe en esta version (no se toca)" % a_)
        elif igual(leer(_inc, a_), v_):
            ok("ComInc.%s = %s" % (a_, fmt(v_)))
        else:
            mal("ComInc.%s = %s (para EMT desbalanceado: %s)" % (a_, fmt(leer(_inc, a_)), fmt(v_)))
            plan(_inc, a_, v_, "condiciones iniciales EMT")

flujo("F. FLUJO DE CARGA (estado actual)")
cortocircuito("   CORTOCIRCUITO (estado actual; Bera: SCR 12,9 red fuerte, 2,4 red debil)")
if ldf.Execute() == 0:
    inicializar("   CONDICIONES INICIALES DE LA SIMULACION (estado actual)")

# =============================================================================
# RESUMEN / APLICAR
# =============================================================================
P("")
P("RESUMEN: %d OK, %d observaciones" % (N_OK[0], N_MAL[0]))
P("CORRECCIONES PLANEADAS: %d cambios de atributo, %d copias de tipo" % (len(CAMBIOS), len(COPIAS_TIPO)))
for o, a, v, d in CAMBIOS:
    P("   %-28s %-8s %s -> %s   (%s)" % (nombre(o), a, fmt(leer(o, a)), fmt(v), d))
for e, ty, nc, esp in COPIAS_TIPO:
    P("   %s -> '%s' con la especificacion y asignarlo a %s"
      % ("crear tipo nuevo" if ty is None else "copiar tipo %s" % nombre(ty), nc, nombre(e)))

if DRY_RUN or (not CAMBIOS and not COPIAS_TIPO):
    P("")
    P("FIN (no se escribio nada). %s" % ("Si esta bien: DRY_RUN = False." if (CAMBIOS or COPIAS_TIPO)
                                         else "No hay nada que corregir."))
    _f.close()
    sys.exit(0)


def valor_json(v):
    if hasattr(v, "GetClassName"):
        return {"ruta_obj": ruta(v)}
    return v


FALLIDOS = []
RELACIONADOS = {"TypTr2": ["strn", "uktr", "uktrr", "pcutr", "uk0tr", "ur0tr", "uk0rtr", "zx0hl_n",
                           "rtox0_n", "itrdl", "i_uk", "tr2cn_h", "tr2cn_l", "nt2ag"]}


def escribir_seguro(o, a, v, d):
    """escribe, lee de vuelta; si no queda, reintenta una vez y si sigue mal lo anota
    (con los atributos relacionados) y sigue con los demas en vez de abortar"""
    antes = leer(o, a)
    err = None
    for intento in (1, 2):
        try:
            o.SetAttribute(a, v)
        except Exception as exc:
            err = exc
        despues = leer(o, a)
        bien = mismo(despues, v) if hasattr(v, "GetClassName") else igual(despues, v)
        if bien:
            break
    P("   %-28s %-8s %s -> %s  %s" % (nombre(o), a, fmt(antes), fmt(despues),
                                    "OK" if bien else "<<< NO QUEDO (%s)" % (err or "PowerFactory lo cambio")))
    if not bien:
        FALLIDOS.append((o, a, v, despues))
        rel = RELACIONADOS.get(clase(o), [])
        if rel:
            P("        atributos relacionados: %s" % ", ".join(
                "%s=%s" % (x, fmt(leer(o, x))) for x in rel if leer(o, x) is not None))
    return bien


R = []
for o, a, v, d in CAMBIOS:
    R.append({"ruta": ruta(o), "attr": a, "antes": valor_json(leer(o, a))})
for e, ty, nc, esp in COPIAS_TIPO:
    R.append({"ruta": ruta(e), "attr": "typ_id", "antes": valor_json(ty)})
with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(R, indent=1, ensure_ascii=False))
P("")
P("RESPALDO: %s (%d valores)" % (RESPALDO, len(R)))

P("")
P("APLICANDO")
equip = app.GetProjectFolder("equip")
for e, ty, nc, esp in COPIAS_TIPO:
    previo = [x for x in (equip.GetContents("*", 1) or []) if nombre(x) == nc]
    if previo:
        nuevo = previo[0]
        P("   ya existe '%s' en la libreria (de una corrida anterior): se reutiliza" % nc)
    elif ty is None:
        cls_t = "TypLne" if clase(e) == "ElmLne" else "TypTr2"
        nuevo = equip.CreateObject(cls_t, nc)
    else:
        nuevo = equip.AddCopy(ty, nc)
    if nuevo is None:
        abortar("no pude copiar el tipo %s" % nombre(ty))
    for a, v in esp.items():
        if leer(nuevo, a) is None:
            continue
        escribir_seguro(nuevo, a, v, "tipo %s" % nc)
    e.SetAttribute("typ_id", nuevo)
    P("   %s: tipo nuevo %s" % (nombre(e), ruta(nuevo)))
for o, a, v, d in CAMBIOS:
    escribir_seguro(o, a, v, d)

if FALLIDOS:
    P("")
    P("NO SE PUDIERON ESCRIBIR %d VALORES (el resto si quedo):" % len(FALLIDOS))
    for o, a, v, quedo in FALLIDOS:
        P("   %s.%s: pedido %s, quedo %s" % (nombre(o), a, fmt(v), fmt(quedo)))
    P("   -> ponerlos a mano en el dialogo de PowerFactory y volver a correr en DRY_RUN.")

# respaldo definitivo con las rutas FINALES (los nombres pueden haber cambiado)
for r, (o, a, v, d) in zip(R, CAMBIOS):
    r["ruta"] = ruta(o)
for r, (e, ty, nc, esp) in zip(R[len(CAMBIOS):], COPIAS_TIPO):
    r["ruta"] = ruta(e)
with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(R, indent=1, ensure_ascii=False))

flujo("FLUJO DE CARGA DESPUES DE CORREGIR")
cortocircuito("   CORTOCIRCUITO DESPUES DE CORREGIR")
if ldf.Execute() == 0:
    inicializar("   CONDICIONES INICIALES DESPUES DE CORREGIR")
P("")
P("FIN. Ya puedes abrir PowerFactory: los cambios estan guardados.")
P("Vuelve a correr con DRY_RUN = True para confirmar que no queda nada por corregir.")
_f.close()