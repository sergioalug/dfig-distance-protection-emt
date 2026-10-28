"""Generates Verification_Dataset_NineBus.ipynb (v1.8). For it to count, run it completely with nbconvert (see README)."""
import nbformat as nbf
from pathlib import Path

C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s.strip("\n")))
code = lambda s: C.append(nbf.v4.new_code_cell(s.strip("\n")))

md(r"""
# Computational verification of the EMT Nine-bus + DFIG dataset

**Declared scope.** This notebook verifies the **published files and their processing**: integrity, exact coverage
of the design, sanity of each waveform, analytical response of the measurement chain, convergence of the relay measurement
with respect to the EMT step (anchor and sentinel cases), equivalence of the DFIG/SYNC_EQ pairs and reproducibility.
It **does not validate** the physical model of the grid/DFIG/crowbar (master plan T10–T16, T30–T44), nor the replication of Bera, nor the
protection performance against a defined obligation (T50–T62).

**Global state** it issues: `NO_CERTIFICADO` (sample run, error or changed environment) · `NO_CONFORME` (some gate
FALLIDA) · `INCOMPLETO` (pending/partial gates) · `CONFORME_PARA_ALCANCE` (all closed). Only the last one
produces a document titled "certificate". Gate states: `APROBADA` = passed, `FALLIDA` = failed, `PARCIAL` = partial,
`PENDIENTE` = pending, `INFORMATIVA` = informative, `MUESTRA` = sample run (codes kept in Spanish; they are data values).

**Rules**
1. Criteria in `verification_criteria.json`, versioned; previous versions are kept. A threshold is never relaxed
   in order to pass.
2. Read only. Output in a new, exclusive folder. Cache tied to code, criteria, indices and input hashes.
3. For it to count, run it completely and from scratch:

```
jupyter nbconvert --to notebook --execute Verification_Dataset_NineBus.ipynb --output verification_executed.ipynb --ExecutePreprocessor.timeout=-1
```
""")

md("## 0. Configuration")
code(r"""
from pathlib import Path
import sys, json, time, traceback
import pandas as pd, numpy as np
import matplotlib.pyplot as plt

BASE_PF = Path(r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9")   # campaigns + active code (English pipeline copied here)
DATASET = Path(r"D:\Dataset")
CARPETA_MODULO = Path.cwd()
N_JOBS = 6
MUESTRA_POR_FAMILIA = None        # None = full population. An integer = quick test (global state NO_CERTIFICADO)
EJECUTAR_REPROCESO_G8 = True

sys.path.insert(0, str(CARPETA_MODULO))
import checks as P
import package_manifest as MP
_ok_paq, _dif_paq = MP.comprobar()
print("package:", "matches PACKAGE_MANIFEST.json" if _ok_paq else "does NOT match the manifest: %s" % _dif_paq)
cfg = P.Config(base_pf=BASE_PF, dataset=DATASET, n_jobs=N_JOBS, muestra_por_familia=MUESTRA_POR_FAMILIA)
P.preparar_salida(cfg)
crit = P.cargar_criterios(cfg)
print("module v%s · criteria v%s (%s) · output %s" % (P.VERSION, crit["version"], crit["_sha256"][:16], cfg.salida))
print(json.dumps(cfg.huellas_inicio, indent=1))
PUERTAS, CTX = [], {}

def correr(nombre, f, *a, **k):
    # Computation, printing and recording inside the try: a gate that crashes is recorded as ERROR and the rest continue.
    t0 = time.time()
    try:
        r = f(*a, **k)
        g = r[0] if isinstance(r, tuple) else r
        json.dumps(g)                      # must be serialisable (C01)
    except Exception as e:
        traceback.print_exc()
        r = g = P.resultado(nombre, nombre, "ERROR", "-", {"excepcion": repr(e)})
    PUERTAS.append(g)
    try:
        print(f"{g['puerta']} · {g['estado']} · {time.time() - t0:.0f} s · population {g['poblacion']}")
        print(json.dumps(g["resultado"], indent=1, ensure_ascii=False)[:3000])
    except Exception:
        traceback.print_exc()
    return r if isinstance(r, tuple) else (r, None)
""")

md("## G1. Cryptographic integrity\nSHA-256 of each waveform and index against the manifest of 14-Oct.")
code(r"""g1, T1 = correr("G1", P.g1_integridad, cfg, crit)""")

md("## G2. Exact design coverage\nProduct id × context, repetitions of the raw index, DFIG/SYNC_EQ pairing.")
code(r"""g2, IDX = correr("G2", P.g2_cobertura, cfg, crit)""")

md(r"""
## Reading the waveforms (G3, G4, G6)
Requires G1 (its hashes form the cache key) and G2 (population).
""")
code(r"""
if T1 is None or IDX is None:
    W, EVID, INFO_CACHE = None, None, {}
    print("G1 or G2 in ERROR: waveforms are not read; G3/G4/G6 will be ERROR")
else:
    W, EVID, INFO_CACHE = P.recorrer_ondas(cfg, crit, IDX, T1)
    net_col = "network_variant" if "network_variant" in W else "red"
    fam_col = "family" if "family" in W else "familia"
    print(INFO_CACHE); display(W.groupby([net_col, fam_col]).size().unstack(0))
""")

md(r"""
## G3. Waveform sanity
Exact inventory of the V/I channels of the 14 relays, finite; non-finite values only in declared channels (G2 out of service in
WEAK_GRID); time and grid; measurable and stable pre-fault; visible event; fault windows inside the record; phases.
""")
code(r"""
g3, _ = correr("G3", P.g3_sanidad, cfg, crit, W, EVID, IDX)
if W is not None and len(W):
    g3_c = crit.get("G3_sanity", crit.get("G3_sanidad", {}))
    v1_col = "prefault_v1_var_pct" if "prefault_v1_var_pct" in W else "prefalla_var_V1_pct"
    ev_col = "event_min_change_pct" if "event_min_change_pct" in W else "evento_cambio_min_pct"
    v1_thresh = g3_c.get("max_prefault_v1_variation_pct", g3_c.get("prefalla_variacion_V1_max_pct"))
    ev_thresh = g3_c.get("min_event_change_rms_pct", g3_c.get("evento_cambio_rms_min_pct"))
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.2))
    pd.to_numeric(W[v1_col], errors="coerce").plot.hist(bins=50, ax=ax[0], log=True)
    if v1_thresh is not None:
        ax[0].axvline(v1_thresh, c="r")
    ax[0].set_title("pre-fault |V1| variation (%)")
    np.log10(pd.to_numeric(W[ev_col], errors="coerce").clip(lower=1e-3)).plot.hist(bins=50, ax=ax[1])
    if ev_thresh is not None:
        ax[1].axvline(np.log10(ev_thresh), c="r")
    ax[1].set_title("log10 change at the event (%)")
    plt.tight_layout(); plt.show()
""")

md(r"""
## G4. Analytical response of the measurement chain
a) Bolted fault on the own line → $mZ_L$ at **all** terminals (DR2′9 included). b) Infeed law at DR2′9 for
bolted phase-to-phase faults on 8–9. If it fails, the residual per section (2′–9 and 9–fault) shows where the deviation is.
""")
code(r"""
g4, _ = correr("G4", P.g4_respuesta_conocida, cfg, crit, W, IDX)
b4 = P.leer_csv(cfg.salida / "G4b_ley_infeed.csv")
z_col = "err_pct_z" if "err_pct_z" in b4 else "err_pct_Z"
if len(b4) and z_col in b4:
    display(b4.sort_values(z_col, ascending=False).head(10))
""")

md(r"""
## G5. Convergence of the relay measurement with respect to the EMT step
**Pre-registered** usage gate of the master plan (T14.6): phasor ΔV/ΔI ≤ 1 %, RMS ΔZ ≤ 1 % and maximum ≤ 2 % of the
Zone 3 reach, same zone outside a 2 % band, pickup ≤ 1 sample + solver step, with comparable pre-fault. It requires the
complete matrix of comparisons: 5 anchors (AUDIT copy; production→/2→/4; A1/A2 down to /16) and, in the production
model, 5 campaign equivalents of the anchors and 6 F2 sentinels, each production→/2 and /2→/4 (v1.6).
Temporal evidence: production in native samples; /2 and /4 interpolated to those same instants (identical t_efectivo_s,
v1.8) with an empirical estimator of the interpolation error ≤ 0.1 % (the solver does not share instants after an event).
""")
code(r"""
g5, C5 = correr("G5", P.g5_convergencia, cfg, crit)
if C5 is not None and len(C5): display(C5)
""")

md("## G6. Electrical equivalence of ALL DFIG/SYNC_EQ pairs")
code(r"""g6, _ = correr("G6", P.g6_pares, cfg, crit, W, IDX)""")

md(r"""
## G10. Physical consistency of events and measurement (independent of the loop selection)
a) Pre-fault: on each line, the currents of both ends (measured into the line) must add up only to the shunt
current; a wrong sign or channel gives a residual of the order of 2·I. b) Two-ended location of **every** line
fault: $m=\frac{V_S-V_R+Z I_R}{Z(I_S+I_R)}$ (insensitive to $R_f$ and infeed) against the labelled location.
d) Faults behind T WF: loops chosen by the label versus loops that respond (informative).
""")
code(r"""
g10, _ = correr("G10", P.g10_eventos_y_medida, cfg, crit, W, IDX)
b10 = P.leer_csv(cfg.salida / "G10b_localizacion.csv")
if len(b10) and "err_frac" in b10:
    st_col = "status" if "status" in b10 else "estado"
    e = b10[b10[st_col].isin(["evaluated", "evaluado"])]
    l_col = "line" if "line" in e else "linea"
    v_col = "source_variant" if "source_variant" in e else "variante"
    display(e.groupby([l_col, v_col]).err_frac.describe().round(4))
d10 = P.leer_csv(cfg.salida / "G10d_trafo.csv")
if len(d10):
    grp_cols = [c for c in ["relay", "fault_type", "labeled_loops", "responding_loops"] if c in d10] or [c for c in ["rele", "tipo", "lazos_etiqueta", "lazos_responden"] if c in d10]
    display(d10.groupby(grp_cols).size().rename("cases" if "cases" in d10 else "casos"))
""")

md(r"""
## G11. Event re-simulation
F1 cases re-simulated with the campaign generator (`generate_validation_runs.py`, LOTE EVENTOS): (a) each EvtShc
read back matches the request; (b) the fault type **observed** in the fault current by KCL (without using the label
or the loops; KCL complete and consistent in the pre-fault interval) matches the label; (c) the re-simulated waveform has all the
required V/I channels and reproduces the published one; (d, diagnostic) loop with the smallest |Z| versus LAZOS[tipo].
""")
code(r"""
g11, F11 = correr("G11", P.g11_resimulacion, cfg, crit)
if F11 is not None and len(F11):
    f_col = "fault_type" if "fault_type" in F11 else "tipo"
    o_col = "observed_type" if "observed_type" in F11 else "tipo_observado"
    display(F11.groupby([f_col, o_col]).size().unstack(fill_value=0))
    display(F11[~F11[["a_ok", "b_ok", "c_ok"]].all(axis=1) | (F11.d_ok == False)].head(20))
""")

md("## G7. Contrast with Bera (informative)")
code(r"""g7, _ = correr("G7", P.g7_bera, cfg, crit)""")

md("## G8. Reproducibility and package to be published")
code(r"""g8, _ = correr("G8", P.g8_reproducibilidad, cfg, crit, EJECUTAR_REPROCESO_G8)""")

md("## G9. Independent review (requires a review record)")
code(r"""g9, _ = correr("G9", P.g9_revision, cfg, crit)""")

md("## Derived labels (informative)")
code(r"""ginf, _ = correr("INF", P.etiquetas_derivadas, cfg, IDX if IDX is not None else {})""")

md("## Global state and report")
code(r"""
ESTADO, jf, mf = P.escribir_informe(cfg, crit, PUERTAS, extra=dict(n_jobs=N_JOBS, paquete_coincide=_ok_paq,
                                                                  paquete_diferencias=_dif_paq))
print("GLOBAL STATE:", ESTADO); print(jf); print(mf)
RES = pd.DataFrame([{**{k: g.get(k, g.get(P.labels.ES.get(k, k), "-")) for k in ("puerta", "titulo", "estado")}, **g.get("poblacion", {})} for g in PUERTAS])
RES
""")

nb = nbf.v4.new_notebook()
nb["cells"] = C
nb["metadata"]["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
out = Path(__file__).with_name("Verification_Dataset_NineBus.ipynb")
nbf.write(nb, out)
print(out)
