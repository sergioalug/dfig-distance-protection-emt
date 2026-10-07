# -*- coding: utf-8 -*-
"""
inventario_9barras_emt.py        (py -3.9; SOLO LECTURA: no crea, no modifica, no activa proyectos)

Paso 0 del montaje del IEEE 9 barras con parque DFIG en EMT (reproducir Ber23).
Busca lo que ya hay para no construir desde cero:

  1. Proyectos del usuario (nombres) -> por si ya existe un 9 barras.
  2. Ejemplos de 9 barras que trae PowerFactory: en la base de datos (proyectos de
     ejemplo en la libreria global) y en disco (archivos .pfd / .dz bajo la carpeta
     de instalacion). Patrones: nine, 9 bus, 9bus, 9-bus, wscc, anderson.
  3. Templates de aerogeneradores DFIG en la libreria global (el que usamos en Mod(7)
     fue "DIgSILENT DFIG WTG 2.0MW 50Hz"): se busca tambien la version de 60 Hz, porque
     el 9 barras de Ber23 es de 60 Hz. Para cada template: maquina (ElmAsm), tipo
     (frecuencia, potencia, velocidad), composite de control y cuantos bloques tiene.

COMO SE EJECUTA
  Cerrar PowerFactory.   py -3.9 inventario_9barras_emt.py
  Pegame inventario_9barras_emt.txt
"""
import sys, os, io, re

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

SALIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inventario_9barras_emt.txt")
RE_9 = re.compile(r"nine|9[\s_\-]*bus|9[\s_\-]*barras|wscc|anderson", re.IGNORECASE)
RE_WT = re.compile(r"dfig|wtg|wind|type\s*3|doubly", re.IGNORECASE)
PROF_MAX = 7
_f = io.open(SALIDA, "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")
    _f.flush()


try:
    import powerfactory
    app = powerfactory.GetApplication()
    if app is None:
        raise RuntimeError("GetApplication() devolvio None")
except Exception as exc:
    P("ABORTADO: no pude cargar PowerFactory: %s" % exc)
    _f.close()
    sys.exit(1)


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


def contenidos(o, filtro="*"):
    try:
        return list(o.GetContents(filtro) or [])
    except Exception:
        return []


def ruta(o):
    try:
        return o.GetFullName()
    except Exception:
        return nombre(o)


CONTENEDORES = ("IntFolder", "IntLibrary", "IntPrjfolder", "IntTemplate", "IntUser", "IntPrj")


def recorrer(o, visitar, prof=0):
    if o is None or prof > PROF_MAX:
        return
    for h in contenidos(o):
        visitar(h, prof)
        if clase(h) in CONTENEDORES and clase(h) != "IntPrj":
            recorrer(h, visitar, prof + 1)


# ----------------------------------------------------------------------------- 1
P("=" * 90)
P("1) PROYECTOS DEL USUARIO")
usuario = app.GetCurrentUser()
prjs = []
recorrer(usuario, lambda h, p: prjs.append(h) if clase(h) == "IntPrj" else None)
P("  %d proyectos" % len(prjs))
for pj in sorted(prjs, key=nombre):
    marca = "   <-- posible 9 barras" if RE_9.search(nombre(pj)) else ""
    P("   %s%s" % (nombre(pj), marca))

# ----------------------------------------------------------------------------- 2
P("")
P("=" * 90)
P("2) EJEMPLOS DE 9 BARRAS")
glib = app.GetGlobalLibrary()
P("  libreria global: %s" % ruta(glib))
ej = []
recorrer(glib, lambda h, p: ej.append(h) if RE_9.search(nombre(h)) else None)
raiz_db = None
try:
    raiz_db = glib.GetParent()
except Exception:
    pass
if raiz_db is not None:
    recorrer(raiz_db, lambda h, p: ej.append(h) if (RE_9.search(nombre(h)) and clase(h) == "IntPrj") else None)
vistos = set()
for h in ej:
    r = ruta(h)
    if r in vistos:
        continue
    vistos.add(r)
    P("   [%s] %s" % (clase(h), r))
if not vistos:
    P("   (nada en la base de datos con esos nombres)")
P("  en disco (bajo %s):" % PF_DIR)
n_disco = 0
for base, dirs, archivos in os.walk(PF_DIR):
    for a in archivos:
        if a.lower().endswith((".pfd", ".dz", ".pfdz")) and (RE_9.search(a) or "example" in base.lower()):
            P("   %s  (%.1f MB)" % (os.path.join(base, a), os.path.getsize(os.path.join(base, a)) / 1e6))
            n_disco += 1
            if n_disco > 80:
                break
    if n_disco > 80:
        P("   ... (corto en 80)")
        break
if n_disco == 0:
    P("   (ningun .pfd/.dz de ejemplo encontrado)")

# ----------------------------------------------------------------------------- 3
P("")
P("=" * 90)
P("3) TEMPLATES DE AEROGENERADORES EN LA LIBRERIA GLOBAL")
tpls = []
recorrer(glib, lambda h, p: tpls.append(h) if (clase(h) == "IntTemplate" and RE_WT.search(nombre(h))) else None)
if not tpls:
    P("   (ningun IntTemplate con DFIG/WTG/wind en el nombre)")
for t in sorted(tpls, key=nombre):
    P("  * %s" % nombre(t))
    P("      ruta: %s" % ruta(t))
    hijos = contenidos(t)
    P("      contiene: %s" % ", ".join("%s(%s)" % (nombre(h), clase(h)) for h in hijos[:12]))
    for h in hijos:
        if clase(h) in ("ElmAsm", "ElmGenstat", "ElmSym"):
            ty = leer(h, "typ_id")
            P("      maquina %s [%s]: tipo %s | frequ %s Hz | sgn %s | ugn %s | anend %s rpm | ngnum %s | pgini %s"
              % (nombre(h), clase(h), nombre(ty), leer(ty, "frequ"), leer(ty, "sgn"), leer(ty, "ugn"),
                 leer(ty, "anend"), leer(h, "ngnum"), leer(h, "pgini")))
        if clase(h) == "ElmComp":
            pelm = list(leer(h, "pelm") or [])
            P("      composite %s: %d bloques -> %s" % (nombre(h), len(pelm),
                                                       ", ".join(nombre(x) for x in pelm[:17] if x is not None)))

P("")
P("FIN. No se modifico nada.")
_f.close()
