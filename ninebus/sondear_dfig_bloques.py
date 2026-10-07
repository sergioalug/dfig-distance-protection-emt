# -*- coding: utf-8 -*-
"""
sondear_dfig_bloques.py      (py -3.9; PowerFactory CERRADO; SOLO LECTURA)

Paso 0 para montar el enlace DC y el convertidor del lado de red del DFIG (Ber23:
7500 uF, convertidor lado red, filtro AC, crowbar). Vuelca, del parque del proyecto
"Nine-bus System", todo lo que hace falta para decidir como conectarlo:

  1. El frame del composite del DFIG: sus slots con entradas/salidas y los demas
     objetos que contiene (conexiones), con todos los atributos legibles de una
     lista de candidatos.
  2. Cada bloque DSL del parque: entradas, salidas, parametros, internas, limites y
     ecuaciones completas (sobre todo Compensation, que tiene una entrada "udc",
     Protection y Current Measurement).
  3. El DFIG (ElmAsm) y su tipo: datos del rotor/convertidor.
  4. Si en la libreria global hay elementos/bloques para armar el convertidor
     completo (ElmAsmsc, ElmVsc, ElmVscmono, bloques de control del lado de red).

No crea, cambia ni borra nada.

COMO SE EJECUTA
  py -3.9 sondear_dfig_bloques.py   -> pegame sondear_dfig_bloques.txt (o lo tomo yo)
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

PROYECTO = "Nine-bus System"
DIR = os.path.dirname(os.path.abspath(__file__))
_f = io.open(os.path.join(DIR, "sondear_dfig_bloques.txt"), "w", encoding="utf-8")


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


def texto(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return " | ".join(texto(x) for x in v)
    try:
        if hasattr(v, "GetClassName"):
            return "%s(%s)" % (nombre(v), clase(v))
    except Exception:
        pass
    return str(v)


def volcar(o, cands, sangria="     "):
    for a in cands:
        v = leer(o, a)
        if v is None or v == "" or v == []:
            continue
        t = texto(v)
        if "\n" in t or len(t) > 150:
            P("%s%s =" % (sangria, a))
            for linea in t.replace(" | ", "\n").split("\n"):
                P("%s    %s" % (sangria, linea))
        else:
            P("%s%-12s = %s" % (sangria, a, t))


if app.ActivateProject(PROYECTO) != 0:
    P("no pude activar %s" % PROYECTO)
    sys.exit(1)
prj = app.GetActiveProject()
asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
comp = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
             if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)
P("SONDEO DEL DFIG PARA EL ENLACE DC (solo lectura)")
P("DFIG: %s ; composite: %s" % (ruta(asm), ruta(comp)))
frame = leer(comp, "typ_id")
P("frame: %s" % ruta(frame))

P("")
P("=" * 78)
P("1. FRAME: contenido")
P("=" * 78)
C_SLOT = ("sInput", "sOutput", "sfiltcls", "sfilt", "clsfilt", "filtcls", "sClass", "iClass", "cls", "sName",
          "filtname", "iuse", "iopt_slot", "limits", "sLimits")
C_OTRO = ("sSignal", "signal", "sName", "p_from", "p_to", "pfrom", "pto", "pFrom", "pTo", "from", "to",
          "sfrom", "sto", "pSource", "pDest", "pdest", "psrc", "iFromPort", "iToPort", "ifrom", "ito",
          "nfrom", "nto", "iport1", "iport2", "cfrom", "cto", "outserv")
for o in (frame.GetContents() or []):
    P("  %-28s %s" % (nombre(o), clase(o)))
    volcar(o, C_SLOT if clase(o) == "BlkSlot" else C_OTRO, "      ")
    for h in (o.GetContents() or []):
        P("      contiene: %s (%s)" % (nombre(h), clase(h)))
P("  slots segun el composite (pblk): %s" % texto(leer(comp, "pblk")))
P("  elementos (pelm): %s" % texto(leer(comp, "pelm")))

P("")
P("=" * 78)
P("2. BLOQUES DSL DEL PARQUE (definiciones completas)")
P("=" * 78)
C_BLK = ("sInput", "sOutput", "sParams", "sInternals", "sState", "sLimits", "sLimInp", "sLimPar",
         "sUpLimPar", "sLowLimPar", "sUpLimInp", "sLowLimInp", "sAddEquat", "sEquat", "iopt_mac", "imacro")
vistos = set()
for e in (leer(comp, "pelm") or []):
    if e is None:
        continue
    P("")
    P("  [%s] %s" % (nombre(e), clase(e)))
    if clase(e) == "ElmDsl":
        volcar(e, ("params",), "     ")
        b = leer(e, "typ_id")
        if b is None:
            continue
        P("     BlkDef: %s" % ruta(b))
        if ruta(b) in vistos:
            P("     (definicion ya volcada)")
            continue
        vistos.add(ruta(b))
        volcar(b, C_BLK, "     ")
        for h in (b.GetContents() or []):
            P("     contiene: %s (%s)" % (nombre(h), clase(h)))
            if clase(h) == "BlkDef":
                volcar(h, C_BLK, "         ")
    else:
        volcar(e, ("outserv", "pbusbar", "pcubic", "i_mode", "iopt_dfig"), "     ")

P("")
P("=" * 78)
P("3. DFIG (ElmAsm) Y SU TIPO")
P("=" * 78)
C_ASM = ("ngnum", "pgini", "qgini", "i_mode", "iopt_dfig", "i_dfig", "Udc", "udc", "i_rsc", "iconv", "pmaxconv",
         "Srsc", "Snom", "outserv", "bus1", "bus2", "bus3", "iopt_crow", "rcrow", "xcrow", "Rcrow", "Xcrow",
         "c_pmod", "typ_id")
volcar(asm, C_ASM)
ty = leer(asm, "typ_id")
P("  tipo: %s (%s)" % (ruta(ty), clase(ty)))
C_TY = ("sgn", "ugn", "frequ", "nppol", "anend", "i_mode", "i_cage", "Urot", "urot", "Uror", "uror", "Udcnom",
        "rstr", "xstr", "xm", "rrtrA", "xrtrA", "rrtr", "xrtr", "rcrow", "xcrow", "J", "iopt_mod", "iConv", "aiazn")
volcar(ty, C_TY)

P("")
P("=" * 78)
P("4. LIBRERIA GLOBAL: piezas para el convertidor completo")
P("=" * 78)
g = app.GetGlobalLibrary()
for patron in ("*.ElmAsmsc", "*.ElmVsc", "*.ElmVscmono", "*.ElmDcu", "*.ElmCapdc", "*.ElmDcd"):
    try:
        objs = list(g.GetContents(patron, 1) or [])
    except Exception:
        objs = []
    P("  %-14s %d ; ejemplos: %s" % (patron, len(objs), ", ".join(ruta(o) for o in objs[:4])))
try:
    blks = list(g.GetContents("*.BlkDef", 1) or [])
except Exception:
    blks = []
n = 0
for b in blks:
    nm = nombre(b).lower()
    if any(k in nm for k in ("grid side", "grid-side", "gsc", "dc-link", "dc link", "dclink", "udc", "vdc",
                             "dc voltage", "chopper", "crowbar", "dfig")):
        n += 1
        if n > 60:
            continue
        P("  BLKDEF %s" % ruta(b))
        volcar(b, ("sInput", "sOutput", "sParams"), "      ")
P("")
P("FIN. Pegame sondear_dfig_bloques.txt.")
_f.close()
