"""Unit tests for pipeline/labels.py: vocabulary consistency, aliases and normalization."""
import json
import tempfile
import unittest
from pathlib import Path
import pandas as pd
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "pipeline"))
import labels


class TestLabels(unittest.TestCase):
    def test_vocabulary_consistency(self):
        """labels.py tables must be generated from tools/vocabulary.json."""
        vocab_path = REPO_ROOT / "tools" / "vocabulary.json"
        V = json.loads(vocab_path.read_text(encoding="utf-8"))
        for sec in ("folders", "networks", "variants", "families", "files"):
            for es, en in V[sec].items():
                if es != en:
                    self.assertEqual(labels.EN.get(es), en, f"Mismatch in {sec} for {es}")
                    self.assertEqual(labels.ES.get(en), es, f"Reverse mismatch in {sec} for {en}")

    def test_bidirectional_aliases(self):
        """Common data labels map back and forth."""
        cases = [
            ("matriz_z3_ninebus", "campaign_base"),
            ("SIN_PARQUE", "NO_FARM"),
            ("F1_FALLA", "F1_FAULT"),
            ("indice_matriz.csv", "case_index.csv"),
            ("APROBADA", "PASSED"),
            ("RED_DEBIL", "WEAK_GRID"),
            ("DESPLAZA", "G1_DISPLACED"),
        ]
        for es, en in cases:
            self.assertEqual(labels.EN[es], en)
            self.assertEqual(labels.ES[en], es)

    def test_waveform_time_column(self):
        df_old = pd.DataFrame({"t_ciclos": [0.0, 1.0], "val": [1, 2]})
        df_new = pd.DataFrame({"t_cycles": [0.0, 1.0], "val": [1, 2]})
        self.assertEqual(labels.waveform_time_column(df_old), "t_ciclos")
        self.assertEqual(labels.waveform_time_column(df_new), "t_cycles")
        with self.assertRaises(KeyError):
            labels.waveform_time_column(pd.DataFrame({"t": [1]}))

    def test_find_new_and_alias(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Create old name
            old_file = tmp / "indice_matriz.csv"
            old_file.write_text("dummy", encoding="utf-8")
            self.assertEqual(labels.find(tmp, "case_index.csv", "indice_matriz.csv"), old_file)
            self.assertEqual(labels.find(tmp, "case_index.csv"), old_file)

            # Now create new name; it should be preferred
            new_file = tmp / "case_index.csv"
            new_file.write_text("new", encoding="utf-8")
            self.assertEqual(labels.find(tmp, "case_index.csv"), new_file)

    def test_read_index_equivalence(self):
        """read_index returns identical tables whether reading Spanish or English files."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            old_csv = tmp / "indice_matriz.csv"
            old_csv.write_text(
                "id,variante,familia,clase,estres,viento_ms,archivo\n"
                "F1_loc5_bc,SIN_PARQUE,F1_FALLA,falla,carga,8.0,matriz_z3_ninebus/F1.csv.gz\n",
                encoding="utf-8"
            )
            df_from_old = labels.read_index(tmp)

            # Write new style
            new_tmp = tmp / "new"
            new_tmp.mkdir()
            new_csv = new_tmp / "case_index.csv"
            new_csv.write_text(
                "case_id,source_variant,family,event_class,stress,wind_speed_ms,file\n"
                "F1_loc5_bc,NO_FARM,F1_FAULT,fault,load,8.0,campaign_base/F1.csv.gz\n",
                encoding="utf-8"
            )
            df_from_new = labels.read_index(new_tmp)

            pd.testing.assert_frame_equal(df_from_old, df_from_new)


if __name__ == "__main__":
    unittest.main()
