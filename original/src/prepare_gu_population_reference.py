"""Prepare the stable gu-level living-population reference table.

This script intentionally does not read the common bus data. Re-run it only
when the living-population or boundary source itself changes.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import shapefile


PROJECT = Path.cwd()
LIVING_CSV = PROJECT / "생활인구[자치구]" / "data" / "processed" / "자치구_단위_생활인구_2025_전처리.csv"
BOUNDARY_SHP = PROJECT / "자치구_경계데이터" / "data" / "raw" / "bnd_sigungu_00_2025_2Q.shp"
OUT = PROJECT / "공통데이터" / "data" / "reference"


def load_boundary() -> pd.DataFrame:
    """Return the 25 Seoul gu names and boundary codes from the SHP file."""
    reader = shapefile.Reader(str(BOUNDARY_SHP), encoding="utf-8")
    fields = [field[0] for field in reader.fields[1:]]
    rows = [dict(zip(fields, record)) for record in reader.records()]
    boundary = pd.DataFrame(rows)
    boundary["boundary_sigungu_code"] = boundary["SIGUNGU_CD"].astype("string")
    boundary = boundary.loc[boundary["boundary_sigungu_code"].str.startswith("11", na=False)].copy()
    boundary = boundary.rename(columns={"SIGUNGU_NM": "gu_name"})[
        ["boundary_sigungu_code", "gu_name"]
    ].drop_duplicates()
    if len(boundary) != 25 or boundary["gu_name"].nunique() != 25:
        raise ValueError("경계 파일에서 서울 자치구 25개를 확인하지 못했습니다.")
    return boundary.sort_values("gu_name")


def prepare_reference() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    living = pd.read_csv(LIVING_CSV, encoding="utf-8-sig", low_memory=False)
    living["date"] = pd.to_datetime(living["date"])
    living["year_month"] = living["date"].dt.strftime("%Y%m").astype("int64")
    living["hour"] = pd.to_numeric(living["hour"], errors="raise").astype("int64")
    living["gu_code"] = living["gu_code"].astype("string")

    gu_dimension = living[["gu_code", "gu_name"]].drop_duplicates()
    if len(gu_dimension) != 25:
        raise ValueError("생활인구 파일의 자치구 코드·명칭이 25개인지 확인이 필요합니다.")

    boundary = load_boundary()
    gu_dimension = gu_dimension.merge(boundary, on="gu_name", how="left", validate="one_to_one")
    if gu_dimension["boundary_sigungu_code"].isna().any():
        missing = gu_dimension.loc[gu_dimension["boundary_sigungu_code"].isna(), "gu_name"].tolist()
        raise ValueError(f"경계와 연결되지 않은 자치구: {missing}")

    usable = living.loc[living["analysis_excluded"].fillna(0).eq(0)].copy()
    population = (
        usable.groupby(["year_month", "hour", "gu_code", "gu_name"], as_index=False)
        .agg(
            average_living_population=("total_living_population", "mean"),
            observed_day_count=("date", "nunique"),
            imputed_day_count=("is_imputed", "sum"),
        )
        .merge(gu_dimension, on=["gu_code", "gu_name"], how="left", validate="many_to_one")
        .sort_values(["year_month", "hour", "gu_code"])
    )

    expected = 12 * 24 * 25
    quality = pd.DataFrame(
        [
            ["gu_dimension_rows", len(gu_dimension)],
            ["population_reference_rows", len(population)],
            ["expected_12_months_x_24_hours_x_25_gus", expected],
            ["duplicate_reference_keys", population.duplicated(["year_month", "hour", "gu_code"]).sum()],
            ["missing_boundary_code", population["boundary_sigungu_code"].isna().sum()],
            ["missing_population", population["average_living_population"].isna().sum()],
        ],
        columns=["check_item", "value"],
    )
    return gu_dimension, population, quality


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    gu_dimension, population, quality = prepare_reference()
    gu_dimension.to_csv(OUT / "자치구_기준정보.csv", index=False, encoding="utf-8-sig")
    population.to_csv(OUT / "자치구_생활인구_월_시간대_기준_2025.csv", index=False, encoding="utf-8-sig")
    population.to_parquet(OUT / "자치구_생활인구_월_시간대_기준_2025.parquet", index=False)
    quality.to_csv(OUT / "자치구_생활인구_기준_품질검사.csv", index=False, encoding="utf-8-sig")
    print(f"완료: 자치구 기준 {len(gu_dimension):,}행, 생활인구 기준 {len(population):,}행")


if __name__ == "__main__":
    main()
