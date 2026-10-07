# -*- coding: utf-8 -*-
"""
generar_matriz_z3_ninebus.py      (py -3.9; PowerFactory CERRADO)

MATRIZ DE CASOS PARA LA TESIS (1-oct): foco en OSCILACIONES DE POTENCIA y ZONA 3, sin dejar de
lado Z1/Z2. Modelo: Nine-bus EMT 50 Hz calibrado contra Ber23 (T WF Dyn11 uk 3 %, T2 uk0 156 %,
MOV en C, crowbar por deslizamiento). Diseno: claude/DISENO_matriz_Z3_oscilaciones_2026-10-01.md
(cada familia con su respaldo en la literatura del workspace de Undermind).

FAMILIAS (clase falla / no falla)
  F1_FALLA          fallas Z1/Z2/region (Ber23: 10 tipos, Rf 0,01/1/10, 8 ubicaciones; fronteras 70/90 %)
  F2_Z3_SOSTENIDA   falla de respaldo sostenida 1,2 s (temporizador Z3 0,8-1,2 s: Puj25, Ven21b);
                    Rf hasta 50 ohm (Sah22, Sah21); incluye fallas fuera de Z3
  F3_OSCILACION     3F en Line 4-5 (Ber23) al 20/50/80 % (Bah23) y en Line 6-7; despeje 3-18 ciclos
                    (Ber23 3; Sah21 SPS 4-9 / UPS 12-20; Ven21 7,5/17,5), quitando la falla (Ber23) o
                    abriendo la linea (Had19c, Jal23, Muk24); 3 s despues del despeje
  F4_FALLA_EN_OSC   falla durante la oscilacion (Ber23 1320 casos; Moh19; Tah22; Sah22)
  F5_CARGA          carga pesada: escalon x1,2/1,35/1,5 (Ven21, Ber23 hasta 150 %), rampa (Ven21b),
                    salida de Line 5-6 + cargas 6 y 8 x1,5/2 (Sah21, WSCC 9 barras)
  F6_TENSION        estres de tension: Q de las cargas en escalones cada 0,5 s (Ven21, Ven21b, Sah22)
  F7_FALLA_EN_ESTRES falla sostenida en zona 3 durante carga pesada / estres de tension (Sah22)
  F8_CONTINGENCIA   disparo de G3 y salidas de lineas, sola y con sobrecarga (Ven21, Ven21b, Muk24)
  F9_MANIOBRA       conexion de carga (no falla, Ber23 Tabla II; tamanos no publicados)

VARIANTES DEL PARQUE (para atribuir el efecto al DFIG)
  DFIG        el parque calibrado, vientos 11 / 9 / 8 m/s (22 m/s = 11: los dos a potencia nominal)
  SYNC_EQ     maquina sincrona equivalente (mismo P y Q que el DFIG en cada viento) en la barra del
              DFIG: se CREA en la corrida (tipo copia del de G2 con la tension y potencia del parque)
              y se BORRA al final; el DFIG queda fuera de servicio mientras tanto
  SIN_PARQUE  T WF, DFIG y su composite fuera de servicio (G1 toma la diferencia)

PERFIL
  "PRUEBA"   1 caso por familia (DFIG 11 m/s) + 1 oscilacion con SYNC_EQ y SIN_PARQUE + chequeo de
             cargas en paralelo; mide segundos de computo por segundo simulado y ESTIMA las horas de REDUCIDO y
             COMPLETO. Correr esto primero.
  "REDUCIDO" malla recortada (para una primera campana)
  "COMPLETO" malla completa
REANUDABLE: un caso con su archivo ya escrito se salta.

SENALES (CSV comprimido .csv.gz por caso, tiempo uniforme)
  tensiones fase-tierra (kV) en Bus 2', 4, 5, 6, 7, 8, 9, 9C ; corrientes (kA) en ambos extremos
  de TODAS las lineas (nombres del piloto para 2'-9, 4-9 y 8-9: Iw, Ig, I4_49, I9C_49, I8_89,
  I9_89) ; G1-G3 velocidad y angulo ; DFIG bypass, Irot, P, Q, velocidad ; SYNC_EQ P, velocidad ;
  P y Q de las cargas. Casos cortos (F1, F9): 128 muestras/ciclo, -6 a +7,8 ciclos (como Bera).
  Casos largos: 64 muestras/ciclo, de 0,1 s antes del primer evento hasta el final.
SALIDAS (carpeta matriz_z3_ninebus junto al script)
  <variante>\\<familia>\\<id>.csv.gz ; indice_matriz.csv (etiquetas por caso) ;
  generar_matriz_z3_ninebus.txt ; estimacion_tiempos.txt (PRUEBA) ; la PRUEBA escribe en _prueba\\
  CARGA/TENSION/MANIOBRA: cargas en paralelo conectadas por interruptor (EvtLod no actua en EMT, 1-oct)
LECTURA: ComRes exporta el ElmRes a un CSV temporal (%TEMP%\z3mat_export.csv) y se verifica contra
  GetValue la 1.a vez de cada variante; si no coincide, vuelve a GetValue (lento) y lo avisa

COMO SE EJECUTA
  py -3.9 generar_matriz_z3_ninebus.py      (PERFIL = "PRUEBA" primero)
"""
import sys, os, io, csv, gzip, json, math, bisect, cmath, time

# =============================================================================
PERFIL = "COMPLETO"                      # "PRUEBA" | "REDUCIDO" | "COMPLETO" (3.a prueba 1-oct: COMPLETO ~6 h, ~5 GB)
VARIANTES = ["DFIG", "SYNC_EQ", "SIN_PARQUE"]
VIENTOS = [11, 9, 8]                     # DFIG y SYNC_EQ ; SIN_PARQUE corre una sola vez
FAMILIAS = ["F1_FALLA", "F2_Z3_SOSTENIDA", "F3_OSCILACION", "F4_FALLA_EN_OSC", "F5_CARGA",
            "F6_TENSION", "F7_FALLA_EN_ESTRES", "F8_CONTINGENCIA", "F9_MANIOBRA"]
T_POST = 2.0                             # s simulados despues del ultimo evento (oscilacion 0,6-2,6 Hz: Ven21, Bah23; Z3 1 s)
# PRUEBA: que familias y variantes probar (None = todas). 3.a prueba (1-oct): todas, para medir los tiempos
# con la lectura rapida (en la 2.a, el 95 % del tiempo era leer el ElmRes con GetValue)
PRUEBA_FAMILIAS = None
PRUEBA_VARIANTES = None
T_Z3 = 1.2                               # s de duracion de la falla sostenida (temporizador Z3)
CON = "YD"
CROWBAR_SUPER = (2.5, 0.07)              # regla adoptada (30-sep): crowbar 70 ms si s < 0
CROWBAR_SUB = (10.0, 0.07)               # bloqueado si s > 0
TIPO_T_CAL, TIPO_T2_CAL = "TypTr2 T WF Dyn11 uk3 cal", "T2 uk0 156 cal"
LINEAS = ["Line 2'-9", "Line 4-9", "Line 8-9", "Line 4-5", "Line 5-6", "Line 6-7", "Line 7-8"]
BARRAS = [("V2p", "Bus 2 prime"), ("V4", "Bus 4"), ("V5", "Bus 5"), ("V6", "Bus 6"), ("V7", "Bus 7"),
          ("V8", "Bus 8"), ("V9", "Bus 9"), ("V9C", "Bus 9C")]
CARGAS = ["Load 4", "Load 6", "Load 8"]
GENS = ["G1", "G2", "G3"]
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
F = 50.0
T = 1.0 / F
W = 2 * math.pi * F
FRACCION = {8: 0.2815 / 1.0044, 9: 0.5991 / 1.0044, 11: 1.0, 22: 1.0}
PGINI_NOM = 1.94
T_REF = 0.30
UBIC_BERA = {1: ("bus", "Bus 1 prime", None, None), 2: ("bus", "Bus T33", None, None),
             3: ("bus", "Bus 2 prime", None, None), 4: ("lin", "Line 2'-9", 10.0, "Bus 2 prime"),
             5: ("lin", "Line 2'-9", 50.0, "Bus 2 prime"), 6: ("bus", "Bus 9C", None, None),
             7: ("lin", "Line 4-9", 50.0, "Bus 9C"), 8: ("lin", "Line 8-9", 50.0, "Bus 9")}
TIPOS = {"abcg": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2), "abg": (3, 0), "bcg": (3, 1),
         "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}
TODOS_TIPOS = ["ag", "bg", "cg", "ab", "bc", "ac", "abg", "bcg", "acg", "abcg"]

DIR = os.path.dirname(os.path.abspath(__file__))
DIR_OUT = os.path.join(DIR, "matriz_z3_ninebus")
os.makedirs(DIR_OUT, exist_ok=True)
DIR_EST = DIR_OUT                        # estado y estimaciones siempre en la carpeta principal
if PERFIL == "PRUEBA":
    # la prueba escribe en _prueba\ (la anterior se MUEVE a _prueba_anterior_<fecha>\): no se mezcla con la matriz
    _pr = os.path.join(DIR_OUT, "_prueba")
    if os.path.isdir(_pr):
        os.replace(_pr, os.path.join(DIR_OUT, "_prueba_anterior_" + time.strftime("%Y%m%d_%H%M%S")))
    DIR_OUT = _pr
    os.makedirs(DIR_OUT, exist_ok=True)
ESTADO = os.path.join(DIR_EST, "estado_matriz.json")
_f = io.open(os.path.join(DIR, "generar_matriz_z3_ninebus.txt"), "a", encoding="utf-8")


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


# ------------------------------------------------------------- utilidades
def leer(o, a, d=None):
    try:
        v = o.GetAttribute(a)
        return d if v is None else v
    except Exception:
        return d


def existe(o, a):
    try:
        o.GetAttribute(a)
        return True
    except Exception:
        return False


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


def fmt_n(x):
    try:
        return "%g" % float(x)
    except Exception:
        return str(x)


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


def interp_lista(t, y, grid):
    out, i, n = [], 1, len(t)
    for tk in grid:
        while i < n - 1 and t[i] < tk:
            i += 1
        t0, t1 = t[i - 1], t[i]
        if tk <= t0:
            out.append(y[i - 1])
        elif tk >= t1:
            out.append(y[i])
        else:
            out.append(y[i - 1] + (y[i] - y[i - 1]) * (tk - t0) / (t1 - t0))
    return out


def iguales(a, b):
    try:
        return abs(float(a) - float(b)) <= 1e-3 * max(1.0, abs(float(a)))
    except Exception:
        return str(a) == str(b)


# ------------------------------------------------------------- casos (malla)
def L(nom, pct, ref):
    return ("lin", nom, float(pct), ref)


def Bu(nom):
    return ("bus", nom, None, None)


def ubic_txt(u):
    return u[1] if u[0] == "bus" else "%s@%g%%(%s)" % (u[1], u[2], u[3].replace("Bus ", "B").replace(" prime", "p"))


def ubic_id(u):
    if u[0] == "bus":
        return u[1].replace("Bus ", "B").replace(" prime", "p").replace(" ", "")
    return "%s_%02d" % (u[1].replace("Line ", "L").replace("'", "p").replace("-", ""), int(round(u[2])))


def region_dr29(u):
    """region de la falla para el rele de Bera DR2'9 (en 2' mirando a Bus 9)"""
    if u[0] == "bus" and u[1] in ("Bus 1 prime", "Bus T33", "Bus 2 prime"):
        return "inversa"
    if u[0] == "lin" and u[1] == "Line 2'-9":
        return "interna"
    if u[1] in ("Bus 9C", "Line 4-9", "Line 8-9", "Bus 9"):
        return "directa"
    return "remota"


def familias(perfil):
    """lista de (familia, descriptor) ; el descriptor es un dict con lo que define el caso"""
    R = perfil == "REDUCIDO"
    out = []
    # F1: fallas Z1/Z2/region (despeje 6 ciclos, ventana como Bera)
    ub = [("loc%d" % k, UBIC_BERA[k]) for k in range(1, 9)] + [
        ("b29_70", L("Line 2'-9", 70, "Bus 2 prime")), ("b29_90", L("Line 2'-9", 90, "Bus 2 prime")),
        ("b89_10", L("Line 8-9", 10, "Bus 9")), ("b89_90", L("Line 8-9", 90, "Bus 9")),
        ("b49_90", L("Line 4-9", 90, "Bus 9C"))]
    if R:
        ub = [x for x in ub if x[0] in ("loc3", "loc4", "loc5", "loc6", "loc7", "loc8", "b29_90")]
    for nm, u in ub:
        for tp in (["ag", "bc", "bcg", "abcg"] if R else TODOS_TIPOS):
            for rf in ([0.01, 10.0] if R else [0.01, 1.0, 10.0]):
                out.append(("F1_FALLA", {"ub": u, "ub_nombre": nm, "tipo": tp, "rf": rf, "dur": 6 * T, "theta": 0.0}))
    # F2: falla de respaldo sostenida (Z3), incluye fuera de Z3
    lug = [L("Line 8-9", 10, "Bus 9"), L("Line 8-9", 50, "Bus 9"), L("Line 8-9", 90, "Bus 9"),
           L("Line 4-9", 10, "Bus 9C"), L("Line 4-9", 50, "Bus 9C"), L("Line 4-9", 90, "Bus 9C"),
           L("Line 7-8", 50, "Bus 8"), L("Line 4-5", 50, "Bus 4")]
    if R:
        lug = [lug[1], lug[2], lug[4], lug[5], lug[6]]
    for u in lug:
        for tp in (["ag", "abcg"] if R else ["ag", "bc", "bcg", "abcg"]):
            for rf in ([0.01, 50.0] if R else [0.01, 10.0, 50.0]):
                out.append(("F2_Z3_SOSTENIDA", {"ub": u, "tipo": tp, "rf": rf, "dur": T_Z3, "theta": 0.0}))
    # F3: oscilaciones sin falla
    ini = [L("Line 4-5", 50, "Bus 4")] if R else [L("Line 4-5", 20, "Bus 4"), L("Line 4-5", 50, "Bus 4"),
                                                  L("Line 4-5", 80, "Bus 4"), L("Line 6-7", 50, "Bus 6")]
    for u in ini:
        for cic in ([3, 9, 15] if R else [3, 6, 9, 12, 15, 18]):
            for modo in ("quita_falla", "abre_linea"):
                out.append(("F3_OSCILACION", {"ub": u, "tipo": "abcg", "rf": 0.01, "dur": cic * T, "modo": modo}))
    # F4: falla durante la oscilacion
    for cic in ([15] if R else [6, 15]):
        for dt2 in ([1.0] if R else [0.5, 1.0]):
            for nm, u2 in ([("loc5", UBIC_BERA[5]), ("loc8", UBIC_BERA[8])] if R else
                           [("loc5", UBIC_BERA[5]), ("b29_90", L("Line 2'-9", 90, "Bus 2 prime")),
                            ("loc7", UBIC_BERA[7]), ("loc8", UBIC_BERA[8])]):
                for tp in (["ag", "abcg"] if R else ["ag", "bc", "abcg"]):
                    for rf in ([0.01] if R else [0.01, 10.0]):
                        out.append(("F4_FALLA_EN_OSC", {"ub": L("Line 4-5", 50, "Bus 4"), "tipo": "abcg", "rf": 0.01,
                                                        "dur": cic * T, "modo": "abre_linea", "dt2": dt2, "ub2": u2,
                                                        "ub2_nombre": nm, "tipo2": tp, "rf2": rf, "dur2": 6 * T}))
    # F5: carga pesada
    for fac in ([1.5] if R else [1.2, 1.35, 1.5]):
        out.append(("F5_CARGA", {"cargas": CARGAS, "fac_p": fac, "fac_q": fac, "pasos": 1, "dtp": 0.0}))
    if not R:
        out.append(("F5_CARGA", {"cargas": CARGAS, "fac_p": 1.5, "fac_q": 1.5, "pasos": 10, "dtp": 0.15}))
    for fac in ([2.0] if R else [1.5, 2.0]):
        out.append(("F5_CARGA", {"cargas": ["Load 6", "Load 8"], "fac_p": fac, "fac_q": fac, "pasos": 1, "dtp": 0.0,
                                 "fuera": "Line 5-6"}))
    # F6: estres de tension (Q en escalones cada 0,5 s)
    for fac in ([3.0] if R else [2.0, 3.0, 4.0]):
        out.append(("F6_TENSION", {"cargas": CARGAS, "fac_p": 1.0, "fac_q": fac, "pasos": 6, "dtp": 0.5}))
    if not R:
        out.append(("F6_TENSION", {"cargas": CARGAS, "fac_p": 1.0, "fac_q": 3.0, "pasos": 6, "dtp": 0.5, "fuera": "Line 5-6"}))
    # F7: falla sostenida en zona 3 durante estres
    for est in ([("carga", 1.5, 1.5, 1, 0.0)] if R else [("carga", 1.5, 1.5, 1, 0.0), ("tension", 1.0, 3.0, 6, 0.5)]):
        for nm, u2 in ([("loc8", UBIC_BERA[8])] if R else [("loc8", UBIC_BERA[8]), ("b49_90", L("Line 4-9", 90, "Bus 9C"))]):
            for tp in (["abcg"] if R else ["ag", "abcg"]):
                for rf in ([0.01] if R else [0.01, 10.0]):
                    out.append(("F7_FALLA_EN_ESTRES", {"cargas": CARGAS, "estres": est[0], "fac_p": est[1], "fac_q": est[2],
                                                      "pasos": est[3], "dtp": est[4], "ub2": u2, "ub2_nombre": nm,
                                                      "tipo2": tp, "rf2": rf, "dur2": T_Z3}))
    # F8: contingencias
    for c in ([("gen", "G3", 1.0), ("lin", "Line 5-6", 1.0)] if R else
              [("gen", "G3", 1.0), ("lin", "Line 5-6", 1.0), ("lin", "Line 6-7", 1.0), ("lin", "Line 7-8", 1.0),
               ("gen", "G3", 1.35)]):
        out.append(("F8_CONTINGENCIA", {"tipo_c": c[0], "objeto": c[1], "fac_p": c[2], "fac_q": c[2], "cargas": CARGAS}))
    # F9: maniobra de carga (no falla)
    for cg in (["Load 8"] if R else CARGAS):
        for pct in ([40.0] if R else [20.0, 40.0]):
            for th in ([0.0] if R else [0.0, 90.0]):
                out.append(("F9_MANIOBRA", {"cargas": [cg], "fac_p": 1 + pct / 100.0, "fac_q": 1 + pct / 100.0,
                                            "pasos": 1, "dtp": 0.0, "theta": th}))
    return out


def id_caso(fam, d):
    if fam in ("F1_FALLA", "F2_Z3_SOSTENIDA"):
        return "%s_%s_%s_R%s" % (fam[:2], d.get("ub_nombre") or ubic_id(d["ub"]), d["tipo"], fmt_n(d["rf"]).replace(".", "p"))
    if fam == "F3_OSCILACION":
        return "F3_%s_c%02d_%s" % (ubic_id(d["ub"]), int(round(d["dur"] / T)), "QF" if d["modo"] == "quita_falla" else "AL")
    if fam == "F4_FALLA_EN_OSC":
        return "F4_c%02d_d%02d_%s_%s_R%s" % (int(round(d["dur"] / T)), int(round(10 * d["dt2"])), d["ub2_nombre"],
                                             d["tipo2"], fmt_n(d["rf2"]).replace(".", "p"))
    if fam in ("F5_CARGA", "F6_TENSION"):
        return "%s_%s_p%03d_q%03d_n%02d%s" % (fam[:2], "".join(c.split()[-1] for c in d["cargas"]), int(round(100 * d["fac_p"])),
                                              int(round(100 * d["fac_q"])), d["pasos"], ("_sin" + d["fuera"].split()[-1].replace("-", "")) if d.get("fuera") else "")
    if fam == "F7_FALLA_EN_ESTRES":
        return "F7_%s_%s_%s_R%s" % (d["estres"], d["ub2_nombre"], d["tipo2"], fmt_n(d["rf2"]).replace(".", "p"))
    if fam == "F8_CONTINGENCIA":
        return "F8_%s_%s_p%03d" % (d["tipo_c"], d["objeto"].replace("Line ", "L").replace("-", ""), int(round(100 * d["fac_p"])))
    if fam == "F9_MANIOBRA":
        return "F9_%s_p%03d_th%03d" % (d["cargas"][0].split()[-1], int(round(100 * d["fac_p"])), int(d["theta"]))
    return fam


# s de computo por s simulado medidos en la 1.a PRUEBA (1-oct, DFIG 11 m/s): se usan para estimar las
# familias que la prueba actual no corre
TASA_PREVIA = {"F1_FALLA": 71.7, "F2_Z3_SOSTENIDA": 52.9, "F3_OSCILACION": 63.8, "F4_FALLA_EN_OSC": 64.8,
               "F5_CARGA": 107.5, "F6_TENSION": 127.4, "F7_FALLA_EN_ESTRES": 138.2, "F8_CONTINGENCIA": 108.4,
               "F9_MANIOBRA": 58.3}


def duracion(fam, d):
    """s simulados de un caso (t0 nominal = T_REF + medio ciclo)"""
    t0 = T_REF + T / 2
    if fam in ("F1_FALLA", "F9_MANIOBRA"):
        return t0 + 7.8 * T
    if fam == "F2_Z3_SOSTENIDA":
        return t0 + d["dur"] + 0.3
    if fam == "F3_OSCILACION":
        return t0 + d["dur"] + T_POST
    if fam == "F4_FALLA_EN_OSC":
        return t0 + d["dur"] + d["dt2"] + d["dur2"] + 0.3
    if fam in ("F5_CARGA", "F6_TENSION"):
        return t0 + (0.3 if d.get("fuera") else 0.0) + (d["pasos"] - 1) * d["dtp"] + T_POST
    if fam == "F7_FALLA_EN_ESTRES":
        return t0 + (d["pasos"] - 1) * d["dtp"] + 1.0 + d["dur2"] + 0.3
    if fam == "F8_CONTINGENCIA":
        return t0 + (0.5 if d["fac_p"] != 1.0 else 0.0) + T_POST
    return 2.0


def es_largo(fam):
    return fam not in ("F1_FALLA", "F9_MANIOBRA")


def seleccion_prueba(casos):
    """PRUEBA: el primer caso 'representativo' de cada familia"""
    pref = {"F1_FALLA": "F1_loc5_bc_R0p01", "F2_Z3_SOSTENIDA": "F2_L89_50_abcg_R0p01",
            "F3_OSCILACION": "F3_L45_50_c15_AL", "F4_FALLA_EN_OSC": "F4_c15_d10_loc8_abcg_R0p01",
            "F5_CARGA": "F5_468_p150_q150_n01", "F6_TENSION": "F6_468_p100_q300_n06",
            "F7_FALLA_EN_ESTRES": "F7_carga_loc8_abcg_R0p01", "F8_CONTINGENCIA": "F8_gen_G3_p100",
            "F9_MANIOBRA": "F9_8_p140_th000"}
    sel = []
    for fam in FAMILIAS:
        c = [x for x in casos if x[0] == fam and id_caso(*x) == pref.get(fam)]
        if not c:
            c = [x for x in casos if x[0] == fam][:1]
        sel += c
    return sel


# ------------------------------------------------------------- PowerFactory
P("=" * 78)
P("MATRIZ Z3 / OSCILACIONES DEL NINE-BUS (%s) ; PERFIL %s" % (time.strftime("%Y-%m-%d %H:%M"), PERFIL))
P("=" * 78)
if PERFIL not in ("PRUEBA", "REDUCIDO", "COMPLETO"):
    abortar("PERFIL debe ser PRUEBA, REDUCIDO o COMPLETO")
if app.ActivateProject(PROYECTO) != 0:
    abortar("no pude activar '%s'" % PROYECTO)
prj = app.GetActiveProject()
caso = app.GetActiveStudyCase()
inc = app.GetFromStudyCase("ComInc")
sim = app.GetFromStudyCase("ComSim")
ldf = app.GetFromStudyCase("ComLdf")
evtfold = leer(inc, "p_event")
if str(leer(inc, "iopt_sim")) != "ins":
    abortar("ComInc no esta en EMT")
P("  paso EMT %s s" % fmt_n(leer(inc, "dtemt")))
red = None


def todos(patron):
    try:
        return list(red.GetContents(patron, 1) or [])
    except Exception:
        return []


terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
b9 = terms.get("Bus 9")
x = b9
for _ in range(10):
    try:
        x = x.GetParent()
    except Exception:
        x = None
    if x is None or clase(x) == "ElmNet":
        break
red = x
if red is None:
    abortar("no encontre la red (ElmNet)")


# --- estado de una corrida anterior cortada
def restaurar_estado_previo():
    if not os.path.isfile(ESTADO):
        return
    try:
        with io.open(ESTADO, encoding="utf-8") as fh:
            st = json.load(fh)
    except Exception:
        return
    if not st.get("activo"):
        return
    P("  !! la corrida anterior no termino: restauro su estado guardado")
    cand = todos("*.ElmTr2") + todos("*.ElmAsm") + todos("*.ElmComp") + todos("*.ElmLod")
    for rt_, cambios in st.get("attrs", {}).items():
        o = next((x for x in cand if ruta(x) == rt_), None)
        for a, val in cambios.items():
            if o is not None:
                try:
                    o.SetAttribute(a, val)
                    P("     %s.%s = %s" % (rt_, a, val))
                except Exception:
                    P("     !! no pude restaurar %s.%s (revisalo a mano: %s)" % (rt_, a, val))
    try:
        sobrantes = list(prj.GetContents("Z3MAT_*", 1) or [])
    except Exception:
        sobrantes = []
    for o in sobrantes:
        if nombre(o).startswith("Z3MAT_"):
            try:
                o.Delete()
                P("     borro %s" % nombre(o))
            except Exception:
                pass
    st["activo"] = False
    with io.open(ESTADO, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


restaurar_estado_previo()
for e in list(evtfold.GetContents() or []):
    if nombre(e).startswith("Z3MAT_"):
        e.Delete()
for o in list(caso.GetContents("*.ElmRes") or []):
    if nombre(o).startswith("Res_matriz_z3"):
        o.Delete()
terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
lineas = {nombre(l): l for l in (app.GetCalcRelevantObjects("*.ElmLne") or [])}
trafos = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
cargas = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmLod") or [])}
gens = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmSym") or [])}
falta = [n for n in LINEAS if n not in lineas] + [n for _, n in BARRAS if n not in terms] + \
        [n for n in CARGAS if n not in cargas] + [n for n in GENS if n not in gens]
P("  lineas: %s" % ", ".join(sorted(lineas)))
P("  cargas: %s ; generadores: %s" % (", ".join(sorted(cargas)), ", ".join(sorted(gens))))
if falta:
    abortar("no encontre: %s (ajusta LINEAS/BARRAS/CARGAS/GENS arriba)" % ", ".join(falta))
for el, esperado in (("T WF", TIPO_T_CAL), ("T2", TIPO_T2_CAL)):
    if nombre(leer(trafos.get(el), "typ_id")) != esperado:
        abortar("%s no tiene el tipo calibrado '%s'" % (el, esperado))
asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
comp = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
             if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)
twf = trafos.get("T WF")
if asm is None or comp is None:
    abortar("no encontre el DFIG o su composite")


def bloque(clave):
    return next((d for d in (leer(comp, "pelm") or [])
                 if d is not None and clase(d) == "ElmDsl" and clave.lower() in nombre(d).lower()), None)


def es_evento_del_dfig(e):
    if clase(e) != "EvtParam":
        return False
    tgt = leer(e, "p_target")
    ok_tgt = tgt is not None and (ruta(tgt) == ruta(asm) or any(
        x is not None and ruta(x) == ruta(tgt) for x in (leer(comp, "pelm") or [])))
    return ok_tgt or "crow" in nombre(e).lower()


activos = [e for e in (evtfold.GetContents() or []) if not int(leer(e, "outserv", 0) or 0)]
activos = [e for e in activos if not es_evento_del_dfig(e)]
if activos:
    abortar("el caso tiene eventos activos que no son de este script: %s" % ", ".join(nombre(e) for e in activos))
for _n in LINEAS:
    if int(leer(lineas[_n], "ishclne", 0) or 0):
        lineas[_n].SetAttribute("ishclne", 0)

prot = bloque("Protection")
_sp = leer(leer(prot, "typ_id"), "sParams")
_sp = _sp if isinstance(_sp, str) else ",".join(map(str, _sp or []))
nombres_prot = [x.strip() for x in _sp.split(",") if x.strip()]
params_prot_orig = list(leer(prot, "params") or [])
if "MaxIrotor" not in nombres_prot or "tbypass" not in nombres_prot:
    abortar("el bloque de proteccion del DFIG no tiene MaxIrotor/tbypass")
i_mx, i_tb = nombres_prot.index("MaxIrotor"), nombres_prot.index("tbypass")


def poner_crowbar(mx, tb):
    lst = list(params_prot_orig)
    lst[i_mx], lst[i_tb] = mx, tb
    prot.SetAttribute("params", lst)
    ld = list(leer(prot, "params") or [])
    if not (iguales(ld[i_mx], mx) and iguales(ld[i_tb], tb)):
        raise RuntimeError("no quedaron MaxIrotor/tbypass")


# --- estado modificable (se registra para restaurar)
cambios = []          # (objeto, atributo, valor original)
creados = []


def cambiar(o, a, v):
    if not any(o is c[0] and a == c[1] for c in cambios):
        cambios.append((o, a, leer(o, a)))
    o.SetAttribute(a, v)


def guardar_estado(activo):
    st = {"activo": activo, "fecha": time.strftime("%Y-%m-%d %H:%M"), "attrs": {}}
    for (o, a, val) in cambios:
        try:
            json.dumps(val)
        except Exception:
            continue
        st["attrs"].setdefault(ruta(o), {})[a] = val
    with io.open(ESTADO, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


def lado_de(linea, barra):
    return "bus1" if nombre(terminal_de(leer(linea, "bus1"))) == barra else "bus2"


def num(barra):
    return barra.replace("Bus ", "").replace(" prime", "p")


# --- variables a registrar
ALIAS = {("Line 2'-9", "Bus 2 prime"): "Iw", ("Line 2'-9", "Bus 9"): "Ig", ("Line 4-9", "Bus 4"): "I4_49",
         ("Line 4-9", "Bus 9C"): "I9C_49", ("Line 8-9", "Bus 8"): "I8_89", ("Line 8-9", "Bus 9"): "I9_89"}
VARS = []
for pref, bn in BARRAS:
    for f_ in "ABC":
        VARS.append(("%s_%s" % (pref, f_.lower()), terms[bn], "m:U:%s" % f_))
for ln in LINEAS:
    l_ = lineas[ln]
    for lado in ("bus1", "bus2"):
        bn = nombre(terminal_de(leer(l_, lado)))
        pref = ALIAS.get((ln, bn), "I%s_%s" % (ln.replace("Line ", "").replace("'", "p").replace("-", ""), num(bn)))
        for f_ in "ABC":
            VARS.append(("%s_%s" % (pref, f_.lower()), l_, "m:I:%s:%s" % (lado, f_)))
for g in GENS:
    VARS += [("%s_speed" % g, gens[g], "s:speed"), ("%s_ang" % g, gens[g], "c:firel"), ("%s_P" % g, gens[g], "m:Psum:bus1")]
for c in CARGAS:
    VARS += [("%s_P" % c.replace(" ", ""), cargas[c], "m:Psum:bus1"), ("%s_Q" % c.replace(" ", ""), cargas[c], "m:Qsum:bus1")]
VARS_DFIG = [("bypass", bloque("Protection"), "s:bypass"), ("Irot", bloque("Current Meas"), "s:irot"),
             ("DFIG_P", asm, "m:Psum:bus1"), ("DFIG_Q", asm, "m:Qsum:bus1"), ("DFIG_speed", bloque("Shaft"), "s:speed_gen")]
res_orig, tstop_orig, pgini_orig = leer(inc, "p_resvar"), leer(sim, "tstop"), leer(asm, "pgini")
dtout_orig = leer(inc, "dtout")


def nuevo_res(extra):
    for o in list(caso.GetContents("*.ElmRes") or []):
        if nombre(o).startswith("Res_matriz_z3"):
            o.Delete()
    res = caso.CreateObject("ElmRes", "Res_matriz_z3")
    LECTURA["ok"].clear()                  # ElmRes nuevo -> se vuelve a verificar la lectura rapida (3.a prueba:
                                           # SIN_PARQUE no se verifico porque Python reuso el id del objeto)
    for _, o, v in VARS + extra:
        if o is not None:
            res.AddVariable(o, v)
    inc.SetAttribute("p_resvar", res)
    return res


def series_lento(res, lista):
    """lectura celda a celda con GetValue (la de la 1.a y 2.a prueba: ~95 % del tiempo de cada caso)"""
    res.Load()
    n = res.GetNumberOfRows()
    t = [res.GetValue(i, -1)[1] for i in range(n)]
    out = {"t": t}
    for e, o, v in lista:
        c = res.FindColumn(o, v) if o is not None else -1
        out[e] = [res.GetValue(i, c)[1] for i in range(n)] if c >= 0 else None
    return out


# lectura rapida: ComRes exporta el ElmRes a un CSV temporal (fuera de tus carpetas) y se lee de una vez.
# La 1.a vez de cada ElmRes se COMPARA contra GetValue (filas, tiempo y 6 columnas en 40 filas); si no
# coincide o el ComRes falla, se vuelve a GetValue (lento) y se avisa en el log.
import tempfile
F_EXPORT = os.path.join(tempfile.gettempdir(), "z3mat_export.csv")
LECTURA = {"cr": None, "ok": {}, "aviso": False}


def _a_float(x, dec_coma):
    x = x.strip().strip('"')
    if dec_coma:
        x = x.replace(",", ".")
    return float(x)


def _leer_csv_export(n_col):
    with io.open(F_EXPORT, "r", encoding="latin-1") as fh:
        lineas_ = fh.read().splitlines()
    filas = []
    ult = [ln for ln in lineas_ if ln.strip()][-1] if any(ln.strip() for ln in lineas_) else ""
    delim = ";" if ult.count(";") >= n_col - 1 else ("\t" if ult.count("\t") >= n_col - 1 else ",")
    dec_coma = delim != ","                            # con ; o tab, una coma solo puede ser decimal
    for ln in lineas_:
        if not ln.strip():
            continue
        campos = ln.split(delim)
        if len(campos) != n_col:
            continue
        try:
            filas.append([_a_float(c, dec_coma) for c in campos])
        except ValueError:
            continue                                   # encabezados
    return filas


def series_rapido(res, lista):
    res.Load()
    sel = [(e, o, v) for e, o, v in lista if o is not None and res.FindColumn(o, v) >= 0]
    cr = LECTURA["cr"]
    if cr is None:
        cr = caso.CreateObject("ComRes", "Z3MAT_export")
        creados.append(cr)
        LECTURA["cr"] = cr
    for a, val in (("pResult", res), ("iopt_exp", 6), ("f_name", F_EXPORT), ("iopt_csel", 1), ("iopt_tsel", 0),
                   ("iopt_sep", 0), ("col_Sep", ";"), ("dec_Sep", "."), ("iopt_honly", 0)):
        if existe(cr, a):
            cr.SetAttribute(a, val)
    cr.SetAttribute("resultobj", [res] * (len(sel) + 1))
    cr.SetAttribute("element", [res] + [o for _, o, _ in sel])
    cr.SetAttribute("variable", ["b:tnow"] + [v for _, _, v in sel])
    if os.path.isfile(F_EXPORT):
        os.remove(F_EXPORT)
    rc = cr.Execute()
    if rc or not os.path.isfile(F_EXPORT):
        raise RuntimeError("ComRes devolvio %s / sin archivo" % rc)
    filas = _leer_csv_export(len(sel) + 1)
    if not filas:
        raise RuntimeError("CSV exportado sin filas numericas")
    cols = list(zip(*filas))
    out = {"t": list(cols[0])}
    for k, (e, _, _) in enumerate(sel):
        out[e] = list(cols[k + 1])
    for e, o, v in lista:
        out.setdefault(e, None)
    return out, sel


def verificar(res, rap, sel):
    """compara la exportacion contra GetValue; devuelve '' si coincide o el motivo"""
    n = res.GetNumberOfRows()
    if n != len(rap["t"]):
        return "filas %d (ComRes) vs %d (GetValue)" % (len(rap["t"]), n)
    filas = sorted(set(int(round(k * (n - 1) / 39.0)) for k in range(40)))
    for i in filas:
        if abs(res.GetValue(i, -1)[1] - rap["t"][i]) > 1e-5:
            return "tiempo de la fila %d" % i
    for e, o, v in [sel[k] for k in sorted(set(int(round(j * (len(sel) - 1) / 5.0)) for j in range(6)))]:
        c = res.FindColumn(o, v)
        ref = [res.GetValue(i, c)[1] for i in filas]
        esc = max(1e-9, max(abs(x) for x in ref))
        if any(abs(a - rap[e][i]) > 1e-4 * esc for a, i in zip(ref, filas)):
            return "valores de %s" % e
    return ""


def series(res, lista):
    clave = nombre(res) + "|" + str(id(res))
    if LECTURA["ok"].get(clave) is False:
        return series_lento(res, lista)
    try:
        rap, sel = series_rapido(res, lista)
        if clave not in LECTURA["ok"]:
            motivo = verificar(res, rap, sel)
            LECTURA["ok"][clave] = not motivo
            if motivo:
                P("  !! lectura rapida (ComRes) NO coincide con GetValue (%s): sigo con GetValue (lento)" % motivo)
                return series_lento(res, lista)
            P("  lectura rapida (ComRes -> CSV) verificada contra GetValue: %d filas, %d columnas" % (len(rap["t"]), len(sel)))
        return rap
    except Exception as exc:
        LECTURA["ok"][clave] = False
        P("  !! lectura rapida (ComRes) fallo (%s): sigo con GetValue (lento)" % exc)
        return series_lento(res, lista)


def correr(tstop, n_out):
    if existe(inc, "dtout"):
        try:
            inc.SetAttribute("dtout", T / n_out)
        except Exception:
            pass
    ventana(limpiar=True)
    rc_l = ldf.Execute()
    m0 = ventana()
    ventana(limpiar=True)
    rc_i = inc.Execute()
    m1 = ventana()
    sim.SetAttribute("tstop", tstop)
    ventana(limpiar=True)
    rc_s = sim.Execute()
    m2 = ventana()
    return rc_l, rc_i, rc_s, errores(m0) + errores(m1) + errores(m2)


# ------------------------------------------------------------- eventos
def objeto_ubic(u):
    obj = terms.get(u[1]) if u[0] == "bus" else lineas.get(u[1])
    if obj is None:
        raise RuntimeError("no encontre %s" % u[1])
    return obj


def ev_falla(tag, u, tipo, rf, t_on, t_off, abrir=False):
    obj = objeto_ubic(u)
    i_shc, fases = TIPOS[tipo]
    e = evtfold.CreateObject("EvtShc", "Z3MAT_%s_SC" % tag)
    creados.append(e)
    e.SetAttribute("p_target", obj)
    e.SetAttribute("time", t_on)
    e.SetAttribute("i_shc", i_shc)
    e.SetAttribute("R_f", rf)
    e.SetAttribute("X_f", 0.0)
    if fases is not None:
        for a in ("i_pspgf", "i_p2psc", "i_p2pgf"):
            if existe(e, a):
                try:
                    e.SetAttribute(a, fases)
                except Exception:
                    pass
    if u[0] == "lin":
        pct = u[2] if nombre(terminal_de(leer(obj, "bus1"))) == u[3] else 100.0 - u[2]
        for o, a in ((e, "shcLocation"), (e, "i_loc"), (obj, "fshcloc")):
            if existe(o, a):
                try:
                    o.SetAttribute(a, pct)
                except Exception:
                    pass
        if existe(obj, "ishclne"):
            obj.SetAttribute("ishclne", 1)
    d = evtfold.CreateObject("EvtShc", "Z3MAT_%s_CLR" % tag)
    creados.append(d)
    d.SetAttribute("p_target", obj)
    d.SetAttribute("time", t_off)
    d.SetAttribute("i_shc", 4)
    if abrir:
        if u[0] != "lin":
            raise RuntimeError("abrir solo para fallas en linea")
        ev_abrir("%s_AB" % tag, obj, t_off)


def ev_abrir(tag, obj, t_):
    sw = evtfold.CreateObject("EvtSwitch", "Z3MAT_%s" % tag)
    creados.append(sw)
    sw.SetAttribute("p_target", obj)
    sw.SetAttribute("time", t_)
    if existe(sw, "i_switch"):
        sw.SetAttribute("i_switch", 0)


TEMP_CASO = []          # objetos temporales del caso (cargas conmutadas): se borran con los eventos


def ev_cargas(tag, lista, fac_p, fac_q, pasos, dtp, t0):
    """lleva P y Q de las cargas a fac_p, fac_q x su valor de flujo en 'pasos' escalones separados dtp.
    1-oct: EvtLod NO actua en EMT (la carga queda igual; medido en la 1.a prueba), asi que el aumento
    es una CARGA EN PARALELO (mismo tipo de carga) cuyo interruptor se cierra con EvtSwitch: es la
    'conexion de carga' de Ber23. Un escalon = una carga en paralelo."""
    for cn in lista:
        base = cargas[cn]
        p0, q0 = float(leer(base, "plini", 0) or 0), float(leer(base, "qlini", 0) or 0)
        barra = terminal_de(leer(base, "bus1"))
        dp, dq = (fac_p - 1) * p0 / pasos, (fac_q - 1) * q0 / pasos
        if abs(dp) < 1e-6 and abs(dq) < 1e-6:
            continue
        for j in range(1, pasos + 1):
            cub = barra.CreateObject("StaCubic", "Z3MAT_cub_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            TEMP_CASO.append(cub)
            sw = cub.CreateObject("StaSwitch", "Z3MAT_sw_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            TEMP_CASO.append(sw)
            for a, v in (("on_off", 0), ("isclosed", 0)):
                if existe(sw, a):
                    try:
                        sw.SetAttribute(a, v)
                    except Exception:
                        pass
            ld = red.CreateObject("ElmLod", "Z3MAT_L_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            TEMP_CASO.append(ld)
            ld.SetAttribute("bus1", cub)
            if leer(base, "typ_id") is not None:
                ld.SetAttribute("typ_id", leer(base, "typ_id"))
            ld.SetAttribute("plini", dp)
            ld.SetAttribute("qlini", dq)
            e = evtfold.CreateObject("EvtSwitch", "Z3MAT_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            creados.append(e)
            e.SetAttribute("p_target", sw)
            e.SetAttribute("time", t0 + (j - 1) * dtp)
            if existe(e, "i_switch"):
                e.SetAttribute("i_switch", 1)


def borrar_eventos():
    for e in list(evtfold.GetContents() or []):
        if nombre(e).startswith("Z3MAT_"):
            try:
                e.Delete()
            except Exception:
                pass
    creados[:] = [o for o in creados if not clase(o).startswith("Evt")]
    for o in reversed(TEMP_CASO):
        try:
            o.Delete()
        except Exception:
            pass
    TEMP_CASO[:] = []
    for _n in LINEAS:
        if int(leer(lineas[_n], "ishclne", 0) or 0):
            lineas[_n].SetAttribute("ishclne", 0)


# ------------------------------------------------------------- variantes del parque
SYNC = {"obj": None, "tipo": None}


def poner_variante(var, viento, ref_dfig):
    """deja la red en la variante; devuelve texto"""
    for o, a in ((asm, "outserv"), (comp, "outserv"), (twf, "outserv")):
        cambiar(o, a, 0)
    if SYNC["obj"] is not None:
        cambiar(SYNC["obj"], "outserv", 1)
    if var == "DFIG":
        cambiar(asm, "pgini", round(FRACCION[viento] * PGINI_NOM, 4))
        return "DFIG pgini %s MW/maq" % fmt_n(leer(asm, "pgini"))
    if var == "SIN_PARQUE":
        for o in (asm, comp, twf):
            cambiar(o, "outserv", 1)
        return "parque fuera de servicio (T WF, DFIG y composite)"
    # SYNC_EQ
    if SYNC["obj"] is None:
        crear_sync()
    for o in (asm, comp):
        cambiar(o, "outserv", 1)
    s = SYNC["obj"]
    cambiar(s, "outserv", 0)
    p_mw, q_mv = ref_dfig[viento]
    cambiar(s, "pgini", p_mw)
    cambiar(s, "qgini", q_mv)
    return "SYNC_EQ P %.1f MW Q %+.1f Mvar (los del DFIG a %d m/s)" % (p_mw, q_mv, viento)


def crear_sync():
    """maquina sincrona equivalente en la barra del DFIG: tipo = copia del de G2 con la tension de la
    barra y la potencia del parque; despacho PQ (no es referencia)"""
    g2 = gens["G2"]
    ty2 = leer(g2, "typ_id")
    cub_dfig = leer(asm, "bus1")
    barra = terminal_de(cub_dfig)
    u_b = float(leer(barra, "uknom", 0) or 0)
    sgn_t = float(leer(leer(asm, "typ_id"), "sgn", 0) or 0)
    if sgn_t > 50.0:                     # el tipo del DFIG lo da en kVA (2222 = 2,222 MVA): 1-oct, salio 222200 MVA
        sgn_t /= 1000.0
    s_parque = sgn_t * float(leer(asm, "ngnum", 1) or 1)
    if not 50.0 < s_parque < 1000.0:
        raise RuntimeError("potencia del parque fuera de rango: %.1f MVA" % s_parque)
    if ty2 is None or barra is None or u_b <= 0 or s_parque <= 0:
        raise RuntimeError("no pude armar el equivalente sincrono (tipo de G2 / barra / potencia del parque)")
    carpeta = ty2.GetParent()
    ty = carpeta.AddCopy(ty2, "Z3MAT_TypSym_equiv")
    if ty is None:
        raise RuntimeError("AddCopy del tipo de G2 fallo")
    creados.append(ty)
    for a, v in (("ugn", u_b), ("sgn", s_parque)):
        ty.SetAttribute(a, v)
        if not iguales(leer(ty, a), v):
            raise RuntimeError("no quedo %s en la copia del tipo" % a)
    cub = barra.CreateObject("StaCubic", "Z3MAT_cub")
    creados.append(cub)
    s = red.CreateObject("ElmSym", "Z3MAT_SYNC_EQ")
    creados.append(s)
    s.SetAttribute("bus1", cub)
    s.SetAttribute("typ_id", ty)
    for a, v in (("ngnum", 1), ("ip_ctrl", 0), ("av_mode", "constq"), ("outserv", 1)):
        if existe(s, a):
            try:
                s.SetAttribute(a, v)
            except Exception:
                pass
    SYNC["obj"], SYNC["tipo"] = s, ty
    P("  SYNC_EQ creado en %s (%.2f kV): tipo copia de '%s' con Sn %.1f MVA (H y reactancias de G2 en pu), modo PQ"
      % (nombre(barra), u_b, nombre(ty2), s_parque))


# ------------------------------------------------------------- un caso
def armar_eventos(fam, d, t0, tag):
    """crea los eventos; devuelve (t del ultimo evento, etiquetas extra)"""
    et = {}
    if fam in ("F1_FALLA", "F2_Z3_SOSTENIDA"):
        ev_falla(tag, d["ub"], d["tipo"], d["rf"], t0, t0 + d["dur"])
        return t0 + d["dur"], et
    if fam == "F3_OSCILACION":
        ev_falla(tag, d["ub"], d["tipo"], d["rf"], t0, t0 + d["dur"], abrir=d["modo"] == "abre_linea")
        return t0 + d["dur"], et
    if fam == "F4_FALLA_EN_OSC":
        ev_falla(tag + "a", d["ub"], d["tipo"], d["rf"], t0, t0 + d["dur"], abrir=True)
        t2 = t0 + d["dur"] + d["dt2"]
        ev_falla(tag + "b", d["ub2"], d["tipo2"], d["rf2"], t2, t2 + d["dur2"])
        et["t_falla2_s"] = "%.4f" % t2
        return t2 + d["dur2"], et
    if fam in ("F5_CARGA", "F6_TENSION", "F9_MANIOBRA"):
        if d.get("fuera"):
            ev_abrir(tag + "_out", lineas[d["fuera"]], t0)
        ev_cargas(tag, d["cargas"], d["fac_p"], d["fac_q"], d["pasos"], d["dtp"], t0 + (0.3 if d.get("fuera") else 0.0))
        return t0 + (0.3 if d.get("fuera") else 0.0) + (d["pasos"] - 1) * d["dtp"], et
    if fam == "F7_FALLA_EN_ESTRES":
        ev_cargas(tag, d["cargas"], d["fac_p"], d["fac_q"], d["pasos"], d["dtp"], t0)
        t2 = t0 + (d["pasos"] - 1) * d["dtp"] + 1.0
        ev_falla(tag + "b", d["ub2"], d["tipo2"], d["rf2"], t2, t2 + d["dur2"])
        et["t_falla2_s"] = "%.4f" % t2
        return t2 + d["dur2"], et
    if fam == "F8_CONTINGENCIA":
        t1 = t0
        if d["fac_p"] != 1.0:
            ev_cargas(tag, d["cargas"], d["fac_p"], d["fac_q"], 1, 0.0, t0)
            t1 = t0 + 0.5
        ev_abrir(tag + "_c", gens[d["objeto"]] if d["tipo_c"] == "gen" else lineas[d["objeto"]], t1)
        return t1, et
    raise RuntimeError("familia desconocida %s" % fam)


def etiquetas(fam, d):
    clase_ = "falla" if fam in ("F1_FALLA", "F2_Z3_SOSTENIDA", "F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES") else "no_falla"
    e = {"familia": fam, "clase": clase_}
    u = d.get("ub2") if fam in ("F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES") else (d.get("ub") if clase_ == "falla" else None)
    if u is not None:
        e.update({"falla_ubic": ubic_txt(u), "falla_linea_barra": u[1], "falla_pct": "" if u[2] is None else u[2],
                  "falla_pct_desde": u[3] or "", "region_DR29": region_dr29(u),
                  "falla_tipo": d.get("tipo2") or d.get("tipo"), "falla_rf_ohm": d.get("rf2", d.get("rf")),
                  "falla_dur_s": "%.4f" % d.get("dur2", d.get("dur"))})
    if fam in ("F3_OSCILACION", "F4_FALLA_EN_OSC"):
        e.update({"osc_inicio": ubic_txt(d["ub"]), "osc_despeje_ciclos": int(round(d["dur"] / T)), "osc_modo": d["modo"]})
    if "cargas" in d:
        e.update({"cargas": "+".join(d["cargas"]), "fac_p": d["fac_p"], "fac_q": d["fac_q"],
                  "pasos": d.get("pasos", 1), "dt_pasos_s": d.get("dtp", 0.0), "linea_fuera": d.get("fuera", "")})
    if fam == "F8_CONTINGENCIA":
        e.update({"contingencia": "%s %s" % (d["tipo_c"], d["objeto"])})
    if fam == "F7_FALLA_EN_ESTRES":
        e["estres"] = d["estres"]
    return e


def estabilidad(s, excluir=None):
    """oscilacion estable/inestable: diferencia maxima de angulos de rotor (> 180 grados = perdida de sincronismo);
    'excluir' = generador disparado (su angulo deja de tener sentido)"""
    angs = [s.get("%s_ang" % g) for g in GENS if g != excluir]
    angs = [a for a in angs if a]
    if len(angs) < 2:
        return "", ""
    dmax = 0.0
    for i in range(len(angs)):
        for j in range(i + 1, len(angs)):
            dmax = max(dmax, max(abs(a - b) for a, b in zip(angs[i], angs[j])))
    return ("inestable" if dmax > 180.0 else "estable"), "%.1f" % dmax


# ------------------------------------------------------------- principal
casos_all = familias("COMPLETO" if PERFIL == "PRUEBA" else PERFIL)
casos_all = [c for c in casos_all if c[0] in FAMILIAS]
P("  casos por (variante, viento): %d ; por familia: %s"
  % (len(casos_all), ", ".join("%s %d" % (f, sum(1 for c in casos_all if c[0] == f)) for f in FAMILIAS)))
corridas = []
for var in VARIANTES:
    for v in (VIENTOS if var != "SIN_PARQUE" else [None]):
        if PERFIL == "PRUEBA":
            if PRUEBA_VARIANTES and var not in PRUEBA_VARIANTES:
                continue
            sel = [c for c in seleccion_prueba(casos_all) if not PRUEBA_FAMILIAS or c[0] in PRUEBA_FAMILIAS]
            if var == "DFIG" and v == VIENTOS[0]:
                corridas.append((var, v, sel))
            elif var != "DFIG" and v in (VIENTOS[0], None):
                corridas.append((var, v, [c for c in sel if c[0] == "F3_OSCILACION"]))
        else:
            corridas.append((var, v, casos_all))
P("  corridas: %s" % " ; ".join("%s %s: %d" % (a, b or "-", len(c)) for a, b, c in corridas))
IDX = os.path.join(DIR_OUT, "indice_matriz.csv")
hechos = set()
if os.path.isfile(IDX):
    with io.open(IDX, encoding="utf-8") as fh:
        # los casos de una PRUEBA vieja (1.a prueba del 1-oct, escrita en la carpeta principal) no cuentan como
        # hechos: se rehacen y su renglon nuevo reemplaza al viejo (el analisis se queda con el ultimo)
        hechos = set(r["archivo"] for r in csv.DictReader(fh) if r.get("perfil") != "PRUEBA")
CAMPOS = ["id", "variante", "viento_ms", "familia", "clase", "archivo", "t_evento_s", "t_ultimo_evento_s", "tstop_s",
          "n_ciclo", "falla_ubic", "falla_linea_barra", "falla_pct", "falla_pct_desde", "region_DR29", "falla_tipo",
          "falla_rf_ohm", "falla_dur_s", "t_falla2_s", "osc_inicio", "osc_despeje_ciclos", "osc_modo", "osc_estado",
          "osc_dang_max_deg", "cargas", "fac_p", "fac_q", "pasos", "dt_pasos_s", "linea_fuera", "contingencia", "estres",
          "crowbar_ms", "errores_emt", "seg_computo", "perfil"]
t_ini = time.time()
REF_DFIG = {}
medidas = []          # (familia, segundos simulados, segundos de computo)
n_ok = n_err = 0
try:
    guardar_estado(True)
    for (var, v, lista) in corridas:
        P("")
        P("#" * 78)
        if var == "SYNC_EQ":
            for vv in [x for x in VIENTOS if x not in REF_DFIG]:
                poner_variante("DFIG", vv, REF_DFIG)
                ldf.Execute()
                REF_DFIG[vv] = (float(leer(asm, "m:Psum:bus1", 0)), float(leer(asm, "m:Qsum:bus1", 0)))
        try:
            txt = poner_variante(var, v, REF_DFIG)
        except Exception as exc:
            P("VARIANTE %s %s: NO SE PUDO ARMAR (%s) -> se salta" % (var, v or "", exc))
            n_err += len(lista)
            continue
        guardar_estado(True)
        extra = VARS_DFIG if var == "DFIG" else ([("SYNC_P", SYNC["obj"], "m:Psum:bus1"), ("SYNC_speed", SYNC["obj"], "s:speed")]
                                               if var == "SYNC_EQ" else [])
        res = nuevo_res(extra)
        if var == "DFIG":
            poner_crowbar(*CROWBAR_SUPER)
        rc = correr(T_REF, 64)
        s = series(res, VARS + extra)
        if rc[1] or rc[2] or not s["t"]:
            P("VARIANTE %s %s: la prefalla no corre (ComLdf %s ComInc %s ComSim %s) -> se salta" % (var, v or "", rc[0], rc[1], rc[2]))
            for m in rc[3][:8]:
                P("   " + m)
            n_err += len(lista)
            continue
        if var == "DFIG":
            vel = s["DFIG_speed"][-1] if s.get("DFIG_speed") else 1.1
            poner_crowbar(*(CROWBAR_SUPER if vel > 1.0 else CROWBAR_SUB))
            ldf.Execute()
            REF_DFIG[v] = (float(leer(asm, "m:Psum:bus1", 0)), float(leer(asm, "m:Qsum:bus1", 0)))
            txt += " ; velocidad %.3f pu -> crowbar %s ; P %.1f MW Q %+.1f Mvar" % (
                vel, "70 ms" if vel > 1.0 else "bloqueado", REF_DFIG[v][0], REF_DFIG[v][1])
        # fase de Va en Bus 9 al final de la prefalla (referencia del punto de onda)
        tt = s["t"]
        va = s["V9_a"]
        sre = sum(interp_lista(tt, va, [T_REF - T + k * T / 128 for k in range(128)])[k] * cmath.exp(-2j * math.pi * k / 128)
                  for k in range(128))
        fase_ref = cmath.phase(sre)
        ctx = "%s%s" % (var, ("_v%02d" % v) if v else "")
        P("VARIANTE %s: %s ; %d casos" % (ctx, txt, len(lista)))
        for (fam, d) in lista:
            idc = id_caso(fam, d)
            rel = os.path.join(ctx, fam, idc + ".csv.gz")
            if rel in hechos and os.path.isfile(os.path.join(DIR_OUT, rel)):
                continue
            t_c = time.time()
            try:
                th = math.radians(d.get("theta", 0.0))
                tau = ((th - fase_ref) % (2 * math.pi)) / W
                t0 = T_REF + tau
                borrar_eventos()
                t_last, et_extra = armar_eventos(fam, d, t0, "e")
                largo = es_largo(fam)
                n_out = 64 if largo else 128
                if largo:
                    tstop = t_last + (T_POST if fam in ("F3_OSCILACION", "F5_CARGA", "F6_TENSION", "F8_CONTINGENCIA") else 0.3)
                    t_a, t_b = t0 - 0.1, tstop
                else:
                    tstop = t0 + 7.8 * T + 0.002
                    t_a, t_b = t0 - 6 * T, t0 + 7.8 * T
                t_s0 = time.time()
                rc = correr(tstop, n_out)
                t_s1 = time.time()
                s = series(res, VARS + extra)
                t_s2 = time.time()
                borrar_eventos()
                if rc[1] or rc[2] or not s["t"] or s["t"][-1] < t_b - 2e-3:
                    raise RuntimeError("simulacion incompleta (ComInc %s ComSim %s ; t final %s)"
                                       % (rc[1], rc[2], s["t"][-1] if s["t"] else "-"))
                grid = [t_a + j * T / n_out for j in range(int(round((t_b - t_a) / (T / n_out))))]
                cols = [c for c in ["t_s"] + [x[0] for x in VARS + extra]]
                datos = [grid] + [interp_lista(s["t"], s[c], grid) if s.get(c) else [float("nan")] * len(grid)
                                  for c in cols[1:]]
                os.makedirs(os.path.join(DIR_OUT, ctx, fam), exist_ok=True)
                with gzip.open(os.path.join(DIR_OUT, rel), "wt", encoding="utf-8", newline="") as fh:
                    w = csv.writer(fh)
                    w.writerow(["t_ciclos"] + cols)
                    for j in range(len(grid)):
                        w.writerow(["%.5f" % ((grid[j] - t0) / T)] + ["%.6g" % col[j] for col in datos])
                et = etiquetas(fam, d)
                et.update(et_extra)
                if fam in ("F3_OSCILACION", "F4_FALLA_EN_OSC", "F8_CONTINGENCIA"):
                    et["osc_estado"], et["osc_dang_max_deg"] = estabilidad(
                        s, d.get("objeto") if d.get("tipo_c") == "gen" else None)
                on = [a for a, b in zip(s["t"], s.get("bypass") or []) if b is not None and b > 0.5]
                seg = time.time() - t_c
                fila = {"id": idc, "variante": var, "viento_ms": v or "", "archivo": rel, "t_evento_s": "%.4f" % t0,
                        "t_ultimo_evento_s": "%.4f" % t_last, "tstop_s": "%.4f" % tstop, "n_ciclo": n_out,
                        "crowbar_ms": "" if not on else "%.1f-%.1f" % (1000 * (on[0] - t0), 1000 * (on[-1] - t0)),
                        "errores_emt": len(rc[3]), "seg_computo": "%.1f" % seg, "perfil": PERFIL}
                fila.update(et)
                nuevo = not os.path.isfile(IDX)
                with io.open(IDX, "a", newline="", encoding="utf-8") as fh:
                    w = csv.DictWriter(fh, fieldnames=CAMPOS, extrasaction="ignore")
                    if nuevo:
                        w.writeheader()
                    w.writerow(fila)
                medidas.append((fam, tstop, seg))
                n_ok += 1
                chk = ""
                if fam in ("F5_CARGA", "F6_TENSION", "F7_FALLA_EN_ESTRES", "F9_MANIOBRA", "F8_CONTINGENCIA") and s.get("G1_P"):
                    def _vr(t_):
                        w_ = [v_ for t2, v_ in zip(s["t"], s["V4_a"]) if t_ - T <= t2 < t_]
                        return math.sqrt(sum(x * x for x in w_) / max(1, len(w_)))
                    ip = [k for k, t2 in enumerate(s["t"]) if t2 <= t0 - 0.02]
                    k0 = ip[-1] if ip else 0
                    chk = " ; G1 P %.1f -> %.1f MW, V4 %.1f -> %.1f kV" % (s["G1_P"][k0], s["G1_P"][-1], _vr(t0 - 0.02), _vr(s["t"][-1]))
                P("  %-9s %-40s %5.2f s sim ; %5.1f s (EMT %.0f + lectura %.0f) ; %s%s%s%s" % (
                    ctx, idc, tstop, seg, t_s1 - t_s0, t_s2 - t_s1, et.get("osc_estado", ""),
                    (" dang %s" % et.get("osc_dang_max_deg")) if et.get("osc_dang_max_deg") else "",
                    (" ; crowbar %s" % fila["crowbar_ms"]) if fila["crowbar_ms"] else "", chk))
            except Exception as exc:
                n_err += 1
                borrar_eventos()
                P("  %-9s %-40s !! fallo: %s" % (ctx, idc, exc))
except Exception as exc:
    import traceback
    P("")
    P("EXCEPCION: %s" % exc)
    P(traceback.format_exc())
finally:
    borrar_eventos()
    for (o, a, val) in reversed(cambios):
        if o is SYNC["obj"]:
            continue
        try:
            o.SetAttribute(a, val)
        except Exception as exc:
            P("  !! no pude restaurar %s.%s: %s" % (nombre(o), a, exc))
    for o in reversed(creados):
        try:
            o.Delete()
        except Exception:
            pass
    for accion in ((lambda: inc.SetAttribute("p_resvar", res_orig)), (lambda: sim.SetAttribute("tstop", tstop_orig)),
                   (lambda: prot.SetAttribute("params", params_prot_orig)),
                   (lambda: inc.SetAttribute("dtout", dtout_orig) if dtout_orig is not None else None)):
        try:
            accion()
        except Exception as exc:
            P("  !! no pude restaurar algo: %s" % exc)
    for o in list(caso.GetContents("*.ElmRes") or []):
        if nombre(o).startswith("Res_matriz_z3"):
            try:
                o.Delete()
            except Exception:
                pass
    try:
        guardar_estado(False)
    except Exception:
        pass
    P("")
    P("FIN: %d casos nuevos, %d con problemas, %.0f s. Restaurado: DFIG outserv %s pgini %s ; T WF outserv %s ; objetos Z3MAT_ borrados %s"
      % (n_ok, n_err, time.time() - t_ini, leer(asm, "outserv"), fmt_n(leer(asm, "pgini")), leer(twf, "outserv"),
         not (list(prj.GetContents("Z3MAT_*", 1) or []))))
    if PERFIL == "PRUEBA" and medidas:
        # estimacion: segundos de computo por segundo simulado, por familia ; extrapola REDUCIDO y COMPLETO
        tasa = {}
        for fam, tsim, seg in medidas:
            tasa.setdefault(fam, []).append(seg / max(tsim, 1e-3))
        t_med = sum(seg for _, _, seg in medidas) / sum(t for _, t, _ in medidas)
        lin = ["ESTIMACION (PRUEBA del %s): %.1f s de computo por s simulado en promedio" % (time.strftime("%Y-%m-%d %H:%M"), t_med)]
        for perf in ("REDUCIDO", "COMPLETO"):
            cs = [c for c in familias(perf) if c[0] in FAMILIAS]
            n_corr = sum(1 for var in VARIANTES for _ in (VIENTOS if var != "SIN_PARQUE" else [None]))
            horas = 0.0
            det = []
            for fam in FAMILIAS:
                cf = [c for c in cs if c[0] == fam]
                k = (sum(tasa[fam]) / len(tasa[fam])) if fam in tasa else TASA_PREVIA.get(fam, t_med)
                h = sum(duracion(*c) for c in cf) * k * n_corr / 3600.0
                horas += h
                det.append("%s %d x %d = %.1f h%s" % (fam, len(cf), n_corr, h, "" if fam in tasa else "*"))
            lin.append("  %s: %d casos x %d (variante, viento) = %d corridas ; ~%.1f h" % (perf, len(cs), n_corr, len(cs) * n_corr, horas))
            lin.append("     " + " ; ".join(det))
        lin.append("  (* = tasa de la 1.a prueba ; la de SYNC_EQ y SIN_PARQUE se supone igual a la del DFIG)")
        for l_ in lin:
            P(l_)
        with io.open(os.path.join(DIR_EST, "estimacion_tiempos.txt"), "a", encoding="utf-8") as fh:
            fh.write("\n".join(lin) + "\n")
    P("Pegame generar_matriz_z3_ninebus.txt (desde esta corrida).")
    _f.close()
