# -*- coding: utf-8 -*-
"""
explorar_windfarm_dataset.py      (python; SOLO LECTURA: no modifica el dataset)

Primer paso con el dataset de Bera et al. (IEEE DataPort, doi 10.21227/a8wa-zw47),
"Transients in transmission lines connected with DFIG based Wind Farms".

LO QUE DICE EL README (y hay que verificar)
  - 17 carpetas, archivos .txt, 3 columnas = corrientes de fase a, b, c en el CT "CTw"
    (excepto la carpeta del 39 barras).
  - 1766 filas por archivo, 128 muestras por ciclo de 60 Hz (fs = 7680 Hz),
    de 10.9 s a 11.13 s. Falla/maniobra a 11.0 s para angulo de incidencia 0 (fila 767).
  - Cada grupo de 180 corridas = 10 tipos de falla x 3 Rf x 6 angulos, pero el ORDEN de
    esas combinaciones dentro del indice rNNNNN NO esta documentado.

QUE HACE
  1) INVENTARIO: recorre las 17 carpetas, cuenta archivos por carpeta y por "grupo"
     (nombre sin el indice rNNNNN) y lo compara con lo que declara el README.
  2) FORMATO: en una muestra de archivos por carpeta mira filas, columnas, separador,
     primeras lineas, amplitud (A o kA) y corriente de prefalla.
  3) DECODIFICAR EL INDICE rNNNNN en un grupo de 180 corridas: para cada corrida mide
     el instante de inicio (-> angulo de incidencia), que fases suben (-> tipo de falla),
     si hay corriente residual (-> falla a tierra) y la amplitud (-> Rf). Con eso se
     deduce el orden de los lazos de PSCAD y, por tanto, la etiqueta de cada archivo.
  4) FENOMENOLOGIA DFIG (primer vistazo): en esas corridas estima la frecuencia dominante
     de la corriente despues de la falla (Ber23, Fig. 2: 50 Hz con s=0.2 a 8 m/s y 72 Hz
     con s=-0.2 a 11 m/s, es decir (1-s)*60 Hz).
  5) ETIQUETAS POR CONTENIDO: la carpeta "fault type classification type3 for 9bus data"
     trae subcarpetas Class1ag ... Class10bc. Se calcula el hash (MD5) de cada archivo de
     esas subcarpetas y de la carpeta principal de fallas tipo 3; los archivos identicos
     heredan el tipo de falla. Asi el tipo sale de los autores, no de una deduccion.
     (Del listado de nombres: dentro de cada grupo el tipo de falla es el lazo EXTERNO,
     bloques de 18 corridas = 3 Rf x 6 angulos, pero hay dos familias de nombres,
     "9bus_11ms_..." y "9bus_11_...", con ordenes distintos.)
  El parque TIPO 4 se omite (decision de Sergio, 26-sep).

COMO SE EJECUTA
  python explorar_windfarm_dataset.py
  Pegame explorar_windfarm_dataset.txt (los CSV quedan en tu PC para despues).
"""
import os
import re
import io
import sys
import csv
import collections

import numpy as np

# ----------------------------------------------------------------------------- AJUSTES
RAIZ = r"D:\Dataset\wind farm data\wind farm data"
AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA_TXT = os.path.join(AQUI, "explorar_windfarm_dataset.txt")
SALIDA_INV = os.path.join(AQUI, "explorar_windfarm_inventario.csv")
SALIDA_DEC = os.path.join(AQUI, "explorar_windfarm_decodificar.csv")
MUESTRA_POR_CARPETA = 4          # archivos para revisar formato en cada carpeta
# grupos de 180 corridas para decodificar el indice (se usa el primero que exista)
GRUPOS_A_DECODIFICAR = ["9bus_11ms_tc_wg_loc5", "9bus_9ms_tc_wg_loc5"]
OMITIR = ["9bus wind-farm type4 fault data"]            # tipo 4 fuera del estudio
CARPETA_FALLAS = "9bus wind-farm type3 fault data"
CARPETA_CLASES = "fault type classification type3 for 9bus data"
SALIDA_ETQ = os.path.join(AQUI, "explorar_windfarm_etiquetas_tipo.csv")
F_NOM = 60.0
N_CICLO = 128
FS = F_NOM * N_CICLO               # 7680 Hz segun el README
FILA_FALLA_0 = 767                 # fila (1-based) de la falla con angulo 0
FILAS_ESPERADAS = 1766

# lo que declara el README por carpeta (numero de archivos)
ESPERADO = {
    "9bus wind-farm type3 fault data": 11520,
    "9bus capacitor switching type3 data": 1200,
    "9bus load switching type3 data": 1200,
    "9bus pst fault type3 data": 2160,
    "9bus change in turbine fault type3 data": 3300,
    "9bus double ckt. fault type3 data": 2520,
    "9bus high impedance fault  type3 data": 555,
    "9bus evolving fault type3 data": 396,
    "9bus Cross country fault type3 data": 792,
    "9bus weak grid fault type3 data": 1080,
    "9bus fault during ct saturation type3 data": 1760,
    "9bus tcsc fault type3 data": 2160,
    "39 bus wind farm fault type3 data": 2160,
    "fault type classification type3 for 9bus data": 11520,
    "noise 9bus faults and no-faults 20db data": 11520 + 2400,
    "noise 9bus faults and no-faults 30db data": 11520 + 2400,
}

_f = io.open(SALIDA_TXT, "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")
    _f.flush()


RE_IDX = re.compile(r"_r(\d{5})_(\d{2})\.txt$", re.IGNORECASE)


def grupo_de(nombre):
    """Nombre sin el indice de corrida ni el canal: 9bus_11ms_tc_wg_loc5_r00012_01.txt -> 9bus_11ms_tc_wg_loc5."""
    m = RE_IDX.search(nombre)
    return (nombre[:m.start()], int(m.group(1)), m.group(2)) if m else (os.path.splitext(nombre)[0], None, None)


def leer(ruta):
    """Lee un .txt numerico de forma robusta (espacios, tabs o comas; ignora lineas no numericas)."""
    filas, raras = [], 0
    with io.open(ruta, "r", encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            t = [x for x in re.split(r"[,\s;]+", ln.strip()) if x]
            if not t:
                continue
            try:
                filas.append([float(x) for x in t])
            except ValueError:
                raras += 1
    if not filas:
        return np.empty((0, 0)), raras
    n = collections.Counter(len(r) for r in filas).most_common(1)[0][0]
    return np.array([r for r in filas if len(r) == n], dtype=float), raras


def primeras_lineas(ruta, k=3):
    with io.open(ruta, "r", encoding="utf-8", errors="replace") as fh:
        return [next(fh, "").rstrip("\n") for _ in range(k)]


def rms_ciclo(x, fin):
    """RMS del ciclo que termina en la muestra fin (exclusivo)."""
    ini = max(0, fin - N_CICLO)
    return float(np.sqrt(np.mean(x[ini:fin] ** 2))) if fin > ini else float("nan")


def inicio_perturbacion(M):
    """Primera muestra donde la diferencia con el ciclo anterior supera 5 veces el ruido de prefalla."""
    if M.shape[0] <= 2 * N_CICLO:
        return None
    d = np.max(np.abs(M[N_CICLO:] - M[:-N_CICLO]), axis=1)
    base = d[: max(10, FILA_FALLA_0 - N_CICLO - 50)]
    umbral = max(5.0 * float(np.max(base)) if base.size else 0.0, 1e-9)
    idx = np.where(d > umbral)[0]
    return int(idx[0] + N_CICLO) if idx.size else None


def frecuencia_dominante(x):
    """Pico espectral (Hz) de x, con ventana de Hann y relleno de ceros (resolucion ~1 Hz)."""
    x = x - np.mean(x)
    if x.size < 64:
        return float("nan")
    nfft = int(2 ** np.ceil(np.log2(FS)))            # ~1 Hz por bin
    X = np.abs(np.fft.rfft(x * np.hanning(x.size), nfft))
    f = np.fft.rfftfreq(nfft, 1.0 / FS)
    sel = (f > 5) & (f < 500)
    return float(f[sel][np.argmax(X[sel])])


# ----------------------------------------------------------------------------- 1) inventario
def inventario():
    P("=" * 100)
    P("1) INVENTARIO de %s" % RAIZ)
    if not os.path.isdir(RAIZ):
        P("  NO EXISTE la carpeta. Revisa RAIZ en el script.")
        return {}
    filas = []
    por_carpeta = collections.OrderedDict()
    for carpeta in sorted(os.listdir(RAIZ)):
        rc = os.path.join(RAIZ, carpeta)
        if not os.path.isdir(rc) or carpeta in OMITIR:
            continue
        archivos = []
        for base, _, fs in os.walk(rc):
            for a in fs:
                ra = os.path.join(base, a)
                archivos.append(ra)
                g, r, ch = grupo_de(a)
                filas.append(dict(carpeta=carpeta, subcarpeta=os.path.relpath(base, rc), archivo=a, grupo=g,
                                  indice=r if r is not None else "", canal=ch or "",
                                  bytes=os.path.getsize(ra)))
        por_carpeta[carpeta] = archivos
    with io.open(SALIDA_INV, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)
    P("  %-48s %8s %8s  %s" % ("carpeta", "archivos", "README", "grupos (archivos por grupo)"))
    for carpeta, archivos in por_carpeta.items():
        gr = collections.Counter((os.path.relpath(os.path.dirname(a), os.path.join(RAIZ, carpeta)),
                                  grupo_de(os.path.basename(a))[0]) for a in archivos)
        tam = collections.Counter(gr.values())
        esp = ESPERADO.get(carpeta, "?")
        marca = "" if esp == len(archivos) else "  <-- DIFIERE"
        P("  %-48s %8d %8s  %d grupos; tamanos %s%s" % (carpeta[:48], len(archivos), esp, len(gr),
                                                       dict(sorted(tam.items())), marca))
        for (sub, g), n in sorted(gr.items())[:40]:
            P("        %-12s %-45s %4d" % (sub[:12], g[:45], n))
        if len(gr) > 40:
            P("        ... (%d grupos mas; ver %s)" % (len(gr) - 40, os.path.basename(SALIDA_INV)))
    P("  total archivos: %d | inventario completo: %s" % (len(filas), SALIDA_INV))
    return por_carpeta


# ----------------------------------------------------------------------------- 2) formato
def formato(por_carpeta):
    P("")
    P("=" * 100)
    P("2) FORMATO (muestra de %d archivos por carpeta)" % MUESTRA_POR_CARPETA)
    for carpeta, archivos in por_carpeta.items():
        if not archivos:
            continue
        P("  [%s]" % carpeta)
        idx = np.linspace(0, len(archivos) - 1, min(MUESTRA_POR_CARPETA, len(archivos))).astype(int)
        for i in idx:
            ra = archivos[i]
            M, raras = leer(ra)
            if i == idx[0]:
                for ln in primeras_lineas(ra):
                    P("      | %s" % ln[:110])
            if M.size == 0:
                P("    %-45s VACIO o no numerico (lineas raras %d)" % (os.path.basename(ra)[:45], raras))
                continue
            fin_pre = FILA_FALLA_0 - 1 - 5
            pre = [rms_ciclo(M[:, c], fin_pre) for c in range(M.shape[1])]
            ini = inicio_perturbacion(M)
            P("    %-45s filas %4d%s col %d | lineas no numericas %d | max|x| %.4g | RMS prefalla %s | "
              "inicio perturbacion fila %s (%s ms desde 10.9 s)" % (
                  os.path.basename(ra)[:45], M.shape[0], "" if M.shape[0] == FILAS_ESPERADAS else "(!)",
                  M.shape[1], raras, float(np.max(np.abs(M))), ", ".join("%.4g" % x for x in pre),
                  (ini + 1) if ini is not None else "-", ("%.2f" % (1000.0 * ini / FS)) if ini is not None else "-"))


# ----------------------------------------------------------------------------- 3) y 4) decodificar
def decodificar(por_carpeta):
    P("")
    P("=" * 100)
    P("3) DECODIFICAR EL INDICE rNNNNN (orden de los lazos de PSCAD) y 4) FRECUENCIA POST-FALLA")
    todos = [a for arch in por_carpeta.values() for a in arch]
    principal = por_carpeta.get(CARPETA_FALLAS, [])
    cand = collections.Counter(grupo_de(os.path.basename(a))[0] for a in principal)
    extra = [(principal, g) for g, n in sorted(cand.items()) if n == 180][:1]
    grupo, sel = None, []
    for fuente, g in extra + [(todos, x) for x in GRUPOS_A_DECODIFICAR]:
        sel = sorted([a for a in fuente if grupo_de(os.path.basename(a))[0] == g
                      and CARPETA_CLASES not in a and "noise" not in a],
                     key=lambda a: grupo_de(os.path.basename(a))[1] or 0)
        if sel:
            grupo = g
            break
    if not sel:
        P("  no encontre ninguno de %s" % GRUPOS_A_DECODIFICAR)
        return
    P("  grupo %s: %d corridas" % (grupo, len(sel)))
    P("  columnas: r = indice | inicio = ms desde 10.9 s (angulo 0 -> ~100 ms) | ang = angulo estimado |")
    P("            Ia/Ib/Ic = RMS del 2.o ciclo post-falla / RMS prefalla | I0 = RMS de (ia+ib+ic)/3 post / RMS fase pre |")
    P("            fases = las que suben > 1.5x | f_dom = frecuencia dominante post-falla (fase con mas corriente)")
    filas = []
    for a in sel:
        M, _ = leer(a)
        r = grupo_de(os.path.basename(a))[1]
        if M.size == 0 or M.shape[1] < 3:
            P("  r%05d sin 3 columnas" % r)
            continue
        fin_pre = FILA_FALLA_0 - 1 - 5
        pre = np.array([rms_ciclo(M[:, c], fin_pre) for c in range(3)])
        ini = inicio_perturbacion(M)
        if ini is None:
            P("  r%05d sin perturbacion detectable" % r)
            continue
        t_ini_ms = 1000.0 * ini / FS
        ang = ((t_ini_ms - 100.0) / (1000.0 / F_NOM)) * 360.0
        fin_post = min(M.shape[0], ini + 2 * N_CICLO)
        post = np.array([rms_ciclo(M[:, c], fin_post) for c in range(3)])
        rel = post / np.maximum(pre, 1e-12)
        i0 = (M[:, 0] + M[:, 1] + M[:, 2]) / 3.0
        rel0 = rms_ciclo(i0, fin_post) / max(float(np.mean(pre)), 1e-12)
        fases = "".join(ph for ph, x in zip("abc", rel) if x > 1.5) or "-"
        c_max = int(np.argmax(post))
        f_dom = frecuencia_dominante(M[ini:, c_max])
        filas.append(dict(grupo=grupo, indice=r, inicio_ms=round(t_ini_ms, 2), angulo_est=round(ang % 360, 0),
                          Ia=round(rel[0], 2), Ib=round(rel[1], 2), Ic=round(rel[2], 2), I0=round(rel0, 3),
                          fases=fases, pico_post=round(float(np.max(np.abs(M[ini:]))), 4),
                          f_dom_hz=round(f_dom, 1)))
    for fl in filas:
        P("  r%05d inicio %6.2f ms ang %4.0f | Ia %6.2f Ib %6.2f Ic %6.2f | I0 %6.3f | fases %-3s | pico %.4g | f_dom %.0f Hz" % (
            fl["indice"], fl["inicio_ms"], fl["angulo_est"], fl["Ia"], fl["Ib"], fl["Ic"], fl["I0"], fl["fases"],
            fl["pico_post"], fl["f_dom_hz"]))
    if filas:
        with io.open(SALIDA_DEC, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
            w.writeheader()
            w.writerows(filas)
        # pista del orden: cada cuantas corridas se repite el angulo estimado
        angs = [fl["angulo_est"] for fl in filas]
        rep = next((k for k in range(1, len(angs)) if angs[k:k + 12] == angs[:12][:len(angs[k:k + 12])]), None)
        P("")
        P("  pista: el angulo estimado se repite cada %s corridas (6 -> angulo es el lazo interno)" % rep)
        P("  tabla: %s" % SALIDA_DEC)


# ----------------------------------------------------------------------------- 5) etiquetas por hash
def etiquetas_por_hash(por_carpeta):
    import hashlib
    P("")
    P("=" * 100)
    P("5) ETIQUETAS DE TIPO DE FALLA POR CONTENIDO (MD5: %s -> %s)" % (CARPETA_CLASES, CARPETA_FALLAS))
    clases = por_carpeta.get(CARPETA_CLASES, [])
    principal = por_carpeta.get(CARPETA_FALLAS, [])
    if not clases or not principal:
        P("  falta alguna de las dos carpetas")
        return

    def md5(ruta):
        h = hashlib.md5()
        with open(ruta, "rb") as fh:
            for bloque in iter(lambda: fh.read(1 << 20), b""):
                h.update(bloque)
        return h.hexdigest()

    por_hash = collections.defaultdict(list)
    for a in clases:
        clase = os.path.basename(os.path.dirname(a))            # Class1ag ...
        tipo = re.sub(r"^Class\d+", "", clase)
        por_hash[md5(a)].append((tipo, os.path.basename(a)))
    dup_c = sum(1 for v in por_hash.values() if len(v) > 1)
    P("  archivos en clases: %d | contenidos distintos: %d | contenidos repetidos entre clases/archivos: %d" % (
        len(clases), len(por_hash), dup_c))
    filas, sin, ambiguos = [], 0, 0
    bloque_por_tipo = collections.defaultdict(collections.Counter)
    for a in principal:
        nom = os.path.basename(a)
        g, r, _ = grupo_de(nom)
        v = por_hash.get(md5(a), [])
        tipos = sorted(set(t for t, _ in v))
        if not tipos:
            sin += 1
        elif len(tipos) > 1:
            ambiguos += 1
        tipo = tipos[0] if len(tipos) == 1 else ("|".join(tipos) if tipos else "")
        if len(tipos) == 1 and r is not None:
            bloque_por_tipo[tipo][(r - 1) // 18] += 1
        filas.append(dict(archivo=nom, grupo=g, indice=r if r is not None else "", tipo=tipo,
                          dentro_bloque=((r - 1) % 18 + 1) if r is not None else "",
                          archivo_en_clase=v[0][1] if v else ""))
    with io.open(SALIDA_ETQ, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)
    P("  archivos de fallas: %d | con tipo unico: %d | sin coincidencia: %d | ambiguos: %d" % (
        len(principal), len(principal) - sin - ambiguos, sin, ambiguos))
    P("  bloque de 18 corridas (0 = r1-18, 1 = r19-36, ...) en que cae cada tipo:")
    for tipo, c in sorted(bloque_por_tipo.items()):
        P("    %-5s %s" % (tipo, dict(sorted(c.items()))))
    P("  tabla archivo -> tipo: %s" % SALIDA_ETQ)


def main():
    P("EXPLORACION DEL DATASET WIND FARM (Bera et al.) | fs supuesta %.0f Hz, %d muestras/ciclo" % (FS, N_CICLO))
    por_carpeta = inventario()
    if por_carpeta:
        formato(por_carpeta)
        decodificar(por_carpeta)
        etiquetas_por_hash(por_carpeta)
    P("")
    P("FIN. No se modifico ningun archivo del dataset.")
    _f.close()


if __name__ == "__main__":
    main()
