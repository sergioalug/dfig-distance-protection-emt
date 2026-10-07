# -*- coding: utf-8 -*-
"""
sondear_fuentes_emt.py      (py -3.9; PowerFactory CERRADO; SOLO LECTURA)

Paso 1 del camino "reinyectar corrientes de Bera": averigua en ESTA instalacion
de PowerFactory 2021 como se conecta una fuente controlada en EMT, sin tocar
ningun proyecto. Busca en la libreria global (y en el proyecto activo):
  - ranuras de modelos compuestos (BlkSlot) pensadas para fuentes de corriente
    o tension (ElmIac, ElmVac, ElmIacbi, ElmVacbi, ElmFsrc, ElmFile, ElmGenstat)
    y sus senales de entrada y salida -> nombres de las senales que acepta la
    fuente en EMT;
  - definiciones DSL (BlkDef) cuyo nombre sugiera reproduccion de series o
    fuentes (EMT, RMS_to_EMT, replay, file, source, inject, harmonic);
  - objetos de archivo de medicion (ElmFile) de ejemplo y sus atributos.
No crea, cambia ni borra nada.

COMO SE EJECUTA
  py -3.9 sondear_fuentes_emt.py   -> pegame sondear_fuentes_emt.txt
"""
import sys, os, io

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
_f = io.open(os.path.join(DIR, "sondear_fuentes_emt.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")
    _f.flush()


try:
    import powerfactory
    app = powerfactory.GetApplication()
except Exception as exc:
    P("No pude cargar PowerFactory: %s" % exc)
    sys.exit(1)


def leer(o, a):
    try:
        return o.GetAttribute(a)
    except Exception:
        return None


def nombre(o):
    return str(leer(o, "loc_name"))


def ruta(o):
    try:
        return o.GetFullName()
    except Exception:
        return nombre(o)


CLASES = ("ElmIac", "ElmVac", "ElmIacbi", "ElmVacbi", "ElmFsrc", "ElmFile", "ElmGenstat", "ElmImpulse")
PALABRAS = ("emt", "rms_to", "replay", "file", "source", "fuente", "inject", "harmon", "iac", "vac", "current")
ATR_SLOT = ("sInput", "sOutput", "sfiltcls", "clsfilt", "filtcls", "sclass", "cls", "sfilt", "iclass")
ATR_BLK = ("sInput", "sOutput", "sParams", "sInternals", "sAddEquat")


def texto(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ",".join(str(x) for x in v)
    return str(v)


P("SONDEO DE FUENTES CONTROLADAS EN EMT (solo lectura)")
P("PowerFactory: %s" % texto(leer(app, "version") if hasattr(app, "GetAttribute") else ""))
raices = []
try:
    g = app.GetGlobalLibrary()
    if g is not None:
        raices.append(("libreria global", g))
except Exception as exc:
    P("  sin GetGlobalLibrary: %s" % exc)
prj = app.GetActiveProject()
if prj is not None:
    raices.append(("proyecto activo", prj))

vistos = 0
for etiqueta, raiz in raices:
    P("")
    P("=" * 78)
    P("%s: %s" % (etiqueta, ruta(raiz)))
    # ranuras
    try:
        slots = raiz.GetContents("*.BlkSlot", 1) or []
    except Exception as exc:
        slots = []
        P("  no pude listar BlkSlot: %s" % exc)
    P("  BlkSlot en total: %d" % len(slots))
    for s in slots:
        vals = {a: texto(leer(s, a)) for a in ATR_SLOT}
        todo = (nombre(s) + " " + " ".join(vals.values())).lower()
        if any(c.lower() in todo for c in CLASES) or any(p in todo for p in ("iac", "vac", "current source", "fuente")):
            vistos += 1
            if vistos > 150:
                continue
            P("  SLOT %s" % ruta(s))
            for a, v in vals.items():
                if v:
                    P("      %-9s = %s" % (a, v[:300]))
    # definiciones DSL
    try:
        blks = raiz.GetContents("*.BlkDef", 1) or []
    except Exception:
        blks = []
    P("  BlkDef en total: %d" % len(blks))
    n = 0
    for b in blks:
        nm = nombre(b).lower()
        if any(p in nm for p in PALABRAS):
            n += 1
            if n > 80:
                continue
            P("  BLKDEF %s" % ruta(b))
            for a in ATR_BLK[:3]:
                v = texto(leer(b, a))
                if v:
                    P("      %-9s = %s" % (a, v[:300]))
    # archivos de medicion y fuentes existentes
    for cl in CLASES:
        try:
            objs = raiz.GetContents("*.%s" % cl, 1) or []
        except Exception:
            objs = []
        if objs:
            P("  %s: %d objetos; ejemplos: %s" % (cl, len(objs), ", ".join(ruta(o) for o in objs[:4])))
            for o in objs[:2]:
                for a in ("f_name", "iopt_rel", "iopt_interpol", "iopt_imp", "i_ch", "outserv", "iopt_mode",
                          "i_emt", "iopt_emt", "Ir", "phi", "freq", "Ia", "i_ctrl", "cm_type"):
                    v = leer(o, a)
                    if v is not None:
                        P("      %s.%s = %s" % (nombre(o), a, texto(v)[:120]))
P("")
P("FIN. Pegame sondear_fuentes_emt.txt.")
_f.close()
