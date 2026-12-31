"""Join a replaceable common-data file to the stable gu population reference.

Required common-data columns by default:
year_month, hour, stop_id, x_coordinate, y_coordinate,
boarding_count, alighting_count, bus_operation_count.

Use --help to map different column names when a new common-data file arrives.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
import pyproj
import shapefile


PROJECT = Path.cwd()
BOUNDARY_SHP = PROJECT / "자치구_경계데이터" / "data" / "raw" / "bnd_sigungu_00_2025_2Q.shp"
REFERENCE = PROJECT / "공통데이터" / "data" / "reference" / "자치구_생활인구_월_시간대_기준_2025.parquet"
OUT = PROJECT / "공통데이터" / "data" / "processed"
TRANSFORMER = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)


def point_in_ring(x: float, y: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    for index in range(len(ring)):
        x1, y1 = ring[index - 1]
        x2, y2 = ring[index]
        crosses = (y1 > y) != (y2 > y)
        if crosses and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def load_shapes() -> list[dict]:
    reader = shapefile.Reader(str(BOUNDARY_SHP), encoding="utf-8")
    fields = [field[0] for field in reader.fields[1:]]
    shapes = []
    for record, shape in zip(reader.records(), reader.shapes()):
        row = dict(zip(fields, record))
        if not str(row["SIGUNGU_CD"]).startswith("11"):
            continue
        split_points = list(shape.parts) + [len(shape.points)]
        rings = [shape.points[split_points[i] : split_points[i + 1]] for i in range(len(split_points) - 1)]
        xs, ys = zip(*shape.points)
        shapes.append({"gu_name": row["SIGUNGU_NM"], "rings": rings, "bbox": (min(xs), min(ys), max(xs), max(ys))})
    return shapes


def find_gu(longitude: float, latitude: float, shapes: list[dict]) -> str | None:
    x, y = TRANSFORMER.transform(longitude, latitude)
    for area in shapes:
        min_x, min_y, max_x, max_y = area["bbox"]
        if min_x <= x <= max_x and min_y <= y <= max_y:
            if sum(point_in_ring(x, y, ring) for ring in area["rings"]) % 2 == 1:
                return area["gu_name"]
    return None


def read_common(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".parquet":
        return pd.read_parquet(path)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    raise ValueError("공통 데이터는 CSV 또는 Parquet 파일이어야 합니다.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="공통 데이터를 자치구 생활인구 기준 테이블에 결합합니다.")
    parser.add_argument("common_file", type=Path, help="새 공통 데이터 CSV 또는 Parquet 경로")
    parser.add_argument("--year-month", default="year_month")
    parser.add_argument("--hour", default="hour")
    parser.add_argument("--stop-id", default="stop_id")
    parser.add_argument("--longitude", default="x_coordinate")
    parser.add_argument("--latitude", default="y_coordinate")
    parser.add_argument("--boarding", default="boarding_count")
    parser.add_argument("--alighting", default="alighting_count")
    parser.add_argument("--operation", default="bus_operation_count")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    common = read_common(args.common_file)
    required = [args.year_month, args.hour, args.stop_id, args.longitude, args.latitude, args.boarding, args.alighting, args.operation]
    missing = [column for column in required if column not in common.columns]
    if missing:
        raise ValueError(f"공통 데이터에 없는 필수 컬럼: {missing}")

    common = common.rename(columns={
        args.year_month: "year_month", args.hour: "hour", args.stop_id: "stop_id",
        args.longitude: "longitude", args.latitude: "latitude", args.boarding: "boarding_count",
        args.alighting: "alighting_count", args.operation: "bus_operation_count",
    })
    common["year_month"] = pd.to_numeric(common["year_month"], errors="raise").astype("int64")
    common["hour"] = pd.to_numeric(common["hour"], errors="raise").astype("int64")
    common["stop_id"] = common["stop_id"].astype("string")
    common["longitude"] = pd.to_numeric(common["longitude"], errors="coerce")
    common["latitude"] = pd.to_numeric(common["latitude"], errors="coerce")
    for column in ["boarding_count", "alighting_count", "bus_operation_count"]:
        common[column] = pd.to_numeric(common[column], errors="coerce")
    stops = common[["stop_id", "longitude", "latitude"]].drop_duplicates("stop_id").dropna()
    shapes = load_shapes()
    stops["gu_name"] = [find_gu(lon, lat, shapes) for lon, lat in stops[["longitude", "latitude"]].itertuples(index=False, name=None)]
    common = common.merge(stops[["stop_id", "gu_name"]], on="stop_id", how="left", validate="many_to_one")
    common = common.loc[common["gu_name"].notna()].copy()

    common_gu = (
        common.groupby(["year_month", "hour", "gu_name"], as_index=False)
        .agg(
            boarding_count=("boarding_count", "sum"),
            alighting_count=("alighting_count", "sum"),
            bus_operation_count=("bus_operation_count", "sum"),
            common_record_count=("stop_id", "size"),
        )
    )
    reference = pd.read_parquet(REFERENCE)
    result = reference.merge(common_gu, on=["year_month", "hour", "gu_name"], how="left", validate="one_to_one")
    OUT.mkdir(parents=True, exist_ok=True)
    result.to_parquet(OUT / "공통데이터_생활인구_자치구_월_시간대_결합.parquet", index=False)
    result.to_csv(OUT / "공통데이터_생활인구_자치구_월_시간대_결합.csv", index=False, encoding="utf-8-sig")
    print(f"완료: 공통 데이터 {len(common):,}행, 결합 결과 {len(result):,}행")


if __name__ == "__main__":
    main()
