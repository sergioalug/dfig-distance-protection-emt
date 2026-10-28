# -*- coding: utf-8 -*-
"""
explore_reference_dataset.py      (python; READ ONLY: does not modify the dataset)

First step with the dataset of Bera et al. (IEEE DataPort, doi 10.21227/a8wa-zw47),
"Transients in transmission lines connected with DFIG based Wind Farms".

WHAT THE README SAYS (and must be verified)
  - 17 folders, .txt files, 3 columns = phase currents a, b, c at the CT "CTw"
    (except the 39-bus folder).
  - 1766 rows per file, 128 samples per 60 Hz cycle (fs = 7680 Hz),
    from 10.9 s to 11.13 s. Fault/switching at 11.0 s for inception angle 0 (row 767).
  - Each group of 180 runs = 10 fault types x 3 Rf x 6 angles, but the ORDER of
    those combinations within the index rNNNNN is NOT documented.

WHAT IT DOES
  1) INVENTORY: walks the 17 folders, counts files per folder and per "group"
     (name without the index rNNNNN) and compares it with what the README declares.
  2) FORMAT: on a sample of files per folder it checks rows, columns, separator,
     first lines, amplitude (A or kA) and pre-fault current.
  3) DECODE THE INDEX rNNNNN in a group of 180 runs: for each run it measures
     the onset instant (-> inception angle), which phases rise (-> fault type),
     whether there is residual current (-> ground fault) and the amplitude (-> Rf). From that
     the order of the PSCAD loops is deduced and, therefore, the label of each file.
  4) DFIG PHENOMENOLOGY (first look): in those runs it estimates the dominant frequency
     of the current after the fault (Ber23, Fig. 2: 50 Hz with s=0.2 at 8 m/s and 72 Hz
     with s=-0.2 at 11 m/s, i.e. (1-s)*60 Hz).
  5) LABELS BY CONTENT: the folder "fault type classification type3 for 9bus data"
     contains subfolders Class1ag ... Class10bc. The hash (MD5) of each file of
     those subfolders and of the main type-3 fault folder is computed; identical files
     inherit the fault type. So the type comes from the authors, not from a deduction.
     (From the list of names: within each group the fault type is the OUTER loop,
     blocks of 18 runs = 3 Rf x 6 angles, but there are two families of names,
     "9bus_11ms_..." and "9bus_11_...", with different orders.)
  The TYPE 4 farm is left out (author's decision, 26-Sep).

HOW TO RUN
  python explore_reference_dataset.py
  See the log explore_reference_dataset.txt.
"""
import os
import re
import io
import sys
import csv
import collections

import numpy as np

# ----------------------------------------------------------------------------- SETTINGS
RAIZ = r"D:\Dataset\wind farm data\wind farm data"
AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA_TXT = os.path.join(AQUI, "explore_reference_dataset.txt")
SALIDA_INV = os.path.join(AQUI, "explorar_windfarm_inventario.csv")
SALIDA_DEC = os.path.join(AQUI, "explorar_windfarm_decodificar.csv")
MUESTRA_POR_CARPETA = 4          # files used to check the format in each folder
# groups of 180 runs to decode the index (the first one that exists is used)
GRUPOS_A_DECODIFICAR = ["9bus_11ms_tc_wg_loc5", "9bus_9ms_tc_wg_loc5"]
OMITIR = ["9bus wind-farm type4 fault data"]            # type 4 outside the study
CARPETA_FALLAS = "9bus wind-farm type3 fault data"
CARPETA_CLASES = "fault type classification type3 for 9bus data"
SALIDA_ETQ = os.path.join(AQUI, "explorar_windfarm_etiquetas_tipo.csv")
F_NOM = 60.0
N_CICLO = 128
FS = F_NOM * N_CICLO               # 7680 Hz according to the README
FILA_FALLA_0 = 767                 # row (1-based) of the fault with angle 0
FILAS_ESPERADAS = 1766

# what the README declares per folder (number of files)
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
    """Name without the run index or the channel: 9bus_11ms_tc_wg_loc5_r00012_01.txt -> 9bus_11ms_tc_wg_loc5."""
    m = RE_IDX.search(nombre)
    return (nombre[:m.start()], int(m.group(1)), m.group(2)) if m else (os.path.splitext(nombre)[0], None, None)


def leer(ruta):
    """Reads a numeric .txt robustly (spaces, tabs or commas; ignores non-numeric lines)."""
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
    """RMS of the cycle ending at sample fin (exclusive)."""
    ini = max(0, fin - N_CICLO)
    return float(np.sqrt(np.mean(x[ini:fin] ** 2))) if fin > ini else float("nan")


def inicio_perturbacion(M):
    """First sample where the difference with the previous cycle exceeds 5 times the pre-fault noise."""
    if M.shape[0] <= 2 * N_CICLO:
        return None
    d = np.max(np.abs(M[N_CICLO:] - M[:-N_CICLO]), axis=1)
    base = d[: max(10, FILA_FALLA_0 - N_CICLO - 50)]
    umbral = max(5.0 * float(np.max(base)) if base.size else 0.0, 1e-9)
    idx = np.where(d > umbral)[0]
    return int(idx[0] + N_CICLO) if idx.size else None


def frecuencia_dominante(x):
    """Spectral peak (Hz) of x, with Hann window and zero padding (resolution ~1 Hz)."""
    x = x - np.mean(x)
    if x.size < 64:
        return float("nan")
    nfft = int(2 ** np.ceil(np.log2(FS)))            # ~1 Hz per bin
    X = np.abs(np.fft.rfft(x * np.hanning(x.size), nfft))
    f = np.fft.rfftfreq(nfft, 1.0 / FS)
    sel = (f > 5) & (f < 500)
    return float(f[sel][np.argmax(X[sel])])


# ----------------------------------------------------------------------------- 1) inventory
def inventario():
    P("=" * 100)
    P("1) INVENTORY of %s" % RAIZ)
    if not os.path.isdir(RAIZ):
        P("  the folder DOES NOT EXIST. Check RAIZ in the script.")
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
    P("  %-48s %8s %8s  %s" % ("folder", "files", "README", "groups (files per group)"))
    for carpeta, archivos in por_carpeta.items():
        gr = collections.Counter((os.path.relpath(os.path.dirname(a), os.path.join(RAIZ, carpeta)),
                                  grupo_de(os.path.basename(a))[0]) for a in archivos)
        tam = collections.Counter(gr.values())
        esp = ESPERADO.get(carpeta, "?")
        marca = "" if esp == len(archivos) else "  <-- DIFFERS"
        P("  %-48s %8d %8s  %d groups; sizes %s%s" % (carpeta[:48], len(archivos), esp, len(gr),
                                                       dict(sorted(tam.items())), marca))
        for (sub, g), n in sorted(gr.items())[:40]:
            P("        %-12s %-45s %4d" % (sub[:12], g[:45], n))
        if len(gr) > 40:
            P("        ... (%d more groups; see %s)" % (len(gr) - 40, os.path.basename(SALIDA_INV)))
    P("  total files: %d | inventory complete: %s" % (len(filas), SALIDA_INV))
    return por_carpeta


# ----------------------------------------------------------------------------- 2) format
def formato(por_carpeta):
    P("")
    P("=" * 100)
    P("2) FORMAT (sample of %d files per folder)" % MUESTRA_POR_CARPETA)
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
                P("    %-45s EMPTY or non-numeric (odd lines %d)" % (os.path.basename(ra)[:45], raras))
                continue
            fin_pre = FILA_FALLA_0 - 1 - 5
            pre = [rms_ciclo(M[:, c], fin_pre) for c in range(M.shape[1])]
            ini = inicio_perturbacion(M)
            P("    %-45s rows %4d%s col %d | non-numeric lines %d | max|x| %.4g | pre-fault RMS %s | "
              "disturbance onset row %s (%s ms from 10.9 s)" % (
                  os.path.basename(ra)[:45], M.shape[0], "" if M.shape[0] == FILAS_ESPERADAS else "(!)",
                  M.shape[1], raras, float(np.max(np.abs(M))), ", ".join("%.4g" % x for x in pre),
                  (ini + 1) if ini is not None else "-", ("%.2f" % (1000.0 * ini / FS)) if ini is not None else "-"))


# ----------------------------------------------------------------------------- 3) and 4) decode
def decodificar(por_carpeta):
    P("")
    P("=" * 100)
    P("3) DECODE THE INDEX rNNNNN (order of the PSCAD loops) and 4) POST-FAULT FREQUENCY")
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
        P("  found none of %s" % GRUPOS_A_DECODIFICAR)
        return
    P("  group %s: %d runs" % (grupo, len(sel)))
    P("  columns: r = index | onset = ms from 10.9 s (angle 0 -> ~100 ms) | ang = estimated angle |")
    P("            Ia/Ib/Ic = RMS of the 2nd post-fault cycle / pre-fault RMS | I0 = RMS of (ia+ib+ic)/3 post / phase RMS pre |")
    P("            phases = those rising > 1.5x | f_dom = dominant post-fault frequency (phase with most current)")
    filas = []
    for a in sel:
        M, _ = leer(a)
        r = grupo_de(os.path.basename(a))[1]
        if M.size == 0 or M.shape[1] < 3:
            P("  r%05d without 3 columns" % r)
            continue
        fin_pre = FILA_FALLA_0 - 1 - 5
        pre = np.array([rms_ciclo(M[:, c], fin_pre) for c in range(3)])
        ini = inicio_perturbacion(M)
        if ini is None:
            P("  r%05d without detectable disturbance" % r)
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
        P("  r%05d onset %6.2f ms ang %4.0f | Ia %6.2f Ib %6.2f Ic %6.2f | I0 %6.3f | phases %-3s | peak %.4g | f_dom %.0f Hz" % (
            fl["indice"], fl["inicio_ms"], fl["angulo_est"], fl["Ia"], fl["Ib"], fl["Ic"], fl["I0"], fl["fases"],
            fl["pico_post"], fl["f_dom_hz"]))
    if filas:
        with io.open(SALIDA_DEC, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
            w.writeheader()
            w.writerows(filas)
        # hint of the order: every how many runs the estimated angle repeats
        angs = [fl["angulo_est"] for fl in filas]
        rep = next((k for k in range(1, len(angs)) if angs[k:k + 12] == angs[:12][:len(angs[k:k + 12])]), None)
        P("")
        P("  hint: the estimated angle repeats every %s runs (6 -> angle is the inner loop)" % rep)
        P("  table: %s" % SALIDA_DEC)


# ----------------------------------------------------------------------------- 5) labels by hash
def etiquetas_por_hash(por_carpeta):
    import hashlib
    P("")
    P("=" * 100)
    P("5) FAULT-TYPE LABELS BY CONTENT (MD5: %s -> %s)" % (CARPETA_CLASES, CARPETA_FALLAS))
    clases = por_carpeta.get(CARPETA_CLASES, [])
    principal = por_carpeta.get(CARPETA_FALLAS, [])
    if not clases or not principal:
        P("  one of the two folders is missing")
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
    P("  files in classes: %d | distinct contents: %d | contents repeated across classes/files: %d" % (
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
    P("  fault files: %d | with unique type: %d | without match: %d | ambiguous: %d" % (
        len(principal), len(principal) - sin - ambiguos, sin, ambiguos))
    P("  block of 18 runs (0 = r1-18, 1 = r19-36, ...) in which each type falls:")
    for tipo, c in sorted(bloque_por_tipo.items()):
        P("    %-5s %s" % (tipo, dict(sorted(c.items()))))
    P("  table file -> type: %s" % SALIDA_ETQ)


def main():
    P("EXPLORATION OF THE WIND FARM DATASET (Bera et al.) | assumed fs %.0f Hz, %d samples/cycle" % (FS, N_CICLO))
    por_carpeta = inventario()
    if por_carpeta:
        formato(por_carpeta)
        decodificar(por_carpeta)
        etiquetas_por_hash(por_carpeta)
    P("")
    P("END. No dataset file was modified.")
    _f.close()


if __name__ == "__main__":
    main()
