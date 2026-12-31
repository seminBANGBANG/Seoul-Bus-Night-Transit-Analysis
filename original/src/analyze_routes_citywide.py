"""Analyze every Seoul bus route for all hours and 23:00-05:00 separately."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "data" / "analysis"
REFERENCE = ROOT / "data" / "reference"
RESULT = ROOT / "06_결과"
DETAIL = ANALYSIS / "서울버스_노선_정류장_월_시간대_분석준비_2025.parquet"
NIGHT_HOURS = {23, 0, 1, 2, 3, 4, 5}


def accumulate_route_metrics() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    totals = {"all": defaultdict(lambda: [0.0, 0.0, 0.0, 0]), "night": defaultdict(lambda: [0.0, 0.0, 0.0, 0])}
    months = {"all": defaultdict(lambda: [0.0, 0.0, 0.0]), "night": defaultdict(lambda: [0.0, 0.0, 0.0])}
    pf = pq.ParquetFile(DETAIL)
    columns = ["year_month", "hour", "route_id", "boarding_count", "alighting_count", "bus_operation_count"]
    for batch in pf.iter_batches(batch_size=300_000, columns=columns):
        frame = batch.to_pandas()
        for scope, subset in (("all", frame), ("night", frame.loc[frame.hour.isin(NIGHT_HOURS)])):
            grouped = subset.groupby("route_id", as_index=False).agg(boarding=("boarding_count", "sum"), alighting=("alighting_count", "sum"), operation=("bus_operation_count", "sum"), records=("route_id", "size"))
            for row in grouped.itertuples(index=False):
                values = totals[scope][str(row.route_id)]
                values[0] += float(row.boarding); values[1] += float(row.alighting); values[2] += float(row.operation); values[3] += int(row.records)
            grouped_month = subset.groupby(["route_id", "year_month"], as_index=False).agg(boarding=("boarding_count", "sum"), alighting=("alighting_count", "sum"), operation=("bus_operation_count", "sum"))
            for row in grouped_month.itertuples(index=False):
                values = months[scope][(str(row.route_id), int(row.year_month))]
                values[0] += float(row.boarding); values[1] += float(row.alighting); values[2] += float(row.operation)

    def frames(scope: str) -> tuple[pd.DataFrame, pd.DataFrame]:
        summary = pd.DataFrame([{"route_id": key, "boarding_count": value[0], "alighting_count": value[1], "bus_operation_count": value[2], "detail_record_count": value[3]} for key, value in totals[scope].items()])
        monthly = pd.DataFrame([{"route_id": key[0], "year_month": key[1], "boarding_count": value[0], "alighting_count": value[1], "bus_operation_count": value[2]} for key, value in months[scope].items()])
        return summary, monthly
    all_summary, all_monthly = frames("all")
    night_summary, night_monthly = frames("night")
    return all_summary, all_monthly, night_summary, night_monthly


def enrich(summary: pd.DataFrame, monthly: pd.DataFrame, route_ref: pd.DataFrame, scope: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    summary["zero_operation_with_boarding_flag"] = (summary.bus_operation_count.eq(0) & summary.boarding_count.gt(0)).astype("int8")
    summary["boarding_per_operation"] = summary.boarding_count.div(summary.bus_operation_count.where(summary.bus_operation_count.gt(0)))
    summary["city_boarding_share"] = summary.boarding_count / summary.boarding_count.sum()
    summary["city_operation_share"] = summary.bus_operation_count / summary.bus_operation_count.sum()
    monthly["boarding_per_operation"] = monthly.boarding_count.div(monthly.bus_operation_count.where(monthly.bus_operation_count.gt(0)))
    def safe_cv(values):
        values = values.dropna()
        if len(values) < 2 or values.mean() == 0:
            return float("nan")
        return values.std() / values.mean()
    variation = monthly.groupby("route_id", as_index=False).agg(
        monthly_boarding_per_operation_cv=("boarding_per_operation", safe_cv),
        active_month_count=("year_month", "nunique"),
    )
    summary = summary.merge(variation, on="route_id", how="left", validate="one_to_one").merge(route_ref, on="route_id", how="left", validate="many_to_one")
    operation_floor = float(summary.bus_operation_count.quantile(.25))
    iqr_q1, iqr_q3 = summary.boarding_per_operation.quantile([.25, .75])
    iqr_upper = float(iqr_q3 + 1.5 * (iqr_q3 - iqr_q1))
    summary["minimum_operation_eligibility_flag"] = summary.bus_operation_count.ge(operation_floor).astype("int8")
    summary["boarding_per_operation_outlier_flag"] = summary.boarding_per_operation.gt(iqr_upper).astype("int8")
    summary["priority_route_flag"] = (summary.minimum_operation_eligibility_flag.eq(1) & summary.boarding_per_operation.ge(iqr_q3)).astype("int8")
    summary["boarding_per_operation_rank"] = summary.boarding_per_operation.rank(method="dense", ascending=False).astype("Int64")
    summary = summary.sort_values(["priority_route_flag", "boarding_per_operation"], ascending=[False, False])
    monthly = monthly.merge(route_ref, on="route_id", how="left", validate="many_to_one")
    summary["analysis_scope"] = "전체 시간대" if scope == "all" else "심야 23시~05시"
    return summary, monthly


def chart(summary: pd.DataFrame, scope: str, filename: str) -> None:
    top = summary.loc[summary.minimum_operation_eligibility_flag.eq(1) & summary.boarding_per_operation.notna()].nlargest(12, "boarding_per_operation").sort_values("boarding_per_operation")
    labels = top.route_number.fillna(top.route_id).astype(str).tolist()
    plt.rcParams["font.family"] = "Malgun Gothic"; plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(11, 7.5)); bars = ax.barh(labels, top.boarding_per_operation, color="#4C78A8", height=.62)
    max_value = float(top.boarding_per_operation.max())
    for bar, value in zip(bars, top.boarding_per_operation):
        ax.text(value + max_value * .015, bar.get_y() + bar.get_height() / 2, f"{value:.2f}", va="center", fontsize=10)
    ax.set(title=f"{scope} 노선별 운행 1회당 승차 상위 12개", xlabel="운행 1회당 승차", xlim=(0, max_value * 1.18))
    ax.tick_params(axis="y", labelsize=11); ax.grid(axis="x", alpha=.22); ax.set_axisbelow(True)
    fig.tight_layout(); fig.savefig(RESULT / filename, dpi=180); plt.close(fig)


def update_readme(all_summary: pd.DataFrame, night_summary: pd.DataFrame) -> None:
    path = ROOT / "README.md"
    existing = path.read_text(encoding="utf-8").split("\n## 10. 노선", 1)[0].rstrip() + "\n"
    all_top = all_summary.loc[all_summary.minimum_operation_eligibility_flag.eq(1)].nlargest(5, "boarding_per_operation")
    night_top = night_summary.loc[night_summary.minimum_operation_eligibility_flag.eq(1)].nlargest(5, "boarding_per_operation")
    def rows(frame):
        return "\n".join(f"| {x.route_number if pd.notna(x.route_number) else x.route_id} | {x.route_name if pd.notna(x.route_name) else '-'} | {x.boarding_per_operation:.2f} | {x.city_boarding_share:.2%} | {x.monthly_boarding_per_operation_cv:.3f} |" for x in frame.itertuples(index=False))
    addition = f"""

## 10. 노선별 분석: 서울 전체와 심야 비교

### 분석 범위

자치구를 미리 선택하지 않고, 서울 자치구에 매핑된 모든 노선을 분석한다. 전체 시간대와 심야(23시~05시)를 동일한 기준으로 분리해 비교한다. 노선은 여러 자치구를 지날 수 있으므로, 이 단계에서는 생활인구를 노선에 직접 결합하지 않고 **운행 1회당 승차**와 서울 전체 승차 비중을 사용한다.

### 지표와 선별 기준

- `boarding_per_operation`: 노선의 총 승차 ÷ 총 운행횟수. 수요 대비 운행 부담의 1차 신호다.
- `city_boarding_share`: 서울 자치구 매핑 정류장 승차량 중 해당 노선의 비중이다.
- `monthly_boarding_per_operation_cv`: 월별 운행 1회당 승차의 변동성이다.
- 운영량이 하위 25%인 노선은 작은 분모로 순위가 과대해질 수 있어, 상위 노선 그림·우선 검토에서는 제외하되 원자료 표에는 유지한다.

### 전체 시간대 우선 검토 노선

| 노선번호 | 노선명 | 운행 1회당 승차 | 서울 승차 비중 | 월별 CV |
| --- | --- | ---: | ---: | ---: |
{rows(all_top)}

### 심야 우선 검토 노선

| 노선번호 | 노선명 | 운행 1회당 승차 | 서울 심야 승차 비중 | 월별 CV |
| --- | --- | ---: | ---: | ---: |
{rows(night_top)}

### 산출 파일

- `data/analysis/노선_전체시간_종합분석_2025.csv`
- `data/analysis/노선_심야_종합분석_2025.csv`
- `data/analysis/노선_전체시간_월별분석_2025.csv`
- `data/analysis/노선_심야_월별분석_2025.csv`
- `06_결과/05_전체시간_노선별_운행1회당_승차_상위20.png`
- `06_결과/06_심야_노선별_운행1회당_승차_상위20.png`

다음 단계는 심야 우선 검토 노선과 전체 시간대 우선 검토 노선의 **정류장별 승·하차 집중도**를 비교하는 것이다. 노선별 순위만으로 실제 취약을 단정하지 않고, 정류장 위치·시간대·운행량을 함께 확인한다.
"""
    path.write_text(existing + addition, encoding="utf-8")


def main() -> None:
    route_ref = pd.read_csv(REFERENCE / "노선_기준정보_2025.csv", encoding="utf-8-sig", dtype={"route_id": "string"})
    all_summary, all_monthly, night_summary, night_monthly = accumulate_route_metrics()
    for frame in [all_summary, all_monthly, night_summary, night_monthly]: frame["route_id"] = frame.route_id.astype("string")
    all_summary, all_monthly = enrich(all_summary, all_monthly, route_ref, "all")
    night_summary, night_monthly = enrich(night_summary, night_monthly, route_ref, "night")
    all_summary.to_csv(ANALYSIS / "노선_전체시간_종합분석_2025.csv", index=False, encoding="utf-8-sig")
    all_monthly.to_csv(ANALYSIS / "노선_전체시간_월별분석_2025.csv", index=False, encoding="utf-8-sig")
    night_summary.to_csv(ANALYSIS / "노선_심야_종합분석_2025.csv", index=False, encoding="utf-8-sig")
    night_monthly.to_csv(ANALYSIS / "노선_심야_월별분석_2025.csv", index=False, encoding="utf-8-sig")
    chart(all_summary, "전체 시간대", "05_전체시간_노선별_운행1회당_승차_상위20.png")
    chart(night_summary, "심야(23시~05시)", "06_심야_노선별_운행1회당_승차_상위20.png")
    update_readme(all_summary, night_summary)
    print(f"완료: 전체 노선 {len(all_summary):,}개, 심야 운행 노선 {len(night_summary):,}개")


if __name__ == "__main__": main()
