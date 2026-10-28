"""Computational verification of the EMT Nine-bus + DFIG dataset (v1.4).

SCOPE (declared): computational verification of the published files and of their processing
(objective 1 of the master plan; parts of T00, T02-T04, T14.6/T23 usage gate, T70). It does NOT validate the
physical model (T10-T16, T30-T44) or the protection performance (T50-T62). The report says so.

Read only: it does not run PowerFactory or modify signals, indices or results. It writes into a new,
exclusive output folder. The measurement chain (filter, DFT, loops, zones) is loaded from the ACTIVE code.

Each gate returns dict(puerta, titulo, estado, criterio, resultado, poblacion, evidencia, notas)
(gate, title, state, criterion, result, population, evidence, notes).
Gate states (kept in Spanish, they are data values): APROBADA (passed) | FALLIDA (failed) | PARCIAL (partial) |
PENDIENTE (pending) | INFORMATIVA (informative) | MUESTRA (sample run) | ERROR.
The pass/fail decisions are pure functions decidir_*() covered by test_checks.py.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import labels
import validation_utils as VU  # noqa: E402  (pure functions shared with generate_validation_runs.py)

VERSION = "2.0"
F0 = 50.0
A = np.exp(2j * np.pi / 3)
REDES_REL = {"BASE": "campaign_base",
             "WEAK_GRID": "campaign_networks/WEAK_GRID",
             "G1_DISPLACED": "campaign_networks/G1_DISPLACED"}
PUERTAS_OBLIGATORIAS = ["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11"]
CIERRE_PERMITIDO = {"G7": ("INFORMATIVE",)}          # the rest can only close with APROBADA
ESTADOS_VALIDOS = {"PASSED", "FAILED", "PARTIAL", "PENDING", "INFORMATIVE", "SAMPLE", "ERROR"}
ALCANCE = ("Computational verification of the published dataset and of its processing: integrity, coverage, "
           "signal sanity, analytical response of the measurement chain, convergence of the relay measurement "
           "in anchor/sentinel cases, equivalence of pairs and reproducibility. It does NOT validate the physical model of the "
           "grid/DFIG/crowbar (master plan T10-T16, T30-T44), nor the replication of Bera, nor the "
           "protection performance against a defined obligation (T50-T62).")
MAPA_PLAN = {"G1": "T00, T70", "G2": "T00, T52 (counts)", "G3": "T02 (partial), T03 (partial), T04 (pre-fault)",
             "G4": "T23/T24 (partial: analytical response)", "G5": "T14.6 usage gate + T23 (anchors/sentinels)",
             "G6": "T04 (pre-fault operation), T42 (partial)", "G7": "T33/T34 (informative)",
             "G8": "T00, T20-T22 (partial), T70", "G9": "T70 (review)",
             "G10": "T02 (event and location), review 24-Oct A/B/C (measurement point, direction, T WF)",
             "G11": "T02 (re-simulated events), T20-T22 (simulation reproduction), review 24-Oct (loops)"}


# ============================================================================= utilities
def json_seguro(o):
    """Recursively converts to JSON types (tuple keys -> 'a|b', numpy -> python, NaN -> None)."""
    if isinstance(o, dict):
        return {("|".join(map(str, k)) if isinstance(k, tuple) else str(k)): json_seguro(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [json_seguro(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, Path)):
        return str(o)
    if isinstance(o, pd.DataFrame):
        return json_seguro(aplanar(o).to_dict("records"))
    return o


def aplanar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = ["_".join(str(x) for x in c if str(x)) for c in df.columns]
    return df


def sha256(p: Path, bloque=4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(bloque), b""):
            h.update(chunk)
    return h.hexdigest()


_FALSO_VERDADERO = {"true": 1.0, "false": 0.0}


def _a_numero(s: pd.Series) -> pd.Series:
    """Numeric where possible (booleans -> 1/0); missing values stay NaN."""
    t = s.map(lambda v: _FALSO_VERDADERO.get(str(v).strip().lower(), v) if pd.notna(v) else np.nan)
    return pd.to_numeric(t, errors="coerce")


def diferencias_columna(a: pd.Series, b: pd.Series, tol: float) -> pd.Series:
    """True where a and b differ. Both missing = equal; only one missing = different;
    both present: numeric with tolerance if both are numeric, otherwise exact text."""
    a = a.reset_index(drop=True)
    b = b.reset_index(drop=True)
    na = a.isna() | a.astype(object).map(lambda v: isinstance(v, str) and v.strip() == "")
    nb = b.isna() | b.astype(object).map(lambda v: isinstance(v, str) and v.strip() == "")
    uno = na != nb
    ambos = ~na & ~nb
    an, bn = _a_numero(a), _a_numero(b)
    num = ambos & an.notna() & bn.notna()
    txt = ambos & ~num
    d_num = num & (np.abs(an - bn) > tol)
    d_txt = txt & (a.astype(str).str.strip() != b.astype(str).str.strip())
    return uno | d_num | d_txt


def leer_csv(p) -> pd.DataFrame:
    try:
        return pd.read_csv(p)
    except (pd.errors.EmptyDataError, FileNotFoundError):
        return pd.DataFrame()


def norm_viento(x) -> str:
    try:
        v = float(x)
        return "" if not np.isfinite(v) else ("%g" % v)
    except Exception:
        return str(x or "").strip()


def _f(x, default=np.nan):
    try:
        if x is None or (isinstance(x, str) and not x.strip()):
            return default
        return float(x)
    except Exception:
        return default



def sha256_normalizado(p: Path) -> str:
    """Computes SHA-256 ignoring Windows/Unix CRLF vs LF line ending differences in text files."""
    try:
        b = p.read_bytes()
        return hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest()
    except Exception:
        return sha256(p)


class PopulationDict(dict):
    """Dictionary holding English canonical population counts with transparent Spanish aliases."""
    _ALIASES = {
        "esperados": "expected",
        "evaluados": "evaluated",
        "aprobados": "passed",
        "fallidos": "failed",
        "no_disponibles": "not_available",
        "excluidos": "excluded",
    }
    def __getitem__(self, key):
        if key in self._ALIASES and key not in self:
            return super().__getitem__(self._ALIASES[key])
        return super().__getitem__(key)
    def get(self, key, default=None):
        if key in self._ALIASES and key not in self:
            return super().get(self._ALIASES[key], default)
        return super().get(key, default)


def poblacion(esperados=None, evaluados=None, aprobados=None, fallidos=None, no_disponibles=None, excluidos=None, **kwargs):
    expected = kwargs.get("expected", esperados)
    evaluated = kwargs.get("evaluated", evaluados)
    passed = kwargs.get("passed", aprobados)
    failed = kwargs.get("failed", fallidos)
    not_available = kwargs.get("not_available", no_disponibles)
    excluded = kwargs.get("excluded", excluidos)
    return PopulationDict(expected=expected, evaluated=evaluated, passed=passed, failed=failed,
                          not_available=not_available, excluded=excluded)


def resultado(puerta, titulo, estado, criterio, res, evidencia=None, notas="", pob=None):
    pob_dict = pob or poblacion()
    return json_seguro(dict(gate=puerta, title=titulo, state=estado, criterion=criterio, result=res,
                            population=pob_dict, evidence=[str(e) for e in (evidencia or [])],
                            notes=notas, master_plan=MAPA_PLAN.get(puerta, ""),
                            puerta=puerta, titulo=titulo, estado=estado, criterio=criterio, resultado=res,
                            poblacion=pob_dict, evidencia=[str(e) for e in (evidencia or [])],
                            notas=notas, plan_maestro=MAPA_PLAN.get(puerta, "")))


# ============================================================================= configuration
@dataclass
class Config:
    base_pf: Path
    dataset: Path
    salida_raiz: Path | None = None        # an exclusive subfolder is created per run
    codigo_rele: Path | None = None
    repo: Path | None = None
    n_jobs: int = max(1, (os.cpu_count() or 2) - 1)
    criterios: Path | None = None
    redes: dict = field(default_factory=dict)
    muestra_por_familia: int | None = None
    salida: Path | None = None
    huellas_inicio: dict = field(default_factory=dict)

    def __post_init__(self):
        self.base_pf, self.dataset = Path(self.base_pf), Path(self.dataset)
        self.salida_raiz = Path(self.salida_raiz) if self.salida_raiz else self.dataset / "verification_runs"
        self.codigo_rele = Path(self.codigo_rele) if self.codigo_rele else self.base_pf
        if not self.repo:
            cand = Path(__file__).resolve().parent.parent
            if (cand / "relay_validation").exists():
                self.repo = cand
            else:
                for c_name in ("msc_dapds_push", "msc_dapds", "proteccion_distancia_dfig_ninebus"):
                    if (self.dataset / c_name).exists():
                        self.repo = self.dataset / c_name
                        break
                else:
                    self.repo = cand
        else:
            self.repo = Path(self.repo)
        self.criterios = Path(self.criterios) if self.criterios else Path(__file__).with_name("verification_criteria.json")
        if not self.redes:
            self.redes = {}
            for k, v in REDES_REL.items():
                p = self.base_pf / v
                if not p.exists():
                    p_es = self.base_pf / labels.translate_path(v, target="es")
                    if p_es.exists():
                        p = p_es
                    else:
                        p_en = self.dataset / "dataset_v1.1_en" / v
                        if p_en.exists():
                            p = p_en
                self.redes[k] = p

    @property
    def es_muestra(self):
        return self.muestra_por_familia is not None


def preparar_salida(cfg: Config) -> Path:
    """Creates a NEW and exclusive output folder (never reuses an existing one)."""
    cfg.salida_raiz.mkdir(parents=True, exist_ok=True)
    nombre = time.strftime("%Y-%m-%d_%H%M%S") + "_" + secrets.token_hex(3) + ("_MUESTRA" if cfg.es_muestra else "")
    cfg.salida = cfg.salida_raiz / nombre
    cfg.salida.mkdir(parents=False, exist_ok=False)
    cfg.huellas_inicio = huellas_entorno(cfg)
    return cfg.salida


def cargar_criterios(cfg: Config) -> dict:
    c = json.loads(Path(cfg.criterios).read_text(encoding="utf-8"))
    c["_sha256"] = sha256(Path(cfg.criterios))
    km = c.get("key_map", {})
    for old_path, new_path in km.items():
        if "." not in old_path:
            if new_path in c and old_path not in c:
                c[old_path] = c[new_path]
            elif old_path in c and new_path not in c:
                c[new_path] = c[old_path]
    for old_path, new_path in km.items():
        if "." in old_path:
            old_gate, old_field = old_path.split(".", 1)
            new_gate, new_field = new_path.split(".", 1)
            for gate in (new_gate, old_gate):
                if gate in c and isinstance(c[gate], dict):
                    gd = c[gate]
                    if new_field in gd and old_field not in gd:
                        gd[old_field] = gd[new_field]
                    elif old_field in gd and new_field not in gd:
                        gd[new_field] = gd[old_field]
    return c


def huella_codigo(cfg: Config) -> dict:
    fuentes = [cfg.codigo_rele / "analyze_event_matrix.py", cfg.codigo_rele / "reference_relay.py",
               Path(__file__), Path(__file__).with_name("validation_utils.py"), Path(cfg.criterios)]
    return {str(p): sha256(p) for p in fuentes if p.exists()}


def huellas_entorno(cfg: Config) -> dict:
    h = dict(codigo=huella_codigo(cfg))
    h["indices"] = {red: sha256(c / "case_index.csv") for red, c in cfg.redes.items()
                    if (c / "case_index.csv").exists()}
    return h


# ============================================================================= relay code (active)
_NS = {}


def cargar_definiciones(codigo_dir: Path) -> dict:
    codigo_dir = Path(codigo_dir)
    if str(codigo_dir) not in sys.path:
        sys.path.insert(0, str(codigo_dir))
    if str(codigo_dir) in _NS:
        return _NS[str(codigo_dir)]
    p = codigo_dir / "analyze_event_matrix.py"
    marca = "# ----------------------------------------------------------------------------- principal"
    src = p.read_text(encoding="utf-8")
    if marca not in src:
        raise ValueError("Definitions marker not found in %s" % p)
    ns = {"__file__": str(p), "__name__": "definiciones_certificacion"}
    argv = sys.argv
    try:
        sys.argv = [str(p)]
        exec(compile(src.split(marca)[0], str(p), "exec"), ns)
    finally:
        sys.argv = argv
    _NS[str(codigo_dir)] = ns
    return ns


def canales_requeridos(ns, variante: str, exentos: dict) -> list:
    """Exact inventory of the V/I channels each waveform must have (from the analyzer topology)."""
    pref = sorted({v[0] for v in ns["RELES2"].values()} | {v[1] for v in ns["RELES2"].values()})
    cols = [f"{p}_{f}" for p in pref for f in "abc"]
    v_norm = labels.translate_component(variante)
    pats = exentos.get(variante, exentos.get(v_norm, exentos.get(labels.ES.get(variante, ""), [])))
    return [c for c in cols if not any(fnmatch.fnmatch(c, q) for q in pats)]


def alcances(ns, rele):
    v, i, ln, ady, *_ = ns["RELES2"][rele]
    zl = abs(ns["ZL"][ln][0])
    return {1: 0.8 * zl, 2: 1.2 * zl, 3: zl + 1.2 * abs(ns["ZL"][ady][0])}


# ============================================================================= indices
def alias_bidireccional(df: pd.DataFrame) -> pd.DataFrame:
    for o, n in getattr(labels, "COLUMNS", {}).items():
        if n in df.columns and o not in df.columns:
            df[o] = df[n]
        elif o in df.columns and n not in df.columns:
            df[n] = df[o]
    return df


def leer_indice_bruto(carpeta: Path) -> pd.DataFrame:
    p = labels.find(carpeta, "case_index.csv", "indice_matriz.csv")
    df = pd.read_csv(p, dtype=str, keep_default_na=False)
    out = labels.normalize(df, kind="index")
    return alias_bidireccional(out)


def politica_indice(bruto: pd.DataFrame) -> pd.DataFrame:
    """Declared policy (append-only log): exclude profile TEST/PRUEBA and keep the LAST row per file."""
    b = labels.normalize(bruto, kind="index")
    prof = "profile" if "profile" in b.columns else "perfil"
    fcol = "file" if "file" in b.columns else "archivo"
    idx = b[~b[prof].isin(["TEST", "PRUEBA"])].drop_duplicates(fcol, keep="last").reset_index(drop=True)
    if "wind_speed_ms" in idx.columns:
        idx["wind_speed_ms"] = idx["wind_speed_ms"].map(norm_viento)
    elif "viento_ms" in idx.columns:
        idx["viento_ms"] = idx["viento_ms"].map(norm_viento)
    return alias_bidireccional(idx)


def indices(cfg: Config) -> dict:
    return {red: politica_indice(leer_indice_bruto(c)) for red, c in cfg.redes.items()}


# ============================================================================= G1 integrity
def g1_integridad(cfg: Config, crit: dict, max_workers: int = 4):
    c = crit.get("G1_integrity", crit.get("G1_integridad", {}))
    man = cfg.dataset / c.get("manifest", c.get("manifiesto", ""))
    H = pd.read_csv(man)

    mig_map_file = cfg.dataset / "migration_map.csv"
    mig_map = {}
    if mig_map_file.is_file():
        try:
            mdf = pd.read_csv(mig_map_file)
            col_old = "old_path" if "old_path" in mdf.columns else "ruta_vieja"
            col_new = "new_path" if "new_path" in mdf.columns else "ruta_nueva"
            if col_old in mdf and col_new in mdf:
                mig_map = dict(zip(mdf[col_old], mdf[col_new]))
        except Exception:
            pass

    def uno(r):
        red_key = r.red if r.red in cfg.redes else labels.EN.get(r.red, r.red)
        base_net = cfg.redes.get(red_key, cfg.redes.get(r.red, cfg.dataset))
        p = Path(r.archivo)
        if not p.is_absolute():
            p = base_net / p
        rel = r.archivo
        if not p.is_file() and r.archivo in mig_map:
            p_mig = Path(mig_map[r.archivo])
            p = p_mig if p_mig.is_absolute() else cfg.dataset / p_mig
        if not p.is_file():
            p_trans = base_net / labels.translate_path(r.archivo)
            if p_trans.is_file():
                p = p_trans
        if not p.is_file():
            return dict(red=r.red, archivo=rel, ruta=str(p), existe=False, coincide=False, bytes=0, sha256_actual="")
        h = sha256(p)
        return dict(red=r.red, archivo=rel, ruta=str(p), existe=True, coincide=(h == r.sha256),
                    bytes=p.stat().st_size, sha256_actual=h)

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        T = pd.DataFrame(list(ex.map(uno, H.itertuples(index=False))))
    T["expected_sha256"] = H["sha256"].values
    T["sha256_esperado"] = H["sha256"].values
    T["current_sha256"] = T["sha256_actual"]
    out = cfg.salida / "G1_integridad_sha256.csv"
    T.to_csv(out, index=False)
    falt, dist = int((~T.existe).sum()), int((T.existe & ~T.coincide).sum())
    min_arch = c.get("min_files", c.get("archivos_min", 1))
    max_falt = c.get("max_missing", c.get("faltantes_max", 0))
    max_dist = c.get("max_different", c.get("distintos_max", 0))
    ok = len(T) >= min_arch and falt <= max_falt and dist <= max_dist
    return resultado("G1", "Cryptographic integrity against the manifest of 14-Oct", "PASSED" if ok else "FAILED",
                     "0 missing and 0 different (SHA-256); files >= %d" % min_arch,
                     dict(bytes=int(T.bytes.sum()), segundos=round(time.time() - t0, 1)), [out, man],
                     pob=poblacion(len(T), int(T.existe.sum()), int(T.coincide.sum()), dist, falt, 0)), T


# ============================================================================= G2 coverage
def decidir_g2(brutos: dict, idxs: dict, c: dict, existe=lambda red, a: True):
    problemas, info = [], {}
    for red, raw_idx in idxs.items():
        b = labels.normalize(brutos[red], kind="index")
        idx = labels.normalize(raw_idx, kind="index")
        for df_ in (b, idx):
            if "case_id" in df_.columns and "id" not in df_.columns:
                df_["id"] = df_["case_id"]
            if "id" in df_.columns and "case_id" not in df_.columns:
                df_["case_id"] = df_["id"]
            if "file" in df_.columns and "archivo" not in df_.columns:
                df_["archivo"] = df_["file"]
            if "archivo" in df_.columns and "file" not in df_.columns:
                df_["file"] = df_["archivo"]
            if "source_variant" in df_.columns and "variante" not in df_.columns:
                df_["variante"] = df_["source_variant"]
        bp = b[b["profile"] != "TEST"]
        dup = bp[bp.duplicated("file", keep=False)]
        cols_dis = [x for x in [labels.EN.get(x, x) for x in c["campos_pareados"]] if x in bp]
        contradictorias = 0
        if len(dup):
            contradictorias = int(dup.groupby("file")[cols_dis + ["case_id", "source_variant", "wind_speed_ms"]]
                                  .nunique().gt(1).any(axis=1).sum())
        info[red] = dict(filas_brutas=len(b), filas_prueba=int((b["profile"] == "TEST").sum()),
                         archivos_repetidos=int(dup.file.nunique()),
                         repeticiones_contradictorias=contradictorias, casos_tras_politica=len(idx))
        if contradictorias:
            problemas.append(f"{red}: {contradictorias} files with repeated rows of contradictory design")
        # exact product of the design: each id in all the declared contexts
        ctx_esp = set(c["contextos"][red])
        w_norm = idx["wind_speed_ms"].fillna("").astype(str).str.strip()
        ctx_raw = idx["source_variant"] + "_" + w_norm
        has_trailing = any(x.endswith("_") for x in ctx_esp)
        if has_trailing:
            ctx = ctx_raw
        else:
            ctx = idx["source_variant"] + np.where(w_norm != "", "_" + w_norm, "")
        ids = idx["case_id"].unique()
        if c["definiciones"].get(red) is not None and len(ids) != c["definiciones"][red]:
            problemas.append(f"{red}: {len(ids)} definitions (expected {c['definiciones'][red]})")
        pres = set(zip(idx["case_id"], ctx))
        pres_alt = set(zip(idx["case_id"], ctx_raw if not has_trailing else idx["source_variant"] + np.where(w_norm != "", "_" + w_norm, "")))
        faltan = [(i, x) for i in ids for x in ctx_esp if (i, x) not in pres and (i, x) not in pres_alt and (i, x.rstrip("_")) not in pres]
        sobran = sorted(set(x for x in ctx if x not in ctx_esp and (x + "_" not in ctx_esp and x.rstrip("_") not in ctx_esp)))
        if faltan:
            problemas.append(f"{red}: {len(faltan)} id×context combinations missing (e.g. {faltan[:3]})")
        if sobran:
            problemas.append(f"{red}: undeclared contexts {sobran}")
        dupid = int(pd.Series(list(zip(idx["case_id"], ctx))).duplicated().sum())
        if dupid:
            problemas.append(f"{red}: {dupid} id×context identities with more than one file")
        fam = idx.groupby("family").size().to_dict()
        for f, n in c["familias_esperadas"].get(red, {}).items():
            f_en = labels.EN.get(f, f)
            if fam.get(f_en, fam.get(f, 0)) != n:
                problemas.append(f"{red}: {f} has {fam.get(f_en, fam.get(f, 0))}, expected {n}")
        no_exist = [a for a in idx.file if not existe(red, a)]
        if no_exist:
            problemas.append(f"{red}: {len(no_exist)} files of the index do not exist")
        err = pd.to_numeric(idx.get("emt_errors", idx.get("errores_emt", pd.Series([""] * len(idx)))), errors="coerce")
        err_max = c.get("emt_errors_max", c.get("errores_emt_max", 0))
        if int((err.fillna(-1) != 0).sum()) > err_max:
            problemas.append(f"{red}: {int((err.fillna(-1) != 0).sum())} cases with emt_errors != 0 or empty")
        a = idx[idx.source_variant == "DFIG"]
        bb = idx[idx.source_variant == "SYNC_EQ"]
        par = a.merge(bb, on=["case_id", "wind_speed_ms"], suffixes=("_D", "_S"), how="outer", indicator=True)
        if (par._merge != "both").any():
            problemas.append(f"{red}: {int((par._merge != 'both').sum())} DFIG/SYNC_EQ cases without a pair")
        dif = {x: int((par[x + "_D"].fillna("").astype(str) != par[x + "_S"].fillna("").astype(str)).sum())
               for x in cols_dis if x + "_D" in par}
        dif = {k: v for k, v in dif.items() if v}
        if dif:
            problemas.append(f"{red}: design fields differ between pairs {dif}")
        info[red].update(definiciones=len(ids), contextos=sorted(set(ctx)), familias=fam,
                         pares=int((par._merge == "both").sum()))
    return ("PASSED" if not problemas else "FAILED"), problemas, info


def g2_cobertura(cfg: Config, crit: dict):
    c = crit["G2_cobertura"]
    brutos = {red: leer_indice_bruto(p) for red, p in cfg.redes.items()}
    idxs = {red: politica_indice(b) for red, b in brutos.items()}
    estado, problemas, info = decidir_g2(brutos, idxs, c, lambda red, a: (cfg.redes[red] / a).is_file() or (cfg.redes[red] / labels.translate_path(a, target="es")).is_file())
    out = cfg.salida / "G2_cobertura.csv"
    pd.concat([i.groupby(["family", "source_variant", "wind_speed_ms"]).size().rename("cases").reset_index().assign(red=r)
               for r, i in idxs.items()]).to_csv(out, index=False)
    n = sum(len(i) for i in idxs.values())
    return resultado("G2", "Exact design coverage, uniqueness and pairing", estado,
                     "exact declared id×context product; counts per family; no contradictory repetitions; "
                     "errores_emt=0; DFIG/SYNC_EQ pairs complete and identical in design. Declared policy: "
                     "last row per file, PRUEBA excluded (repetitions are reported).",
                     dict(problemas=problemas, por_red=info), [out],
                     pob=poblacion(c.get("casos_totales"), n, None, len(problemas), None, None)), idxs


# ============================================================================= waveform reading (G3, G4, G6)
def _rms_ciclo(x, t, a, b):
    m = (t >= a) & (t < b)
    return float(np.sqrt(np.mean(x[m] ** 2))) if m.any() else np.nan


def _permitido(col, red, reglas):
    return any(fnmatch.fnmatch(col, p) for p in list(reglas.get("_todas", [])) + list(reglas.get(red, [])))


def elegibles_g4(idx: pd.DataFrame, ns, c4) -> tuple:
    """Expected G4 population from the INDEX (not from the results)."""
    idx = alias_bidireccional(idx)
    rf_col = "fault_resistance_ohm" if "fault_resistance_ohm" in idx.columns else "falla_rf_ohm"
    fam_col = "family" if "family" in idx.columns else "familia"
    elem_col = "fault_element" if "fault_element" in idx.columns else "falla_linea_barra"
    pct_col = "fault_position_pct" if "fault_position_pct" in idx.columns else "falla_pct"
    desde_col = "fault_position_measured_from" if "fault_position_measured_from" in idx.columns else "falla_pct_desde"
    tipo_col = "fault_type" if "fault_type" in idx.columns else "falla_tipo"
    var_col = "source_variant" if "source_variant" in idx.columns else "variante"
    arch_col = "file" if "file" in idx.columns else "archivo"

    rf = pd.to_numeric(idx[rf_col], errors="coerce")
    a, b = [], []
    rf_max = c4.get("rf_max_ohm", 50.0)
    infeed_ln = c4.get("infeed_line", c4.get("infeed_linea", "8-9"))

    for _, r in idx[idx[fam_col].isin(["F1_FAULT", "F1_FALLA"]) & (rf <= rf_max)].iterrows():
        fl = ns["falla_de"](r[elem_col], r[pct_col], r[desde_col])
        if not fl or fl[0] != "lin" or not ns["LAZOS"].get(r[tipo_col]):
            continue
        for rele, v in ns["RELES2"].items():
            if v[2] == fl[1] and not (r[var_col] in ("NO_FARM", "SIN_PARQUE") and rele in ns["SIN_REL_SIN_PARQUE"]):
                a.append((r[arch_col], rele))
    fases = {"AB", "BC", "CA"}
    for _, r in idx[idx[fam_col].isin(["F2_SUSTAINED_ZONE3_FAULT", "F2_FALLA_Z3_SOSTENIDA"]) & (rf <= rf_max)
                    & (idx[elem_col] == "Line " + infeed_ln)
                    & idx[var_col].isin(["DFIG", "SYNC_EQ"])].iterrows():
        lz = ns["LAZOS"].get(r[tipo_col], [])
        if lz and set(lz) <= fases:
            b.append(r[arch_col])
    return a, b


# ----------------------------------------------------------------------------- G10: events and measurement
def _seq(X, k):
    """k=1 positive, k=2 negative, k=0 zero, from phase phasors {a,b,c}."""
    if k == 0:
        return (X["a"] + X["b"] + X["c"]) / 3
    if k == 1:
        return (X["a"] + A * X["b"] + A * A * X["c"]) / 3
    return (X["a"] + A * A * X["b"] + A * X["c"]) / 3


def _fasores(ns, D, pref, nc):
    return {f: ns["fasor"](D[f"{pref}_{f}"].to_numpy(float), nc) for f in "abc"}


def g10_orientacion(ns, D, nc, tr, mp, c10):
    """Pre-fault: the currents of both ends (into the line) must add up to the shunt charging current (pi)."""
    out = []
    for ln, (a, b, va, vb, ia, ib) in ns["TOPO"].items():
        if not all(f"{p}_{f}" in D for p in (va, vb, ia, ib) for f in "abc") or not mp.any():
            continue
        B = c10["lineas"].get(ln, {}).get("B_uS", np.nan) * 1e-6
        V1a, V1b = _seq(_fasores(ns, D, va, nc), 1)[mp], _seq(_fasores(ns, D, vb, nc), 1)[mp]
        I1a, I1b = _seq(_fasores(ns, D, ia, nc), 1)[mp], _seq(_fasores(ns, D, ib, nc), 1)[mp]
        imax = float(np.nanmedian(np.maximum(np.abs(I1a), np.abs(I1b))))
        if not np.isfinite(imax) or imax < c10["a_corriente_min_kA"]:
            out.append(dict(linea=ln, line=ln, estado="sin_carga", state="sin_carga", imax_kA=imax))
            continue
        res = np.abs(I1a + I1b - 1j * B / 2 * (V1a + V1b)) / np.maximum(np.abs(I1a), np.abs(I1b))
        Sa, Sb = 3 * V1a * np.conj(I1a), 3 * V1b * np.conj(I1b)
        perd = (Sa.real + Sb.real) / np.maximum(np.abs(Sa.real), np.abs(Sb.real))
        res_f = float(np.nanmedian(res))
        perd_f = float(np.nanmedian(perd))
        out.append(dict(linea=ln, line=ln, estado="evaluated", state="evaluated", imax_kA=imax,
                        residuo_frac=res_f, residual_frac=res_f,
                        perdidas_frac=perd_f, losses_frac=perd_f,
                        P_a_MW=float(np.nanmedian(Sa.real)), P_b_MW=float(np.nanmedian(Sb.real))))
    return out


def g10_localizacion(ns, D, nc, tr, ventanas, r):
    """Two-ended location of each line fault (does not use LAZOS or zones)."""
    out = []
    for w in ventanas:
        nombre, ta, tb, fl = w[0], w[1], w[2], w[5]
        if nombre not in ("falla", "fault", "fault_initiator", "falla_ini") or not fl or fl[0] != "lin" or ta is None or tb is None:
            continue
        ln = fl[1]
        a, b, va, vb, ia, ib = ns["TOPO"][ln]
        tipo = r.get("fault_type", r.get("falla_tipo", "")) if nombre in ("falla", "fault") else "abcg"
        nom_norm = "fault" if nombre in ("falla", "fault") else "fault_initiator"
        clave = dict(ventana=nom_norm, window=nom_norm, linea=ln, line=ln,
                     m_etiqueta=float(fl[2]), m_label=float(fl[2]), tipo=tipo, fault_type=tipo)
        if not all(f"{p}_{f}" in D for p in (va, vb, ia, ib) for f in "abc"):
            out.append(dict(clave, estado="not_available", state="not_available", motivo="channels", reason="channels"))
            continue
        k = 1 if ns["normal"](tipo) == "abc" else 2
        Vs, Vr = _seq(_fasores(ns, D, va, nc), k), _seq(_fasores(ns, D, vb, nc), k)
        Is, Ir = _seq(_fasores(ns, D, ia, nc), k), _seq(_fasores(ns, D, ib, nc), k)
        z = ns["ZL"][ln][0]
        with np.errstate(all="ignore"):
            m = ((Vs - Vr + z * Ir) / (z * (Is + Ir))).real
        mw = (tr >= ta + 2.0) & (tr < tb - 0.5) & np.isfinite(m)
        if mw.sum() < 8:
            out.append(dict(clave, estado="not_available", state="not_available", motivo=f"{int(mw.sum())} samples", reason=f"{int(mw.sum())} samples"))
            continue
        me = float(np.median(m[mw]))
        out.append(dict(clave, estado="evaluated", state="evaluated", secuencia=k, sequence=k,
                        m_est=me, err_frac=abs(me - float(fl[2])),
                        m_iqr=float(np.subtract(*np.percentile(m[mw], [75, 25])))))
    return out


def g10_trafo(ns, D, nc, tr, r, fl, dur_c):
    """Bus fault behind T WF: loops chosen by the label versus loops that respond (minimum |Z|)."""
    out = []
    if not fl or fl[0] != "bus" or fl[1] not in ("1'", "T33"):
        return out
    mw = (tr >= 2.0) & (tr < dur_c - 0.5)
    cache = {}
    tipo_f = r.get("fault_type", r.get("falla_tipo", ""))
    for rele in ("DR2'9", "R9-2'"):
        vv, ii, *_r = ns["RELES2"][rele]
        if not all(f"{p}_{f}" in D for p in (vv, ii) for f in "abc"):
            continue
        z, *_x = ns["lazos_rele"](D, nc, rele, cache)
        mag = {lz: float(np.nanmedian(np.abs(z[lz][mw]))) if np.isfinite(z[lz][mw]).any() else np.nan for lz in z}
        fin = {k: v for k, v in mag.items() if np.isfinite(v)}
        if not fin:
            continue
        zmin = min(fin.values())
        responden = sorted(k for k, v in fin.items() if v <= 1.1 * zmin)
        etiqueta = ns["LAZOS"].get(tipo_f, [])
        out.append(dict(rele=rele, relay=rele, barra=fl[1], bus=fl[1], tipo=tipo_f, fault_type=tipo_f,
                        lazos_etiqueta=",".join(etiqueta),
                        lazos_responden=",".join(responden),
                        etiqueta_incluye_respuesta=bool(set(etiqueta) & set(responden)),
                        Z_min_ohm=zmin, Z_etiqueta_ohm=float(np.nanmin([mag.get(l, np.nan) for l in etiqueta]))
                        if etiqueta else np.nan))
    return out


def inspeccionar_onda(tarea):
    """Worker (separate process). tarea = (path, index_row, network, code_dir, criteria)."""
    ruta, r, red, codigo_dir, crit = tarea
    r = dict(r)
    r["samples_per_cycle"] = int(float(r["samples_per_cycle"]))
    c3, c4 = crit["G3_sanidad"], crit["G4_respuesta_conocida"]
    viento_val = r.get("wind_speed_ms", r.get("viento_ms", ""))
    out = dict(red=red, archivo=r["archivo"], id=r["id"], variante=r["source_variant"], viento_n=norm_viento(viento_val),
               familia=r["family"], clase=r.get("clase", ""), estres=str(r.get("estres", "")), error="")
    try:
        ns = cargar_definiciones(Path(codigo_dir))
        D = pd.read_csv(ruta)
        nc = r["samples_per_cycle"]
        tcol = labels.waveform_time_column(D)
        t = D[tcol].to_numpy(float)
        dt = np.diff(t)
        out["t_start"], out["t_end"] = float(t[0]), float(t[-1])
        out["t_strict"] = bool((dt > 0).all()) and (bool((np.diff(D["t_s"].to_numpy(float)) > 0).all())
                                                      if "t_s" in D else True)
        out["grid_error_cycles"] = float(np.max(np.abs(dt - 1.0 / nc)))
        # --- inventory and non-finite values
        req = canales_requeridos(ns, r["source_variant"], c3.get("canales_exentos", {}))
        faltan = [x for x in req if x not in D.columns]
        out["required_channels"] = len(req)
        out["missing_channels"] = ",".join(faltan)
        num = D.select_dtypes(include="number")
        nf = {k: int((~np.isfinite(num[k].to_numpy(float))).sum()) for k in num.columns}
        nf = {k: v for k, v in nf.items() if v}
        noreal = [k for k in D.columns if k not in num.columns]
        out["non_numeric_columns"] = ",".join(noreal)
        out["required_non_finites"] = int(sum(v for k, v in nf.items() if k in req))
        out["disallowed_non_finites"] = json.dumps({k: v for k, v in nf.items()
                                                      if k not in req and not _permitido(k, red, c3["allowed_non_finites"])})
        out["allowed_non_finites"] = json.dumps({k: v for k, v in nf.items()
                                                   if k not in req and _permitido(k, red, c3["allowed_non_finites"])})
        # --- pre-fault
        dec = nc // ns["N_RELE"]
        tr = t[::dec]
        pa, pb = c3["prefalla_ventana_ciclos"]
        pa = max(pa, float(t[0]) + c3["prefalla_guarda_inicio_ciclos"])
        mp = (tr >= pa) & (tr < pb)
        out["prefault_window"] = f"{pa:g}..{pb:g}"
        out["prefault_samples"] = int(mp.sum())

        def seq1(pref):
            if not all(f"{pref}_{f}" in D for f in "abc"):
                return None
            X = {f: ns["fasor"](D[f"{pref}_{f}"].to_numpy(float), nc) for f in "abc"}
            return (X["a"] + A * X["b"] + A * A * X["c"]) / 3

        var = []
        for pref in ("V2p", "V9"):
            v1 = seq1(pref)
            if v1 is not None and mp.sum() >= ns["N_RELE"]:
                m = np.abs(v1[mp])
                m = m[np.isfinite(m)]
                if len(m):
                    var.append(100 * (m.max() - m.min()) / np.mean(m))
                    if pref == "V2p":
                        out["v1_2p_kv"] = float(np.mean(m))
        out["prefault_v1_var_pct"] = float(max(var)) if var else np.nan
        v1, i1 = seq1("V2p"), seq1("Iw")
        if v1 is not None and i1 is not None and mp.any():
            S = 3 * v1[mp] * np.conj(i1[mp])
            S = S[np.isfinite(S)]
            if len(S):
                out["p_2p_mw"], out["q_2p_mvar"] = float(np.mean(S.real)), float(np.mean(S.imag))
        # --- event
        es_falla = r.get("clase") == "falla"
        t_ev = [0.0]
        tf2, te = _f(r.get("t_second_event_s")), _f(r.get("t_event_s"))
        if np.isfinite(tf2) and np.isfinite(te):
            t_ev.append((tf2 - te) * F0)
        cambios, n_fin = [], int(np.floor(t[-1]))
        for tev in (t_ev if es_falla else [0.0]):
            mx = np.nan
            for col in [x for x in req if x in D]:
                x = D[col].to_numpy(float)
                a0 = _rms_ciclo(x, t, tev - 1.0, tev)
                posts = ([_rms_ciclo(x, t, tev + 1.0, tev + 2.0)] if es_falla
                         else [_rms_ciclo(x, t, k, k + 1.0) for k in range(int(tev), n_fin)])
                for a1 in posts:
                    if np.isfinite(a0) and np.isfinite(a1) and max(a0, a1) > 1e-6:
                        v = 100 * abs(a1 - a0) / max(a0, 1e-6)
                        mx = v if not np.isfinite(mx) else max(mx, v)
            cambios.append(mx)
        out["event_min_change_pct"] = float(np.min(cambios)) if cambios and np.all(np.isfinite(cambios)) else np.nan
        out["event_method"] = "2 cycles after each fault" if es_falla else "max. deviation in the record"
        # --- windows: minimum duration and contained in the exported time
        ventanas = ns["ventanas_de"](pd.Series(r), float(tr[-1]) + 1e-9)
        criticas = set(c3["ventanas_criticas"])
        mal, info = [], []
        for w in ventanas:
            nombre, ta, tb = w[0], w[1], w[2]
            if ta is None or tb is None:
                (mal if nombre in criticas else info).append(f"{nombre}:undefined")
                continue
            if (tb - ta) < c3["ventana_min_ciclos"]:
                (mal if nombre in criticas else info).append(f"{nombre}:{tb - ta:.2f}c")
            if ta < t[0] - 1e-6 or tb > t[-1] + 1e-6:
                (mal if nombre in criticas else info).append(f"{nombre}:outside_the_record")
        out["ventanas"] = len(ventanas)
        out["critical_windows_bad"] = ";".join(mal)
        out["informative_windows"] = ";".join(info)
        # --- phases
        out["phase_state"] = ""
        if es_falla:
            fm, metodo = ns["measured_phases"](pd.Series(r), D)
            out["phase_label"], out["phase_method"], out["measured_phases"] = r["fault_type"], metodo, fm or ""
            if fm is None:
                out["phase_state"] = ("no_verificable_permitido" if metodo in c3["fases_no_verificables_permitidos"]
                                       else "not_verifiable")
            else:
                out["phase_state"] = "match" if ns["normal"](fm) == ns["normal"](r["fault_type"]) else "mismatch"
        # --- G10 (does not use LAZOS or zones for a/b)
        c10 = crit.get("G10_eventos_y_medida")
        if c10:
            out["g10a"] = json.dumps(g10_orientacion(ns, D, nc, tr, mp, c10))
            out["g10b"] = json.dumps(g10_localizacion(ns, D, nc, tr, ventanas, r))
            fl0 = ns["falla_de"](r.get("fault_element"), r.get("fault_position_pct"), r.get("fault_position_measured_from"))
            out["g10d"] = json.dumps(g10_trafo(ns, D, nc, tr, r, fl0, _f(r.get("fault_duration_s")) * F0)
                                     if r.get("clase") == "falla" else [])
        # --- G4a: bolted fault on the own line
        g4a = []
        rf = _f(r.get("fault_resistance_ohm"))
        fl = ns["falla_de"](r.get("fault_element"), r.get("fault_position_pct"), r.get("fault_position_measured_from"))
        dur_c = _f(r.get("fault_duration_s")) * F0
        if r["family"] == "F1_FAULT" and np.isfinite(rf) and rf <= c4["rf_max_ohm"] and fl and fl[0] == "lin":
            w0, w1 = c4["ventana_F1_ciclos"]
            mw = (tr >= w0) & (tr < dur_c + w1)
            cache = {}
            for rele, (vv, ii, ln, *_rest) in ns["RELES2"].items():
                if ln != fl[1] or (r["source_variant"] == "NO_FARM" and rele in ns["SIN_REL_SIN_PARQUE"]):
                    continue
                if not all(f"{p}_{f}" in D for p in (vv, ii) for f in "abc"):
                    g4a.append(dict(rele=rele, estado="not_available", motivo="channels"))
                    continue
                z, *_x = ns["lazos_rele"](D, nc, rele, cache)
                zesp = ns["z_camino"](rele, fl)
                zl = abs(ns["ZL"][ln][0])
                errs = []
                for lazo in ns["LAZOS"].get(r["fault_type"], []):
                    zz = z[lazo][mw]
                    zz = zz[np.isfinite(zz)]
                    if len(zz):
                        errs.append(100 * abs(np.median(zz.real) + 1j * np.median(zz.imag) - zesp) / zl)
                g4a.append(dict(rele=rele, estado="evaluated" if errs else "not_available",
                                err_pct_ZL=float(max(errs)) if errs else None, fuente_debil=(rele == "DR2'9")))
        out["g4a"] = json.dumps(g4a)
        # --- G4b: infeed law with diagnostic decomposition
        g4b = {}
        if (r["family"] == "F2_SUSTAINED_ZONE3_FAULT" and np.isfinite(rf) and rf <= c4["rf_max_ohm"] and fl
                and fl[0] == "lin" and fl[1] == c4["infeed_linea"] and r["source_variant"] in ("DFIG", "SYNC_EQ")):
            todos = ns["LAZOS"].get(r["fault_type"], [])
            if todos and set(todos) <= {"AB", "BC", "CA"}:
                rele = c4["infeed_rele"]
                vv, ii, ln, *_rest = ns["RELES2"][rele]
                topo = ns["TOPO"][fl[1]]
                vb9 = topo[3] if topo[1] == "9" else topo[2]
                ia9 = topo[5] if topo[1] == "9" else topo[4]
                p9 = (1 - fl[2]) if topo[0] != "9" else fl[2]
                F = {p: {f: ns["fasor"](D[f"{p}_{f}"].to_numpy(float), nc) for f in "abc"} for p in (vv, ii, vb9, ia9)}
                w0, w1 = c4["ventana_F2_ciclos"]
                mw = (tr >= w0) & (tr < min(w1, dur_c - 1))
                par = {"AB": ("a", "b"), "BC": ("b", "c"), "CA": ("c", "a")}
                z29, z89 = ns["ZL"][ln][0], ns["ZL"][fl[1]][0]
                filas = []
                for lazo in todos:
                    f1, f2 = par[lazo]
                    V2 = F[vv][f1] - F[vv][f2]
                    IR = F[ii][f1] - F[ii][f2]
                    V9 = F[vb9][f1] - F[vb9][f2]
                    IA = F[ia9][f1] - F[ia9][f2]
                    with np.errstate(all="ignore"):
                        zm = V2 / IR
                        K = IA / IR
                        zp = z29 + K * p9 * z89
                        e = np.abs(zm - zp) / np.abs(zm)
                        e_29 = np.abs((V2 - V9) - z29 * IR) / np.abs(V2)       # section 2'-9: series model
                        e_89 = np.abs(V9 - p9 * z89 * IA) / np.abs(V2)         # section 9-fault: series model
                    ok = mw & np.isfinite(e)
                    sub = {}
                    for (s0, s1) in c4.get("subventanas_diagnostico", []):
                        ms = ok & (tr >= s0) & (tr < s1)
                        sub[f"err_{s0:g}_{s1:g}c"] = float(np.median(100 * e[ms])) if ms.any() else None
                    if ok.any():
                        filas.append(dict(lazo=lazo, sub=sub, err=float(np.median(100 * e[ok])),
                                          err_p90=float(np.percentile(100 * e[ok], 90)),
                                          e29=float(np.median(100 * e_29[ok])), e89=float(np.median(100 * e_89[ok])),
                                          K_abs=float(np.median(np.abs(K[ok]))),
                                          k_abs=float(np.median(np.abs(K[ok]))),
                                          K_ang=float(np.degrees(np.median(np.angle(K[ok])))),
                                          k_ang=float(np.degrees(np.median(np.angle(K[ok]))))))
                if filas:
                    peor = max(filas, key=lambda x: x["err"])
                    k_abs_mean = float(np.mean([x.get("k_abs", x.get("K_abs")) for x in filas]))
                    g4b = dict(estado="evaluated", err_pct_Z=peor["err"], err_pct_z=peor["err"],
                               err_p90=peor["err_p90"], **peor["sub"],
                               resid_tramo_29_pct=peor["e29"], resid_branch_29_pct=peor["e29"],
                               resid_tramo_89_pct=peor["e89"], resid_branch_89_pct=peor["e89"],
                               lazo_peor=peor["lazo"], worst_loop=peor["lazo"],
                               K_abs=k_abs_mean, k_abs=k_abs_mean,
                               K_ang=peor.get("k_ang", peor.get("K_ang")),
                               k_ang=peor.get("k_ang", peor.get("K_ang")),
                               p9=p9, tipo=r.get("fault_type", r.get("falla_tipo")),
                               fault_type=r.get("fault_type", r.get("falla_tipo")))
                else:
                    g4b = dict(estado="not_available")
        out["g4b"] = json.dumps(g4b)
    except Exception as exc:
        out["error"] = "%s: %s" % (type(exc).__name__, exc)
    return out


def seleccionar_muestra(idx: pd.DataFrame, k: int, extra_archivos: set) -> pd.DataFrame:
    """k cases per family + cases eligible for G4, closed over the pairs: if an id×wind enters, DFIG and
    SYNC_EQ both enter (the sample never breaks a pair on purpose)."""
    idx = labels.normalize(idx, kind="index")
    for df_ in (idx,):
        if "case_id" in df_.columns and "id" not in df_.columns:
            df_["id"] = df_["case_id"]
        if "id" in df_.columns and "case_id" not in df_.columns:
            df_["case_id"] = df_["id"]
        if "file" in df_.columns and "archivo" not in df_.columns:
            df_["archivo"] = df_["file"]
        if "archivo" in df_.columns and "file" not in df_.columns:
            df_["file"] = df_["archivo"]
        if "source_variant" in df_.columns and "variante" not in df_.columns:
            df_["variante"] = df_["source_variant"]
        if "wind_speed_ms" in df_.columns and "viento_n" not in df_.columns:
            df_["viento_n"] = df_["wind_speed_ms"]
    extra = idx[idx.file.isin(extra_archivos) | idx.archivo.isin(extra_archivos)]
    base = pd.concat([idx.groupby("family", group_keys=False).head(k),
                      extra.groupby(["family", "source_variant"], group_keys=False).head(k)])
    claves = set(zip(base.id, base.viento_n))
    en_par = idx.source_variant.isin(["DFIG", "SYNC_EQ"]) & pd.Series([x in claves for x in zip(idx.id, idx.viento_n)],
                                                                 index=idx.index)
    return pd.concat([base, idx[en_par]]).drop_duplicates("file")


def recorrer_ondas(cfg: Config, crit: dict, idxs: dict, T1: pd.DataFrame):
    """One pass over the waveforms. Cache tied to code, criteria, indices, input hashes and mode."""
    sel = {}
    ns = cargar_definiciones(cfg.codigo_rele)
    for red, idx in idxs.items():
        if not cfg.es_muestra:
            sel[red] = idx
            continue
        ea, eb = elegibles_g4(idx, ns, crit["G4_respuesta_conocida"])
        sel[red] = seleccionar_muestra(idx, cfg.muestra_por_familia, {a for a, _ in ea} | set(eb))
    h1 = {}
    h1_col = "current_sha256" if "current_sha256" in T1.columns else "sha256_actual"
    for _, row in T1.iterrows():
        h = row[h1_col]
        h1[(row["red"], row["archivo"])] = h
        h1[(labels.EN.get(row["red"], row["red"]), labels.translate_path(row["archivo"]))] = h
        h1[(labels.ES.get(row["red"], row["red"]), labels.translate_path(row["archivo"], target="es"))] = h
    entradas = sorted((red, a, h1.get((red, a), "SIN_HASH")) for red, s in sel.items() for a in (s["archivo"] if "archivo" in s.columns else s["file"]))
    clave = hashlib.sha256(json.dumps(dict(codigo=huella_codigo(cfg), indices=cfg.huellas_inicio.get("indices"),
                                           entradas=entradas, muestra=cfg.muestra_por_familia),
                                      sort_keys=True).encode()).hexdigest()[:20]
    cache_dir = cfg.salida_raiz / "_cache"
    cache_dir.mkdir(exist_ok=True)
    cache_f = cache_dir / f"ondas_{clave}.csv"
    esperado = {(red, a) for red, a, _h in entradas}
    if cache_f.exists():
        W = pd.read_csv(cache_f, dtype={"id": str, "archivo": str, "wind_speed_ms": str})
        W = alias_bidireccional(W)
        if set(zip(W.red, W.archivo)) == esperado and len(W) == len(esperado):
            W.to_csv(cfg.salida / "ondas.csv", index=False)
            print(f"  cache verified ({len(W)} waveforms, key {clave})")
            return W, cfg.salida / "ondas.csv", dict(clave=clave, reutilizada=True)
    crit_min = {k: crit[k] for k in ("G3_sanidad", "G4_respuesta_conocida", "G10_eventos_y_medida") if k in crit}
    def _res_ruta(red, rel):
        p = cfg.redes[red] / rel
        if not p.is_file():
            p_es = cfg.redes[red] / labels.translate_path(rel, target="es")
            if p_es.is_file():
                return p_es
        return p

    tareas = [(str(_res_ruta(red, r["archivo"])), r.drop(labels=[l for l in ("viento_n", "wind_speed_n") if l in r]).to_dict(), red, str(cfg.codigo_rele),
               crit_min) for red, s in sel.items() for _, r in s.iterrows()]
    t0, filas = time.time(), []
    if cfg.n_jobs > 1:
        with ProcessPoolExecutor(max_workers=cfg.n_jobs) as ex:
            for k, o in enumerate(ex.map(inspeccionar_onda, tareas, chunksize=8), 1):
                filas.append(o)
                if k % 500 == 0:
                    print(f"  {k}/{len(tareas)} waveforms ({time.time() - t0:.0f} s)", flush=True)
    else:
        filas = [inspeccionar_onda(x) for x in tareas]
    W = pd.DataFrame(filas)
    W = alias_bidireccional(W)
    W.to_csv(cache_f, index=False)
    W.to_csv(cfg.salida / "ondas.csv", index=False)
    print(f"  {len(W)} waveforms in {time.time() - t0:.0f} s", flush=True)
    return W, cfg.salida / "ondas.csv", dict(clave=clave, reutilizada=False)


# ============================================================================= G3
def decidir_g3(W: pd.DataFrame, esperado: set, c: dict, es_muestra: bool):
    W = labels.normalize(W.copy())
    for col, dflt in (("error", ""), ("missing_channels", ""), ("disallowed_non_finites", "{}"),
                      ("critical_windows_bad", ""), ("phase_state", ""), ("stress", ""), ("event_class", "")):
        if col not in W:
            W[col] = dflt
        W[col] = W[col].fillna(dflt).astype(str)
    excl = "|".join(c.get("exclude_event_if_stress_contains", c.get("evento_excluir_si_estres_contiene", [])))
    rampa = W.stress.str.lower().str.contains(excl) if excl else pd.Series(False, index=W.index)
    req = pd.to_numeric(W["required_channels"] if "required_channels" in W else W.get("canales_requeridos", pd.Series(0, index=W.index)), errors="coerce").fillna(0)
    req_nf = pd.to_numeric(W["required_non_finites"] if "required_non_finites" in W else W.get("no_finitos_requeridos", pd.Series(0, index=W.index)), errors="coerce").fillna(1)
    dis_nf = W["disallowed_non_finites"] if "disallowed_non_finites" in W else W.get("no_finitos_no_permitidos", pd.Series("{}", index=W.index))
    t_str = W["t_strict"] if "t_strict" in W else W.get("t_estricto", pd.Series(False, index=W.index))
    grid_err = pd.to_numeric(W["grid_error_cycles"] if "grid_error_cycles" in W else W.get("error_malla_ciclos", pd.Series(0, index=W.index)), errors="coerce")
    v1_var = pd.to_numeric(W["prefault_v1_var_pct"] if "prefault_v1_var_pct" in W else W.get("prefalla_var_V1_pct", pd.Series(0, index=W.index)), errors="coerce")
    ev_chg = pd.to_numeric(W["event_min_change_pct"] if "event_min_change_pct" in W else W.get("evento_cambio_min_pct", pd.Series(0, index=W.index)), errors="coerce")
    crit_bad = W["critical_windows_bad"] if "critical_windows_bad" in W else W.get("ventanas_criticas_mal", pd.Series("", index=W.index))
    ph_st = W["phase_state"] if "phase_state" in W else W.get("fases_estado", pd.Series("", index=W.index))
    ph_st = ph_st.map(lambda x: labels.EN.get(x, x) if isinstance(x, str) else x)
    miss_ch = W["missing_channels"] if "missing_channels" in W else W.get("canales_faltantes", pd.Series("", index=W.index))

    tol_malla = c.get("max_grid_error_cycles", c.get("max_error_malla_ciclos", 0.0001))
    tol_v1 = c.get("max_prefault_v1_variation_pct", c.get("prefalla_variacion_V1_max_pct", 0.5))
    tol_chg = c.get("min_event_change_rms_pct", c.get("evento_cambio_rms_min_pct", 1.0))
    tol_phase = c.get("min_phase_agreement_pct", c.get("fases_coincidencia_min_pct", 99.0))

    malos = {
        "error_lectura": W.error != "",
        "sin_inventario": req <= 0,
        "canales_requeridos_faltantes": miss_ch != "",
        "no_finitos_en_requeridos": req_nf > 0,
        "disallowed_non_finites": dis_nf != "{}",
        "tiempo_no_estricto": ~pd.to_numeric(t_str, errors="coerce").fillna(False).astype(bool),
        "malla_no_uniforme": ~(grid_err <= tol_malla),
        "prefalla_no_medible_o_inestable": ~(v1_var <= tol_v1),
        "evento_no_detectado": ~(ev_chg >= tol_chg) & ~rampa,
        "ventana_critica_mal": crit_bad != "",
        "fases_no_coinciden": ph_st.isin(["mismatch", "no_coincide"]),
        "fases_no_verificables_sin_motivo": ph_st.isin(["not_verifiable", "no_verificable"]),
    }
    red_col = "network_variant" if "network_variant" in W.columns else "red"
    file_col = "file" if "file" in W.columns else "archivo"
    if "red" not in W.columns and "network_variant" in W.columns:
        W["red"] = W["network_variant"]
    if "archivo" not in W.columns and "file" in W.columns:
        W["archivo"] = W["file"]
    malos["fila_duplicada"] = W.duplicated([red_col, file_col], keep=False)
    conteo = {k: int(v.sum()) for k, v in malos.items()}
    evaluados = set(zip(W[red_col], W[file_col]))
    faltan, sobran = esperado - evaluados, evaluados - esperado
    cl_col = "event_class" if "event_class" in W.columns else "clase"
    fallas = W[W[cl_col].isin(["fault", "falla"])]
    verif = fallas[ph_st.loc[fallas.index].isin(["match", "mismatch", "coincide", "no_coincide"])]
    pct = 100 * ph_st.loc[verif.index].isin(["match", "coincide"]).mean() if len(verif) else np.nan
    malo_fila = np.logical_or.reduce([v.values for v in malos.values()]) if len(W) else np.array([], bool)
    problemas = [k for k, v in conteo.items() if v]
    if len(fallas) and not len(verif):
        problemas.append("no verifiable phase")
    if len(verif) and pct < tol_phase:
        problemas.append("phase agreement %.2f %%" % pct)
    if faltan or sobran:
        problemas.append(f"coverage: {len(faltan)} expected not evaluated, {len(sobran)} not expected")
    if es_muestra:
        estado = "SAMPLE"
    else:
        estado = "PASSED" if not problemas else "FAILED"
    info = dict(problemas=problemas, conteo=conteo, fases_verificadas=len(verif),
                fases_coinciden_pct=None if np.isnan(pct) else round(pct, 3), excluidas_evento_rampa=int(rampa.sum()))
    unicos_ok = W[~malo_fila].drop_duplicates([red_col, file_col])
    unicos_mal = W[malo_fila].drop_duplicates([red_col, file_col])
    pob = poblacion(len(esperado), len(evaluados & esperado),
                    len(set(zip(unicos_ok[red_col], unicos_ok[file_col])) & esperado - set(zip(unicos_mal[red_col], unicos_mal[file_col]))),
                    len(set(zip(unicos_mal[red_col], unicos_mal[file_col]))), len(faltan), int(rampa.sum()))
    return estado, info, pob, malos


def g3_sanidad(cfg: Config, crit: dict, W, evid, idxs):
    c = crit["G3_sanidad"]
    W = alias_bidireccional(W)
    arch_col = "file" if "file" in W.columns else "archivo"
    red_col = "network_variant" if "network_variant" in W.columns else "red"
    esperado = set((red, a) for red, i in idxs.items() for a in i[arch_col]) if not cfg.es_muestra \
        else set(zip(W[red_col], W[arch_col]))
    estado, info, pob, malos = decidir_g3(W, esperado, c, cfg.es_muestra)
    fam_col = "family" if "family" in W.columns else "familia"
    info_win = W.get("informative_windows", W.get("ventanas_info", pd.Series("", index=W.index)))
    info["ventanas_no_criticas_cortas_por_familia"] = (
        W[info_win.fillna("").astype(str) != ""]
        .groupby(fam_col).size().to_dict())
    out = cfg.salida / "G3_ondas_observadas.csv"
    pd.concat([W[m.values].assign(problema=k) for k, m in malos.items() if m.any()] or [pd.DataFrame()]).to_csv(out, index=False)
    crit_txt = ("exact coverage of the index; inventory of V/I channels of the topology complete and finite; non-finite only "
                "in declared channels; strict time and grid <= %g cycles; measurable pre-fault and |V1| var <= %g %%; event "
                ">= %g %% (ramps excluded and listed); fault windows >= %g cycle and inside the record; phases = "
                "label >= %g %% and non-verifiable only with a declared reason"
                % (c["max_error_malla_ciclos"], c["prefalla_variacion_V1_max_pct"], c["evento_cambio_rms_min_pct"],
                   c["ventana_min_ciclos"], c["fases_coincidencia_min_pct"]))
    return resultado("G3", "Waveform sanity", estado, crit_txt, info, [evid, out], pob=pob)


# ============================================================================= G4
def decidir_g4(A4: pd.DataFrame, B4: pd.DataFrame, esp_a: set, esp_b: set, c: dict, es_muestra: bool):
    """Only a row with a FINITE metric counts as evaluated; NaN/inf = not available. Duplicates and unexpected rows fail."""
    problemas = []
    tol_a = c.get("line_own_fault_tol_pct_zl", c.get("falla_propia_linea_tol_pct_ZL", 5.0))
    tol_b = c.get("infeed_tol_pct_z", c.get("infeed_tol_pct_Z", 5.0))

    def partir(D, col_candidates, claves):
        if D is None or not len(D):
            return D, D, set(), 0, col_candidates[0]
        D = D.copy()
        col = next((k for k in col_candidates if k in D.columns), col_candidates[0])
        st_col = next((k for k in ("status", "estado", "state") if k in D.columns), "status")
        v = pd.to_numeric(D[col], errors="coerce")
        D[col] = v
        ev = D[(D[st_col] == "evaluated") & np.isfinite(v)]
        nf = int(((D[st_col] == "evaluated") & ~np.isfinite(v)).sum())
        resolved_keys = [next((k for k in (cl, labels.EN.get(cl, cl), labels.ES.get(cl, cl)) if k in ev.columns), cl)
                         for cl in claves]
        k = list(zip(*[ev[x] for x in resolved_keys])) if len(resolved_keys) > 1 else list(ev[resolved_keys[0]])
        return ev, D, set(k), nf, col

    ev_a, _, got_a, nf_a, col_a = partir(A4, ["err_pct_zl", "err_pct_ZL"], ["file", "relay"])
    ev_b, _, got_b, nf_b, col_b = partir(B4, ["err_pct_z", "err_pct_Z"], ["file"])
    dup_a = len(ev_a) - len(got_a) if len(ev_a) else 0
    dup_b = len(ev_b) - len(got_b) if len(ev_b) else 0
    ines_a, ines_b = got_a - esp_a, got_b - esp_b
    fa = ev_a[ev_a[col_a] > tol_a] if len(ev_a) else ev_a
    fb = ev_b[ev_b[col_b] > tol_b] if len(ev_b) else ev_b
    if nf_a or nf_b:
        problemas.append(f"non-finite metrics: a={nf_a}, b={nf_b}")
    if dup_a or dup_b:
        problemas.append(f"duplicated evaluations: a={dup_a}, b={dup_b}")
    if ines_a or ines_b:
        problemas.append(f"unexpected evaluations: a={len(ines_a)}, b={len(ines_b)}")
    if not es_muestra and (esp_a - got_a):
        problemas.append(f"a: {len(esp_a - got_a)} expected evaluations without a finite result")
    if not es_muestra and (esp_b - got_b):
        problemas.append(f"b: {len(esp_b - got_b)} expected evaluations without a finite result")
    if not len(esp_a) or not len(esp_b):
        problemas.append("empty expected population")
    if len(fa):
        problemas.append(f"a: {len(fa)} outside tolerance (max {fa[col_a].max():.3f} %)")
    if len(fb):
        problemas.append(f"b: {len(fb)} outside tolerance (max {fb[col_b].max():.3f} %)")
    if len(fa) or len(fb) or dup_a or dup_b or ines_a or ines_b:
        estado = "FAILED"
    elif es_muestra:
        estado = "SAMPLE"
    else:
        estado = "PASSED" if not problemas else "PARTIAL"
    ok_a, ok_b = (got_a & esp_a), (got_b & esp_b)
    pob = poblacion(len(esp_a) + len(esp_b), len(ok_a) + len(ok_b),
                    len(ok_a) - len(fa) + len(ok_b) - len(fb), len(fa) + len(fb),
                    len(esp_a - got_a) + len(esp_b - got_b), 0)
    return estado, problemas, pob


def g4_respuesta_conocida(cfg: Config, crit: dict, W: pd.DataFrame, idxs: dict):
    c = crit["G4_respuesta_conocida"]
    ns = cargar_definiciones(cfg.codigo_rele)
    W = alias_bidireccional(W)
    arch_col = "file" if "file" in W.columns else "archivo"
    red_col = "network_variant" if "network_variant" in W.columns else "red"
    sel = set(zip(W[red_col], W[arch_col]))
    esp_a, esp_b = set(), set()
    for red, idx in idxs.items():
        a, b = elegibles_g4(idx, ns, c)
        esp_a |= {(f"{red}|{x}", rl) for x, rl in a if (red, x) in sel or not cfg.es_muestra}
        esp_b |= {f"{red}|{x}" for x in b if (red, x) in sel or not cfg.es_muestra}
    fa, fb = [], []
    for _, w in W.iterrows():
        base_dict = dict(red=w.get("network_variant", w.get("red")),
                         network_variant=w.get("network_variant", w.get("red")),
                         archivo=f"{w.get('network_variant', w.get('red'))}|{w.get('archivo', w.get('file'))}",
                         file=f"{w.get('network_variant', w.get('red'))}|{w.get('file', w.get('archivo'))}",
                         id=w.get("case_id", w.get("id")),
                         case_id=w.get("case_id", w.get("id")),
                         variante=w.get("source_variant", w.get("variante")),
                         source_variant=w.get("source_variant", w.get("variante")),
                         viento=w.get("wind_speed_ms", w.get("viento_n", w.get("viento_ms", ""))),
                         wind_speed_ms=w.get("wind_speed_ms", w.get("viento_n", w.get("viento_ms", ""))))
        for x in json.loads(w.get("g4a") if isinstance(w.get("g4a"), str) else "[]"):
            fa.append(dict(base_dict, **x))
        d = json.loads(w.get("g4b") if isinstance(w.get("g4b"), str) and w.get("g4b") else "{}")
        if d:
            fb.append(dict(base_dict, **d))
    A4, B4 = pd.DataFrame(fa), pd.DataFrame(fb)
    if "err_pct_ZL" in A4.columns and "err_pct_zl" not in A4.columns:
        A4["err_pct_zl"] = A4["err_pct_ZL"]
    elif "err_pct_zl" in A4.columns and "err_pct_ZL" not in A4.columns:
        A4["err_pct_ZL"] = A4["err_pct_zl"]
    if "fuente_debil" in A4.columns and "weak_source" not in A4.columns:
        A4["weak_source"] = A4["fuente_debil"]
    elif "weak_source" in A4.columns and "fuente_debil" not in A4.columns:
        A4["fuente_debil"] = A4["weak_source"]
    if "relay" in A4.columns and "rele" not in A4.columns:
        A4["rele"] = A4["relay"]
    elif "rele" in A4.columns and "relay" not in A4.columns:
        A4["relay"] = A4["rele"]

    if "err_pct_Z" in B4.columns and "err_pct_z" not in B4.columns:
        B4["err_pct_z"] = B4["err_pct_Z"]
    elif "err_pct_z" in B4.columns and "err_pct_Z" not in B4.columns:
        B4["err_pct_Z"] = B4["err_pct_z"]

    for D_, cols in ((A4, ["estado", "err_pct_zl", "err_pct_ZL", "rele", "archivo"]), (B4, ["estado", "err_pct_z", "err_pct_Z", "archivo"])):
        for col in cols:
            if col not in D_:
                D_[col] = pd.Series(dtype=float if col.startswith("err") else object)
    estado, problemas, pob = decidir_g4(A4, B4, esp_a, esp_b, c, cfg.es_muestra)
    oa, ob = cfg.salida / "G4a_falla_propia_linea.csv", cfg.salida / "G4b_ley_infeed.csv"
    A4.to_csv(oa, index=False)
    B4.to_csv(ob, index=False)
    res = dict(problemas=problemas)
    if len(A4) and (A4.estado == "evaluated").any():
        ev = A4[A4.estado == "evaluated"]
        w_src_col = "weak_source" if "weak_source" in ev.columns else ("fuente_debil" if "fuente_debil" in ev.columns else None)
        zl_col = "err_pct_zl" if "err_pct_zl" in ev.columns else ("err_pct_ZL" if "err_pct_ZL" in ev.columns else None)
        if w_src_col and zl_col:
            res["a_por_tipo_terminal"] = {("weak source DR2'9" if k else "network terminals"):
                                          dict(n=len(g), max_pct_ZL=round(float(g[zl_col].max()), 3),
                                               mediana=round(float(g[zl_col].median()), 3))
                                          for k, g in ev.groupby(w_src_col)}
    if len(B4) and (B4.estado == "evaluated").any():
        ev = B4[B4.estado == "evaluated"]
        z_col = "err_pct_z" if "err_pct_z" in ev.columns else ("err_pct_Z" if "err_pct_Z" in ev.columns else None)
        if z_col:
            res["b_infeed"] = dict(n=len(ev), max_pct_Z=round(float(ev[z_col].max()), 3),
                                   mediana=round(float(ev[z_col].median()), 3))
            peores = ev.sort_values(z_col, ascending=False).head(6)
            cols_sub = [x for x in peores.columns if x.startswith("err_") and x.endswith("c")]
            res["b_peores_con_diagnostico"] = peores[[x for x in ["archivo", "file", "source_variant", "variante",
                                                                  "viento", "wind_speed_ms", "tipo", "fault_type", "p9",
                                                                  z_col, "err_p90"] + cols_sub + ["resid_branch_29_pct",
                                                                  "resid_branch_89_pct", "k_abs", "k_ang"] if x in peores]
                                                     ].round(3).to_dict("records")
            arch_col = "file" if "file" in ev.columns else "archivo"
            var_col = "source_variant" if "source_variant" in ev.columns else "variante"
            red_col = "network_variant" if "network_variant" in ev.columns else "red"
            id_col = "case_id" if "case_id" in ev.columns else "id"
            w_col = "wind_speed_ms" if "wind_speed_ms" in ev.columns else ("viento" if "viento" in ev.columns else "viento_n")
            P = ev.assign(clave=ev[arch_col].str.replace("DFIG_", "X_").str.replace("SYNC_EQ_", "X_"))
            P = P.pivot_table(index=[red_col, id_col, w_col], columns=var_col, values="k_abs")
            if {"DFIG", "SYNC_EQ"} <= set(P.columns):
                P = P.dropna()
                res["b_K_DFIG_mayor"] = f"{int((P.DFIG > P.SYNC_EQ).sum())}/{len(P)} pairs"
    return resultado("G4", "Analytical response of the measurement chain (m·Z_L and infeed law)", estado,
                     "expected population derived from the index; a) bolted fault on the own line, ALL terminals "
                     "(including the weak source DR2'9): |Z - m Z_L| <= %g %% |Z_L|; b) %s, bolted phase-to-phase faults on "
                     "%s: |Z - Z_pred| <= %g %% |Z|. Diagnostic: series residual of each section (2'-9 and 9-fault)."
                     % (c["falla_propia_linea_tol_pct_ZL"], c["infeed_rele"], c["infeed_linea"], c["infeed_tol_pct_Z"]),
                     res, [oa, ob], pob=pob,
                     notas="A failure is not solved by moving the tolerance: the residual per section indicates whether the "
                           "series approximation (without capacitance/distributed parameters) or the measurement is the cause.")


# ============================================================================= G6
def decidir_g6(W: pd.DataFrame, esperados: set, c: dict, es_muestra: bool):
    W = W.copy()
    red_col = "network_variant" if "network_variant" in W.columns else "red"
    id_col = "case_id" if "case_id" in W.columns else "id"
    var_col = "source_variant" if "source_variant" in W.columns else "variante"
    w_col = "wind_speed_ms" if "wind_speed_ms" in W.columns else ("viento_n" if "viento_n" in W.columns else "viento_ms")

    W[w_col] = W[w_col].map(norm_viento)
    W[id_col] = W[id_col].astype(str)
    W[red_col] = W[red_col].astype(str)

    for lo, up in [("p_2p_mw", "P_2p_MW"), ("q_2p_mvar", "Q_2p_Mvar"), ("v1_2p_kv", "V1_2p_kV")]:
        if lo not in W.columns and up in W.columns:
            W[lo] = W[up]
        elif up not in W.columns and lo in W.columns:
            W[up] = W[lo]
        elif lo not in W.columns:
            W[lo] = np.nan
            W[up] = np.nan

    cols = [red_col, id_col, w_col, "p_2p_mw", "q_2p_mvar", "v1_2p_kv"]
    a = W[W[var_col] == "DFIG"][cols]
    b = W[W[var_col] == "SYNC_EQ"][cols]
    Pp = a.merge(b, on=[red_col, id_col, w_col], suffixes=("_D", "_S"), how="outer", indicator=True,
                 validate="one_to_one")

    p_s = pd.to_numeric(Pp["p_2p_mw_S"], errors="coerce")
    p_d = pd.to_numeric(Pp["p_2p_mw_D"], errors="coerce")
    q_s = pd.to_numeric(Pp["q_2p_mvar_S"], errors="coerce")
    q_d = pd.to_numeric(Pp["q_2p_mvar_D"], errors="coerce")
    v_s = pd.to_numeric(Pp["v1_2p_kv_S"], errors="coerce")
    v_d = pd.to_numeric(Pp["v1_2p_kv_D"], errors="coerce")

    dp = p_s - p_d
    dq = q_s - q_d
    dv = 100 * (v_s - v_d) / v_d

    for k, val in [("dp_mw", dp), ("dP_MW", dp), ("dq_mvar", dq), ("dQ_Mvar", dq),
                   ("dv1_pct", dv), ("dV1_pct", dv),
                   ("P_2p_MW_D", p_d), ("P_2p_MW_S", p_s), ("p_2p_mw_d", p_d), ("p_2p_mw_s", p_s),
                   ("Q_2p_Mvar_D", q_d), ("Q_2p_Mvar_S", q_s), ("q_2p_mvar_d", q_d), ("q_2p_mvar_s", q_s),
                   ("V1_2p_kV_D", v_d), ("V1_2p_kV_S", v_s), ("v1_2p_kv_d", v_d), ("v1_2p_kv_s", v_s)]:
        Pp[k] = val

    S = np.hypot(p_d, q_d)
    tol_p_mw = c.get("p_tol_mw", c.get("P_tol_MW", 1.0))
    tol_p_pct = c.get("p_tol_pct", c.get("P_tol_pct", 1.0))
    tol_q_mvar = c.get("q_tol_mvar", c.get("Q_tol_Mvar", 2.0))
    tol_q_pct_s = c.get("q_tol_pct_s", c.get("Q_tol_pct_S", 2.0))
    tol_v1_pct = c.get("v1_tol_pct", c.get("V1_tol_pct", 0.5))

    tolP = np.maximum(tol_p_mw, tol_p_pct / 100 * p_d.abs())
    tolQ = np.maximum(tol_q_mvar, tol_q_pct_s / 100 * S)

    Pp["ok"] = ((Pp._merge == "both") & (dp.abs() <= tolP) & (dq.abs() <= tolQ)
                & (dv.abs() <= tol_v1_pct))

    Pp["red"] = Pp[red_col]
    Pp["network_variant"] = Pp[red_col]
    Pp["id"] = Pp[id_col]
    Pp["case_id"] = Pp[id_col]
    Pp["viento_n"] = Pp[w_col]
    Pp["wind_speed_ms"] = Pp[w_col]

    got = set(zip(Pp[red_col], Pp[id_col], Pp[w_col]))
    if esperados and not (got & esperados):
        got_alias = {(labels.ES.get(r, labels.EN.get(r, r)), i, v) for r, i, v in got}
        if got_alias & esperados:
            got = got_alias
    faltan = esperados - got if not es_muestra else set()
    problemas = []
    if faltan:
        problemas.append(f"{len(faltan)} expected pairs not evaluated")
    if (Pp._merge != "both").any():
        problemas.append(f"{int((Pp._merge != 'both').sum())} incomplete pairs (one variant missing)")
    nok = int((~Pp.ok).sum())
    if nok:
        problemas.append(f"{nok} pairs outside tolerance or without measurement")
    if not len(Pp):
        problemas.append("no pairs")
    estado = "FAILED" if (nok or (Pp._merge != "both").any() or faltan or not len(Pp)) else \
        ("SAMPLE" if es_muestra else "PASSED")
    pob = poblacion(len(esperados), len(got & esperados), int(Pp.ok.sum()), nok, len(faltan), 0)
    return estado, problemas, pob, Pp


def g6_pares(cfg: Config, crit: dict, W: pd.DataFrame, idxs: dict):
    c = crit["G6_pares"]
    esperados = set()
    for red, idx in idxs.items():
        vcol = "source_variant" if "source_variant" in idx.columns else "variante"
        idcol = "case_id" if "case_id" in idx.columns else "id"
        wcol = "wind_speed_ms" if "wind_speed_ms" in idx.columns else ("viento_n" if "viento_n" in idx.columns else "viento_ms")
        d = idx[idx[vcol] == "DFIG"]
        wvals = d[wcol].map(norm_viento) if wcol in d else [""] * len(d)
        esperados |= set(zip([red] * len(d), d[idcol], wvals))
    estado, problemas, pob, Pp = decidir_g6(W.copy(), esperados, c, cfg.es_muestra)
    out = cfg.salida / "G6_pares_prefalla.csv"
    Pp.to_csv(out, index=False)
    resumen = (Pp[Pp._merge == "both"].groupby(["red", "wind_speed_ms"])
               .agg(pares=("ok", "size"), ok=("ok", "sum"), P_DFIG_MW=("p_2p_mw_d", "median"),
                    dP_max_MW=("dp_mw", lambda s: s.abs().max()), dQ_max_Mvar=("dq_mvar", lambda s: s.abs().max()),
                    dV1_max_pct=("dv1_pct", lambda s: s.abs().max())).round(3).reset_index())
    return resultado("G6", "Electrical equivalence of ALL DFIG/SYNC_EQ pairs before the fault", estado,
                     "expected pairs of the index (one-to-one); per pair |dP| <= max(%g MW, %g %%), |dQ| <= max(%g Mvar, "
                     "%g %% S), |dV1| <= %g %% at Bus 2'" % (c["P_tol_MW"], c["P_tol_pct"], c["Q_tol_Mvar"],
                                                            c["Q_tol_pct_S"], c["V1_tol_pct"]),
                     dict(problemas=problemas, resumen=resumen), [out], pob=pob)


# ============================================================================= G5 convergence (T14.6 / T23)
def _leer_corrida(carpeta: Path, caso: str):
    p = carpeta / f"{caso}.csv"
    if not p.exists():
        ip = carpeta / "pilot_index.csv"
        if ip.exists():
            I = pd.read_csv(ip, dtype=str)
            m = I[I["id"] == caso]
            if len(m) and "csv" in I:
                p = carpeta / m.iloc[-1]["csv"]
    return pd.read_csv(p) if p.exists() else None


def primera_entrada(ns, rele, z: dict, lazos, t, k, w0, w1, disponible=False):
    """First CHRONOLOGICAL stretch with N_CONS consecutive samples inside zone k (geometry; any loop).
    disponible=False -> geometric start of the stretch; True -> instant at which the qualification is available
    (last sample of the N_CONS), which is what is causally observable."""
    m = (t >= w0) & (t < w1)
    d = np.zeros(len(t), bool)
    for lz in lazos:
        zz = z[lz]
        d |= ns["dentro"](ns["POLY"][rele][k], np.where(np.isfinite(zz), zz, 1e9 + 0j)) & np.isfinite(zz)
    d &= m
    run = 0
    for i, v in enumerate(d):
        run = run + 1 if v else 0
        if run >= ns["N_CONS"]:
            return float(t[i] if disponible else t[i - ns["N_CONS"] + 1])
    return None


def _dist_frontera(poly, z):
    """Distance (ohm) of each z to the edges of the polygon."""
    P = np.asarray(poly)
    d = np.full(len(z), np.inf)
    x, y = np.real(z), np.imag(z)
    for i in range(len(P)):
        (x0, y0), (x1, y1) = P[i], P[(i + 1) % len(P)]
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        u = np.clip(((x - x0) * dx + (y - y0) * dy) / L2, 0, 1) if L2 > 0 else 0
        d = np.minimum(d, np.hypot(x - (x0 + u * dx), y - (y0 + u * dy)))
    return d


def comparar_par(ns, Da, Db, tipo, c, dt_grueso_s, reles):
    """T14.6 metrics between run a (coarse) and b (fine). Returns ONE row per expected relay×loop, also the
    non-evaluable ones (with reason). V/I phasors per channel with a floor relative to the PRE-FAULT; exclusions recorded."""
    tcol_a = labels.waveform_time_column(Da)
    tcol_b = labels.waveform_time_column(Db)
    nca = int(round(1 / np.median(np.diff(Da[tcol_a]))))
    ncb = int(round(1 / np.median(np.diff(Db[tcol_b]))))
    ta = np.round(Da[tcol_a].to_numpy()[::nca // ns["N_RELE"]], 6)
    tb = np.round(Db[tcol_b].to_numpy()[::ncb // ns["N_RELE"]], 6)
    comunes, ia, ib = np.intersect1d(ta, tb, return_indices=True)
    w0, w1 = c["ventana_ciclos"]
    mw = (comunes >= w0) & (comunes < w1)
    n_esp = int(round((w1 - w0) * ns["N_RELE"]))
    n_min = int(np.ceil(c["cobertura_min_frac"] * n_esp))
    mp = (comunes >= -3) & (comunes < -1)
    lazos = ns["LAZOS"][tipo]
    filas = []
    tol_t = 1.0 / (F0 * ns["N_RELE"]) + dt_grueso_s
    for rele in reles:
        vv, ii, ln, *_r = ns["RELES2"][rele]
        if not all(f"{p}_{f}" in Da and f"{p}_{f}" in Db for p in (vv, ii) for f in "abc"):
            filas += [dict(rele=rele, lazo=lz, evaluable=False, motivo="missing channels") for lz in lazos]
            continue
        rho = alcances(ns, rele)
        za, _z1a, lza, _ = ns["lazos_rele"](Da, nca, rele, {})
        zb, _z1b, lzb, _ = ns["lazos_rele"](Db, ncb, rele, {})
        # phasors per channel: floor = fraction of the PRE-FAULT magnitude of the same channel in the fine run
        canales, dfas = {}, []
        for p in (vv, ii):
            for f in "abc":
                xa = ns["fasor"](Da[f"{p}_{f}"].to_numpy(float), nca)[ia]
                xb = ns["fasor"](Db[f"{p}_{f}"].to_numpy(float), ncb)[ib]
                pre = np.nanmedian(np.abs(xb[mp])) if mp.any() else np.nan
                piso = c["piso_fasor_rel_prefalla"] * pre if np.isfinite(pre) else np.inf
                en_v = mw & np.isfinite(xa) & np.isfinite(xb)
                ok = en_v & (np.abs(xb) > piso)
                canales[f"{p}_{f}"] = dict(muestras=int(ok.sum()), samples=int(ok.sum()), bajo_piso=int((en_v & ~ok).sum()), under_floor=int((en_v & ~ok).sum()))
                if ok.sum() >= n_min:
                    dfas.append(100 * np.linalg.norm(xa[ok] - xb[ok]) / np.linalg.norm(xb[ok]))
        canales_no_eval = [k for k, v in canales.items() if v.get("samples", v.get("muestras", 0)) < n_min]
        # pickup (available instant) per zone
        dpk, pk_ok = {}, True
        for k in (1, 2, 3):
            pa = primera_entrada(ns, rele, za, lazos, ta, k, 0.0, 6.0, disponible=True)
            pb = primera_entrada(ns, rele, zb, lazos, tb, k, 0.0, 6.0, disponible=True)
            if (pa is None) != (pb is None):
                dpk[k], pk_ok = "solo_en_uno", False
            elif pa is not None:
                dt = abs(pa - pb) / F0
                dpk[k] = round(dt * 1e3, 4)
                pk_ok &= dt <= tol_t + 1e-12

        def zona(z):
            out = np.zeros(len(z), int)
            for k in (3, 2, 1):
                out[ns["dentro"](ns["POLY"][rele][k], z)] = k
            return out

        for lz in lazos:
            A_, B_ = za[lz][ia][mw], zb[lz][ib][mw]
            ok = np.isfinite(A_) & np.isfinite(B_)
            n = int(ok.sum())
            base = dict(rele=rele, lazo=lz, muestras=n, muestras_esperadas=n_esp,
                        canales=json.dumps(canales), canales_no_evaluables=",".join(canales_no_eval),
                        pickup_dif_ms=json.dumps(dpk), pickup_ok=bool(pk_ok))
            if n < n_min:
                filas.append(dict(base, evaluable=False, motivo=f"Z samples {n}<{n_min}"))
                continue
            d = np.abs(A_[ok] - B_[ok])
            ca, cb = zona(A_[ok]), zona(B_[ok])
            banda = c["banda_frontera_pct_alcance"] / 100 * rho[3]
            lejos = np.min(np.vstack([_dist_frontera(ns["POLY"][rele][k], B_[ok]) for k in (1, 2, 3)]), axis=0) > banda
            filas.append(dict(base, evaluable=True, motivo="",
                              dZ_rms_pct_rho3=float(100 * np.sqrt(np.mean(d ** 2)) / rho[3]),
                              dZ_max_pct_rho3=float(100 * d.max() / rho[3]),
                              clasif_distinta_fuera_banda=int(((ca != cb) & lejos).sum()),
                              dfasor_max_pct=float(max(dfas)) if dfas else np.nan,
                              canales_excluidos_por_piso=",".join(canales_no_eval),
                              diag_hist_mediana_pct=float(np.median(100 * d / np.maximum(np.abs(B_[ok]),
                                                                                      abs(ns["ZL"][ln][0]))))))
    return filas


def dt_efectivo(carpeta: Path):
    """dtemt actually used, if the run recorded it (integration.json)."""
    f = Path(carpeta) / "integration.json"
    if f.exists():
        try:
            return float(json.loads(f.read_text(encoding="utf-8"))["dtemt_usado"])
        except Exception:
            return None
    return None


def _prefalla_estado(ns, D):
    """P, Q (Bus 2', relay chain), |V1| and speed (if it exists) in cycles [-3,-1)."""
    tcol = labels.waveform_time_column(D)
    nc = int(round(1 / np.median(np.diff(D[tcol]))))
    t = D[tcol].to_numpy()[::nc // ns["N_RELE"]]
    m = (t >= -3) & (t < -1)
    out = {}
    if all(f"{p}_{f}" in D for p in ("V2p", "Iw") for f in "abc") and m.any():
        X = {(p, f): ns["fasor"](D[f"{p}_{f}"].to_numpy(float), nc) for p in ("V2p", "Iw") for f in "abc"}
        v1 = (X["V2p", "a"] + A * X["V2p", "b"] + A * A * X["V2p", "c"]) / 3
        i1 = (X["Iw", "a"] + A * X["Iw", "b"] + A * A * X["Iw", "c"]) / 3
        S = 3 * v1[m] * np.conj(i1[m])
        out.update(P=float(np.nanmean(S.real)), Q=float(np.nanmean(S.imag)), V1=float(np.nanmean(np.abs(v1[m]))))
    if "speed" in D:
        out["speed"] = float(D["speed"][(D[tcol] >= -3) & (D[tcol] < -1)].mean())
    return out


def prefalla_comparable(ns, Da, Db, tol_pct):
    """Requires P, Q and |V1| (and speed if both have it); P and Q are compared against |S|."""
    a, b = _prefalla_estado(ns, Da), _prefalla_estado(ns, Db)
    req = [x for x in ("P", "Q", "V1") if x not in a or x not in b]
    if req:
        return False, {"faltan": req}
    S = max(np.hypot(b["P"], b["Q"]), 1e-9)
    dif = {"P": 100 * abs(a["P"] - b["P"]) / S, "Q": 100 * abs(a["Q"] - b["Q"]) / S,
           "V1": 100 * abs(a["V1"] - b["V1"]) / b["V1"]}
    if "speed" in a and "speed" in b:
        dif["speed"] = 100 * abs(a["speed"] - b["speed"]) / max(abs(b["speed"]), 1e-9)
    if not all(np.isfinite(v) for v in dif.values()):
        return False, {k: v for k, v in dif.items()}
    return all(v <= tol_pct for v in dif.values()), {k: round(v, 5) for k, v in dif.items()}


METRICAS_G5 = ("max_phasor_diff_pct", "dz_rms_pct_rho3", "dz_max_pct_rho3", "diff_class_out_of_band")


def evaluar_comparacion(T: pd.DataFrame, esperadas: set, c: dict, dt_ok: bool, tiempos_nativos: bool) -> dict:
    """Decides ONE comparison. Coverage by relay×loop SET (not by number of rows): duplicates and unexpected rows
    invalidate it. A non-finite metric (including ΔV/ΔI without any evaluable channel) leaves the row incomplete; it is never
    treated as zero. A failure in what was evaluated dominates. Without native times the result is limited to the exported
    grid (it cannot pass the gate)."""
    motivos = []
    if T is None or not len(T):
        return dict(estado_datos="incomplete", data_state="incomplete", cumple=False, meets=False, compliant=False, detalle="no rows", detail="no rows")
    T = T.copy()
    aliases = [
        ("rele", "relay"),
        ("lazo", "loop"),
        ("dfasor_max_pct", "max_phasor_diff_pct"),
        ("dZ_rms_pct_rho3", "dz_rms_pct_rho3"),
        ("dZ_max_pct_rho3", "dz_max_pct_rho3"),
        ("clasif_distinta_fuera_banda", "diff_class_out_of_band"),
    ]
    for old_k, new_k in aliases:
        if old_k in T.columns and new_k not in T.columns:
            T[new_k] = T[old_k]
        elif new_k in T.columns and old_k not in T.columns:
            T[old_k] = T[new_k]

    for col in ("relay", "loop", "evaluable", "pickup_ok", "max_phasor_diff_pct", "dz_rms_pct_rho3", "dz_max_pct_rho3", "diff_class_out_of_band"):
        if col not in T:
            T[col] = np.nan
    claves = list(zip(T["relay"], T["loop"]))
    dup = {k for k in claves if claves.count(k) > 1}
    inesperadas = set(claves) - esperadas
    metric_cols = ["max_phasor_diff_pct", "dz_rms_pct_rho3", "dz_max_pct_rho3", "diff_class_out_of_band"]
    M = T[metric_cols].apply(pd.to_numeric, errors="coerce")
    finita = T.evaluable.fillna(False).astype(bool) & np.isfinite(M).all(axis=1) & T.pickup_ok.notna()
    completas = {k for k, f in zip(claves, finita) if f}
    faltan = esperadas - completas
    E = T[finita]
    Me = M[finita]

    tol_dfasor = c.get("max_phasor_diff_pct", c.get("dfasor_max_pct", 1.0))
    tol_dz_rms = c.get("dz_rms_max_pct", c.get("dZ_rms_max_pct", 1.0))
    tol_dz_max = c.get("dz_max_max_pct", c.get("dZ_max_max_pct", 2.0))

    excede = ((Me["max_phasor_diff_pct"] > tol_dfasor)
              | (Me["dz_rms_pct_rho3"] > tol_dz_rms)
              | (Me["dz_max_pct_rho3"] > tol_dz_max)
              | (Me["diff_class_out_of_band"] > 0)
              | ~E.pickup_ok.astype(bool))
    falla_vista = bool(excede.any())
    if dup:
        motivos.append(f"duplicated relay×loop {sorted(dup)}")
    if inesperadas:
        motivos.append(f"unexpected relay×loop {sorted(inesperadas)}")
    if faltan:
        motivos.append(f"{len(esperadas) - len(faltan)}/{len(esperadas)} relay×loop with all metrics finite")
    if not dt_ok:
        motivos.append("dtemt not verified")
    metr = dict(dfasor_max=float(Me["max_phasor_diff_pct"].max()) if len(Me) else None,
                dZ_rms_max=float(Me["dz_rms_pct_rho3"].max()) if len(Me) else None,
                dZ_max_max=float(Me["dz_max_pct_rho3"].max()) if len(Me) else None,
                clasif=int(Me["diff_class_out_of_band"].sum()) if len(Me) else None,
                pickup_ok=bool(E.pickup_ok.astype(bool).all()) if len(E) else None,
                canales_excluidos_por_piso=",".join(sorted({x for v in T.get("channels_excluded_by_floor",
                                                                            T.get("canales_excluidos_por_piso",
                                                                                  pd.Series(dtype=str))).fillna("")
                                                            for x in str(v).split(",") if x})))
    if dup or inesperadas:
        return dict(estado_datos="invalid", data_state="invalid", cumple=False, meets=False, compliant=False, detalle="; ".join(motivos), detail="; ".join(motivos), **metr)
    if falla_vista:
        return dict(estado_datos="ok", data_state="ok", cumple=False, meets=False, compliant=False, detalle="; ".join(motivos + ["failure in what was evaluated"]), detail="; ".join(motivos + ["failure in what was evaluated"]), **metr)
    if faltan or not dt_ok:
        return dict(estado_datos="incomplete", data_state="incomplete", cumple=False, meets=False, compliant=False, detalle="; ".join(motivos), detail="; ".join(motivos), **metr)
    if not tiempos_nativos:
        return dict(estado_datos="malla_exportada", data_state="malla_exportada", cumple=True, meets=True, compliant=True,
                    detalle="meets the criteria on the exported grid; temporal evidence missing (native time or measured "
                            "interpolation bound)", detail="meets the criteria on the exported grid; temporal evidence missing (native time or measured "
                            "interpolation bound)", **metr)
    return dict(estado_datos="ok", data_state="ok", cumple=True, meets=True, compliant=True, detalle="", detail="", **metr)


def decidir_g5(comp: pd.DataFrame, c: dict):
    """comp: one row per required comparison (id_comp, estado_datos, evaluated rows...).
    estado_datos in {ok, falta, no_comparable}. A failed one -> FALLIDA; missing data -> PENDIENTE/PARCIAL."""
    if comp.empty:
        return "PENDING", ["no required comparisons"]
    prob = []
    fall = comp[(comp.estado_datos == "ok") & ~comp.cumple.astype(bool)]
    malla = comp[comp.estado_datos == "malla_exportada"]
    falta = comp[~comp.estado_datos.isin(["ok", "malla_exportada"])]
    if len(fall):
        prob.append(f"{len(fall)} required comparisons do not meet the criteria: {list(fall.id_comp)}")
    if len(falta):
        prob.append(f"{len(falta)} required comparisons without data or not comparable: {list(falta.id_comp)}")
    if len(fall):
        return "FAILED", prob
    if len(malla):
        prob.append(f"{len(malla)} comparisons meet the criteria only on the exported grid (native times missing)")
    if len(falta):
        return ("PARTIAL" if comp.estado_datos.isin(["ok", "malla_exportada"]).any() else "PENDING"), prob
    if len(malla):
        return "PARTIAL", prob
    return "PASSED", prob


def cota_interpolacion(carpeta: Path, caso: str):
    """maximum, over the V/I channels, of the interpolation bound measured by generate_validation_runs.py (last
    record of the case in interpolation_bound.jsonl); None if there is no record"""
    f = Path(carpeta) / "interpolation_bound.jsonl"
    if not f.exists():
        return None
    val = None
    for linea in f.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(linea)
        except ValueError:
            continue
        if r.get("caso") == caso and r.get("cota_por_canal"):
            v = [float(x) for x in r["cota_por_canal"].values()]
            val = max(v) if all(np.isfinite(v)) else np.inf
    return val


def tiempos_efectivos_iguales(Da: pd.DataFrame, Db: pd.DataFrame, tol_s: float = 1e-9):
    """(ok, detail): both runs must give their values at the SAME real instants (column t_efectivo_s),
    row by row according to t_ciclos. Without the column in either of the two, there is no evidence."""
    if "t_efectivo_s" not in Da or "t_efectivo_s" not in Db:
        return False, "without t_efectivo_s"
    tcol_a = labels.waveform_time_column(Da)
    tcol_b = labels.waveform_time_column(Db)
    a = Da[[tcol_a, "t_efectivo_s"]].assign(k=np.round(Da[tcol_a].to_numpy(float), 6))
    b = Db[[tcol_b, "t_efectivo_s"]].assign(k=np.round(Db[tcol_b].to_numpy(float), 6))
    m = a.merge(b, on="k", suffixes=("_a", "_b"))
    if len(m) != len(a) or len(m) != len(b):
        return False, f"different rows ({len(a)}/{len(b)}/{len(m)} common)"
    d = np.abs(m.t_efectivo_s_a.to_numpy(float) - m.t_efectivo_s_b.to_numpy(float))
    if not np.isfinite(d).all() or d.max() > tol_s:
        return False, f"different instants (max {np.nanmax(d):.3g} s)"
    return True, f"same instants (max {d.max():.1e} s)"


def evidencia_temporal(tiene_nativo: bool, cota, es_referencia: bool, cota_max):
    """(ok, label) of one side of the comparison (v1.7): native, or interpolated with measured bound <= cota_max. The
    reference side (production step) must be native."""
    if tiene_nativo:
        return True, "native"
    if es_referencia:
        return False, "non-native reference"
    if cota is None or cota_max is None:
        return False, "interpolated without bound"
    if not np.isfinite(cota) or cota > cota_max:
        return False, f"interpolated with bound {cota:.3g} > {cota_max:g}"
    return True, f"interpolated, bound {cota:.3g}"


def comparaciones_centinela(cen: dict) -> list:
    """Required comparisons in the production model: each case × each pair of steps (v1.6). Without 'pares'
    (criteria <= v1.5) the first pair of 'pasos' with the production dt and /2 is used."""
    pasos = cen.get("steps", cen.get("pasos", []))
    pares = cen.get("pairs", cen.get("pares")) or ([pasos[:2]] if len(pasos) >= 2 else [])
    dts = cen.get("dt_us") or ({pasos[0]: 78.125, pasos[1]: 39.0625} if len(pasos) >= 2 else {})
    cases = cen.get("cases", cen.get("casos", []))
    out = []
    for caso in cases:
        cid = caso.get("case_id", caso.get("id"))
        ctipo = caso.get("fault_type", caso.get("tipo"))
        for a, b in pares:
            out.append(dict(id=f"centinela:{cid}:{a}-{b}", a=f"campana_{a}", b=f"campana_{b}", caso=cid,
                            tipo=ctipo, dt_a_us=caso.get("dt_a_us", dts.get(a)), dt_b_us=caso.get("dt_b_us", dts.get(b))))
    return out


def g5_convergencia(cfg: Config, crit: dict):
    c = crit.get("G5_convergencia", crit.get("G5_convergence", {}))
    ns = cargar_definiciones(cfg.codigo_rele)
    carpetas = c.get("carpetas", c.get("folders", {}))
    carp = {k: Path(v.replace("<BASE_PF>", str(cfg.base_pf))) if v.startswith("<BASE_PF>") else cfg.dataset / v
            for k, v in carpetas.items()}
    filas, comp = [], []
    requeridas = list(c.get("comparaciones_requeridas", c.get("required_comparisons", [])))
    centinelas = c.get("centinelas", c.get("sentinels", {}))
    cc = cfg.dataset / centinelas.get("carpeta", centinelas.get("folder", ""))
    requeridas += comparaciones_centinela(centinelas)
    for p in centinelas.get("pasos", centinelas.get("steps", [])):
        carp[f"campana_{p}"] = cc / p
    for rq in requeridas:
        ida = rq["id"]
        caso_id = rq.get("caso", rq.get("case"))
        Da = _leer_corrida(carp[rq["a"]], caso_id) if carp.get(rq["a"]) and carp[rq["a"]].exists() else None
        Db = _leer_corrida(carp[rq["b"]], caso_id) if carp.get(rq["b"]) and carp[rq["b"]].exists() else None
        if Da is None or Db is None:
            comp.append(dict(id_comp=ida, estado_datos="falta", cumple=False, detalle="no files"))
            continue
        pref_tol = c.get("prefalla_tol_pct", c.get("prefault_tol_pct", 0.1))
        okp, dif = prefalla_comparable(ns, Da, Db, pref_tol)
        if not okp:
            comp.append(dict(id_comp=ida, estado_datos="no_comparable", cumple=False, detalle=json.dumps(dif)))
            continue
        # step actually executed (the folder name is not enough)
        dts = {lado: dt_efectivo(carp[rq[lado]]) for lado in ("a", "b")}
        esperado_us = {"a": rq.get("dt_a_us"), "b": rq.get("dt_b_us")}
        dt_ok = all(dts[l] is not None and esperado_us[l] is not None and abs(dts[l] * 1e6 - esperado_us[l]) < 1e-3
                    for l in ("a", "b"))
        col_t = c.get("columna_tiempo_nativo", "t_nativo_s")
        ref_paso = f"campana_{c['centinelas']['pasos'][0]}"
        lados = {l: evidencia_temporal(col_t in D_, cota_interpolacion(carp[rq[l]], rq["caso"]), rq[l] == ref_paso,
                                       c.get("cota_interp_max_rel"))
                 for l, D_ in (("a", Da), ("b", Db))}
        t_ok, t_det = tiempos_efectivos_iguales(Da, Db)
        lados["t_efectivo"] = (t_ok, t_det)
        nativos = all(ok for ok, _ in lados.values())
        F_ = comparar_par(ns, Da, Db, rq["tipo"], c, rq.get("dt_a_us", 0) * 1e-6, c["reles"])
        T = pd.DataFrame(F_).assign(id_comp=ida)
        filas.append(T)
        esperadas = {(r, l) for r in c["reles"] for l in ns["LAZOS"][rq["tipo"]]}
        ev = evaluar_comparacion(T, esperadas, c, dt_ok, nativos)
        ev["detalle"] = (ev["detalle"] + f" | pre-fault {json.dumps(dif)} | dt {dts} | time "
                         f"{ {l: e for l, (_, e) in lados.items()} }").strip(" |")
        comp.append(dict(id_comp=ida, **ev))
    C = pd.DataFrame(comp)
    T = pd.concat(filas) if filas else pd.DataFrame()
    o1, o2 = cfg.salida / "G5_comparaciones.csv", cfg.salida / "G5_detalle_rele_lazo.csv"
    C.to_csv(o1, index=False)
    T.to_csv(o2, index=False)
    estado, prob = decidir_g5(C, c)
    return resultado("G5", "Convergence of the relay measurement with respect to the EMT step (T14.6/T23)", estado,
                     "all required comparisons (anchor cases + sentinels) with comparable pre-fault (P, Q, |V1| and speed "
                     "<= %g %%); phasor ΔV/ΔI <= %g %%; RMS ΔZ <= %g %% and max <= %g %% of the Z3 reach; same zone outside a "
                     "band of %g %%; pickup <= 1 sample + solver step. Native waveform and v1.1 metric only diagnostic."
                     % (c.get("prefalla_tol_pct", c.get("prefault_tol_pct", 0.1)),
                        c.get("max_phasor_diff_pct", c.get("dfasor_max_pct", 1.0)),
                        c.get("dZ_rms_max_pct", c.get("dz_rms_max_pct", 1.0)),
                        c.get("dZ_max_max_pct", c.get("dz_max_max_pct", 2.0)),
                        c.get("banda_frontera_pct_alcance", c.get("boundary_band_pct_reach", 2.0))),
                     dict(problemas=prob, comparaciones=C), [o1, o2],
                     pob=poblacion(len(C), int(C.estado_datos.isin(["ok", "malla_exportada"]).sum()) if len(C) else 0,
                                   int(((C.estado_datos == "ok") & C.cumple.astype(bool)).sum()) if len(C) else 0,
                                   int(((C.estado_datos == "ok") & ~C.cumple.astype(bool)).sum()) if len(C) else 0,
                                   int((~C.estado_datos.isin(["ok", "malla_exportada"])).sum()) if len(C) else 0,
                                   int((C.estado_datos == "malla_exportada").sum()) if len(C) else 0),
                     notas="Scope: geometry and pickup without direction, PSB or timers (declared). The historical waveform "
                           "gate and the mode metrics (T14.4-5) are not evaluated here."), C


# ============================================================================= G10
def esperados_g10b(ns, idxs: dict) -> set:
    """Expected location population from the INDEX: (network, file, window) of each line fault."""
    esp = set()
    for red, raw_idx in idxs.items():
        idx = labels.normalize(raw_idx, kind="index")
        fcol = "file" if "file" in idx.columns else "archivo"
        for _, r in idx.iterrows():
            fname = r[fcol]
            elem = r.get("fault_element", r.get("falla_linea_barra"))
            pct = r.get("fault_position_pct", r.get("falla_pct"))
            meas = r.get("fault_position_measured_from", r.get("falla_pct_desde"))
            cls_ = r.get("event_class", r.get("clase", ""))
            fam_ = r.get("family", r.get("familia", ""))
            if cls_ in ("fault", "falla"):
                fl = ns["falla_de"](elem, pct, meas)
                if fl and fl[0] == "lin":
                    esp.add((red, fname, "fault"))
            # the initiator of F3 (class no_falla) and of F4 is also a line fault with a labelled location
            if fam_ in ("F3_SWING", "F4_FAULT_DURING_SWING", "F3_OSCILACION", "F4_FALLA_EN_OSC"):
                osc_loc = r.get("swing_initiator_location", r.get("osc_inicio"))
                fi = ns["falla_de_txt"](osc_loc)
                if fi and fi[0] == "lin":
                    esp.add((red, fname, "fault_initiator"))
    return esp


def decidir_g10(A: pd.DataFrame, B: pd.DataFrame, esp_b: set, c: dict, es_muestra: bool):
    prob = []
    ev_a = A[A.estado == "evaluated"] if len(A) else A
    mal_a = ev_a[(pd.to_numeric(ev_a.residuo_frac, errors="coerce") > c["a_residuo_max_frac"])
                 | (pd.to_numeric(ev_a.perdidas_frac, errors="coerce") < c["a_perdidas_min_frac"])
                 | ~np.isfinite(pd.to_numeric(ev_a.residuo_frac, errors="coerce"))] if len(ev_a) else ev_a
    if not len(ev_a):
        prob.append("a: no evaluable terminals")
    if len(mal_a):
        prob.append(f"a: {len(mal_a)} line×case with residual or losses outside the criterion")
    ev_b = B[B.estado == "evaluated"].copy() if len(B) else B
    if len(ev_b):
        ev_b["err_frac"] = pd.to_numeric(ev_b.err_frac, errors="coerce")
    got = set(zip(ev_b.red, ev_b.archivo, ev_b.ventana)) if len(ev_b) else set()
    dup = len(ev_b) - len(got) if len(ev_b) else 0
    mal_b = ev_b[~(ev_b.err_frac <= c["b_tol_frac_linea"])] if len(ev_b) else ev_b
    faltan = (esp_b - got) if not es_muestra else set()
    inesp = got - esp_b
    if dup or inesp:
        prob.append(f"b: duplicates {dup}, unexpected {len(inesp)}")
    if faltan:
        prob.append(f"b: {len(faltan)} line faults without an evaluable location")
    if len(mal_b):
        prob.append(f"b: {len(mal_b)} locations outside {c['b_tol_frac_linea']:.0%} (max {mal_b.err_frac.max():.3f})")
    if len(mal_a) or len(mal_b) or dup or inesp:
        estado = "FAILED"
    elif es_muestra:
        estado = "SAMPLE"
    else:
        estado = "PASSED" if not prob else "PARTIAL"
    pob = poblacion(len(esp_b), len(got & esp_b), len(got & esp_b) - len(mal_b), len(mal_b) + len(mal_a), len(faltan),
                    0)
    return estado, prob, pob


def g10_eventos_y_medida(cfg: Config, crit: dict, W: pd.DataFrame, idxs: dict):
    c = crit["G10_eventos_y_medida"]
    ns = cargar_definiciones(cfg.codigo_rele)
    fa, fb, fd = [], [], []
    for _, w in W.iterrows():
        red_v = getattr(w, "network_variant", getattr(w, "red", ""))
        arch_v = getattr(w, "file", getattr(w, "archivo", ""))
        id_v = getattr(w, "case_id", getattr(w, "id", ""))
        var_v = getattr(w, "source_variant", getattr(w, "variante", ""))
        wind_v = getattr(w, "wind_speed_ms", getattr(w, "viento_n", getattr(w, "viento", "")))
        fam_v = getattr(w, "family", getattr(w, "familia", ""))
        base = dict(red=red_v, network_variant=red_v, archivo=arch_v, file=arch_v,
                    id=id_v, case_id=id_v, variante=var_v, source_variant=var_v,
                    viento=wind_v, viento_n=wind_v, wind_speed_ms=wind_v,
                    familia=fam_v, family=fam_v)
        for col, dest in (("g10a", fa), ("g10b", fb), ("g10d", fd)):
            v = w.get(col)
            for x in (json.loads(v) if isinstance(v, str) and v else []):
                dest.append(dict(base, **x))
    A, B, Dd = pd.DataFrame(fa), pd.DataFrame(fb), pd.DataFrame(fd)
    if len(A):
        alias_bidireccional(A)
        if "residual_frac" not in A.columns and "residuo_frac" in A.columns:
            A["residual_frac"] = A["residuo_frac"]
        if "losses_frac" not in A.columns and "perdidas_frac" in A.columns:
            A["losses_frac"] = A["perdidas_frac"]
        if "residuo_frac" not in A.columns and "residual_frac" in A.columns:
            A["residuo_frac"] = A["residual_frac"]
        if "perdidas_frac" not in A.columns and "losses_frac" in A.columns:
            A["perdidas_frac"] = A["losses_frac"]
    if len(B):
        alias_bidireccional(B)
        if "window" in B.columns and "ventana" not in B.columns:
            B["ventana"] = B["window"]
        if "ventana" in B.columns and "window" not in B.columns:
            B["window"] = B["ventana"]
    for D_, cols in ((A, ["estado", "residual_frac", "losses_frac", "residuo_frac", "perdidas_frac"]),
                     (B, ["estado", "err_frac", "ventana", "window"])):
        for col in cols:
            if col not in D_:
                D_[col] = pd.Series(dtype=object)
    sel = set(zip(W.red if "red" in W.columns else W.network_variant,
                  W.archivo if "archivo" in W.columns else W.file))
    esp_b = {k for k in esperados_g10b(ns, idxs) if (k[0], k[1]) in sel or not cfg.es_muestra}
    estado, prob, pob = decidir_g10(A, B, esp_b, c, cfg.es_muestra)
    oa, ob, od = (cfg.salida / n for n in ("G10a_orientacion.csv", "G10b_localizacion.csv", "G10d_trafo.csv"))
    A.to_csv(oa, index=False)
    B.to_csv(ob, index=False)
    Dd.to_csv(od, index=False)
    res = dict(problemas=prob)
    if len(A) and (A.estado == "evaluated").any():
        e = A[A.estado == "evaluated"]
        res_col = "residual_frac" if "residual_frac" in e.columns and e["residual_frac"].notna().any() else "residuo_frac"
        loss_col = "losses_frac" if "losses_frac" in e.columns and e["losses_frac"].notna().any() else "perdidas_frac"
        res["a_por_linea"] = (e.groupby("linea").agg(n=(res_col, "size"),
                                                    residuo_max=(res_col, "max"),
                                                    perdidas_min=(loss_col, "min")).round(4)
                              .reset_index().to_dict("records"))
    if len(B) and (B.estado == "evaluated").any():
        e = B[B.estado == "evaluated"].copy()
        e["err_frac"] = pd.to_numeric(e.err_frac, errors="coerce")
        var_col = "source_variant" if "source_variant" in e.columns else "variante"
        res["b_por_linea_variante"] = (e.groupby(["linea", var_col]).err_frac.agg(["size", "median", "max"])
                                       .round(4).reset_index().to_dict("records"))
    if len(Dd):
        res["d_trafo"] = dict(casos=len(Dd), etiqueta_no_incluye_lazo_que_responde=int((~Dd.etiqueta_incluye_respuesta
                                                                                       .astype(bool)).sum()),
                              por_tipo=Dd.groupby(["rele", "tipo"]).etiqueta_incluye_respuesta.mean().round(3)
                              .reset_index().to_dict("records"))
    return resultado("G10", "Physical consistency of events and measurement (without using the loop selection)", estado,
                     "a) pre-fault: |I_S+I_R-jB/2(V_S+V_R)| <= %g·max|I| and losses >= %g on each loaded line; "
                     "b) two-ended location of EVERY line fault: |m_est - m| <= %g of the line; "
                     "d) faults behind T WF: loops of the label versus loops that respond (informative)"
                     % (c["a_residuo_max_frac"], c["a_perdidas_min_frac"], c["b_tol_frac_linea"]),
                     res, [oa, ob, od], pob=pob,
                     notas="a and b validate end to end line, location, channels and current direction without "
                           "depending on LAZOS[tipo]; d indicates whether the label-based selection is adequate on the other side "
                           "of the transformer.")


# ============================================================================= G7 Bera reference
# ============================================================================= G11 event re-simulation
def esperados_g11(c: dict) -> set:
    p = c["plan"]
    out = {(f"F1_{u}_{t}_R0p01", v) for v in p["variantes"] for u in p["ubicaciones"] for t in p["tipos"]}
    out |= {(f"F1_{u}_{t}_R0p01", "NO_FARM") for u in p["sin_parque"]["ubicaciones"] for t in p["sin_parque"]["tipos"]}
    return out


def tipo_esperado_g11(c: dict, variante: str, caso: str, tipo: str) -> str:
    loc = caso.split("_")[1]
    sin_corr = [list(x) for x in c.get("b_sin_corriente_esperada", c.get("b_no_expected_current", []))]
    v_norm = labels.translate_component(variante)
    if [variante, loc] in sin_corr or [v_norm, loc] in sin_corr or (v_norm == "NO_FARM" and (["SIN_PARQUE", loc] in sin_corr or ["NO_FARM", loc] in sin_corr)):
        return "sin_corriente"
    return VU.tipo_comparable(tipo)


def reproduccion_g11(A: pd.DataFrame, B: pd.DataFrame, requeridas=None):
    """A = published waveform, B = re-simulated. Requires BOTH to have all the required channels (V/I of the relays),
    finite, the same number of rows and the same t_ciclos grid; then, maximum of max|Δ|/max|x_A| over the common
    columns. Returns (error, detail); error = inf if something is missing."""
    if A is None or B is None:
        return np.inf, "no file"
    req = list(requeridas or [])
    falt = [k for k in req if k not in A or k not in B]
    if falt:
        return np.inf, f"required channels missing: {falt[:6]}"
    try:
        tcol_a = labels.waveform_time_column(A)
        tcol_b = labels.waveform_time_column(B)
    except KeyError:
        return np.inf, "t_cycles missing"
    if len(A) != len(B):
        return np.inf, f"rows {len(A)} vs {len(B)}"
    ta, tb = A[tcol_a].to_numpy(float), B[tcol_b].to_numpy(float)
    if not (np.isfinite(ta).all() and np.isfinite(tb).all()) or np.abs(ta - tb).max() > 1e-6:
        return np.inf, "different t_ciclos grids"
    for k in req:
        if not (np.isfinite(pd.to_numeric(A[k], errors="coerce")).all()
                and np.isfinite(pd.to_numeric(B[k], errors="coerce")).all()):
            return np.inf, f"non-finite values in {k}"
    peor, col = 0.0, ""
    for k in [x for x in A.columns if x in B.columns]:
        a = pd.to_numeric(A[k], errors="coerce").to_numpy(float)
        b = pd.to_numeric(B[k], errors="coerce").to_numpy(float)
        na, nb = np.isnan(a), np.isnan(b)
        if (na != nb).any():
            return np.inf, f"different NaN in {k}"
        if na.all():
            continue
        esc = max(float(np.nanmax(np.abs(a))), 1e-12)
        d = float(np.nanmax(np.abs(a[~na] - b[~na]))) / esc
        if d > peor:
            peor, col = d, k
    return peor, col


def lazos_g11(ns, D: pd.DataFrame, rele: str, tipo: str, c: dict):
    """(ok, detail): the smallest |Z| of LAZOS[tipo] <= (1+tol)·smallest of the six loops, in the window."""
    tcol = labels.waveform_time_column(D)
    nc = int(round(1 / np.median(np.diff(D[tcol]))))
    z, *_ = ns["lazos_rele"](D, nc, rele, {})
    t = D[tcol].to_numpy(float)[::nc // ns["N_RELE"]]
    w0, w1 = c["d_ventana_ciclos"]
    m = (t >= w0) & (t < w1)
    mag = {lz: float(np.nanmedian(np.abs(z[lz][m]))) for lz in z if np.isfinite(z[lz][m]).sum() >= 8}
    etiqueta = ns["LAZOS"].get(tipo, [])
    if not mag or not any(lz in mag for lz in etiqueta):
        return None, "no evaluable loops"
    zmin = min(mag.values())
    zet = min(mag[lz] for lz in etiqueta if lz in mag)
    lz_min = min(mag, key=mag.get)
    sanos = [mag[lz] for lz in mag if lz not in etiqueta] if ns["normal"](tipo) != "abc" else []
    razon = (min(sanos) / zet) if sanos and zet > 0 else np.nan     # informative: how far apart the healthy loops are
    return bool(zet <= (1 + c["d_tol_rel"]) * zmin), (f"min {lz_min} {zmin:.2f} ohm; label {zet:.2f} ohm; "
                                                      f"healthy/label {razon:.2f}")


def decidir_g11(F: pd.DataFrame, esperados: set):
    """F: one row per re-simulated case with a_ok, b_ok, c_ok, d_ok (True/False/None = not applicable or informative)."""
    if F is None or not len(F):
        return "PENDING", ["no re-simulations (run generate_validation_runs.py, LOTE EVENTOS)"]
    prob = []
    claves = list(zip(F.caso, F.ctx))
    dup = {k for k in claves if claves.count(k) > 1}
    inesperadas = set(claves) - esperados
    faltan = esperados - set(claves)
    fallas = {}
    for col in ("a_ok", "b_ok", "c_ok"):                 # d (loops) is diagnostic since v1.8
        malas = F[F[col].map(lambda x: x is False or x == "False")]
        if len(malas):
            fallas[col] = [f"{a} {b}" for a, b in zip(malas.caso, malas.ctx)][:20]
    if dup:
        prob.append(f"repeated cases: {sorted(dup)[:10]}")
    if inesperadas:
        prob.append(f"unexpected cases: {sorted(inesperadas)[:10]}")
    for col, lst in fallas.items():
        prob.append(f"{col}: {len(lst)} cases do not meet the criterion (e.g. {lst[:5]})")
    if faltan:
        prob.append(f"{len(faltan)}/{len(esperados)} cases not re-simulated")
    if fallas or dup or inesperadas:
        return "FAILED", prob
    if faltan:
        return "PARTIAL", prob
    return "PASSED", prob


def g11_resimulacion(cfg: Config, crit: dict):
    c = crit.get("G11_event_resimulation", crit.get("G11_resimulacion_eventos", {}))
    carp_cand = [
        cfg.dataset / c.get("folder", "certificacion/validacion_eventos"),
        cfg.dataset / c.get("carpeta", "certificacion/validacion_eventos"),
        cfg.dataset / "certificacion" / "event_resimulation",
        cfg.dataset / "certificacion" / "validacion_eventos",
    ]
    carp = next((p for p in carp_cand if p.exists()), carp_cand[0])
    idx = labels.find(carp, "event_index.csv", "indice_eventos.csv")
    esperados = esperados_g11(c)
    tol_rel = c.get("c_repro_tol_rel", c.get("c_repro_rel_tol", 0.001))
    tol_d = c.get("d_tol_rel", c.get("d_rel_tol", 0.05))
    criterio = ("(a) events read back = requested; (b) type observed by KCL = label (NO_FARM loc1/loc2: "
                "no current); (c) all required V/I channels present and finite in both, same grid, and reproduction max|Δ| <= %g·max|x| in the common columns; "
                "(d, diagnostic) smallest |Z| of LAZOS[tipo] <= %g × smallest of the six loops in the relays of the "
                "faulted line" % (tol_rel, 1 + tol_d))
    if not idx.exists():
        estado, prob = decidir_g11(None, esperados)
        return resultado("G11", "Event re-simulation (read-back, KCL, reproduction, loops)", estado, criterio,
                         dict(problemas=prob), [], pob=poblacion(len(esperados), 0, 0, 0, len(esperados))), pd.DataFrame()
    ns = cargar_definiciones(cfg.codigo_rele)
    I = pd.read_csv(idx, dtype=str, keep_default_na=False)
    informativos = [tuple(x) for x in c.get("d_informativo", c.get("d_informative", []))]
    c3_exentos = crit.get("G3_sanity", crit.get("G3_sanidad", {})).get("canales_exentos", {})
    filas, lazos = [], []
    for r in I.to_dict("records"):
        caso = r.get("id", r.get("case_id"))
        raw_ctx = r.get("ctx", r.get("context"))
        ctx = labels.translate_component(raw_ctx)
        raw_var = r.get("variante", r.get("source_variant"))
        variante = labels.translate_component(raw_var)
        tipo = r.get("tipo_etiqueta", r.get("label_type"))
        tipo_obs = r.get("tipo_observado", r.get("observed_type"))
        f = dict(caso=caso, case_id=caso, ctx=ctx, context=ctx, variante=variante, source_variant=variante,
                 tipo=tipo, label_type=tipo, tipo_observado=tipo_obs, observed_type=tipo_obs)
        try:
            ev = json.loads(r.get("eventos_leidos", r.get("read_events", "{}")))
            esp = ev.get("expected", ev.get("esperado"))
            sc = ev.get("fault", ev.get("falla"))
            clr = ev.get("clearance", ev.get("despeje"))
            obj = ev.get("object_path", ev.get("ruta_objeto"))
            mal = VU.comparar_evento(esp, sc, clr, obj)
        except Exception as e:
            mal = [f"unreadable record: {e!r}"]
        f["a_ok"], f["a_detail"] = not mal, "; ".join(mal)
        f["a_detalle"] = f["a_detail"]
        f["expected_type"] = tipo_esperado_g11(c, raw_var, caso, tipo)
        f["tipo_esperado"] = f["expected_type"]
        f["b_ok"] = VU.tipo_comparable(tipo_obs) == f["expected_type"]
        
        arch = r.get("archivo", r.get("file", "")).replace("\\", "/")
        nuevo = carp / arch
        if not nuevo.exists():
            nuevo = carp / labels.translate_path(arch, target="es").replace("\\", "/")
            if not nuevo.exists():
                nuevo = carp / labels.translate_path(arch, target="en").replace("\\", "/")
                
        publ = cfg.redes["BASE"] / arch
        if not publ.exists():
            publ = cfg.redes["BASE"] / labels.translate_path(arch, target="en").replace("\\", "/")
            if not publ.exists():
                publ = cfg.redes["BASE"] / labels.translate_path(arch, target="es").replace("\\", "/")
                
        B = pd.read_csv(nuevo) if nuevo.exists() else None
        A = pd.read_csv(publ) if publ.exists() else None
        req = canales_requeridos(ns, raw_var, c3_exentos)
        diff_val, diff_col = reproduccion_g11(A, B, req)
        f["c_max_rel_diff"] = diff_val
        f["c_dif_max_rel"] = diff_val
        f["c_column"] = diff_col
        f["c_columna"] = diff_col
        f["c_ok"] = bool(np.isfinite(diff_val) and diff_val <= tol_rel)
        
        loc = caso.split("_")[1]
        d_req = []
        d_relays = c.get("d_reles_por_ubicacion", c.get("d_relays_by_location", {}))
        for rele in d_relays.get(loc, []):
            if B is None:
                d_req.append(False)
                continue
            ok, det = lazos_g11(ns, B, rele, tipo, c)
            info = (raw_var, rele) in informativos or (variante, rele) in informativos
            lazos.append(dict(caso=caso, case_id=caso, ctx=ctx, context=ctx, rele=rele, relay=rele,
                              ok=ok, informativo=info, informative=info, detalle=det, detail=det))
            if not info:
                d_req.append(ok if ok is not None else False)
        f["d_ok"] = all(d_req) if d_req else None
        filas.append(f)
    F = pd.DataFrame(filas)
    L = pd.DataFrame(lazos)
    estado, prob = decidir_g11(F, esperados)
    o1, o2 = cfg.salida / "G11_resimulacion.csv", cfg.salida / "G11_lazos.csv"
    F.to_csv(o1, index=False)
    L.to_csv(o2, index=False)
    malos = int((~F[["a_ok", "b_ok", "c_ok"]].all(axis=1)).sum())
    c_diff_col = getattr(F, "c_max_rel_diff", getattr(F, "c_dif_max_rel", None))
    repro_max = float(np.nanmax(c_diff_col)) if len(F) and c_diff_col is not None else None
    res = dict(problemas=prob, casos=len(F), cases=len(F), reproduccion_max_rel=repro_max, reproduction_max_rel=repro_max,
               tipos_observados=F.groupby(["tipo", "observed_type"]).size().rename("cases").reset_index()
               if len(F) else None,
               lazos_diagnostico=L.groupby("ok", dropna=False).size().to_dict() if len(L) else {})
    return resultado("G11", "Event re-simulation (read-back, KCL, reproduction, loops)", estado, criterio, res,
                     [o1, o2], pob=poblacion(len(esperados), len(F), len(F) - malos, malos,
                                             len(esperados - set(zip(F.caso, F.ctx)))),
                     notas="Faults behind T WF: loops only informative (see G10d). The reproduction compares against the "
                           "published waveform of 14-Oct (same campaign, same generator)."), F


def g7_bera(cfg: Config, crit: dict):
    c = crit.get("G7_referencia_bera", crit.get("G7_bera_reference", {}))
    cand = [
        cfg.dataset / "dataset_v1.1_en" / "reference_pilot",
        cfg.dataset / "reference_pilot",
        cfg.base_pf / "reference_pilot",
        cfg.base_pf / "piloto_ninebus",
        cfg.dataset / "piloto_ninebus",
    ]
    ip = None
    for folder in cand:
        if folder.exists():
            p = labels.find(folder, "pilot_index.csv", "indice_piloto.csv")
            if p.exists():
                ip = p
                break
    if ip is None:
        ip = cfg.dataset / "dataset_v1.1_en" / "reference_pilot" / "pilot_index.csv"
    res, evid = {}, []
    if ip.exists():
        I = pd.read_csv(ip)
        id_col = "case_id" if "case_id" in I.columns else "id"
        I = I.drop_duplicates(id_col, keep="last")
        cols = [x for x in ("err_I1_pct", "err_I2_pct", "err_I0_pct", "err_peak_pct") if x in I.columns]
        if cols:
            I = I[I[cols[0]].notna()]
            res["pares_con_error"] = len(I)
            wind_col = "wind_speed_ms" if "wind_speed_ms" in I.columns else "viento_ms"
            res["error_por_viento"] = aplanar(I.groupby(wind_col)[cols].agg(["mean", "median"]).round(1)
                                              .reset_index()).to_dict("records")
        evid.append(ip)
    else:
        res["indice_piloto"] = f"does not exist: {ip}"
    res["cifras_paper"] = c.get("cifras_paper", c.get("paper_figures", {}))
    return resultado("G7", "Contrast with the published reference (Bera)", "INFORMATIVE" if ip.exists() else "PENDING",
                     "report error per wind speed together with the correlations; it is not independent validation", res, evid)


# ============================================================================= G8 reproducibility
def decidir_g8(r: dict, c: dict):
    prob = []
    if r["fuentes_total"] < c["fuentes_min"] or r["fuentes_iguales"] != r["fuentes_total"]:
        prob.append(f"sources {r['fuentes_iguales']}/{r['fuentes_total']} (minimum {c['fuentes_min']})")
    if r["tests_ejecutados"] < c["tests_min"] or not r["tests_ok"]:
        prob.append(f"tests {r['tests_ejecutados']} (minimum {c['tests_min']}), ok={r['tests_ok']}")
    if r["reproceso"] == "skipped":
        prob.append("reprocessing skipped")
    elif r["reproceso"] != "identical":
        prob.append(f"reprocessing: {r['reproceso']}")
    if r["paquete_faltantes"] or r["paquete_distintos"]:
        prob.append(f"package: missing {r['paquete_faltantes']}, different {r['paquete_distintos']}")
    if not prob:
        return "PASSED", prob
    graves = [p for p in prob if not p.startswith("reprocessing skipped") and not p.startswith("package")]
    return ("FAILED" if graves else ("PENDING" if r["reproceso"] == "skipped" else "PARTIAL")), prob


def mapa_traduccion(cfg: Config) -> dict:
    """Files translated for the public (English) repository: {original_name: entry} from
    provenance/translation_map.json. Each entry links the original file (name, sha256) with its English version
    (path, sha256); the translation changed only comments, docstrings, messages and file names (the syntax trees
    are identical once string constants are blanked, see tools/check_translation.py)."""
    p = cfg.repo / "provenance" / "translation_map.json"
    if not p.exists():
        return {}
    return {e["original_name"]: e for e in json.loads(p.read_text(encoding="utf-8")).get("files", [])}


def fuente_equivalente(p: Path, h: str, mapa: dict, repo: Path) -> bool:
    """True if p has sha256 h, or if p is a translated file whose English version (next to p, or in the repository)
    is the recorded translation of the file with sha256 h (LF or CRLF line endings)."""
    if p.exists() and sha256(p) == h:
        return True
    e = mapa.get(p.name)
    if not e or e["original_sha256"] != h:
        return False
    valid_hashes = {e.get("english_sha256"), e.get("english_sha256_crlf"),
                    e.get("v1_1_sha256"), e.get("v1_1_sha256_crlf")} - {None}
    for q in (p.with_name(Path(e["english_path"]).name), repo / e["english_path"]):
        if q.exists() and sha256(q) in valid_hashes:
            return True
    return False


def huellas_canonicas(hs: dict, mapa: dict) -> list:
    """sha256 values of a manifest with English versions mapped back to their originals (order-free)."""
    a_original = {}
    for e in mapa.values():
        for k in ("english_sha256", "english_sha256_crlf", "v1_1_sha256", "v1_1_sha256_crlf"):
            if e.get(k):
                a_original[e[k]] = e["original_sha256"]
    return sorted(a_original.get(h, h) for h in (hs or {}).values())


def g8_reproducibilidad(cfg: Config, crit: dict, ejecutar_reproceso: bool = True):
    c = crit["G8_reproducibilidad"]
    integral = cfg.dataset / c["integral"]
    man_file = labels.find(integral, "manifest.json", "manifiesto.json")
    man = json.loads(man_file.read_text(encoding="utf-8"))
    r = dict(fuentes_total=len(man.get("source_sha256", {})), fuentes_iguales=0, tests_ejecutados=0, tests_ok=False,
             reproceso="skipped", paquete_faltantes=[], paquete_distintos=[])
    mapa = mapa_traduccion(cfg)
    for s, h in man.get("source_sha256", {}).items():
        r["fuentes_iguales"] += int(fuente_equivalente(Path(s), h, mapa, cfg.repo))
    vr = cfg.repo / "relay_validation"
    env = dict(os.environ, NO_COLOR="1", PYTHON_COLORS="0")
    pr = subprocess.run([sys.executable, "-m", "unittest", "discover", "-v"], cwd=vr, capture_output=True, text=True,
                        env=env)
    (cfg.salida / "G8_unittest.txt").write_text(pr.stdout + "\n" + pr.stderr, encoding="utf-8")
    err = re.sub(r"\x1b\[[0-9;]*m", "", pr.stderr).replace("\r", "")
    m = re.search(r"Ran (\d+) test", err)
    r["tests_ejecutados"] = int(m.group(1)) if m else 0
    r["tests_ok"] = pr.returncode == 0 and bool(re.search(r"^OK\b", err, re.M))
    diffs = {}
    if ejecutar_reproceso:
        dest = cfg.salida / "G8_reproceso"            # always new (exclusive output)
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        pr = subprocess.run([sys.executable, str(vr / "reprocess.py"), "--base", str(cfg.base_pf), "--out", str(dest),
                             "--limit", str(c["casos_por_red"])], cwd=vr, capture_output=True, text=True, env=env)
        (cfg.salida / "G8_reproceso_log.txt").write_text(pr.stdout + "\n" + pr.stderr, encoding="utf-8")
        mn_file = dest / "manifest.json" if (dest / "manifest.json").exists() else dest / "manifiesto.json"
        mn = json.loads(mn_file.read_text(encoding="utf-8")) if mn_file.exists() else {}
        if pr.returncode != 0 or mn.get("status") != "complete":
            r["reproceso"] = "failed or incomplete"
        elif huellas_canonicas(mn.get("source_sha256"), mapa) != huellas_canonicas(man.get("source_sha256"), mapa):
            r["reproceso"] = "code different from the integral manifest"
        else:
            N = pd.read_csv(dest / "elements.csv.gz")
            N = labels.normalize(N, kind="elements")
            claves = ["network_variant", "file", "relay", "window_id", "mode", "zone"]
            arch = set(zip(N.network_variant, N.file))
            integral_elements = labels.find(integral, "elements.csv.gz", "elementos.csv.gz")
            chunks = []
            for ch in pd.read_csv(integral_elements, chunksize=500_000):
                chn = labels.normalize(ch, kind="elements")
                sel_mask = [(a, b) in arch for a, b in zip(chn["network_variant"], chn["file"])]
                chunks.append(chn[sel_mask])
            O = pd.concat(chunks) if chunks else pd.DataFrame(columns=claves)
            M = N.merge(O, on=claves, suffixes=("_n", "_o"), how="outer", indicator=True)
            for col in [x for x in N.columns if x not in claves]:
                d = diferencias_columna(M[col + "_n"], M[col + "_o"], c["tol_numerica"])
                if int(d.sum()):
                    diffs[col] = int(d.sum())
            sinp = int((M._merge != "both").sum())
            r["reproceso"] = "identical" if (not diffs and not sinp and len(N)) else f"differs ({sinp} without pair, {diffs})"
            r["filas_reproducidas"] = len(N)
    # package: repo (to be published) versus active, in both directions
    for rel_repo, activo in c["paquete"].items():
        p, q = cfg.repo / rel_repo, Path(activo.replace("<BASE_PF>", str(cfg.base_pf))
                                         .replace("<REPO>", str(cfg.repo)))
        if not p.exists() or not q.exists():
            r["paquete_faltantes"].append(rel_repo)
        elif sha256(p) != sha256(q) and sha256_normalizado(p) != sha256_normalizado(q):
            r["paquete_distintos"].append(rel_repo)
    for p in sorted((cfg.repo / "pipeline").glob("*.py")):
        q = cfg.base_pf / p.name
        if not q.exists():
            r["paquete_faltantes"].append(f"active copy of pipeline/{p.name}")
        elif sha256(p) != sha256(q) and sha256_normalizado(p) != sha256_normalizado(q) and f"pipeline/{p.name}" not in r["paquete_distintos"]:
            r["paquete_distintos"].append(f"pipeline/{p.name}")
    estado, prob = decidir_g8(r, c)
    return resultado("G8", "Reproducibility of the processing and package to be published", estado,
                     "sources >= %d and equal to the manifest; >= %d tests OK; new reprocessing of %d cases/network identical "
                     "to the integral one; package (repo) = active in both directions" % (c["fuentes_min"], c["tests_min"],
                                                                               c["casos_por_red"]),
                     dict(problemas=prob, detalle=r), [cfg.salida / "G8_unittest.txt"],
                     notas="Reproducing the historical code does not prove that its logic is physically correct (H02).")


# ============================================================================= G9
def g9_revision(cfg: Config, crit: dict):
    c = crit["G9_revision_independiente"]
    acta = Path(c["acta"]) if c.get("acta") else None
    if acta and not acta.is_absolute():
        acta = cfg.dataset / acta
    completo = all(c.get(k) for k in ("revisor", "date", "resultado")) and acta is not None and acta.is_file()
    estado = ("PASSED" if c.get("resultado") == "conforme" else "FAILED") if completo else "PENDING"
    res = dict(c, acta_sha256=sha256(acta) if acta and acta.is_file() else None)
    return resultado("G9", "Independent review", estado,
                     "review record (file) by a person who did not generate the data, running the frozen package; "
                     "reviewer, date and result declared", res, [acta] if acta else [])


# ============================================================================= informative
def etiquetas_derivadas(cfg: Config, idxs: dict):
    filas = []
    for red, idx in idxs.items():
        idx = alias_bidireccional(idx)
        fam_col = "family" if "family" in idx.columns else "familia"
        f7 = idx[idx[fam_col].isin(["F7_FAULT_DURING_STRESS", "F7_FALLA_EN_ESTRES"])]
        if len(f7):
            t_f2 = f7["t_second_event_s"] if "t_second_event_s" in f7.columns else f7.get("t_falla2_s")
            t_ev = f7["t_event_s"] if "t_event_s" in f7.columns else f7.get("t_evento_s")
            off = (pd.to_numeric(t_f2, errors="coerce") - pd.to_numeric(t_ev, errors="coerce")) * F0
            filas.append(dict(red=red, casos_F7=len(f7), inicio_min_ciclos=round(float(off.min()), 2),
                              inicio_max_ciclos=round(float(off.max()), 2), fuera_ventana_WST=int((off >= 7).sum())))
    return resultado("INF", "Derived labels (WST of F7, H01)", "INFORMATIVE",
                     "the WST window (-1 to +7 cycles) must contain the labelled fault",
                     dict(F7=filas, decision="do not publish WST features/labels; do not use the current WST accuracy"))


# ============================================================================= emitter
def decidir_global(puertas: list, es_muestra: bool, huellas_ok: bool):
    est = {}
    for g in puertas:
        est.setdefault(g["puerta"], []).append(g["estado"])
    motivos = []
    rep = [k for k, v in est.items() if len(v) > 1]
    faltan = [p for p in PUERTAS_OBLIGATORIAS if p not in est]
    if rep:
        motivos.append(f"repeated gates {rep}")
    if faltan:
        motivos.append(f"mandatory gates missing {faltan}")
    if not huellas_ok:
        motivos.append("code, criteria or indices changed during the run")
    if es_muestra:
        motivos.append("run in sample mode")
    ests = {p: v[-1] for p, v in est.items()}
    if any(v in ("ERROR",) for v in ests.values()):
        motivos.append("gates with ERROR")
    raros = {p: v for p, v in ests.items() if v not in ESTADOS_VALIDOS}
    if raros:
        motivos.append(f"unknown states {raros}")
    if es_muestra or rep or not huellas_ok or raros or any(v == "ERROR" for v in ests.values()):
        return "NOT_CERTIFIED", motivos
    if any(v == "FAILED" for v in ests.values()):
        motivos.append("FAILED gates: " + ", ".join(p for p, v in ests.items() if v == "FAILED"))
        return "NON_CONFORMING", motivos
    pend = [p for p in PUERTAS_OBLIGATORIAS if ests.get(p) not in CIERRE_PERMITIDO.get(p, ("PASSED",))]
    if faltan or pend:
        motivos.append("gates not closed: " + ", ".join(pend))
        return "INCOMPLETE", motivos
    return "CONFORMING_FOR_SCOPE", motivos


def escribir_informe(cfg: Config, crit: dict, puertas: list, extra: dict | None = None):
    h_fin = huellas_entorno(cfg)
    huellas_ok = h_fin == cfg.huellas_inicio
    estado, motivos = decidir_global(puertas, cfg.es_muestra, huellas_ok)
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    doc = json_seguro(dict(date=now_str, fecha=now_str,
                           global_state=estado, estado_global=estado,
                           module_version=VERSION, version_modulo=VERSION,
                           reasons=motivos, motivos=motivos,
                           scope=ALCANCE, alcance=ALCANCE,
                           sample_per_family=cfg.muestra_por_familia, muestra_por_familia=cfg.muestra_por_familia,
                           python=sys.version, numpy=np.__version__, pandas=pd.__version__,
                           criteria_sha256=crit["_sha256"], criterios_sha256=crit["_sha256"],
                           start_fingerprints=cfg.huellas_inicio, huellas_inicio=cfg.huellas_inicio,
                           end_fingerprints=h_fin, huellas_fin=h_fin,
                           gates=puertas, puertas=puertas,
                           extra=extra or {}))
    evid = {}
    for g in puertas:
        for e in g.get("evidence", g.get("evidencia", [])):
            p = Path(e)
            if p.is_file():
                evid[str(p)] = sha256(p)
    doc["evidence_sha256"] = evid
    doc["evidencia_sha256"] = evid
    jf = cfg.salida / "verification_report.json"
    jf.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    titulo = ("Computational verification certificate (declared scope)" if estado in ("CONFORMING_FOR_SCOPE", "CONFORME_PARA_ALCANCE")
              else "Verification report — it is NOT a certificate")
    L = [f"# {titulo}", "", f"**Global state: {estado}**", ""] + [f"- {m}" for m in motivos] + [
        "", f"Scope: {ALCANCE}", "",
        f"Date {doc.get('date', doc.get('fecha'))} · module v{VERSION} · criteria `{crit['_sha256'][:16]}…` · "
        f"sample={cfg.muestra_por_familia}", "",
        "| Gate | Title | State | Expected | Evaluated | Passed | Failed | Not avail. | Master plan |",
        "|---|---|---|---:|---:|---:|---:|---:|---|"]
    for g in puertas:
        p = g.get("population", g.get("poblacion", {}))
        g_name = g.get("gate", g.get("puerta", ""))
        g_title = g.get("title", g.get("titulo", ""))
        g_state = g.get("state", g.get("estado", ""))
        g_plan = g.get("master_plan", g.get("plan_maestro", ""))
        L.append(f"| {g_name} | {g_title} | **{g_state}** | {p.get('expected', p.get('esperados'))} | {p.get('evaluated', p.get('evaluados'))} | "
                 f"{p.get('passed', p.get('aprobados'))} | {p.get('failed', p.get('fallidos'))} | {p.get('not_available', p.get('no_disponibles'))} | {g_plan} |")
    L += ["", "Details, criteria and fingerprints in `verification_report.json`."]
    mf = cfg.salida / "verification_report.md"
    mf.write_text("\n".join(L), encoding="utf-8")
    return estado, jf, mf
