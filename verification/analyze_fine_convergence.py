"""Convergence diagnostic of the DFIG (batch CONVERGENCIA_FINA). It is NOT a gate. For each case, relay and loop it computes
the T14.6 metrics between neighbouring steps (/1-/2, /2-/4, /4-/8, /8-/16) and against the finest step (/16, approximate
numerical reference, not an exact solution).

v2 (25-Oct, external review):
  - a loop without metrics is shown as NOT EVALUABLE (with its reason); it no longer disappears in a maximum that skips NaN;
  - "meets T14.6" for a pair requires: all expected loops evaluable, RMS ΔZ, max ΔZ and ΔV/ΔI below threshold,
    equal pickup and no different classification outside the boundary band;
  - the observed order p is computed PER LOOP, only with consecutive pairs of ratio 2, finite metrics and differences
    that decrease; if the series is not monotonic "no monótona" (non-monotonic) is reported and nothing is extrapolated.

    py -3.14 analyze_fine_convergence.py  [folder]   (default D:/Dataset/verification_runs/convergence_fine)
"""
import json
import math
import sys
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

METR = ("dz_rms_pct_rho3", "dz_max_pct_rho3", "max_phasor_diff_pct")


def _fin(x):
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


def cumple_par(g, c):
    """g: rows of one (case, relay, a, b) with all its loops. Returns (meets, reason)."""
    no_ev = g[~g.evaluable.astype(bool)]
    if len(no_ev):
        return False, "not evaluable: " + ", ".join(f"{r.lazo} ({r.motivo})" for r in no_ev.itertuples())
    mal = []
    for r in g.itertuples():
        for k, lim in (("dz_rms_pct_rho3", c["dZ_rms_max_pct"]), ("dz_max_pct_rho3", c["dZ_max_max_pct"]),
                       ("max_phasor_diff_pct", c["max_phasor_diff_pct"])):
            v = getattr(r, k)
            if not _fin(v):
                mal.append(f"{r.lazo} {k} not finite")
            elif float(v) > lim:
                mal.append(f"{r.lazo} {k} {float(v):.2f} > {lim}")
        if not bool(r.pickup_ok):
            mal.append(f"{r.lazo} different pickup")
        if _fin(r.clasif_distinta_fuera_banda) and int(r.clasif_distinta_fuera_banda) > 0:
            mal.append(f"{r.lazo} {int(r.clasif_distinta_fuera_banda)} different classifications outside the band")
    return (not mal), "; ".join(mal)


def orden_lazo(serie):
    """serie: [(a, b, e)] of neighbouring pairs ordered by a, for ONE loop and one metric. p_i = log2(e_i / e_{i+1}) only if
    a_{i+1} = 2 a_i, b = 2 a, e finite and positive and e decreases over the whole series; otherwise (None, reason)."""
    if len(serie) < 2:
        return None, "fewer than two pairs"
    for (a, b, e) in serie:
        if b != 2 * a:
            return None, f"pair /{a}-/{b} is not of ratio 2"
        if not _fin(e) or float(e) <= 0:
            return None, f"pair /{a}-/{b} without a finite positive difference"
    for (a1, _, _), (a2, _, _) in zip(serie, serie[1:]):
        if a2 != 2 * a1:
            return None, "non-consecutive pairs"
    es = [float(e) for _, _, e in serie]
    if any(e2 >= e1 for e1, e2 in zip(es, es[1:])):
        return None, "no monótona (" + ", ".join(f"{e:.3g}" for e in es) + ")"
    return [math.log2(e1 / e2) for e1, e2 in zip(es, es[1:])], ""


def resumir(F, c):
    """F: rows of comparar_par with case, a, b, class, relay, loop, evaluable, reason, metrics. Returns (pairs, orders)."""
    V = F[F.clase == "vecinos"]
    pares = []
    for (caso, rele, a, b), g in V.groupby(["caso", "rele", "a", "b"]):
        ok, mot = cumple_par(g, c)
        ev = g[g.evaluable.astype(bool)]
        pares.append(dict(caso=caso, rele=rele, a=int(a), b=int(b), lazos=len(g), lazos_evaluables=len(ev),
                          dZ_rms_max=ev.dZ_rms_pct_rho3.max() if len(ev) else float("nan"),
                          dZ_max_max=ev.dZ_max_pct_rho3.max() if len(ev) else float("nan"),
                          dfasor_max=ev.dfasor_max_pct.max() if len(ev) else float("nan"),
                          cumple_T14_6=ok, motivo=mot))
    ordenes = []
    for (caso, rele, lazo), g in V.groupby(["caso", "rele", "lazo"]):
        g = g.sort_values("a")
        serie = [(int(r.a), int(r.b), r.dZ_max_pct_rho3 if bool(r.evaluable) else float("nan")) for r in g.itertuples()]
        p, mot = orden_lazo(serie)
        ordenes.append(dict(caso=caso, rele=rele, lazo=lazo, p=None if p is None else ", ".join(f"{x:.2f}" for x in p),
                            motivo=mot, serie_dZ_max=", ".join(f"{s[2]:.3g}" if _fin(s[2]) else "NE" for s in serie)))
    return pd.DataFrame(pares), pd.DataFrame(ordenes)


def main():
    import checks as P
    carpeta = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"D:\Dataset\verification_runs\convergence_fine")
    codigo = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9")
    crit = json.loads((AQUI / "verification_criteria.json").read_text(encoding="utf-8"))
    c = crit["G5_convergencia"]
    ns = P.cargar_definiciones(codigo)
    pasos = sorted([p for p in carpeta.glob("paso_*") if p.is_dir()], key=lambda p: int(p.name.split("_")[1]))
    f = [int(p.name.split("_")[1]) for p in pasos]
    casos = sorted({x.stem for p in pasos for x in p.glob("*.csv") if not x.name.startswith("indice")})
    filas = []
    for caso in casos:
        tipo = caso.split("__")[0].split("_")[-2]          # F1_loc7_bc_R0p01 -> bc ; F2_L89_10_bc_R0p01 -> bc
        D = {k: pd.read_csv(p / f"{caso}.csv") for k, p in zip(f, pasos) if (p / f"{caso}.csv").exists()}
        ks = sorted(D)
        pares = [(a, b, "vecinos") for a, b in zip(ks, ks[1:])] + [(a, ks[-1], "vs_mas_fino") for a in ks[:-2]]
        for a, b, clase in pares:
            for r in P.comparar_par(ns, D[a], D[b], tipo, c, 78.125e-6 / a, c["reles"]):
                filas.append(dict(caso=caso, a=a, b=b, clase=clase, rele=r.get("rele"), lazo=r.get("lazo"),
                                  evaluable=bool(r.get("evaluable", False)), motivo=r.get("motivo", ""),
                                  **{k: r.get(k, float("nan")) for k in METR + ("diff_class_out_of_band", "pickup_ok")}))
    F = pd.DataFrame(filas)
    F.to_csv(carpeta / "diagnostico_convergencia_fina.csv", index=False)
    pares, ordenes = resumir(F, c)
    pares.to_csv(carpeta / "diagnostico_pares.csv", index=False)
    ordenes.to_csv(carpeta / "diagnostico_orden_por_lazo.csv", index=False)
    pd.set_option("display.width", 240)
    pd.set_option("display.max_colwidth", 90)
    print("Neighbouring pairs (maximum over EVALUABLE loops; 'lazos_evaluables' < 'lazos' means there are loops without metrics):")
    print(pares.round(3).to_string(index=False))
    print("\nObserved order per loop (max ΔZ; only ratio-2 and monotonic series):")
    print(ordenes.to_string(index=False))
    for (caso, rele), g in pares.groupby(["caso", "rele"]):
        primero = next((f"/{r.a}-/{r.b}" for r in g.sort_values("a").itertuples() if r.cumple_T14_6), "ninguno")
        print(f"  {caso:32s} {rele:6s} first pair meeting the COMPLETE T14.6: {primero}")
    print("\n(diagnostic, not a gate; the finest step is an approximate numerical reference)", carpeta)


if __name__ == "__main__":
    main()
