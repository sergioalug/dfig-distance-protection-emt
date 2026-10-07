# -*- coding: utf-8 -*-
"""
ajustar_ninebus_z0_longitudes.py      (py -3.9; PowerFactory CERRADO)

Segundo ajuste del "Nine-bus System" (ya a 50 Hz y con nombres de Bera):
longitudes reales y secuencia cero de las 6 lineas, tomando a Bera (Ber23)
como guia. Correr desde D:\\Dataset (el respaldo queda junto al script).

DRY_RUN = True por defecto: solo lee, calcula y muestra el plan.

CRITERIO (todo sale de Ber23)
-----------------------------
1. LONGITUDES. Bera dice que su linea 4-5 mide 100 km (Sec. VI.K.1). Con los
   ohmios de esa linea se fija la reactancia por km,
        x1 = X1(Line 4-5) / 100 km = 0,4497 ohm/km,
   y cada linea toma la longitud L = X1_total / x1. Los ohmios y microsiemens
   TOTALES de secuencia positiva no cambian (el flujo de carga debe quedar
   identico). Resultado esperado: 4-5 100 km, 4-9 189 km, 5-6 108 km,
   6-7 200 km, 7-8 119 km, 8-9 85 km; B1 queda entre 2,8 y 3,4 uS/km, que es
   lo tipico de 230 kV (consistencia fisica del criterio).
2. SECUENCIA CERO. De la linea 2'-9 de Bera (Tabla I, 100 km):
        Z1 = 0,96 + j31,18 ohm,  Z0 = 33,6 + j112,9 ohm
   el aporte del retorno por tierra por km es
        (Z0 - Z1)/100 = 0,3264 + j0,8172 ohm/km,
   y se aplica igual a cada linea:  z0 = z1 + (0,3264 + j0,8172) ohm/km.
   Da X0/X1 = 2,82 en todas (rango tipico 2,5-3,5).
   B0: Bera no la da. Se usa B0 = 0,6 * B1 (valor tipico). Constante B0_B1.
3. Solo informa (no toca): datos de secuencia cero de T1-T3 y potencias de
   cortocircuito trifasica y monofasica en las barras de 230 kV (referencia:
   Bera tiene SCR 12,9 en su barra 9 -> Scc ~ 2580 MVA con el parque de 200 MW).

VERIFICACION: flujo de carga antes y despues identico; Z1 total de cada linea
igual; Z0 total = el calculado.
RESPALDO: respaldo_ninebus_z0_antes.json junto al script; RESTAURAR = True
(con DRY_RUN = False) lo deshace.
"""
import sys, os, io, json

# =============================================================================
DRY_RUN = False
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
LINEA_REF = "Line 4-5"            # Bera: 100 km
LONG_REF_KM = 100.0
Z1_BERA = complex(0.96, 31.18)    # linea 2'-9, 100 km (Tabla I de Ber23)
Z0_BERA = complex(33.6, 112.9)
LONG_BERA_KM = 100.0
DZ0 = (Z0_BERA - Z1_BERA) / LONG_BERA_KM     # ohm/km
B0_B1 = 0.6
LINEAS = {"Line 4-5": (4, 5), "Line 4-9": (4, 9), "Line 5-6": (5, 6),
          "Line 6-7": (6, 7), "Line 7-8": (7, 8), "Line 8-9": (8, 9)}
ATR = ["rline", "xline", "bline", "rline0", "xline0", "bline0"]

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "ajustar_ninebus_z0_longitudes.txt")
RESPALDO = os.path.join(DIR, "respaldo_ninebus_z0_antes.json")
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


def igual(a, b, rel=1e-6):
    try:
        a, b = float(a), float(b)
        return abs(a - b) <= max(1e-9, rel * max(abs(a), abs(b)))
    except Exception:
        return a == b


def escribir(o, a, v):
    o.SetAttribute(a, v)
    if not igual(leer(o, a), v):
        abortar("%s.%s no quedo en %s (quedo %s)" % (nombre(o), a, fmt(v), fmt(leer(o, a))))


P("=" * 78)
P("NINE-BUS: LONGITUDES Y SECUENCIA CERO (guia Ber23)  |  DRY_RUN = %s  |  RESTAURAR = %s"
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
redes = [n for n in (prj.GetContents("*.ElmNet", 1) or []) if nombre(n) == PROYECTO]
P("  frecuencia de la red: %s Hz" % ", ".join(fmt(leer(n, "frnom")) for n in redes))
if not redes or not all(igual(leer(n, "frnom"), 50.0) for n in redes):
    abortar("la red no esta a 50 Hz: primero ajustar_ninebus_50hz_bera.py")

# ---------------------------------------------------------------- restaurar
if RESTAURAR:
    if DRY_RUN:
        abortar("RESTAURAR = True requiere DRY_RUN = False")
    if not os.path.isfile(RESPALDO):
        abortar("no existe %s" % RESPALDO)
    R = json.load(io.open(RESPALDO, encoding="utf-8"))
    for r in R:
        objs = [o for o in (prj.GetContents("*." + r["clase"], 1) or []) if nombre(o) == r["nombre"]]
        if len(objs) != 1:
            P("  !! no encontre un unico %s '%s'" % (r["clase"], r["nombre"]))
            continue
        objs[0].SetAttribute(r["attr"], r["antes"])
        P("  %s.%s -> %s" % (r["nombre"], r["attr"], fmt(leer(objs[0], r["attr"]))))
    P("FIN RESTAURAR.")
    _f.close()
    sys.exit(0)

# ---------------------------------------------------------------- lineas
lineas = {nombre(l): l for l in (app.GetCalcRelevantObjects("*.ElmLne") or [])}
P("")
P("1. LINEAS ACTUALES (totales = por km x longitud)")
datos = {}
uso = {}
for l in lineas.values():
    ty = leer(l, "typ_id")
    if ty is not None:
        uso[ruta(ty)] = uso.get(ruta(ty), 0) + 1
for nl, (a, b) in LINEAS.items():
    l = lineas.get(nl)
    if l is None:
        abortar("no encontre la linea '%s' (se corrio el primer script?)" % nl)
    ex = sorted(nombre(terminal_de(leer(l, x))) for x in ("bus1", "bus2"))
    if ex != sorted(["Bus %d" % a, "Bus %d" % b]):
        abortar("%s conecta %s, esperado Bus %d y Bus %d" % (nl, ex, a, b))
    ty = leer(l, "typ_id")
    if ty is None or uso.get(ruta(ty), 0) != 1:
        abortar("el tipo de %s no existe o lo comparten varias lineas" % nl)
    if not ruta(ty).startswith(ruta(prj)):
        abortar("el tipo de %s esta fuera del proyecto" % nl)
    dl = float(leer(l, "dline"))
    nl_par = int(leer(l, "nlnum", 1) or 1)
    if nl_par != 1:
        abortar("%s tiene %d circuitos en paralelo; el script asume 1" % (nl, nl_par))
    v = {x: float(leer(ty, x, 0.0) or 0.0) for x in ATR}
    datos[nl] = dict(linea=l, tipo=ty, L0=dl, R1=v["rline"] * dl, X1=v["xline"] * dl,
                     B1=v["bline"] * dl, R0=v["rline0"] * dl, X0=v["xline0"] * dl,
                     B0=v["bline0"] * dl, v=v)
    P("  %-9s %-18s L = %6.1f km  Z1 = %7.3f + j%7.3f ohm  B1 = %7.2f uS  Z0 = %.3f + j%.3f  B0 = %.2f"
      % (nl, nombre(ty), dl, datos[nl]["R1"], datos[nl]["X1"], datos[nl]["B1"],
         datos[nl]["R0"], datos[nl]["X0"], datos[nl]["B0"]))

if igual(datos[LINEA_REF]["L0"], LONG_REF_KM, 1e-3) and datos[LINEA_REF]["X0"] > 0:
    abortar("%s ya mide %.0f km y tiene X0 > 0: el ajuste ya se aplico (RESTAURAR para deshacer)"
            % (LINEA_REF, LONG_REF_KM))

x1_km = datos[LINEA_REF]["X1"] / LONG_REF_KM
P("")
P("2. PLAN")
P("  x1 = X1(%s) / %.0f km = %.4f ohm/km" % (LINEA_REF, LONG_REF_KM, x1_km))
P("  retorno por tierra de Bera: (Z0-Z1)/km = %.4f + j%.4f ohm/km ; B0 = %.1f B1" % (DZ0.real, DZ0.imag, B0_B1))
plan = {}
P("  %-9s %7s %9s %9s %9s %9s %9s %9s %7s %6s" % ("linea", "L km", "r1/km", "x1/km", "b1 uS/km",
                                                  "r0/km", "x0/km", "b0 uS/km", "X0/X1", "R0 tot"))
for nl, d in datos.items():
    L = d["X1"] / x1_km
    n = dict(L=L, rline=d["R1"] / L, xline=d["X1"] / L, bline=d["B1"] / L)
    n["rline0"] = n["rline"] + DZ0.real
    n["xline0"] = n["xline"] + DZ0.imag
    n["bline0"] = B0_B1 * n["bline"]
    plan[nl] = n
    P("  %-9s %7.1f %9.5f %9.5f %9.4f %9.5f %9.5f %9.4f %7.3f %6.1f"
      % (nl, L, n["rline"], n["xline"], n["bline"], n["rline0"], n["xline0"], n["bline0"],
         n["xline0"] / n["xline"], n["rline0"] * L))

# ---------------------------------------------------------------- trafos (info)
P("")
P("3. TRANSFORMADORES (solo informa: secuencia cero)")
for t in sorted(app.GetCalcRelevantObjects("*.ElmTr2") or [], key=nombre):
    ty = leer(t, "typ_id")
    P("  %-4s %-6s grupo %-6s AT %s / BT %s  uk %s %%  uk0 %s %%  ur0 %s %%  Sn %s MVA"
      % (nombre(t), nombre(ty), leer(ty, "vecgrp"), leer(ty, "tr2cn_h"), leer(ty, "tr2cn_l"),
         fmt(leer(ty, "uktr")), fmt(leer(ty, "uk0tr")), fmt(leer(ty, "ur0tr")), fmt(leer(ty, "strn"))))

# ---------------------------------------------------------------- flujo antes
ldf = app.GetFromStudyCase("ComLdf")
terms = sorted([t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])], key=nombre)
lins = [d["linea"] for d in datos.values()]


def foto():
    rc = ldf.Execute()
    vals = []
    for t in terms:
        vals += [(t, "m:u", leer(t, "m:u")), (t, "m:phiu", leer(t, "m:phiu"))]
    for l in lins:
        vals += [(l, "m:P:bus1", leer(l, "m:P:bus1")), (l, "m:Q:bus1", leer(l, "m:Q:bus1"))]
    return rc, vals


def cortocircuitos(titulo):
    P("")
    P(titulo)
    shc = app.GetFromStudyCase("ComShc")
    if shc is None:
        P("  (sin ComShc)")
        return
    guard = {a: leer(shc, a) for a in ("iopt_shc", "iopt_allbus", "shcobj")}
    try:
        for tipo, etq in (("3psc", "3F"), ("spgf", "1F-T")):
            shc.SetAttribute("iopt_shc", tipo)
            shc.SetAttribute("iopt_allbus", 1)   # todas las barras
            rc = shc.Execute()
            for t in terms:
                if float(leer(t, "uknom", 0) or 0) < 100:
                    continue
                P("  %-5s %-6s Ik'' = %s kA  (fase A: %s kA)   Sk'' = %s MVA   (rc %s)"
                  % (etq, nombre(t), fmt(leer(t, "m:Ikss")), fmt(leer(t, "m:Ikss:A")),
                     fmt(leer(t, "m:Skss")), rc))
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
P("4. FLUJO DE CARGA ANTES")
rc0, F0 = foto()
P("  ComLdf -> %s" % rc0)
cortocircuitos("5. CORTOCIRCUITO ANTES (con Z0 = 0 en las lineas, la 1F-T no es fisica)")

if DRY_RUN:
    P("")
    P("FIN DEL PLAN (no se escribio nada). Si esta bien: DRY_RUN = False.")
    _f.close()
    sys.exit(0)

# ---------------------------------------------------------------- respaldo
R = []
for nl, d in datos.items():
    R.append({"clase": "ElmLne", "nombre": nl, "attr": "dline", "antes": d["L0"]})
    for a in ATR:
        R.append({"clase": "TypLne", "nombre": nombre(d["tipo"]), "attr": a, "antes": d["v"][a]})
with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(R, indent=1, ensure_ascii=False))
P("")
P("6. RESPALDO: %s (%d valores)" % (RESPALDO, len(R)))

# ---------------------------------------------------------------- escritura
P("")
P("7. ESCRITURA")
for nl, d in datos.items():
    n = plan[nl]
    for a in ATR:
        escribir(d["tipo"], a, n[a])
    escribir(d["linea"], "dline", n["L"])
    ty, L = d["tipo"], float(leer(d["linea"], "dline"))
    R1, X1, B1 = leer(ty, "rline") * L, leer(ty, "xline") * L, leer(ty, "bline") * L
    R0, X0, B0 = leer(ty, "rline0") * L, leer(ty, "xline0") * L, leer(ty, "bline0") * L
    ok = igual(R1, d["R1"]) and igual(X1, d["X1"]) and igual(B1, d["B1"])
    P("  %-9s L = %6.1f km  Z1 = %.3f + j%.3f  B1 = %.2f uS  %s   Z0 = %.2f + j%.2f  B0 = %.2f uS"
      % (nl, L, R1, X1, B1, "(Z1 total igual)" if ok else "<<< Z1 CAMBIO", R0, X0, B0))
    if not ok:
        abortar("el Z1 total de %s cambio" % nl)

P("")
P("8. FLUJO DE CARGA DESPUES (debe ser identico)")
rc1, F1 = foto()
P("  ComLdf -> %s" % rc1)
peor = 0.0
for (o, a, v0), (_, _, v1) in zip(F0, F1):
    if v0 is not None and v1 is not None:
        dif = abs(float(v1) - float(v0))
        peor = max(peor, dif)
        if dif > 1e-4:
            P("  !! %-10s %-9s antes %s  despues %s" % (nombre(o), a, fmt(v0), fmt(v1)))
P("  maxima diferencia: %.2e -> %s" % (peor, "IDENTICO" if peor <= 1e-4 else "REVISAR"))
cortocircuitos("9. CORTOCIRCUITO DESPUES (3F sin cambio; 1F-T ya con Z0 de lineas)")

P("")
P("FIN. Ya puedes abrir PowerFactory: los cambios estan guardados.")
P("Pegame todo el archivo ajustar_ninebus_z0_longitudes.txt.")
_f.close()
