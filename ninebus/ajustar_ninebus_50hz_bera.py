# -*- coding: utf-8 -*-
"""
ajustar_ninebus_50hz_bera.py      (py -3.9; PowerFactory CERRADO)

Deja el proyecto de ejemplo "Nine-bus System" de PowerFactory listo para montar
encima el sistema de Bera et al. (Ber23): lo pasa a 50 Hz y renombra barras,
lineas y cargas con la numeracion de la Fig. 1 de Bera. Despues de esto, los
elementos que faltan (barra 2', linea 2'-9, parque DFIG, capacitor serie) se
agregan a mano.

DRY_RUN = True por defecto: solo LEE, valida la topologia, corre un flujo de
carga y muestra el plan. No escribe nada.

QUE HACE (con DRY_RUN = False)
------------------------------
1. FRECUENCIA 60 -> 50 Hz, con el criterio "mismos ohmios":
   - frecuencia nominal de la(s) red(es) (ElmNet.frnom);
   - frecuencia nominal de los tipos de linea (TypLne.frnom). Despues de
     cambiarla se vuelven a escribir R, X y B (secuencia positiva y cero) con
     los valores de antes, por si PowerFactory los recalcula. Asi las lineas
     quedan con los mismos ohmios y microsiemens por km;
   - frecuencia nominal de los tipos de trafo (TypTr2.frnom); sus datos son
     en % y no cambian;
   - cualquier otro tipo del proyecto con frnom = 60 se reporta (no se toca).
   - Bloques DSL con parametros cercanos a 60 se reportan (no se tocan).
2. NOMENCLATURA DE BERA (Fig. 1 del README del dataset):
     barras  PF -> Bera : 1->1, 2->2, 3->3, 4->5, 5->4, 6->6, 7->9, 8->8, 9->7
     lineas  PF -> Bera : Line 4-5 -> Line 4-5   (ahora entre Bera 5 y 4)
                          Line 4-6 -> Line 5-6
                          Line 5-7 -> Line 4-9   (la del capacitor serie)
                          Line 6-9 -> Line 6-7
                          Line 7-8 -> Line 8-9   (la de loc 8)
                          Line 8-9 -> Line 7-8
     cargas              Load A -> Load 4, Load B -> Load 6, Load C -> Load 8
     G1, G2, G3, T1, T2, T3: sin cambio (ya coinciden con Bera).
   El nombre nuevo de cada linea se CALCULA de las barras a las que esta
   conectada (no del nombre viejo). Los tipos de linea usados por una sola
   linea se renombran "TypLne <linea nueva>". El renombrado se hace en dos
   pasos (nombre temporal y luego final) porque varios nombres se cruzan.
   La barra 9 de Bera (PF Bus 7) es donde llega la linea 2'-9 del parque.
3. VERIFICACION: flujo de carga antes y despues; tensiones, angulos y flujos
   deben quedar identicos (mismos ohmios). Cualquier diferencia se marca.

RESPALDO Y REVERSA
------------------
Antes de escribir guarda cada valor viejo en respaldo_ninebus_antes.json
(junto al script). Con RESTAURAR = True (y DRY_RUN = False) el script deshace
todo a partir de ese archivo: valores y nombres.
Recomendado ademas: exportar el proyecto a .pfd desde PowerFactory antes.

SI HAY VARIACIONES DE RED ACTIVAS el script se detiene: los cambios quedarian
grabados en la variacion y no en la red base.

COMO SE EJECUTA
---------------
  1. Cierra PowerFactory.
  2. py -3.9 ajustar_ninebus_50hz_bera.py        (DRY_RUN = True)
  3. Pegame ajustar_ninebus_50hz_bera.txt. Si el plan esta bien,
     DRY_RUN = False y otra vez.
"""
import sys, os, io, re, json, math

# =============================================================================
DRY_RUN = False
RESTAURAR = False          # True + DRY_RUN = False: deshace desde el respaldo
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
F_VIEJA = 60.0
F_NUEVA = 50.0

# numeracion PowerFactory -> numeracion Bera (Fig. 1 del README)
BUS_PF_A_BERA = {1: 1, 2: 2, 3: 3, 4: 5, 5: 4, 6: 6, 7: 9, 8: 8, 9: 7}
# topologia esperada del ejemplo (numeracion PF); si no coincide, se aborta
LINEAS_PF = {(4, 5), (4, 6), (5, 7), (6, 9), (7, 8), (8, 9)}
TRAFOS_PF = {(1, 4), (2, 7), (3, 9)}
GENS_PF = {"G1": 1, "G2": 2, "G3": 3}
CARGAS_PF = {5, 6, 8}

ATR_LINEA = ["rline", "xline", "bline", "gline", "rline0", "xline0", "bline0", "gline0"]
ATR_LINEA_INFO = ["cline", "cline0"]

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "ajustar_ninebus_50hz_bera.txt")
RESPALDO = os.path.join(DIR, "respaldo_ninebus_antes.json")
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


def fmt(v):
    if isinstance(v, float):
        return "%.6g" % v
    return str(v)


def terminal_de(cub):
    t = leer(cub, "cterm")
    if t is None:
        try:
            t = cub.GetParent()
        except Exception:
            t = None
    return t


def num_bus(term):
    """'Bus 7' -> 7 ; otra cosa -> None"""
    m = re.match(r"^\s*Bus\s*0*(\d+)\s*$", nombre(term), re.IGNORECASE)
    return int(m.group(1)) if m else None


def igual(a, b):
    try:
        a, b = float(a), float(b)
        return abs(a - b) <= max(1e-9, 1e-6 * max(abs(a), abs(b)))
    except Exception:
        return a == b


def del_proyecto(o, prj):
    return ruta(o).startswith(ruta(prj))


# =============================================================================
P("=" * 78)
P("AJUSTE NINE-BUS -> 50 Hz + NOMENCLATURA BERA  |  DRY_RUN = %s  |  RESTAURAR = %s"
  % (DRY_RUN, RESTAURAR))
P("=" * 78)

if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar el proyecto '%s'" % PROYECTO)
prj = app.GetActiveProject()
P("  proyecto : %s" % ruta(prj))
caso = app.GetActiveStudyCase()
P("  caso     : %s" % nombre(caso))
if caso is None:
    abortar("el proyecto no tiene caso de estudio activo")

try:
    vars_act = app.GetActiveNetworkVariations() or []
except Exception:
    vars_act = []
if vars_act:
    abortar("hay variaciones de red activas (%s): desactivalas primero"
            % ", ".join(nombre(v) for v in vars_act))

redes = [n for n in (prj.GetContents("*.ElmNet", 1) or [])]
P("  redes    : %s" % ", ".join("%s (%s Hz)" % (nombre(n), fmt(leer(n, "frnom"))) for n in redes))


# =============================================================================
# MODO RESTAURAR
# =============================================================================
def buscar_obj(cls, nom):
    return [o for o in (prj.GetContents("*." + cls, 1) or []) if nombre(o) == nom]


if RESTAURAR:
    if DRY_RUN:
        abortar("RESTAURAR = True requiere DRY_RUN = False")
    if not os.path.isfile(RESPALDO):
        abortar("no existe %s" % RESPALDO)
    R = json.load(io.open(RESPALDO, encoding="utf-8"))
    P("")
    P("RESTAURANDO desde %s" % RESPALDO)
    for r in R["atributos"]:      # orden original: primero frnom, luego R/X/B
        objs = buscar_obj(r["clase"], r["nombre_final"])
        if len(objs) != 1:
            P("   !! no encontre un unico %s '%s' (%d)" % (r["clase"], r["nombre_final"], len(objs)))
            continue
        objs[0].SetAttribute(r["attr"], r["antes"])
        P("   %s.%s -> %s" % (r["nombre_final"], r["attr"], fmt(leer(objs[0], r["attr"]))))
    ren = []
    for r in R["renombres"]:
        objs = buscar_obj(r["clase"], r["despues"])
        if len(objs) == 1:
            ren.append((objs[0], r["antes"]))
        else:
            P("   !! no encontre un unico %s '%s'" % (r["clase"], r["despues"]))
    for i, (o, _) in enumerate(ren):
        o.SetAttribute("loc_name", "__rest_%03d" % i)
    for o, antes in ren:
        o.SetAttribute("loc_name", antes)
        P("   nombre -> %s" % nombre(o))
    P("")
    P("FIN RESTAURAR. Corre de nuevo con RESTAURAR = False y DRY_RUN = True para ver el estado.")
    _f.close()
    sys.exit(0)

# =============================================================================
# 0. ESTADO Y TOPOLOGIA
# =============================================================================
if all(igual(leer(n, "frnom"), F_NUEVA) for n in redes) and os.path.isfile(RESPALDO):
    abortar("la red ya esta a 50 Hz y existe el respaldo: el ajuste ya se aplico. "
            "Para deshacer: RESTAURAR = True.")

terms = app.GetCalcRelevantObjects("*.ElmTerm") or []
lineas = app.GetCalcRelevantObjects("*.ElmLne") or []
trafos = app.GetCalcRelevantObjects("*.ElmTr2") or []
gens = app.GetCalcRelevantObjects("*.ElmSym") or []
cargas = app.GetCalcRelevantObjects("*.ElmLod") or []

P("")
P("0. TOPOLOGIA DEL EJEMPLO (numeracion PowerFactory)")
bus = {}
for t in terms:
    n = num_bus(t)
    if n is not None:
        if n in bus:
            abortar("hay dos barras llamadas 'Bus %d'" % n)
        bus[n] = t
P("  barras: %s   (otras: %s)" % (sorted(bus), [nombre(t) for t in terms if num_bus(t) is None]))
if set(bus) != set(range(1, 10)):
    abortar("no encontre exactamente Bus 1 ... Bus 9 (los nombres ya cambiaron o no es el ejemplo)")


def extremos(o, a, b):
    return tuple(sorted(x for x in (num_bus(terminal_de(leer(o, a))), num_bus(terminal_de(leer(o, b))))
                        if x is not None))


top_l = {}
for l in lineas:
    e = extremos(l, "bus1", "bus2")
    P("  %-12s  Bus %s  long %.1f km  tipo %s" % (nombre(l), " - Bus ".join(map(str, e)),
                                                 float(leer(l, "dline", 0) or 0), nombre(leer(l, "typ_id"))))
    top_l[e] = l
top_t = {}
for t in trafos:
    e = extremos(t, "bushv", "buslv")
    P("  %-12s  Bus %s  tipo %s" % (nombre(t), " - Bus ".join(map(str, e)), nombre(leer(t, "typ_id"))))
    top_t[e] = t
bus_gen = {nombre(g): num_bus(terminal_de(leer(g, "bus1"))) for g in gens}
bus_car = {nombre(c): num_bus(terminal_de(leer(c, "bus1"))) for c in cargas}
P("  generadores: %s" % bus_gen)
P("  cargas     : %s" % bus_car)

errores = []
if set(top_l) != LINEAS_PF or len(top_l) != len(lineas):
    errores.append("lineas: %s (esperado %s)" % (sorted(top_l), sorted(LINEAS_PF)))
if set(top_t) != TRAFOS_PF or len(top_t) != len(trafos):
    errores.append("trafos: %s (esperado %s)" % (sorted(top_t), sorted(TRAFOS_PF)))
if bus_gen != GENS_PF:
    errores.append("generadores: %s (esperado %s)" % (bus_gen, GENS_PF))
if set(bus_car.values()) != CARGAS_PF or len(bus_car) != 3:
    errores.append("cargas en barras %s (esperado %s)" % (sorted(bus_car.values()), sorted(CARGAS_PF)))
if errores:
    for e in errores:
        P("  !! " + e)
    abortar("la topologia no es la del ejemplo esperado; no toco nada")
P("  topologia OK: es el 9 barras de Anderson/WSCC")

# =============================================================================
# 1. PLAN DE RENOMBRADO (calculado de la topologia)
# =============================================================================
P("")
P("1. RENOMBRADO A NUMERACION BERA")
renombres = []           # (objeto, nombre_nuevo)
for n, t in sorted(bus.items()):
    renombres.append((t, "Bus %d" % BUS_PF_A_BERA[n]))
for e, l in sorted(top_l.items()):
    a, b = sorted(BUS_PF_A_BERA[x] for x in e)
    renombres.append((l, "Line %d-%d" % (a, b)))
for c in cargas:
    renombres.append((c, "Load %d" % BUS_PF_A_BERA[bus_car[nombre(c)]]))

# tipos de linea: renombrar solo si los usa una sola linea y estan en el proyecto
uso_tipo = {}
for l in lineas:
    ty = leer(l, "typ_id")
    if ty is not None:
        uso_tipo.setdefault(ruta(ty), []).append(l)
nuevo_de = {ruta(o): nn for o, nn in renombres}
for rt, ls in uso_tipo.items():
    ty = leer(ls[0], "typ_id")
    if len(ls) == 1 and del_proyecto(ty, prj):
        renombres.append((ty, "TypLne %s" % nuevo_de[ruta(ls[0])]))
    else:
        P("  tipo %s: lo usan %d lineas o esta fuera del proyecto -> no se renombra" % (nombre(ty), len(ls)))

P("  %-22s %-10s  ->  %s" % ("objeto", "clase", "nombre nuevo"))
for o, nn in renombres:
    marca = "" if nombre(o) != nn else "   (sin cambio)"
    P("  %-22s %-10s  ->  %s%s" % (nombre(o), clase(o), nn, marca))
nuevos = [(clase(o), nn) for o, nn in renombres]
if len(set(nuevos)) != len(nuevos):
    abortar("el plan produce nombres repetidos")
# choque con objetos que no se renombran
ids_ren = {ruta(o) for o, _ in renombres}
for cls in ("ElmTerm", "ElmLne", "ElmLod", "TypLne"):
    for o in (prj.GetContents("*." + cls, 1) or []):
        if ruta(o) not in ids_ren and (cls, nombre(o)) in nuevos:
            abortar("ya existe otro %s llamado '%s'" % (cls, nombre(o)))

# =============================================================================
# 2. PLAN DE FRECUENCIA
# =============================================================================
P("")
P("2. FRECUENCIA %.0f -> %.0f Hz (mismos ohmios)" % (F_VIEJA, F_NUEVA))
tipos_lin = []
for l in lineas:
    ty = leer(l, "typ_id")
    if ty is not None and all(ty is not x and ruta(ty) != ruta(x) for x in tipos_lin):
        tipos_lin.append(ty)
tipos_tr = []
for t in trafos:
    ty = leer(t, "typ_id")
    if ty is not None and all(ruta(ty) != ruta(x) for x in tipos_tr):
        tipos_tr.append(ty)

cambios_f = []           # (objeto, frnom viejo)
for n in redes:
    P("  red   %-22s frnom %s" % (nombre(n), fmt(leer(n, "frnom"))))
    cambios_f.append(n)
for ty in tipos_lin + tipos_tr:
    fuera = not del_proyecto(ty, prj)
    P("  tipo  %-22s %-7s frnom %s%s" % (nombre(ty), clase(ty), fmt(leer(ty, "frnom")),
                                         "   <<< FUERA DEL PROYECTO" if fuera else ""))
    if fuera:
        abortar("el tipo %s esta en una libreria externa; copialo al proyecto primero" % nombre(ty))
    cambios_f.append(ty)
for ty in tipos_lin:
    P("        %s: %s" % (nombre(ty), ", ".join("%s=%s" % (a, fmt(leer(ty, a))) for a in ATR_LINEA + ATR_LINEA_INFO)))

ids_f = {ruta(o) for o in cambios_f}
otros = [o for o in (prj.GetContents("*.Typ*", 1) or [])
         if ruta(o) not in ids_f and igual(leer(o, "frnom", -1), F_VIEJA)]
if otros:
    P("  otros tipos con frnom = 60 (NO se tocan, revisar): %s"
      % ", ".join("%s (%s)" % (nombre(o), clase(o)) for o in otros))
dsl = app.GetCalcRelevantObjects("*.ElmDsl") or []
comps = app.GetCalcRelevantObjects("*.ElmComp") or []
P("  controladores: %d ElmComp, %d ElmDsl" % (len(comps), len(dsl)))
for d in dsl:
    par = leer(d, "params") or []
    sosp = [(i, v) for i, v in enumerate(par) if isinstance(v, (int, float)) and
            any(abs(v - x) < 0.5 for x in (60.0, 59.5, 60.5, 3600.0, 376.99, 377.0))]
    ty = leer(d, "typ_id")
    P("     %-22s %-26s params=%d%s" % (nombre(d), nombre(ty), len(par),
                                        ("   sospechosos (indice, valor): %s" % sosp) if sosp else ""))

# =============================================================================
# 3. FLUJO DE CARGA ANTES
# =============================================================================
ldf = app.GetFromStudyCase("ComLdf")


def foto():
    rc = ldf.Execute()
    d = {"rc": rc, "val": []}
    for t in bus.values():
        d["val"].append((t, "m:u", leer(t, "m:u")))
        d["val"].append((t, "m:phiu", leer(t, "m:phiu")))
    for o in lineas + trafos:
        d["val"].append((o, "m:P:bus1", leer(o, "m:P:bus1")))
        d["val"].append((o, "m:Q:bus1", leer(o, "m:Q:bus1")))
    for g in gens:
        d["val"].append((g, "m:P:bus1", leer(g, "m:P:bus1")))
        d["val"].append((g, "m:Q:bus1", leer(g, "m:Q:bus1")))
    return d


P("")
P("3. FLUJO DE CARGA ANTES")
F0 = foto()
P("  ComLdf -> %s (0 = convergio)" % F0["rc"])
for t in [bus[k] for k in sorted(bus)]:
    P("  %-8s -> Bera %-6s U = %s pu  ang = %s deg" % (
        nombre(t), "Bus %d" % BUS_PF_A_BERA[num_bus(t)], fmt(leer(t, "m:u")), fmt(leer(t, "m:phiu"))))

if DRY_RUN:
    P("")
    P("FIN DEL PLAN (no se escribio nada). Si esta bien: DRY_RUN = False y volver a correr.")
    _f.close()
    sys.exit(0)

# =============================================================================
# 4. RESPALDO
# =============================================================================
reg_attr = []            # se completa con el nombre final al terminar
for o in cambios_f:
    reg_attr.append([o, "frnom", leer(o, "frnom")])
for ty in tipos_lin:
    for a in ATR_LINEA:
        v = leer(ty, a)
        if v is not None:
            reg_attr.append([ty, a, v])
reg_ren = [(o, nombre(o), nn) for o, nn in renombres if nombre(o) != nn]
nombre_final = {ruta(o): nn for o, nn in renombres}      # ruta ANTES de renombrar


def guardar_respaldo():
    R = {"proyecto": ruta(prj),
         "atributos": [{"clase": clase(o), "nombre_final": nombre_final.get(ruta(o), nombre(o)),
                        "attr": a, "antes": v} for o, a, v in reg_attr],
         "renombres": [{"clase": clase(o), "antes": an, "despues": de} for o, an, de in reg_ren]}
    with io.open(RESPALDO, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(R, indent=1, ensure_ascii=False))


guardar_respaldo()
P("")
P("4. RESPALDO escrito: %s (%d valores, %d nombres)" % (RESPALDO, len(reg_attr), len(reg_ren)))

# =============================================================================
# 5. ESCRITURA
# =============================================================================
P("")
P("5. FRECUENCIA")
viejos_lin = {ruta(ty): {a: leer(ty, a) for a in ATR_LINEA} for ty in tipos_lin}
for o in cambios_f:
    antes = leer(o, "frnom")
    o.SetAttribute("frnom", F_NUEVA)
    P("   %-22s frnom %s -> %s" % (nombre(o), fmt(antes), fmt(leer(o, "frnom"))))
    if not igual(leer(o, "frnom"), F_NUEVA):
        abortar("no quedo frnom = %.0f en %s" % (F_NUEVA, nombre(o)))
for ty in tipos_lin:
    for a, v in viejos_lin[ruta(ty)].items():
        if v is None:
            continue
        ahora = leer(ty, a)
        if not igual(ahora, v):
            ty.SetAttribute(a, v)
            P("   %-22s %s recalculado por PF (%s) -> repuesto %s" % (nombre(ty), a, fmt(ahora), fmt(leer(ty, a))))
        if not igual(leer(ty, a), v):
            abortar("%s.%s no quedo igual (%s frente a %s)" % (nombre(ty), a, fmt(leer(ty, a)), fmt(v)))
    P("   %-22s R/X/B iguales a antes; C ahora %s / %s uF/km" % (
        nombre(ty), fmt(leer(ty, "cline")), fmt(leer(ty, "cline0"))))

P("")
P("6. NOMBRES")
for i, (o, an, de) in enumerate(reg_ren):
    o.SetAttribute("loc_name", "__tmp_%03d" % i)
for o, an, de in reg_ren:
    o.SetAttribute("loc_name", de)
    ok = nombre(o) == de
    P("   %-22s -> %-22s %s" % (an, nombre(o), "OK" if ok else "<<< NO COINCIDE"))
    if not ok:
        abortar("PowerFactory no acepto el nombre '%s' (el respaldo ya esta guardado)" % de)

# =============================================================================
# 7. VERIFICACION
# =============================================================================
P("")
P("7. FLUJO DE CARGA DESPUES (debe ser identico)")
F1 = foto()
P("  ComLdf -> %s" % F1["rc"])
peor = 0.0
for (o, a, v0), (_, _, v1) in zip(F0["val"], F1["val"]):
    if v0 is None or v1 is None:
        continue
    dif = abs(float(v1) - float(v0))
    peor = max(peor, dif)
    if dif > 1e-4:
        P("  !! %-14s %-9s antes %s  despues %s" % (nombre(o), a, fmt(v0), fmt(v1)))
P("  maxima diferencia (pu, grados, MW, Mvar): %.2e  -> %s" % (peor, "IDENTICO" if peor <= 1e-4 else "REVISAR"))
for t in [bus[k] for k in sorted(bus, key=lambda k: BUS_PF_A_BERA[k])]:
    P("  %-8s U = %s pu  ang = %s deg" % (nombre(t), fmt(leer(t, "m:u")), fmt(leer(t, "m:phiu"))))
for l in sorted(lineas, key=nombre):
    P("  %-10s P = %s MW  Q = %s Mvar (desde bus1)" % (nombre(l), fmt(leer(l, "m:P:bus1")), fmt(leer(l, "m:Q:bus1"))))

P("")
P("FIN. Los cambios quedan en la base de datos de PowerFactory (se ven al abrir el proyecto).")
P("Pegame todo el archivo ajustar_ninebus_50hz_bera.txt.")
_f.close()
