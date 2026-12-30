from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from src.analysis import (annual, evaluate, jaccard, living_means, prepare,
                          save_results, select_candidates)


class AnalysisTests(unittest.TestCase):
    def test_calendar_days_and_zero_operations(self):
        sample = pd.DataFrame({
            "stop_id": ["s", "s", "t"], "gu_name": ["g"] * 3,
            "year_month": [202501, 202502, 202502],
            "boarding_count": [31, 56, 0], "bus_operation_count": [1, 8, 0],
        })
        result = annual(sample).set_index("stop_id")
        self.assertAlmostEqual(result.loc["s", "일평균 승차"], 87 / 59)
        self.assertAlmostEqual(result.loc["s", "회당 승차"], 87 / 9)
        self.assertTrue(np.isnan(result.loc["t", "회당 승차"]))
        self.assertEqual(len(select_candidates(result)), 1)

    def test_constant_distribution(self):
        x = pd.DataFrame({"일평균 승차": [3, 3], "일평균 운행": [1, 1],
                          "회당 승차": [3, 3], "bus_operation_count": [1, 1]})
        result = select_candidates(x)
        self.assertTrue(result["C안 점수"].eq(0).all())
        self.assertTrue(result["충족 기준 수"].eq(3).all())

    def test_cv_threshold(self):
        sample = pd.DataFrame({
            "stop_id": ["s"] * 6, "gu_name": ["g"] * 6,
            "year_month": list(range(202501, 202507)),
            "boarding_count": list(range(1, 7)), "bus_operation_count": [1] * 6,
        })
        self.assertTrue(evaluate(sample.iloc[:5])[2].CV.isna().all())
        self.assertAlmostEqual(evaluate(sample)[2].CV.iloc[0], np.std(range(1, 7), ddof=1) / 3.5)

    def test_monthly_dedup_and_separate_totals(self):
        rows = []
        for month in range(202501, 202513):
            for hour in [23, 0, 1, 2, 3, 4]:
                rows.append((month, hour, "r", "s", "g", 2, 0, int(hour != 0)))
        rows.append(rows[0])
        frame = pd.DataFrame(rows, columns=["year_month", "hour", "route_id", "stop_id",
                                            "gu_name", "boarding_count", "alighting_count",
                                            "bus_operation_count"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.parquet"
            frame.to_parquet(path)
            monthly, totals, audit = prepare(path)
            self.assertEqual(audit.tolist(), [73, 1, 12])
            self.assertEqual(totals.boarding_count.sum(), 144)
            self.assertEqual(monthly.boarding_count.sum(), 120)
            frame.loc[0, "boarding_count"] = -1
            frame.to_parquet(path)
            with self.assertRaises(ValueError):
                prepare(path)


    def test_mapping_before_ratio_exclusions(self):
        rows = [(m, h, "r", "s", "g", 2, 0, 1)
                for m in range(202501, 202513) for h in [23, 0, 1, 2, 3, 4]]
        frame = pd.DataFrame(rows, columns=["year_month", "hour", "route_id", "stop_id",
                                            "gu_name", "boarding_count", "alighting_count",
                                            "bus_operation_count"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.parquet"
            for i, expected in [(0, "여러 자치구"), (6, "이전 월")]:
                with self.subTest(row=i):
                    bad = frame.copy()
                    bad.loc[i, ["gu_name", "bus_operation_count"]] = ["other", 0]
                    if i == 6:
                        bad.loc[6:11, "gu_name"] = "other"
                    bad.to_parquet(path)
                    with self.assertRaisesRegex(ValueError, expected):
                        prepare(path)

    def test_living_population_validation(self):
        frame = pd.DataFrame({"hour": [23, 0], "gu_name": ["g", "g"],
                              "average_living_population": [100., 200.]})
        self.assertEqual(living_means(frame, ["g"]).loc["g"], 150)
        for value in [np.nan, 0, -1, np.inf]:
            with self.subTest(value=value):
                bad = frame.copy()
                bad.loc[0, "average_living_population"] = value
                with self.assertRaisesRegex(ValueError, "생활인구"):
                    living_means(bad, ["g"])
        with self.assertRaisesRegex(ValueError, "자료가 없는 자치구"):
            living_means(frame, ["missing"])
        with self.assertRaisesRegex(ValueError, "필수 열 누락"):
            living_means(frame.drop(columns="hour"), ["g"])

    def test_empty_jaccard(self):
        self.assertTrue(np.isnan(jaccard(set(), set())))
        self.assertEqual(jaccard({"a"}, set()), 0)
        self.assertEqual(jaccard({"a", "b"}, {"b", "c"}), 1 / 3)

    def test_csv_outputs(self):
        selected = pd.DataFrame({"stop_id": ["0001"], "gu_name": ["강북구"]})
        ranks = pd.DataFrame({"0.3": [1]}, index=["강북구"])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "results"
            save_results(selected, ranks, folder)
            saved = pd.read_csv(folder / "candidates.csv", dtype={"stop_id": str})
            pd.testing.assert_frame_equal(saved, selected)
            table = pd.read_csv(folder / "district_ranks.csv", index_col="gu_name")
            pd.testing.assert_frame_equal(table, ranks.rename_axis("gu_name"))
            save_results(selected.iloc[:0], ranks, folder)
            self.assertTrue(pd.read_csv(folder / "candidates.csv").empty)


if __name__ == "__main__":
    unittest.main()
