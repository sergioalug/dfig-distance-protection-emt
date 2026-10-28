"""Tests of the pass/fail rules (includes the counterexamples of the independent review of 23-Oct, C01-C09).
Run:  py -3.14 -m unittest test_checks -v   (from this folder)"""
import json
import unittest

import numpy as np
import pandas as pd

import checks as P

C3 = dict(max_error_malla_ciclos=1e-4, prefalla_variacion_V1_max_pct=0.5, evento_cambio_rms_min_pct=1.0,
          ventana_min_ciclos=1.0, fases_coincidencia_min_pct=99.0, evento_excluir_si_estres_contiene=["rampa"])


def fila_ok(**k):
    d = dict(red="BASE", archivo="a.csv.gz", id="x", variante="DFIG", viento_n="11", familia="F1_FAULT", clase="falla",
             estres="", error="", canales_requeridos=66, canales_faltantes="", no_finitos_requeridos=0,
             no_finitos_no_permitidos="{}", t_estricto=True, error_malla_ciclos=1e-6, prefalla_var_V1_pct=0.001,
             evento_cambio_min_pct=50.0, ventanas_criticas_mal="", fases_estado="match")
    d.update(k)
    return d


class TestSerializacion(unittest.TestCase):
    def test_C01_claves_tuple(self):
        df = pd.DataFrame(dict(v=[8, 8, 11], e=[1.0, 2.0, 3.0])).groupby("v")[["e"]].agg(["mean", "median"]).reset_index()
        g = P.resultado("G7", "t", "INFORMATIVE", "-", dict(tabla=df.to_dict("records"), nan=float("nan")))
        json.dumps(g)


class TestG3(unittest.TestCase):
    def test_C04_fila_sin_medidas_no_aprueba(self):
        W = pd.DataFrame([fila_ok(canales_requeridos=0, prefalla_var_V1_pct=np.nan, evento_cambio_min_pct=np.nan,
                                  fases_estado="not_verifiable")])
        estado, info, *_ = P.decidir_g3(W, {("BASE", "a.csv.gz")}, C3, False)
        self.assertEqual(estado, "FAILED")
        for k in ("sin_inventario", "prefalla_no_medible_o_inestable", "evento_no_detectado",
                  "fases_no_verificables_sin_motivo"):
            self.assertEqual(info["conteo"][k], 1, k)

    def test_C04_cobertura_incompleta(self):
        W = pd.DataFrame([fila_ok()])
        estado, info, pob, _ = P.decidir_g3(W, {("BASE", "a.csv.gz"), ("BASE", "b.csv.gz")}, C3, False)
        self.assertEqual(estado, "FAILED")
        self.assertEqual(pob["not_available"], 1)

    def test_C04_muestra_nunca_aprueba(self):
        W = pd.DataFrame([fila_ok()])
        self.assertEqual(P.decidir_g3(W, {("BASE", "a.csv.gz")}, C3, True)[0], "SAMPLE")

    def test_fila_correcta_aprueba(self):
        W = pd.DataFrame([fila_ok()])
        self.assertEqual(P.decidir_g3(W, {("BASE", "a.csv.gz")}, C3, False)[0], "PASSED")


class TestG4(unittest.TestCase):
    C = dict(falla_propia_linea_tol_pct_ZL=5.0, infeed_tol_pct_Z=5.0)

    def test_C05_poblacion_incompleta(self):
        A = pd.DataFrame([dict(archivo="r|a", rele="R1", estado="evaluated", err_pct_ZL=0.1)])
        B = pd.DataFrame([dict(archivo="r|b", estado="evaluated", err_pct_Z=0.1)])
        estado, prob, _ = P.decidir_g4(A, B, {("r|a", "R1"), ("r|a", "R2")}, {"r|b"}, self.C, False)
        self.assertEqual(estado, "PARTIAL")

    def test_fuera_de_tolerancia_falla(self):
        A = pd.DataFrame([dict(archivo="r|a", rele="R1", estado="evaluated", err_pct_ZL=0.1)])
        B = pd.DataFrame([dict(archivo="r|b", estado="evaluated", err_pct_Z=5.94)])
        self.assertEqual(P.decidir_g4(A, B, {("r|a", "R1")}, {"r|b"}, self.C, False)[0], "FAILED")


class TestG5(unittest.TestCase):
    def test_C02_produccion_perfecta_refinamientos_fallidos(self):
        C = pd.DataFrame([dict(id_comp="A1:p1-p2", estado_datos="ok", cumple=True),
                          dict(id_comp="A1:p2-p4", estado_datos="ok", cumple=False)])
        self.assertEqual(P.decidir_g5(C, {})[0], "FAILED")

    def test_C02_faltantes_no_aprueban(self):
        C = pd.DataFrame([dict(id_comp="A1:p1-p2", estado_datos="ok", cumple=True),
                          dict(id_comp="A2:p1-p2", estado_datos="falta", cumple=False),
                          dict(id_comp="centinela:x", estado_datos="no_comparable", cumple=False)])
        self.assertEqual(P.decidir_g5(C, {})[0], "PARTIAL")
        C2 = pd.DataFrame([dict(id_comp="x", estado_datos="falta", cumple=False)])
        self.assertEqual(P.decidir_g5(C2, {})[0], "PENDING")

    def test_C03_prefalla_sin_columnas_no_es_comparable(self):
        D = pd.DataFrame(dict(t_ciclos=np.arange(-5, 5, 1 / 128)))
        ns = dict(N_RELE=32, fasor=lambda x, nc: x)
        ok, det = P.prefalla_comparable(ns, D, D, 0.1)
        self.assertFalse(ok)

    def test_C03_primera_entrada_cronologica(self):
        poly = lambda r: np.array([(-r, -r), (-r, r), (r, r), (r, -r)])
        ns = dict(N_CONS=3, POLY={"R": {1: poly(1), 2: poly(2), 3: poly(3)}},
                  dentro=lambda pg, z: (np.abs(np.real(z)) <= pg[2][0]) & (np.abs(np.imag(z)) <= pg[2][1]))
        t = np.arange(20) / 32
        z = np.full(20, 10 + 0j)
        z[4:10] = 2.5      # first only in Z3
        z[10:] = 0.5       # then in Z1
        t3 = P.primera_entrada(ns, "R", {"L": z}, ["L"], t, 3, 0, 1)
        t1 = P.primera_entrada(ns, "R", {"L": z}, ["L"], t, 1, 0, 1)
        self.assertLess(t3, t1)
        self.assertAlmostEqual(t3, t[4])


class TestG6(unittest.TestCase):
    C = dict(P_tol_pct=1, P_tol_MW=1, Q_tol_pct_S=2, Q_tol_Mvar=2, V1_tol_pct=0.5)

    def test_C05_par_ausente(self):
        W = pd.DataFrame([dict(red="B", id="a", viento_n="11", variante="DFIG", P_2p_MW=100, Q_2p_Mvar=0, V1_2p_kV=130),
                          dict(red="B", id="a", viento_n="11", variante="SYNC_EQ", P_2p_MW=100, Q_2p_Mvar=0, V1_2p_kV=130),
                          dict(red="B", id="b", viento_n="11", variante="DFIG", P_2p_MW=100, Q_2p_Mvar=0, V1_2p_kV=130)])
        estado, prob, pob, _ = P.decidir_g6(W, {("B", "a", "11"), ("B", "b", "11")}, self.C, False)
        self.assertEqual(estado, "FAILED")


class TestG8(unittest.TestCase):
    C = dict(fuentes_min=4, tests_min=15)

    def test_C07_vacios_no_aprueban(self):
        r = dict(fuentes_total=0, fuentes_iguales=0, tests_ejecutados=0, tests_ok=True, reproceso="skipped",
                 paquete_faltantes=[], paquete_distintos=[])
        self.assertNotEqual(P.decidir_g8(r, self.C)[0], "PASSED")

    def test_C07_reproceso_omitido_pendiente(self):
        r = dict(fuentes_total=4, fuentes_iguales=4, tests_ejecutados=15, tests_ok=True, reproceso="skipped",
                 paquete_faltantes=[], paquete_distintos=[])
        self.assertEqual(P.decidir_g8(r, self.C)[0], "PENDING")

    def test_paquete_distinto_parcial(self):
        r = dict(fuentes_total=4, fuentes_iguales=4, tests_ejecutados=15, tests_ok=True, reproceso="identical",
                 paquete_faltantes=[], paquete_distintos=["pipeline/analyze_event_matrix.py"])
        self.assertEqual(P.decidir_g8(r, self.C)[0], "PARTIAL")


class TestG2(unittest.TestCase):
    C = dict(campos_pareados=["family", "fault_type"], contextos={"B": ["DFIG_11", "SYNC_EQ_11"]},
             definiciones={"B": 2}, familias_esperadas={}, errores_emt_max=0)

    def _bruto(self, filas):
        return pd.DataFrame(filas).assign(perfil="PRODUCCION", errores_emt="0")

    def test_C08_repeticion_contradictoria(self):
        b = self._bruto([dict(id="a", variante="DFIG", viento_ms="11", familia="F1", falla_tipo="ag", archivo="1"),
                         dict(id="a", variante="DFIG", viento_ms="11", familia="F1", falla_tipo="bc", archivo="1"),
                         dict(id="a", variante="SYNC_EQ", viento_ms="11", familia="F1", falla_tipo="bc", archivo="2"),
                         dict(id="b", variante="DFIG", viento_ms="11", familia="F1", falla_tipo="ag", archivo="3"),
                         dict(id="b", variante="SYNC_EQ", viento_ms="11", familia="F1", falla_tipo="ag", archivo="4")])
        estado, prob, info = P.decidir_g2({"B": b}, {"B": P.politica_indice(b)}, self.C)
        self.assertEqual(estado, "FAILED")
        self.assertEqual(info["B"]["repeticiones_contradictorias"], 1)

    def test_C08_producto_incompleto(self):
        b = self._bruto([dict(id="a", variante="DFIG", viento_ms="11", familia="F1", falla_tipo="ag", archivo="1"),
                         dict(id="a", variante="SYNC_EQ", viento_ms="11.0", familia="F1", falla_tipo="ag", archivo="2"),
                         dict(id="b", variante="DFIG", viento_ms="11", familia="F1", falla_tipo="ag", archivo="3")])
        estado, prob, _ = P.decidir_g2({"B": b}, {"B": P.politica_indice(b)}, self.C)
        self.assertEqual(estado, "FAILED")
        self.assertTrue(any("missing" in p for p in prob))


class TestGlobal(unittest.TestCase):
    def g(self, p, e):
        return dict(puerta=p, estado=e)

    def test_C09(self):
        todas = [self.g(p, "INFORMATIVE" if p == "G7" else "PASSED") for p in P.PUERTAS_OBLIGATORIAS]
        self.assertEqual(P.decidir_global(todas, False, True)[0], "CONFORMING_FOR_SCOPE")
        self.assertEqual(P.decidir_global(todas[:3], False, True)[0], "INCOMPLETE")
        self.assertEqual(P.decidir_global(todas, True, True)[0], "NOT_CERTIFIED")
        self.assertEqual(P.decidir_global(todas, False, False)[0], "NOT_CERTIFIED")
        mal = [self.g(g["puerta"], "FAILED") if g["puerta"] == "G4" else g for g in todas]
        self.assertEqual(P.decidir_global(mal, False, True)[0], "NON_CONFORMING")
        self.assertEqual(P.decidir_global(todas + [self.g("G1", "PASSED")], False, True)[0], "NOT_CERTIFIED")


# ============================================================================ second review (V12-01..06)
from unittest import mock


class TestV12(unittest.TestCase):
    def test_V12_01_comparador_ausentes(self):
        a = pd.Series([np.nan, np.nan, 1.0, "True", "abc", 2.0, None, "1.0"], dtype=object)
        b = pd.Series([np.nan, 3.0, 1.0 + 1e-12, True, "abc", 2.5, "", 1], dtype=object)
        d = P.diferencias_columna(a, b, 1e-9).tolist()
        self.assertEqual(d, [False, True, False, False, False, True, False, False])

    def test_V12_01_texto_distinto(self):
        self.assertTrue(P.diferencias_columna(pd.Series(["Z1"]), pd.Series(["Z2"]), 1e-9).iloc[0])

    def test_V12_02_g5_cobertura_minima_no_aprueba(self):
        crit = {"G5_convergencia": dict(
            carpetas={"x": "x", "y": "y"}, reles=["R1", "R2"], prefalla_tol_pct=0.1, dfasor_max_pct=1,
            dZ_rms_max_pct=1, dZ_max_max_pct=2, banda_frontera_pct_alcance=2, ventana_ciclos=[2, 5],
            comparaciones_requeridas=[dict(id="c1", a="x", b="y", caso="k", tipo="bc", dt_a_us=1.0, dt_b_us=0.5)],
            centinelas=dict(carpeta="nada", pasos=["p1", "p2"], casos=[]))}
        crit["_sha256"] = "0"
        una_fila = [dict(rele="R1", lazo="BC", evaluable=True, dfasor_max_pct=0, dZ_rms_pct_rho3=0, dZ_max_pct_rho3=0,
                         clasif_distinta_fuera_banda=0, pickup_ok=True, diag_hist_mediana_pct=0)]
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            (tmp / "x").mkdir(); (tmp / "y").mkdir()
            cfg = mock.Mock(base_pf=tmp, dataset=tmp, salida=tmp, codigo_rele=tmp)
            ns = dict(LAZOS={"bc": ["BC"]})
            with mock.patch.object(P, "cargar_definiciones", return_value=ns), \
                    mock.patch.object(P, "_leer_corrida", return_value=pd.DataFrame()), \
                    mock.patch.object(P, "prefalla_comparable", return_value=(True, {})), \
                    mock.patch.object(P, "dt_efectivo", side_effect=[1e-6, 0.5e-6]), \
                    mock.patch.object(P, "comparar_par", return_value=una_fila):
                g, C = P.g5_convergencia(cfg, crit)
        self.assertNotEqual(g["estado"], "PASSED")          # 1 of 2 relay×loop: incomplete

    def test_V12_02_dt_no_verificado(self):
        crit = {"G5_convergencia": dict(
            carpetas={"x": "x", "y": "y"}, reles=["R1"], prefalla_tol_pct=0.1, dfasor_max_pct=1,
            dZ_rms_max_pct=1, dZ_max_max_pct=2, banda_frontera_pct_alcance=2, ventana_ciclos=[2, 5],
            comparaciones_requeridas=[dict(id="c1", a="x", b="y", caso="k", tipo="bc", dt_a_us=1.0, dt_b_us=0.5)],
            centinelas=dict(carpeta="nada", pasos=["p1", "p2"], casos=[]))}
        fila = [dict(rele="R1", lazo="BC", evaluable=True, dfasor_max_pct=0, dZ_rms_pct_rho3=0, dZ_max_pct_rho3=0,
                     clasif_distinta_fuera_banda=0, pickup_ok=True, diag_hist_mediana_pct=0)]
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            (tmp / "x").mkdir(); (tmp / "y").mkdir()
            cfg = mock.Mock(base_pf=tmp, dataset=tmp, salida=tmp, codigo_rele=tmp)
            with mock.patch.object(P, "cargar_definiciones", return_value=dict(LAZOS={"bc": ["BC"]})), \
                    mock.patch.object(P, "_leer_corrida", return_value=pd.DataFrame()), \
                    mock.patch.object(P, "prefalla_comparable", return_value=(True, {})), \
                    mock.patch.object(P, "dt_efectivo", return_value=None), \
                    mock.patch.object(P, "comparar_par", return_value=fila):
                g, C = P.g5_convergencia(cfg, crit)
        self.assertNotEqual(g["estado"], "PASSED")

    def test_V12_03_g4_nan_no_aprueba(self):
        C = dict(falla_propia_linea_tol_pct_ZL=5.0, infeed_tol_pct_Z=5.0)
        A = pd.DataFrame([dict(archivo="r|a", rele="R1", estado="evaluated", err_pct_ZL=np.nan)])
        B = pd.DataFrame([dict(archivo="r|b", estado="evaluated", err_pct_Z=np.inf)])
        estado, prob, pob = P.decidir_g4(A, B, {("r|a", "R1")}, {"r|b"}, C, False)
        self.assertNotEqual(estado, "PASSED")
        self.assertEqual(pob["passed"], 0)

    def test_V12_03_g4_duplicados_e_inesperadas(self):
        C = dict(falla_propia_linea_tol_pct_ZL=5.0, infeed_tol_pct_Z=5.0)
        A = pd.DataFrame([dict(archivo="r|a", rele="R1", estado="evaluated", err_pct_ZL=0.1)] * 2 +
                         [dict(archivo="r|z", rele="R9", estado="evaluated", err_pct_ZL=0.1)])
        B = pd.DataFrame([dict(archivo="r|b", estado="evaluated", err_pct_Z=0.1)])
        self.assertEqual(P.decidir_g4(A, B, {("r|a", "R1")}, {"r|b"}, C, False)[0], "FAILED")

    def test_V12_04_informativa_no_cierra_otras(self):
        todas = [dict(puerta=p, estado="INFORMATIVE") for p in P.PUERTAS_OBLIGATORIAS]
        self.assertEqual(P.decidir_global(todas, False, True)[0], "INCOMPLETE")
        raro = [dict(puerta=p, estado="PASSED") for p in P.PUERTAS_OBLIGATORIAS]
        raro[0]["estado"] = "OK??"
        self.assertEqual(P.decidir_global(raro, False, True)[0], "NOT_CERTIFIED")

    def test_V12_05_muestra_cierra_pares(self):
        filas = []
        for i in range(6):
            for v in ("DFIG", "SYNC_EQ"):
                filas.append(dict(id=f"id{i}", variante=v, viento_n="11", familia="F1" if i < 3 else "F2",
                                  archivo=f"{v}_{i}"))
        idx = pd.DataFrame(filas)
        sel = P.seleccionar_muestra(idx, 1, set())
        g = sel.groupby(["id", "wind_speed_ms"]).variante.nunique()
        self.assertTrue((g == 2).all())

    def test_V12_06_g3_duplicados(self):
        W = pd.DataFrame([fila_ok(), fila_ok()])
        estado, info, pob, _ = P.decidir_g3(W, {("BASE", "a.csv.gz")}, C3, False)
        self.assertEqual(estado, "FAILED")
        self.assertLessEqual(pob["passed"], pob["expected"])


# ============================================================================ third review (G5: NaN and duplicates)
G5C = dict(dfasor_max_pct=1.0, dZ_rms_max_pct=1.0, dZ_max_max_pct=2.0)


def fila_g5(rele, lazo, **k):
    d = dict(rele=rele, lazo=lazo, evaluable=True, dfasor_max_pct=0.1, dZ_rms_pct_rho3=0.1, dZ_max_pct_rho3=0.2,
             clasif_distinta_fuera_banda=0, pickup_ok=True)
    d.update(k)
    return d


class TestG5Revision3(unittest.TestCase):
    ESP = {("R1", "BC"), ("R2", "BC")}

    def test_fasor_nan_no_es_cero(self):
        T = pd.DataFrame([fila_g5("R1", "BC"), fila_g5("R2", "BC", dfasor_max_pct=np.nan)])
        r = P.evaluar_comparacion(T, self.ESP, G5C, True, True)
        self.assertEqual(r["data_state"], "incomplete")
        self.assertFalse(r["compliant"])

    def test_rele_duplicado_no_rellena_faltante(self):
        T = pd.DataFrame([fila_g5("R1", "BC"), fila_g5("R1", "BC")])          # 2 rows, R2 missing
        r = P.evaluar_comparacion(T, self.ESP, G5C, True, True)
        self.assertEqual(r["data_state"], "invalid")
        self.assertFalse(r["compliant"])

    def test_rele_inesperado(self):
        T = pd.DataFrame([fila_g5("R1", "BC"), fila_g5("R9", "BC")])
        self.assertEqual(P.evaluar_comparacion(T, self.ESP, G5C, True, True)["data_state"], "invalid")

    def test_fallo_visto_domina(self):
        T = pd.DataFrame([fila_g5("R1", "BC", dZ_max_pct_rho3=19.0), fila_g5("R2", "BC", dfasor_max_pct=np.nan)])
        r = P.evaluar_comparacion(T, self.ESP, G5C, True, True)
        self.assertEqual((r["data_state"], r["compliant"]), ("ok", False))

    def test_sin_tiempos_nativos_solo_parcial(self):
        T = pd.DataFrame([fila_g5("R1", "BC"), fila_g5("R2", "BC")])
        r = P.evaluar_comparacion(T, self.ESP, G5C, True, False)
        self.assertEqual(r["data_state"], "malla_exportada")
        C = pd.DataFrame([dict(id_comp="c1", **r)])
        self.assertEqual(P.decidir_g5(C, {})[0], "PARTIAL")

    def test_completo_con_tiempos_nativos_aprueba(self):
        T = pd.DataFrame([fila_g5("R1", "BC"), fila_g5("R2", "BC")])
        r = P.evaluar_comparacion(T, self.ESP, G5C, True, True)
        self.assertEqual((r["data_state"], r["compliant"]), ("ok", True))
        self.assertEqual(P.decidir_g5(pd.DataFrame([dict(id_comp="c1", **r)]), {})[0], "PASSED")

    def test_dt_no_verificado_incompleto(self):
        T = pd.DataFrame([fila_g5("R1", "BC"), fila_g5("R2", "BC")])
        self.assertEqual(P.evaluar_comparacion(T, self.ESP, G5C, False, True)["data_state"], "incomplete")


# ============================================================================ G10 (events and measurement)
C10 = dict(a_residuo_max_frac=0.2, a_perdidas_min_frac=-0.02, b_tol_frac_linea=0.03)


class TestG10(unittest.TestCase):
    def A(self, res=0.001, perd=0.005):
        return pd.DataFrame([dict(red="B", archivo="x", linea="8-9", estado="evaluated", residuo_frac=res,
                                  perdidas_frac=perd)])

    def B(self, err=0.001, archivo="x", ventana="falla"):
        return pd.DataFrame([dict(red="B", archivo=archivo, ventana=ventana, estado="evaluated", err_frac=err)])

    def test_signo_invertido_falla(self):           # residual ~2 = current of one end with the sign changed
        self.assertEqual(P.decidir_g10(self.A(res=1.98), self.B(), {("B", "x", "falla")}, C10, False)[0], "FAILED")

    def test_perdidas_negativas_falla(self):
        self.assertEqual(P.decidir_g10(self.A(perd=-0.5), self.B(), {("B", "x", "falla")}, C10, False)[0], "FAILED")

    def test_ubicacion_equivocada_falla(self):
        self.assertEqual(P.decidir_g10(self.A(), self.B(err=0.4), {("B", "x", "falla")}, C10, False)[0], "FAILED")

    def test_localizacion_nan_no_aprueba(self):
        self.assertNotEqual(P.decidir_g10(self.A(), self.B(err=np.nan), {("B", "x", "falla")}, C10, False)[0],
                            "PASSED")

    def test_falta_localizacion_parcial(self):
        e = {("B", "x", "falla"), ("B", "y", "falla")}
        self.assertEqual(P.decidir_g10(self.A(), self.B(), e, C10, False)[0], "PARTIAL")

    def test_correcto_aprueba(self):
        self.assertEqual(P.decidir_g10(self.A(), self.B(), {("B", "x", "falla")}, C10, False)[0], "PASSED")

    def test_localizacion_dos_extremos_sintetica(self):
        # bolted fault at 30 % of a line, sources at both ends: the method must recover m
        z = 5 + 40j
        m = 0.3
        Is, Ir = 2.0 * np.exp(-1j * 1.2), 1.3 * np.exp(-1j * 0.9)
        Vf = 0.0
        Vs, Vr = Vf + m * z * Is, Vf + (1 - m) * z * Ir
        me = ((Vs - Vr + z * Ir) / (z * (Is + Ir))).real
        self.assertAlmostEqual(me, m, places=12)


class TestG5Centinelas(unittest.TestCase):
    def test_v16_pares_y_pasos(self):
        crit = json.loads(__import__("pathlib").Path("verification_criteria.json").read_text(encoding="utf-8"))
        g5 = crit.get("G5_convergence", crit.get("G5_convergencia", {}))
        cen = g5.get("sentinels", g5.get("centinelas", {}))
        r = P.comparaciones_centinela(cen)
        self.assertEqual(len(r), 22)
        self.assertEqual(len({x["id"] for x in r}), 22)
        d = {x["id"]: x for x in r}
        x = d["centinela:F2_L89_10_bc_R0p01__SYNC_EQ_v11:paso_2-paso_4"]
        self.assertEqual((x["dt_a_us"], x["dt_b_us"]), (39.0625, 19.53125))

    def test_formato_viejo_un_par(self):
        r = P.comparaciones_centinela(dict(pasos=["paso_1", "paso_2"], casos=[dict(id="c", tipo="bc")]))
        self.assertEqual([(x["a"], x["b"], x["dt_a_us"]) for x in r], [("campana_paso_1", "campana_paso_2", 78.125)])

    def test_anclas_siguen_requeridas(self):          # v1.6 does not remove comparisons
        v15 = json.loads(__import__("pathlib").Path("criteria_history/criterios_certificacion_v1.5.json").read_text(encoding="utf-8"))["G5_convergencia"]
        v16 = json.loads(__import__("pathlib").Path("criteria_history/criterios_certificacion_v1.6.json").read_text(encoding="utf-8"))["G5_convergencia"]
        self.assertEqual(v15["comparaciones_requeridas"], v16["comparaciones_requeridas"])
        for k in ("dfasor_max_pct", "dZ_rms_max_pct", "dZ_max_max_pct", "banda_frontera_pct_alcance", "prefalla_tol_pct"):
            self.assertEqual(v15[k], v16[k])


VU = P.VU


class TestValidacionUtil(unittest.TestCase):
    A_ = np.exp(2j * np.pi / 3)

    def corrientes(self, tipo):
        f = {"a": 0, "b": 1, "c": 2}
        v = [0j, 0j, 0j]
        if tipo == "abcg":
            return 5, 5 * self.A_ ** 2, 5 * self.A_
        fas = tipo.replace("g", "")
        if len(fas) == 1:
            v[f[fas]] = 5 * np.exp(-1.2j)
        else:
            i, j = f[fas[0]], f[fas[1]]
            v[i], v[j] = 5, -5
            if tipo.endswith("g"):
                v[j] = -2.5 + 3j
        return tuple(x + 0.01 for x in v)           # small measurement residual

    def test_clasifica_los_diez_tipos(self):
        for t in ("ag", "bg", "cg", "ab", "bc", "ac", "abg", "bcg", "acg", "abcg"):
            self.assertEqual(VU.tipo_comparable(VU.clasificar_falla(*self.corrientes(t))), VU.tipo_comparable(t), t)

    def test_sin_corriente(self):
        self.assertEqual(VU.clasificar_falla(0.001, 0.002, 0.0), "sin_corriente")
        self.assertEqual(VU.clasificar_falla(None, 1, 1), "sin_datos")

    def test_filas_nativas(self):
        tn = [k * 1e-5 for k in range(100)]
        self.assertEqual(VU.filas_nativas(tn, [2e-5, 5.00000001e-5, 2.5e-5], 1e-7), [2, 5, None])

    def esperado(self):
        return VU.esperado_evento("bc", 0.01, 0.31, 0.43, 50.0)

    def leidos(self, **k):
        sc = dict(p_target="L", time=0.31, i_shc=1, R_f=0.01, X_f=0.0, i_p2psc=1, fshcloc=50.0, ishclne=1)
        sc.update(k)
        return sc, dict(p_target="L", time=0.43, i_shc=4)

    def test_evento_correcto(self):
        self.assertEqual(VU.comparar_evento(self.esperado(), *self.leidos(), "L"), [])

    def test_evento_fase_equivocada(self):
        self.assertTrue(VU.comparar_evento(self.esperado(), *self.leidos(i_p2psc=0), "L"))

    def test_evento_fase_no_legible(self):
        self.assertTrue(VU.comparar_evento(self.esperado(), *self.leidos(i_p2psc=None), "L"))

    def test_evento_ubicacion_equivocada(self):
        self.assertTrue(VU.comparar_evento(self.esperado(), *self.leidos(fshcloc=10.0), "L"))

    def test_evento_otro_destino(self):
        self.assertTrue(VU.comparar_evento(self.esperado(), *self.leidos(), "OTRA"))

    def test_cuantizar(self):
        self.assertAlmostEqual(VU.cuantizar(0.30507, 0.0, 7.8125e-5), 3905 * 7.8125e-5, places=15)


class TestG11(unittest.TestCase):
    C = dict(plan=dict(variantes=["DFIG_v11"], ubicaciones=["loc5"], tipos=["ag", "bc"],
                       sin_parque=dict(ubicaciones=["loc1"], tipos=["ag"])),
             b_sin_corriente_esperada=[["NO_FARM", "loc1"]])

    def F(self, **k):
        filas = [dict(caso="F1_loc5_ag_R0p01", ctx="DFIG_v11", a_ok=True, b_ok=True, c_ok=True, d_ok=True),
                 dict(caso="F1_loc5_bc_R0p01", ctx="DFIG_v11", a_ok=True, b_ok=True, c_ok=True, d_ok=None),
                 dict(caso="F1_loc1_ag_R0p01", ctx="NO_FARM", a_ok=True, b_ok=True, c_ok=True, d_ok=None)]
        for i, (c, v) in k.items():
            filas[int(i[1:])][c] = v
        return pd.DataFrame(filas)

    def esp(self):
        return P.esperados_g11(self.C)

    def test_poblacion(self):
        self.assertEqual(len(self.esp()), 3)

    def test_aprueba(self):
        self.assertEqual(P.decidir_g11(self.F(), self.esp())[0], "PASSED")

    def test_sin_datos_pendiente(self):
        self.assertEqual(P.decidir_g11(None, self.esp())[0], "PENDING")

    def test_un_fallo_de_cada_tipo(self):
        for col in ("a_ok", "b_ok", "c_ok"):
            self.assertEqual(P.decidir_g11(self.F(f0=(col, False)), self.esp())[0], "FAILED", col)

    def test_lazos_son_diagnostico_v18(self):
        self.assertEqual(P.decidir_g11(self.F(f0=("d_ok", False)), self.esp())[0], "PASSED")

    def test_falta_un_caso_parcial(self):
        self.assertEqual(P.decidir_g11(self.F().iloc[:2], self.esp())[0], "PARTIAL")

    def test_duplicado_falla(self):
        F = self.F()
        self.assertEqual(P.decidir_g11(pd.concat([F, F.iloc[:1]]), self.esp())[0], "FAILED")

    def test_sin_parque_loc1_espera_sin_corriente(self):
        self.assertEqual(P.tipo_esperado_g11(self.C, "NO_FARM", "F1_loc1_ag_R0p01", "ag"), "sin_corriente")
        self.assertEqual(P.tipo_esperado_g11(self.C, "NO_FARM", "F1_loc3_ag_R0p01", "ag"), "ag")
        self.assertEqual(P.tipo_esperado_g11(self.C, "DFIG", "F1_loc1_abcg_R0p01", "abcg"), "abc")

    def test_reproduccion(self):
        A = pd.DataFrame(dict(t_ciclos=[0.0, 0.5, 1.0], x=[1.0, 2.0, np.nan], y=[0.0, 10.0, 5.0]))
        self.assertEqual(P.reproduccion_g11(A, A.copy(), ["y"])[0], 0.0)
        B = A.copy()
        B.loc[1, "y"] = 10.5
        self.assertAlmostEqual(P.reproduccion_g11(A, B, ["y"])[0], 0.05)
        B = A.copy()
        B.loc[2, "x"] = 1.0
        self.assertEqual(P.reproduccion_g11(A, B, ["y"])[0], np.inf)
        self.assertEqual(P.reproduccion_g11(A, A.iloc[:2], ["y"])[0], np.inf)

    def test_reproduccion_sin_senales_no_aprueba(self):     # counterexample of the review of 24-Oct (06:09)
        A = pd.DataFrame(dict(t_ciclos=[0.0, 0.5], t_s=[0.1, 0.2], Va=[1.0, 2.0], Ia=[0.1, 0.2]))
        tcol = "t_cycles" if "t_cycles" in A.columns else "t_ciclos"
        B = A[[tcol, "t_s"]].copy()
        self.assertEqual(P.reproduccion_g11(A, B, ["Va", "Ia"])[0], np.inf)

    def test_reproduccion_requerido_no_finito(self):
        A = pd.DataFrame(dict(t_ciclos=[0.0, 0.5], Va=[1.0, np.nan]))
        self.assertEqual(P.reproduccion_g11(A, A.copy(), ["Va"])[0], np.inf)

    def test_reproduccion_malla_distinta(self):
        A = pd.DataFrame(dict(t_ciclos=[0.0, 0.5], Va=[1.0, 2.0]))
        B = A.assign(t_ciclos=[0.0, 0.6])
        self.assertEqual(P.reproduccion_g11(A, B, ["Va"])[0], np.inf)


class TestV18(unittest.TestCase):
    def D(self, t):
        return pd.DataFrame(dict(t_ciclos=[0.0, 0.5, 1.0], t_efectivo_s=t))

    def test_tiempos_efectivos_iguales(self):
        self.assertTrue(P.tiempos_efectivos_iguales(self.D([0.1, 0.2, 0.3]), self.D([0.1, 0.2, 0.3]))[0])

    def test_tiempos_efectivos_distintos(self):           # temporal error mixed with the step error: not compared
        self.assertFalse(P.tiempos_efectivos_iguales(self.D([0.1, 0.2, 0.3]), self.D([0.1, 0.2000138, 0.3]))[0])

    def test_sin_tiempo_efectivo(self):
        self.assertFalse(P.tiempos_efectivos_iguales(self.D([0.1, 0.2, 0.3]).drop(columns="t_efectivo_s"),
                                                     self.D([0.1, 0.2, 0.3]))[0])

    def test_residuo_kcl(self):
        a = {"a": 1 + 0j, "b": 1j, "c": -1 + 0j}
        b = {"a": -1 + 0j, "b": -1j, "c": 1 + 0j}
        self.assertAlmostEqual(VU.residuo_kcl([a, b]), 0.0)
        self.assertAlmostEqual(VU.residuo_kcl([a, a]), 2.0)                       # an inverted sign
        self.assertAlmostEqual(VU.residuo_kcl([a]), 1.0)                          # a missing element
        cero = {"a": 1e-6 + 0j, "b": 0j, "c": 0j}
        self.assertEqual(VU.residuo_kcl([cero]), 0.0)                             # isolated bus, no current
        self.assertEqual(VU.residuo_kcl([{"a": complex("nan"), "b": 0j, "c": 0j}]), float("inf"))

    def test_filas_muestra(self):
        f = VU.filas_muestra(10000, 4000, 6000)
        self.assertLessEqual(len(f), 500)
        self.assertIn(0, f)
        self.assertIn(9999, f)

    def test_versiones_coinciden(self):
        import pathlib
        crit = json.loads(pathlib.Path("verification_criteria.json").read_text(encoding="utf-8"))
        self.assertEqual(P.VERSION, crit["version"])        # the validation generator carries its own version

    def test_g10b_espera_iniciadores_f3(self):            # accounting corrected in v1.9
        class NS(dict):
            pass
        ns = {"falla_de": lambda a, b, c: ("lin", "4-5", 0.5) if a else None,
              "falla_de_txt": lambda t: ("lin", "4-5", 0.5) if t else None}
        idx = pd.DataFrame([dict(archivo="f3.csv", clase="no_fault", familia="F3_SWING", osc_inicio="Line 4-5@50%",
                                 falla_linea_barra=None, falla_pct=None, falla_pct_desde=None),
                            dict(archivo="f1.csv", clase="falla", familia="F1_FAULT", osc_inicio=None,
                                 falla_linea_barra="Line 4-5", falla_pct=50, falla_pct_desde="Bus 4")])
        self.assertEqual(P.esperados_g10b(ns, {"BASE": idx}),
                         {("BASE", "f3.csv", "fault_initiator"), ("BASE", "f1.csv", "fault")})

    def test_v18_no_cambia_umbrales(self):
        import pathlib
        v17 = json.loads(pathlib.Path("criteria_history/criterios_certificacion_v1.7.json").read_text(encoding="utf-8"))
        v18_ = json.loads(pathlib.Path("criteria_history/criterios_certificacion_v1.8.json").read_text(encoding="utf-8"))
        v110 = json.loads(pathlib.Path("criteria_history/criterios_certificacion_v1.10.json").read_text(encoding="utf-8"))
        v20 = json.loads(pathlib.Path("verification_criteria.json").read_text(encoding="utf-8"))
        for g in ("G3_sanidad", "G4_respuesta_conocida", "G5_convergencia", "G6_pares", "G10_eventos_y_medida",
                  "G11_resimulacion_eventos"):
            self.assertEqual(v18_[g], v110[g], g)                # v1.10 only corrects code
        for k in ("dfasor_max_pct", "dZ_rms_max_pct", "dZ_max_max_pct", "banda_frontera_pct_alcance",
                  "prefalla_tol_pct", "comparaciones_requeridas", "centinelas", "cota_interp_max_rel"):
            self.assertEqual(v17["G5_convergencia"][k], v110["G5_convergencia"][k])
        for k in ("c_repro_tol_rel", "plan", "b_sin_corriente_esperada"):
            self.assertEqual(v17["G11_resimulacion_eventos"][k], v110["G11_resimulacion_eventos"][k])
        km = v20.get("key_map", {})
        for old_k, new_k in km.items():
            if "." in old_k and "." in new_k:
                sec, k = old_k.split(".", 1)
                new_sec, new_f = new_k.split(".", 1)
                if sec in v110 and k in v110[sec] and new_sec in v20 and new_f in v20[new_sec]:
                    old_v = v110[sec][k]
                    new_v = v20[new_sec][new_f]
                    if isinstance(old_v, (int, float)):
                        self.assertEqual(old_v, new_v, f"Threshold mismatch on {new_k}")

class TestG5EvidenciaTemporal(unittest.TestCase):
    def test_nativo(self):
        self.assertTrue(P.evidencia_temporal(True, None, True, 1e-3)[0])

    def test_referencia_debe_ser_nativa(self):
        self.assertFalse(P.evidencia_temporal(False, 1e-6, True, 1e-3)[0])

    def test_interpolado_con_estimador_bajo(self):
        self.assertTrue(P.evidencia_temporal(False, 2e-4, False, 1e-3)[0])

    def test_interpolado_estimador_alto_o_ausente(self):
        self.assertFalse(P.evidencia_temporal(False, 2e-3, False, 1e-3)[0])
        self.assertFalse(P.evidencia_temporal(False, None, False, 1e-3)[0])
        self.assertFalse(P.evidencia_temporal(False, float("nan"), False, 1e-3)[0])
        self.assertFalse(P.evidencia_temporal(False, 1e-4, False, None)[0])

    def test_estimador_leido_de_archivo(self):
        import tempfile, pathlib
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "interpolation_bound.jsonl").write_text(
            json.dumps({"caso": "x", "cota_por_canal": {"V_a": 1e-4, "I_a": 3e-4}}) + "\n" +
            json.dumps({"caso": "y", "cota_por_canal": {"V_a": 1.0}}) + "\n", encoding="utf-8")
        self.assertAlmostEqual(P.cota_interpolacion(d, "x"), 3e-4)
        self.assertIsNone(P.cota_interpolacion(d, "z"))


if __name__ == "__main__":
    unittest.main()
