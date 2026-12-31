"""Run the first gu-level analysis and prepare Tableau/map-ready artifacts."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.collections import PatchCollection
import numpy as np
import pandas as pd
import pyproj
import shapefile


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parent
ANALYSIS = ROOT / "data" / "analysis"
REFERENCE = ROOT / "data" / "reference"
TABLEAU = ROOT / "data" / "tableau"
RESULT = ROOT / "06_결과"
BOUNDARY = PROJECT / "01_데이터" / "자치구_경계데이터" / "data" / "raw" / "bnd_sigungu_00_2025_2Q.shp"


def build_gu_summary(final: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    monthly = final.groupby(["gu_code", "gu_name", "year_month"], as_index=False).agg(
        monthly_mean_daily_boarding_per_1000=("daily_boarding_per_1000_living_population", "mean"),
        monthly_boarding_count=("boarding_count", "sum"),
        monthly_mean_living_population=("average_living_population", "mean"),
    )
    hourly = final.groupby(["gu_code", "gu_name", "hour"], as_index=False).agg(
        mean_daily_boarding_per_1000=("daily_boarding_per_1000_living_population", "mean"),
        total_boarding_count=("boarding_count", "sum"),
        mean_living_population=("average_living_population", "mean"),
    )
    basic = final.groupby(["gu_code", "gu_name"], as_index=False).agg(
        annual_boarding_count=("boarding_count", "sum"),
        annual_alighting_count=("alighting_count", "sum"),
        annual_bus_operation_count=("bus_operation_count", "sum"),
        mean_daily_boarding_per_1000=("daily_boarding_per_1000_living_population", "mean"),
        median_daily_boarding_per_1000=("daily_boarding_per_1000_living_population", "median"),
        mean_living_population=("average_living_population", "mean"),
    )
    variation = monthly.groupby(["gu_code", "gu_name"], as_index=False).agg(
        monthly_metric_std=("monthly_mean_daily_boarding_per_1000", "std"),
        monthly_metric_min=("monthly_mean_daily_boarding_per_1000", "min"),
        monthly_metric_max=("monthly_mean_daily_boarding_per_1000", "max"),
    )
    peak = hourly.loc[hourly.groupby(["gu_code", "gu_name"])["mean_daily_boarding_per_1000"].idxmax(), ["gu_code", "gu_name", "hour", "mean_daily_boarding_per_1000"]].rename(columns={"hour": "peak_hour", "mean_daily_boarding_per_1000": "peak_hour_daily_boarding_per_1000"})
    summary = basic.merge(variation, on=["gu_code", "gu_name"], validate="one_to_one").merge(peak, on=["gu_code", "gu_name"], validate="one_to_one")
    summary["monthly_metric_cv"] = summary.monthly_metric_std / summary.mean_daily_boarding_per_1000
    city_mean = float(final.daily_boarding_per_1000_living_population.mean())
    high_threshold = float(summary.mean_daily_boarding_per_1000.quantile(.75))
    high = summary.mean_daily_boarding_per_1000.ge(high_threshold)
    high_cv_median = float(summary.loc[high, "monthly_metric_cv"].median())
    summary["analysis_candidate_type"] = "일반 비교 대상"
    summary.loc[high & summary.monthly_metric_cv.le(high_cv_median), "analysis_candidate_type"] = "높은 수준·안정형"
    summary.loc[high & summary.monthly_metric_cv.gt(high_cv_median), "analysis_candidate_type"] = "높은 수준·변동형"
    comparison = summary.loc[~high].assign(city_mean_distance=lambda x: (x.mean_daily_boarding_per_1000 - city_mean).abs()).nsmallest(3, "city_mean_distance").index
    summary.loc[comparison, "analysis_candidate_type"] = "서울 평균 비교형"
    summary["candidate_selected_flag"] = summary.analysis_candidate_type.ne("일반 비교 대상").astype("int8")
    summary["mean_metric_rank"] = summary.mean_daily_boarding_per_1000.rank(method="dense", ascending=False).astype(int)
    return summary.sort_values("mean_metric_rank"), monthly, hourly


def build_geo_reference() -> tuple[pd.DataFrame, dict]:
    reader = shapefile.Reader(str(BOUNDARY), encoding="utf-8")
    fields = [field[0] for field in reader.fields[1:]]
    transformer = pyproj.Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True)
    features, centers = [], []
    for record, shape in zip(reader.records(), reader.shapes()):
        attrs = dict(zip(fields, record))
        code = str(attrs["SIGUNGU_CD"])
        if not code.startswith("11"):
            continue
        parts = list(shape.parts) + [len(shape.points)]
        rings = []
        for i in range(len(parts) - 1):
            ring = [transformer.transform(x, y) for x, y in shape.points[parts[i]:parts[i + 1]]]
            rings.append(ring)
        minx, miny, maxx, maxy = shape.bbox
        lon, lat = transformer.transform((minx + maxx) / 2, (miny + maxy) / 2)
        features.append({"type": "Feature", "properties": {"boundary_sigungu_code": code, "gu_name": attrs["SIGUNGU_NM"]}, "geometry": {"type": "Polygon", "coordinates": rings}})
        centers.append({"gu_name": attrs["SIGUNGU_NM"], "map_longitude": lon, "map_latitude": lat, "boundary_sigungu_code": code})
    geo = {"type": "FeatureCollection", "features": features}
    return pd.DataFrame(centers), geo


def make_map(summary: pd.DataFrame, geo: dict) -> None:
    value = summary.set_index("gu_name")["mean_daily_boarding_per_1000"].to_dict()
    centers = summary.set_index("gu_name")[["map_longitude", "map_latitude"]].to_dict("index")
    patches, colors = [], []
    for feature in geo["features"]:
        for ring in feature["geometry"]["coordinates"]:
            patches.append(Polygon(ring, closed=True))
            colors.append(value.get(feature["properties"]["gu_name"], np.nan))
    plt.rcParams["font.family"] = "Malgun Gothic"; plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(9, 10))
    collection = PatchCollection(patches, cmap="YlOrRd", edgecolor="white", linewidth=.8)
    collection.set_array(np.asarray(colors)); ax.add_collection(collection); ax.autoscale_view(); ax.set_axis_off()
    for name, point in centers.items():
        ax.text(point["map_longitude"], point["map_latitude"], name, ha="center", va="center", fontsize=7, color="#202020")
    fig.colorbar(collection, ax=ax, shrink=.65, label="생활인구 1천 명당 일평균 승차")
    ax.set_title("2025년 서울 자치구별 생활인구 대비 버스 승차", pad=14)
    fig.tight_layout(); fig.savefig(RESULT / "03_자치구별_생활인구대비_승차_지도.png", dpi=180); plt.close(fig)


def update_readme(summary: pd.DataFrame) -> None:
    readme = ROOT / "README.md"
    existing = readme.read_text(encoding="utf-8").split("\n## 6. 1단계 자치구 분석 방법론", 1)[0].rstrip() + "\n"
    candidates = summary.loc[summary.candidate_selected_flag.eq(1), ["gu_name", "analysis_candidate_type", "mean_daily_boarding_per_1000", "monthly_metric_cv", "peak_hour"]]
    rows = "\n".join(f"| {x.gu_name} | {x.analysis_candidate_type} | {x.mean_daily_boarding_per_1000:.2f} | {x.monthly_metric_cv:.3f} | {int(x.peak_hour):02d}시 |" for x in candidates.itertuples(index=False))
    addition = f"""

## 6. 1단계 자치구 분석 방법론

### 기본 결정

첫 분석은 **승차 중심**, **2025년 12개월·24시간 전체**, **생활인구 1천 명당 일평균 승차**를 기본 지표로 사용한다. 이는 생활인구 규모가 다른 자치구를 비교하기 위한 기준이다.

### 후보 자치구 선정 규칙

1. 자치구별 평균 지표의 상위 25%를 `높은 수준`으로 정의한다.
2. 높은 수준 자치구 중 월별 변동계수(CV)가 중앙값 이하이면 `높은 수준·안정형`, 초과면 `높은 수준·변동형`으로 구분한다.
3. 상위 25%가 아닌 자치구 중 서울 전체 평균과 가장 가까운 3개를 `서울 평균 비교형`으로 둔다.
4. 위 세 유형을 노선·정류장 상세 분석 후보로 사용한다. 이 규칙은 투명한 기본안이며, 팀의 정책·현장 관심 자치구가 있다면 이후 후보를 교체하거나 추가할 수 있다.

| 자치구 | 후보 유형 | 평균 지표 | 월별 CV | 피크 시간 |
| --- | --- | ---: | ---: | --- |
{rows}

## 7. 태블로·보고서 지도 시각화 준비

### 태블로에 바로 연결할 파일

- `data/tableau/자치구_종합비교_2025.csv`: 자치구별 순위·후보 유형·피크 시간·지도 중심좌표
- `data/tableau/자치구_월별_비교_2025.csv`: 월 필터가 가능한 자치구 비교 데이터
- `data/tableau/자치구_시간대별_비교_2025.csv`: 시간 필터가 가능한 자치구 비교 데이터
- `data/tableau/자치구_월_시간대_지도_2025.csv`: 월·시간대 필터 지도용 데이터
- `data/tableau/서울_자치구_경계_2025.geojson`: Tableau의 공간 파일로 연결할 자치구 경계

### 권장 대시보드

1. **자치구 지도**: 색상=`mean_daily_boarding_per_1000`, 레이블=`gu_name`, 도구 설명=`candidate_type`, `peak_hour`
2. **월별 추세**: 열=`year_month`, 행=`monthly_mean_daily_boarding_per_1000`, 색상=`gu_name`
3. **시간대 패턴**: 열=`hour`, 행=`mean_daily_boarding_per_1000`, 색상=`gu_name`
4. **후보 상세화**: 선택한 자치구·시간대를 노선·정류장 분석 데이터의 필터로 전달

보고서용 지도는 `06_결과/03_자치구별_생활인구대비_승차_지도.png`를 사용할 수 있다. 지도는 정류장 소재지 자치구 기준이며 실제 승객 거주지를 의미하지 않는다.

## 8. 다음 분석 순서

1. 자치구 후보 유형과 월별·시간대별 차이를 해석한다.
2. 선정 자치구의 피크 시간대를 확정한다.
3. 해당 자치구·시간대에서 상위 노선을 비교한다.
4. 핵심 노선의 정류장별 승·하차 집중도를 분석한다.
5. 이상치·생활인구 보간 민감도를 함께 확인해 결론을 검증한다.
"""
    readme.write_text(existing + addition, encoding="utf-8")


def main() -> None:
    TABLEAU.mkdir(parents=True, exist_ok=True)
    final = pd.read_csv(ANALYSIS / "서울버스_생활인구_자치구_월_시간대_분석준비_2025.csv", encoding="utf-8-sig", dtype={"gu_code": "string"})
    summary, monthly, hourly = build_gu_summary(final)
    centers, geo = build_geo_reference()
    map_summary = summary.merge(centers, on="gu_name", how="left", validate="one_to_one")
    geo_data = final.merge(centers[["gu_name", "map_longitude", "map_latitude"]], on="gu_name", how="left", validate="many_to_one")
    map_summary.to_csv(TABLEAU / "자치구_종합비교_2025.csv", index=False, encoding="utf-8-sig")
    monthly.merge(centers, on="gu_name", how="left", validate="many_to_one").to_csv(TABLEAU / "자치구_월별_비교_2025.csv", index=False, encoding="utf-8-sig")
    hourly.merge(centers, on="gu_name", how="left", validate="many_to_one").to_csv(TABLEAU / "자치구_시간대별_비교_2025.csv", index=False, encoding="utf-8-sig")
    geo_data.to_csv(TABLEAU / "자치구_월_시간대_지도_2025.csv", index=False, encoding="utf-8-sig")
    (TABLEAU / "서울_자치구_경계_2025.geojson").write_text(json.dumps(geo, ensure_ascii=False), encoding="utf-8")
    make_map(map_summary, geo)
    update_readme(map_summary)
    print(f"완료: 자치구 요약 {len(summary)}행, 지도용 자치구·월·시간대 {len(geo_data)}행")


if __name__ == "__main__": main()
