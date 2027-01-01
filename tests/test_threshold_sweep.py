import sys
import unittest
import tempfile
from pathlib import Path
from zipfile import ZipFile
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from threshold_sweep import FILES, tables, overlap, sweep
from threshold_sweep import select_candidates


def fixture():
    rng = np.random.default_rng(5)
    x = pd.DataFrame({"stop_id": [f"{i:05}" for i in range(600)],
                      "일평균 승차": rng.uniform(1,20,600), "일평균 운행": rng.uniform(1,8,600)})
    x["회당 승차"] = x["일평균 승차"]/x["일평균 운행"]
    x["bus_operation_count"] = x["일평균 운행"] * 365
    full = select_candidates(x)
    return full, full[full["충족 기준 수"] >= 2]


class TestThreshold(unittest.TestCase):
    def test_grid_and_inclusion(self):
        x, ref = fixture()
        result = sweep(x, ref.stop_id, official=False)
        rows = result["scenarios"]
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[4]["two_plus"]["jaccard"], 1)
        self.assertEqual(rows[-1]["two_plus"]["dropped"], 0)
        self.assertEqual(result["all_nine_candidates"], rows[0]["two_plus"]["n"])

    def test_reference_mismatch(self):
        x, ref = fixture()
        with self.assertRaises(ValueError):
            sweep(x, ref.stop_id.iloc[1:], official=False)
        with self.assertRaises(ValueError):
            sweep(x, ref.stop_id)

    def test_empty_union(self):
        self.assertIsNone(overlap(set(), set())["jaccard"])

    def test_zip_stream(self):
        with tempfile.TemporaryDirectory() as d:
            archive = Path(d) / "test.zip"
            with ZipFile(archive, "w") as z:
                for name, df in zip(FILES, fixture()):
                    z.writestr("output/"+name, df.to_csv(index=False))
            x, y = tables(archive)
            self.assertEqual(x.stop_id.iloc[0], "00000")
            self.assertTrue(sweep(x, y.stop_id, official=False)["baseline_verified"])
