"""Create the first join-ready Seoul bus/living-population dataset.

Raw inputs are only read. All generated files are written below the project
``data/processed`` and ``docs`` folders.
"""

from __future__ import annotations

import csv
import os
from collections import defaultdict
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pyproj
import shapefile


PROJECT = Path.cwd()
COMMON = PROJECT / "공통데이터"
BOUNDARY = PROJECT / "자치구_경계데이터"
LIVING = PROJECT / "생활인구[자치구]"

BUS_PARQUET = COMMON / "data" / "processed" / "버스_노선_정류장_시간대_승하차_운행_2025_세로형.parquet"
LIVING_CSV = LIVING / "data" / "processed" / "자치구_단위_생활인구_2025_전처리.csv"
SIGUNGU_SHP = BOUNDARY / "data" / "raw" / "bnd_sigungu_00_2025_2Q.shp"
OUT = COMMON / "data" / "processed"
DOCS = COMMON / "docs"


def point_in_ring(x: float, y: float, ring: list[tuple[float, float]]) -> bool:
    """Even-odd point-in-ring test; adequate for assigning fixed stop points."""
    inside = False
    for i in range(len(ring)):
        x1, y1 = ring[i - 1]
        x2, y2 = ring[i]
        crosses = (y1 > y) != (y2 > y)
        if crosses and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def load_seoul_gu_shapes() -> list[dict]:
    reader = shapefile.Reader(str(SIGUNGU_SHP), encoding="utf-8")
    fields = [field[0] for field in reader.fields[1:]]
    shapes = []
    for record, shape in zip(reader.records(), reader.shapes()):
        row = dict(zip(fields, record))
        code = str(row["SIGUNGU_CD"])
        if not code.startswith("11"):
            continue
        start_points = list(shape.parts) + [len(shape.points)]
        rings = [shape.points[start_points[i] : start_points[i + 1]] for i in range(len(start_points) - 1)]
        xs, ys = zip(*shape.points)
        shapes.append(
            {
                "boundary_sigungu_code": code,
                "gu_name": row["SIGUNGU_NM"],
                "rings": rings,
                "bbox": (min(xs), min(ys), max(xs), max(ys)),
            }
        )
    if len(shapes) != 25:
        raise ValueError(f"서울 자치구 경계가 25개여야 합니다. 현재: {len(shapes)}")
    return shapes


def find_gu(x: float, y: float, shapes: list[dict]) -> dict | None:
    for area in shapes:
        min_x, min_y, max_x, max_y = area["bbox"]
        if not (min_x <= x <= max_x and min_y <= y <= max_y):
            continue
        # Even-odd rule across all rings treats interior holes correctly.
        if sum(point_in_ring(x, y, ring) for ring in area["rings"]) % 2 == 1:
            return area
    return None


def load_living_population() -> tuple[pd.DataFrame, pd.DataFrame]:
    living = pd.read_csv(LIVING_CSV, encoding="utf-8-sig", low_memory=False)
    living["date"] = pd.to_datetime(living["date"])
    living["year_month"] = living["date"].dt.strftime("%Y%m").astype(int)
    living["gu_code"] = living["gu_code"].astype(str)
    name_code = living[["gu_name", "gu_code"]].drop_duplicates()
    if name_code["gu_name"].nunique() != 25 or name_code["gu_code"].nunique() != 25:
        raise ValueError("생활인구 자치구 코드·명칭이 25개인지 확인이 필요합니다.")

    usable = living.loc[living["analysis_excluded"].fillna(0).eq(0)].copy()
    summary = (
        usable.groupby(["year_month", "hour", "gu_code", "gu_name"], as_index=False)
        .agg(
            average_living_population=("total_living_population", "mean"),
            observed_day_count=("date", "nunique"),
            imputed_day_count=("is_imputed", "sum"),
        )
        .sort_values(["year_month", "hour", "gu_code"])
    )
    return name_code, summary


def make_stop_mapping(name_code: pd.DataFrame, shapes: list[dict]) -> pd.DataFrame:
    parquet = pq.ParquetFile(BUS_PARQUET)
    stops: dict[str, tuple[float, float]] = {}
    for batch in parquet.iter_batches(batch_size=200_000, columns=["stop_id", "x_coordinate", "y_coordinate"]):
        frame = batch.to_pandas()
        for row in frame.drop_duplicates("stop_id").itertuples(index=False):
            if pd.notna(row.x_coordinate) and pd.notna(row.y_coordinate):
                stops.setdefault(str(row.stop_id), (float(row.x_coordinate), float(row.y_coordinate)))

    transformer = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
    name_to_code = name_code.set_index("gu_name")["gu_code"].to_dict()
    rows = []
    for stop_id, (longitude, latitude) in stops.items():
        x, y = transformer.transform(longitude, latitude)
        area = find_gu(x, y, shapes)
        rows.append(
            {
                "stop_id": stop_id,
                "longitude": longitude,
                "latitude": latitude,
                "boundary_sigungu_code": area["boundary_sigungu_code"] if area else pd.NA,
                "gu_code": name_to_code.get(area["gu_name"]) if area else pd.NA,
                "gu_name": area["gu_name"] if area else pd.NA,
                "mapping_status": "matched" if area else "unmatched",
                "mapping_method": "WGS84 stop point -> EPSG:5179 point-in-polygon",
            }
        )
    mapping = pd.DataFrame(rows).sort_values("stop_id")
    mapping.to_csv(OUT / "정류장_자치구_매핑_2025.csv", index=False, encoding="utf-8-sig")
    return mapping


def aggregate_bus(mapping: pd.DataFrame) -> pd.DataFrame:
    stop_to_gu = mapping.set_index("stop_id")["gu_code"].to_dict()
    stop_to_name = mapping.set_index("stop_id")["gu_name"].to_dict()
    totals: dict[tuple[int, int, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0, 0])
    parquet = pq.ParquetFile(BUS_PARQUET)
    columns = ["year_month", "hour", "stop_id", "boarding_count", "alighting_count", "bus_operation_count"]
    for batch in parquet.iter_batches(batch_size=250_000, columns=columns):
        frame = batch.to_pandas()
        frame["gu_code"] = frame["stop_id"].astype(str).map(stop_to_gu)
        frame = frame.loc[frame["gu_code"].notna()].copy()
        grouped = frame.groupby(["year_month", "hour", "gu_code"], as_index=False).agg(
            boarding_count=("boarding_count", "sum"),
            alighting_count=("alighting_count", "sum"),
            bus_operation_count=("bus_operation_count", "sum"),
            bus_record_count=("stop_id", "size"),
        )
        for row in grouped.itertuples(index=False):
            key = (int(row.year_month), int(row.hour), str(row.gu_code))
            value = totals[key]
            value[0] += float(row.boarding_count)
            value[1] += float(row.alighting_count)
            value[2] += float(row.bus_operation_count)
            value[3] += int(row.bus_record_count)
            value[4] += int(row.bus_record_count)

    records = [
        {
            "year_month": key[0],
            "hour": key[1],
            "gu_code": key[2],
            "gu_name": stop_to_name[next(s for s, c in stop_to_gu.items() if c == key[2])],
            "boarding_count": values[0],
            "alighting_count": values[1],
            "bus_operation_count": values[2],
            "bus_record_count": values[3],
        }
        for key, values in totals.items()
    ]
    bus = pd.DataFrame(records).sort_values(["year_month", "hour", "gu_code"])
    bus.to_parquet(OUT / "버스_자치구_월_시간대_집계_2025.parquet", index=False)
    bus.to_csv(OUT / "버스_자치구_월_시간대_집계_2025.csv", index=False, encoding="utf-8-sig")
    return bus


def save_final(living: pd.DataFrame, bus: pd.DataFrame, mapping: pd.DataFrame) -> pd.DataFrame:
    final = living.merge(bus, on=["year_month", "hour", "gu_code", "gu_name"], how="left", validate="one_to_one")
    for col in ["boarding_count", "alighting_count", "bus_operation_count", "bus_record_count"]:
        final[col] = final[col].fillna(0)
    final["calendar_day_count"] = pd.to_datetime(final["year_month"].astype(str) + "01").dt.days_in_month
    final["daily_average_boarding_count"] = final["boarding_count"] / final["calendar_day_count"]
    final["daily_average_alighting_count"] = final["alighting_count"] / final["calendar_day_count"]
    final["daily_boarding_per_1000_living_population"] = (
        final["daily_average_boarding_count"] / final["average_living_population"] * 1000
    )
    final["daily_alighting_per_1000_living_population"] = (
        final["daily_average_alighting_count"] / final["average_living_population"] * 1000
    )
    final = final.sort_values(["year_month", "hour", "gu_code"])
    final.to_parquet(OUT / "버스_생활인구_자치구_월_시간대_결합_2025.parquet", index=False)
    final.to_csv(OUT / "버스_생활인구_자치구_월_시간대_결합_2025.csv", index=False, encoding="utf-8-sig")

    quality = pd.DataFrame(
        [
            ["source_bus_rows", pq.ParquetFile(BUS_PARQUET).metadata.num_rows],
            ["unique_stop_points", len(mapping)],
            ["matched_stop_points", int(mapping["mapping_status"].eq("matched").sum())],
            ["unmatched_stop_points", int(mapping["mapping_status"].eq("unmatched").sum())],
            ["bus_gu_month_hour_rows", len(bus)],
            ["living_gu_month_hour_rows", len(living)],
            ["final_rows", len(final)],
            ["expected_rows_12_months_x_24_hours_x_25_gus", 12 * 24 * 25],
            ["final_duplicate_keys", int(final.duplicated(["year_month", "hour", "gu_code"]).sum())],
            ["final_missing_living_population", int(final["average_living_population"].isna().sum())],
            ["final_missing_bus_after_zero_fill", int(final["boarding_count"].isna().sum())],
        ],
        columns=["check_item", "value"],
    )
    quality.to_csv(OUT / "버스_생활인구_자치구_결합_2025_품질검사.csv", index=False, encoding="utf-8-sig")
    return final


def write_methodology(mapping: pd.DataFrame, bus: pd.DataFrame, final: pd.DataFrame) -> None:
    matched = int(mapping["mapping_status"].eq("matched").sum())
    text = f"""# 버스·생활인구 자치구 월·시간대 결합 데이터 — 초기 완성본

## 목적

2025년 버스 승하차·운행 데이터를 서울 자치구, 월, 시간대 단위로 집계하고, 같은 단위의 생활인구와 결합했다. 원본 데이터는 변경하지 않았으며 모든 결과는 `공통데이터/data/processed`에 새 파일로 저장했다.

## 결합 단위와 판단 기준

- 최종 관측 단위: `year_month × hour × gu_code`.
- 생활인구는 한 사람이 한 달 동안 반복 관측되므로 합계가 아니라 해당 월·시간·자치구의 **일별 시간대 평균**(`average_living_population`)으로 집계했다.
- 버스 승·하차·운행은 원천 월별 집계량이므로 합계로 집계했다. 생활인구와 비교할 때에는 달력 일수로 나눈 `daily_average_*` 지표를 사용한다.
- `gu_code`는 기존 생활인구 데이터의 코드 체계를 기준으로 고정했다. 경계 파일의 `SIGUNGU_CD`는 명칭으로 연결해 별도 `boundary_sigungu_code`로만 보존했다. 두 코드 체계가 다르므로 숫자 코드만으로 직접 결합하지 않는다.

## 공간 결합

- 경계: `자치구_경계데이터/data/raw/bnd_sigungu_00_2025_2Q.shp`의 서울 25개 시군구.
- 정류장 좌표: 버스 파일의 경위도(WGS84)를 경계 좌표계 EPSG:5179로 변환했다.
- 방식: 변환한 정류장 점이 포함되는 자치구 폴리곤을 찾는 point-in-polygon 방식.
- 결과: 정류장 좌표 {len(mapping):,}개 중 {matched:,}개가 매핑되었다. 미매핑 정류장은 임의의 인접 자치구로 대치하지 않았으며 자치구 집계에서 제외된다.

## 산출 파일

- `정류장_자치구_매핑_2025.csv`: 공간 결합의 검증·재사용용 매핑표.
- `버스_자치구_월_시간대_집계_2025.parquet/csv`: 버스 집계 결과. CSV는 확인용, Parquet은 분석용이다.
- `버스_생활인구_자치구_월_시간대_결합_2025.parquet/csv`: 분석용 최종 데이터. {len(final):,}행이어야 하며, 12개월 × 24시간 × 25자치구 = 7,200행을 기대한다.
- `버스_생활인구_자치구_결합_2025_품질검사.csv`: 행 수, 중복 키, 결측 여부 검사.

## 최종 컬럼

| 구분 | 컬럼 | 설명 |
|---|---|---|
| 키 | `year_month`, `hour`, `gu_code`, `gu_name` | 결합·분석 기준 |
| 생활인구 | `average_living_population`, `observed_day_count`, `imputed_day_count` | 월·시간대 평균 및 전처리 이력 |
| 버스 | `boarding_count`, `alighting_count`, `bus_operation_count`, `bus_record_count` | 월 합계 |
| 비교 지표 | `calendar_day_count`, `daily_average_boarding_count`, `daily_average_alighting_count` | 기간 길이를 보정한 일평균 |
| 비교 지표 | `daily_boarding_per_1000_living_population`, `daily_alighting_per_1000_living_population` | 생활인구 1천 명당 일평균 승·하차 |

## 이번 결합에서 제외한 원본

첨부된 성·연령, 가구, 주택, 사업체 통계는 소지역 격자 단위 통계로 보인다. 버스·생활인구의 자치구 단위와 바로 더하면 공간 단위가 달라 왜곡될 수 있으므로, 이번 초기 완성본에는 포함하지 않았다. 향후 격자-행정구역 매핑 파일의 기준과 가중 집계 방식을 검토한 뒤 자치구 특성 변수로 추가한다.

## 해석 주의

- 정류장의 소재지 자치구를 기준으로 승하차를 집계한 것이며, 실제 승객의 거주지·출발지와는 다르다.
- 생활인구는 추정 인구이며, `imputed_day_count`가 있는 월·시간대는 기존 생활인구 전처리의 대치 이력을 함께 확인한다.
- 월 합계 버스량과 일평균 생활인구를 직접 비교하지 말고, `daily_average_*` 또는 인구 1천 명당 지표를 사용한다.
"""
    (DOCS / "bus_living_population_initial_methodology.md").write_text(text, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    name_code, living = load_living_population()
    shapes = load_seoul_gu_shapes()
    mapping = make_stop_mapping(name_code, shapes)
    bus = aggregate_bus(mapping)
    final = save_final(living, bus, mapping)
    write_methodology(mapping, bus, final)
    print(f"완료: 정류장 {len(mapping):,}개, 버스 집계 {len(bus):,}행, 최종 {len(final):,}행")


if __name__ == "__main__":
    main()
