"""Apply the agreed A-method: transparent demand/service-opportunity screening.

This is a first-stage screening tool.  It never labels an area as actually
undersupplied or crowded: operation counts are stop-route service opportunities,
not vehicle capacity, realised headway, or passenger load.
"""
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
TABLEAU = ROOT / "data" / "tableau"
RESULT = ROOT / "06_결과"
DETAIL = ANALYSIS / "서울버스_노선_정류장_월_시간대_분석준비_2025.parquet"
NIGHT_HOURS = {23, 0, 1, 2, 3, 4, 5}
SCOPE_LABEL = {"all": "전체 시간대", "night": "심야 23시~05시"}


def add_metrics(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame["daily_boarding_count"] = frame["boarding_count"] / frame["calendar_day_count"]
    frame["daily_alighting_count"] = frame["alighting_count"] / frame["calendar_day_count"]
    frame["daily_service_opportunity_count"] = frame["bus_operation_count"] / frame["calendar_day_count"]
    frame["boarding_per_stop_service_opportunity"] = frame["boarding_count"].div(
        frame["bus_operation_count"].where(frame["bus_operation_count"].gt(0))
    )
    return frame


def a_signals(frame: pd.DataFrame, threshold_group: list[str]) -> pd.DataFrame:
    """Attach transparent percentile thresholds and A-method flags."""
    frame = frame.copy()
    group = frame.groupby(threshold_group, observed=True)
    frame["demand_high_threshold_p75"] = group["daily_boarding_count"].transform(lambda s: s.quantile(.75))
    frame["supply_low_threshold_p25"] = group["daily_service_opportunity_count"].transform(lambda s: s.quantile(.25))
    frame["supply_ratio_reliability_floor_p05"] = group["daily_service_opportunity_count"].transform(lambda s: s.quantile(.05))
    frame["pressure_high_threshold_p75"] = group["boarding_per_stop_service_opportunity"].transform(lambda s: s.quantile(.75))
    frame["zero_service_with_boarding_flag"] = (frame.bus_operation_count.eq(0) & frame.boarding_count.gt(0)).astype("int8")
    frame["ratio_eligible_flag"] = (
        frame.bus_operation_count.gt(0)
        & frame.daily_service_opportunity_count.ge(frame.supply_ratio_reliability_floor_p05)
    ).astype("int8")
    frame["high_demand_flag"] = frame.daily_boarding_count.ge(frame.demand_high_threshold_p75).astype("int8")
    frame["low_service_opportunity_flag"] = frame.daily_service_opportunity_count.le(frame.supply_low_threshold_p25).astype("int8")
    frame["high_demand_pressure_flag"] = (
        frame.ratio_eligible_flag.eq(1)
        & frame.boarding_per_stop_service_opportunity.ge(frame.pressure_high_threshold_p75)
    ).astype("int8")
    frame["a_signal_count"] = (
        frame.high_demand_flag + frame.low_service_opportunity_flag + frame.high_demand_pressure_flag
    ).astype("int8")
    frame["a_screening_tier"] = "일반"
    frame.loc[
        frame.high_demand_flag.eq(1)
        & frame.low_service_opportunity_flag.eq(1)
        & frame.high_demand_pressure_flag.eq(1),
        "a_screening_tier",
    ] = "1단계 우선 점검"
    frame.loc[
        frame.high_demand_flag.eq(1)
        & frame.a_screening_tier.eq("일반")
        & (frame.low_service_opportunity_flag.eq(1) | frame.high_demand_pressure_flag.eq(1)),
        "a_screening_tier",
    ] = "2단계 점검"
    frame.loc[
        frame.high_demand_flag.eq(1) & frame.a_screening_tier.eq("일반"),
        "a_screening_tier",
    ] = "수요 집중형"
    frame.loc[
        frame.high_demand_flag.eq(0) & frame.low_service_opportunity_flag.eq(1),
        "a_screening_tier",
    ] = "낮은 서비스기회·저수요"
    return frame


def summarize_persistence(monthly: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    first = monthly.a_screening_tier.eq("1단계 우선 점검")
    second = monthly.a_screening_tier.eq("2단계 점검")
    out = monthly.assign(_first=first.astype("int8"), _second=second.astype("int8")).groupby(keys, as_index=False).agg(
        first_priority_month_count=("_first", "sum"),
        second_priority_month_count=("_second", "sum"),
        observed_month_count=("year_month", "nunique"),
    )
    out["priority_signal_month_count"] = out["first_priority_month_count"] + out["second_priority_month_count"]
    out["a_persistence_type"] = "신호 없음"
    out.loc[out.first_priority_month_count.between(1, 2), "a_persistence_type"] = "일시형 1단계 신호"
    out.loc[out.first_priority_month_count.between(3, 5), "a_persistence_type"] = "반복형 1단계 신호"
    out.loc[out.first_priority_month_count.ge(6), "a_persistence_type"] = "지속형 1단계 신호"
    return out


def gu_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    final = pd.read_csv(ANALYSIS / "서울버스_생활인구_자치구_월_시간대_분석준비_2025.csv", encoding="utf-8-sig", dtype={"gu_code": "string"})
    pieces = []
    for scope, data in (("all", final), ("night", final.loc[final.hour.isin(NIGHT_HOURS)])):
        monthly = data.groupby(["gu_code", "gu_name", "year_month"], as_index=False).agg(
            boarding_count=("boarding_count", "sum"), alighting_count=("alighting_count", "sum"),
            bus_operation_count=("bus_operation_count", "sum"),
            average_living_population=("average_living_population", "mean"),
            calendar_day_count=("calendar_day_count", "first"),
        )
        monthly["analysis_scope"] = SCOPE_LABEL[scope]
        monthly = add_metrics(monthly)
        monthly["daily_boarding_per_1000_living_population"] = monthly.daily_boarding_count / monthly.average_living_population * 1000
        monthly["daily_service_opportunity_per_1000_living_population"] = monthly.daily_service_opportunity_count / monthly.average_living_population * 1000
        # For gu comparisons, the demand signal is population-normalised.  The pressure ratio remains unchanged.
        monthly["daily_boarding_count"] = monthly["daily_boarding_per_1000_living_population"]
        monthly["daily_service_opportunity_count"] = monthly["daily_service_opportunity_per_1000_living_population"]
        pieces.append(a_signals(monthly, ["analysis_scope", "year_month"]))
    monthly = pd.concat(pieces, ignore_index=True)
    persistence = summarize_persistence(monthly, ["analysis_scope", "gu_code", "gu_name"])
    summary = monthly.groupby(["analysis_scope", "gu_code", "gu_name"], as_index=False).agg(
        mean_daily_boarding_per_1000_living_population=("daily_boarding_per_1000_living_population", "mean"),
        mean_daily_service_opportunity_per_1000_living_population=("daily_service_opportunity_per_1000_living_population", "mean"),
        mean_boarding_per_stop_service_opportunity=("boarding_per_stop_service_opportunity", "mean"),
        annual_boarding_count=("boarding_count", "sum"), annual_alighting_count=("alighting_count", "sum"),
        annual_bus_operation_count=("bus_operation_count", "sum"),
    )
    # Reclassify annual summaries, still separately for all-hours and night.
    summary = summary.rename(columns={
        "mean_daily_boarding_per_1000_living_population": "daily_boarding_count",
        "mean_daily_service_opportunity_per_1000_living_population": "daily_service_opportunity_count",
        "mean_boarding_per_stop_service_opportunity": "boarding_per_stop_service_opportunity",
    })
    summary["boarding_count"] = summary.annual_boarding_count
    summary["bus_operation_count"] = summary.annual_bus_operation_count
    summary = a_signals(summary, ["analysis_scope"])
    summary = summary.rename(columns={
        "daily_boarding_count": "mean_daily_boarding_per_1000_living_population",
        "daily_service_opportunity_count": "mean_daily_service_opportunity_per_1000_living_population",
        "boarding_per_stop_service_opportunity": "mean_boarding_per_stop_service_opportunity",
    }).merge(persistence, on=["analysis_scope", "gu_code", "gu_name"], how="left", validate="one_to_one")
    return monthly, summary


def route_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    pieces = []
    for scope, filename in (("all", "노선_전체시간_월별분석_2025.csv"), ("night", "노선_심야_월별분석_2025.csv")):
        frame = pd.read_csv(ANALYSIS / filename, encoding="utf-8-sig", dtype={"route_id": "string"})
        frame = frame.rename(columns={"boarding_count": "boarding_count", "alighting_count": "alighting_count"})
        frame["calendar_day_count"] = pd.to_datetime(frame.year_month.astype(str) + "01").dt.days_in_month
        frame["analysis_scope"] = SCOPE_LABEL[scope]
        pieces.append(a_signals(add_metrics(frame), ["analysis_scope", "year_month"]))
    monthly = pd.concat(pieces, ignore_index=True)
    persistence = summarize_persistence(monthly, ["analysis_scope", "route_id"])
    summary = monthly.groupby(["analysis_scope", "route_id", "route_number", "route_name"], dropna=False, as_index=False).agg(
        annual_boarding_count=("boarding_count", "sum"), annual_alighting_count=("alighting_count", "sum"), annual_bus_operation_count=("bus_operation_count", "sum"),
        mean_daily_boarding_count=("daily_boarding_count", "mean"), mean_daily_service_opportunity_count=("daily_service_opportunity_count", "mean"),
        mean_boarding_per_stop_service_opportunity=("boarding_per_stop_service_opportunity", "mean"),
    ).rename(columns={"mean_daily_boarding_count": "daily_boarding_count", "mean_daily_service_opportunity_count": "daily_service_opportunity_count", "mean_boarding_per_stop_service_opportunity": "boarding_per_stop_service_opportunity"})
    summary["boarding_count"] = summary.annual_boarding_count; summary["bus_operation_count"] = summary.annual_bus_operation_count
    summary = a_signals(summary, ["analysis_scope"]).rename(columns={"daily_boarding_count": "mean_daily_boarding_count", "daily_service_opportunity_count": "mean_daily_service_opportunity_count", "boarding_per_stop_service_opportunity": "mean_boarding_per_stop_service_opportunity"})
    return monthly, summary.merge(persistence, on=["analysis_scope", "route_id"], how="left", validate="one_to_one")


def stop_monthly_data() -> pd.DataFrame:
    totals: dict[tuple, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    parquet = pq.ParquetFile(DETAIL)
    columns = ["year_month", "hour", "gu_code", "gu_name", "stop_id", "boarding_count", "alighting_count", "bus_operation_count"]
    for batch in parquet.iter_batches(batch_size=300_000, columns=columns):
        frame = batch.to_pandas()
        for scope, subset in (("all", frame), ("night", frame.loc[frame.hour.isin(NIGHT_HOURS)])):
            grouped = subset.groupby(["year_month", "gu_code", "gu_name", "stop_id"], as_index=False).agg(
                boarding_count=("boarding_count", "sum"), alighting_count=("alighting_count", "sum"), bus_operation_count=("bus_operation_count", "sum"),
            )
            for row in grouped.itertuples(index=False):
                key = (scope, int(row.year_month), str(row.gu_code), str(row.gu_name), str(row.stop_id))
                value = totals[key]; value[0] += float(row.boarding_count); value[1] += float(row.alighting_count); value[2] += float(row.bus_operation_count)
    rows = [{"scope_key": k[0], "year_month": k[1], "gu_code": k[2], "gu_name": k[3], "stop_id": k[4], "boarding_count": v[0], "alighting_count": v[1], "bus_operation_count": v[2]} for k, v in totals.items()]
    monthly = pd.DataFrame(rows)
    monthly["analysis_scope"] = monthly.scope_key.map(SCOPE_LABEL)
    monthly["calendar_day_count"] = pd.to_datetime(monthly.year_month.astype(str) + "01").dt.days_in_month
    stops = pd.read_csv(REFERENCE / "서울_정류장_자치구_기준정보_2025.csv", encoding="utf-8-sig", dtype={"stop_id": "string", "gu_code": "string"})
    monthly = monthly.merge(stops[["stop_id", "stop_name", "ars_id", "longitude", "latitude"]], on="stop_id", how="left", validate="many_to_one")
    return a_signals(add_metrics(monthly), ["analysis_scope", "year_month"])


def stop_summary(monthly: pd.DataFrame) -> pd.DataFrame:
    persistence = summarize_persistence(monthly, ["analysis_scope", "gu_code", "gu_name", "stop_id"])
    summary = monthly.groupby(["analysis_scope", "gu_code", "gu_name", "stop_id", "stop_name", "ars_id", "longitude", "latitude"], dropna=False, as_index=False).agg(
        annual_boarding_count=("boarding_count", "sum"), annual_alighting_count=("alighting_count", "sum"), annual_bus_operation_count=("bus_operation_count", "sum"),
        mean_daily_boarding_count=("daily_boarding_count", "mean"), mean_daily_alighting_count=("daily_alighting_count", "mean"),
        mean_daily_service_opportunity_count=("daily_service_opportunity_count", "mean"),
        mean_boarding_per_stop_service_opportunity=("boarding_per_stop_service_opportunity", "mean"),
    ).rename(columns={"mean_daily_boarding_count": "daily_boarding_count", "mean_daily_service_opportunity_count": "daily_service_opportunity_count", "mean_boarding_per_stop_service_opportunity": "boarding_per_stop_service_opportunity"})
    summary["boarding_count"] = summary.annual_boarding_count; summary["bus_operation_count"] = summary.annual_bus_operation_count
    summary = a_signals(summary, ["analysis_scope"]).rename(columns={"daily_boarding_count": "mean_daily_boarding_count", "daily_service_opportunity_count": "mean_daily_service_opportunity_count", "boarding_per_stop_service_opportunity": "mean_boarding_per_stop_service_opportunity"})
    summary = summary.merge(persistence, on=["analysis_scope", "gu_code", "gu_name", "stop_id"], how="left", validate="one_to_one")
    return summary.sort_values(["analysis_scope", "first_priority_month_count", "a_signal_count", "mean_boarding_per_stop_service_opportunity"], ascending=[True, False, False, False])


def write_readme_summary(gu: pd.DataFrame, routes: pd.DataFrame, stops: pd.DataFrame) -> None:
    path = ROOT / "README.md"
    existing = path.read_text(encoding="utf-8").split("\n## 12. A안", 1)[0].rstrip() + "\n"
    def counts(frame, entity):
        grouped = frame.groupby(["analysis_scope", "a_screening_tier"], as_index=False).size()
        return "\n".join(f"| {x.analysis_scope} | {x.a_screening_tier} | {x.size:,}개 {entity} |" for x in grouped.itertuples(index=False))
    gu_first = gu.loc[gu.a_screening_tier.eq("1단계 우선 점검")].copy()
    # A strict three-signal screen can legitimately return no gu.  In that case,
    # show annual Tier 2 areas as transparent *supplementary* case-study areas.
    gu_cases = gu_first if not gu_first.empty else gu.loc[gu.a_screening_tier.eq("2단계 점검")].copy()
    gu_case_rule = "연간 1단계 우선 점검" if not gu_first.empty else "연간 1단계가 없어, 연간 2단계 점검을 보완 사례로 사용"
    gu_case_rows = "\n".join(
        f"| {x.analysis_scope} | {x.gu_name} | {x.a_screening_tier} | {x.second_priority_month_count} | {x.mean_daily_boarding_per_1000_living_population:.2f} | {x.mean_daily_service_opportunity_per_1000_living_population:.2f} | {x.mean_boarding_per_stop_service_opportunity:.3f} |"
        for x in gu_cases.sort_values(["analysis_scope", "mean_boarding_per_stop_service_opportunity"], ascending=[True, False]).itertuples(index=False)
    ) or "| 해당 없음 | - | - | - | - | - | - |"
    addition = f"""

## 12. A안: 수요·서비스기회 기반 잠재 취약 신호 선별

### 확정한 적용 원칙

- 분석 단위는 자치구·노선·정류장이고, 전체 시간대와 심야(23시~05시)를 분리한다.
- `수요`는 승차를 주지표로, 하차는 목적지 활동·환승 맥락을 읽는 보조지표로 유지한다.
- `공급`은 차량 공급량이 아니라 정류장-노선 기록의 **서비스 기회**다. 따라서 결과는 실제 부족·혼잡 판정이 아닌 잠재 점검 신호다.
- 자치구에는 생활인구 보정을 적용한다. 노선·정류장은 생활인구를 직접 배분하지 않고 동일 단위 안에서 일평균 승차, 일평균 서비스 기회, 서비스기회당 승차를 비교한다.

### A안 계산·선별 절차

1. `일평균 승차` = 월 승차 ÷ 월 일수
2. `일평균 서비스 기회` = 월 서비스 기회 ÷ 월 일수
3. `서비스기회당 승차` = 승차 ÷ 서비스 기회. 서비스 기회 0인 경우 값은 비워 두고 별도 플래그로 남긴다.
4. 자치구는 위 1·2를 생활인구 1천 명당으로 바꾼다.
5. 같은 월·같은 범위 안에서 수요 상위 25%, 서비스 기회 하위 25%, 수요압력 상위 25%를 계산한다. 비율은 서비스 기회 하위 5% 미만의 극소 분모를 제외한 뒤 계산한다.
6. 세 신호가 동시에 있으면 `1단계 우선 점검`, 높은 수요와 나머지 두 신호 중 하나가 있으면 `2단계 점검`이다. 12개월 중 6개월 이상 1단계면 `지속형`, 3~5개월이면 `반복형`, 1~2개월이면 `일시형`으로 표시한다.

### 종합 선별 결과 수

#### 자치구

| 범위 | 연간 A안 등급 | 수 |
| --- | --- | ---: |
{counts(gu, '자치구')}

#### 노선

| 범위 | 연간 A안 등급 | 수 |
| --- | --- | ---: |
{counts(routes, '노선')}

#### 정류장

| 범위 | 연간 A안 등급 | 수 |
| --- | --- | ---: |
{counts(stops, '정류장')}

### 자치구 상세 비교의 선택 규칙과 결과

자치구는 연간 1단계 우선 점검이 있으면 그 자치구를 상세 사례로 쓴다. 없으면 결과를 억지로 1단계로 올리지 않고, **연간 2단계 점검 자치구를 보완 사례**로 사용한다. 이번 결과는 **{gu_case_rule}**이다. 정류장 분석 자체는 이 선택과 무관하게 서울 전체 정류장을 대상으로 수행했다.

| 범위 | 자치구 | 연간 A안 등급 | 2단계 신호 월수 | 생활인구 1천 명당 일평균 승차 | 생활인구 1천 명당 일평균 서비스 기회 | 서비스기회당 승차 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
{gu_case_rows}

### 분석·지도 파일

- `data/analysis/자치구_수요서비스기회_A안_월별_2025.csv`, `..._종합_2025.csv`: 자치구 선정의 근거 지표와 12개월 반복성
- `data/analysis/노선_수요서비스기회_A안_월별_2025.csv`, `..._종합_2025.csv`: 노선별 수요·서비스기회 신호
- `data/analysis/정류장_수요서비스기회_A안_월별_2025.csv`, `..._종합_2025.csv`: 정류장별 수요·서비스기회 불균형 탐색용 원표
- `data/tableau/자치구_수요서비스기회_A안_지도_2025.csv`: 자치구명·지도좌표·등급·세 판단지표를 한 번에 담은 지도용 파일

정류장 결과는 `1단계 우선 점검`과 `지속형/반복형`을 먼저 필터하고, 이후 하차량·노선 수·주변 토지이용 또는 환승 맥락을 함께 읽어 인사이트를 만든다. 이 결과만으로 서비스 부족·혼잡을 확정하지 않는다.
"""
    path.write_text(existing + addition, encoding="utf-8")


def make_result_charts(gu: pd.DataFrame, stops: pd.DataFrame) -> None:
    """Small readable charts for the agreed A-method results only."""
    plt.rcParams["font.family"] = "Malgun Gothic"
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(1, 2, figsize=(14, 6), sharex=False)
    for ax, scope in zip(axes, ["전체 시간대", "심야 23시~05시"]):
        data = gu.loc[(gu.analysis_scope.eq(scope)) & (gu.a_screening_tier.eq("2단계 점검"))].sort_values("mean_boarding_per_stop_service_opportunity")
        labels = data.gu_name.tolist()
        y = range(len(data))
        ax.barh(y, data.mean_daily_boarding_per_1000_living_population, color="#E45756", alpha=.82, label="생활인구 1천 명당 일평균 승차")
        ax.set_yticks(list(y), labels); ax.set_title(f"{scope}: A안 2단계 점검 자치구")
        max_value = float(data.mean_daily_boarding_per_1000_living_population.max())
        ax.set_xlabel("생활인구 1천 명당 일평균 승차"); ax.set_xlim(0, max_value * 1.20); ax.grid(axis="x", alpha=.2); ax.set_axisbelow(True)
        for i, row in enumerate(data.itertuples(index=False)):
            ax.text(row.mean_daily_boarding_per_1000_living_population, i, f"  압력 {row.mean_boarding_per_stop_service_opportunity:.2f}", va="center", fontsize=9)
    fig.suptitle("2025 서울 자치구 A안: 수요·서비스기회 기반 보완 점검 결과", y=1.02, fontsize=14)
    fig.tight_layout(); fig.savefig(RESULT / "07_A안_자치구_2단계점검_결과.png", dpi=180, bbox_inches="tight"); plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(15, 8), sharex=False)
    for ax, scope in zip(axes, ["전체 시간대", "심야 23시~05시"]):
        data = stops.loc[(stops.analysis_scope.eq(scope)) & (stops.first_priority_month_count.ge(3))].nlargest(12, "mean_boarding_per_stop_service_opportunity").sort_values("mean_boarding_per_stop_service_opportunity")
        labels = (data.stop_name.fillna(data.stop_id).astype(str) + " (" + data.gu_name.astype(str) + ")").tolist()
        ax.barh(labels, data.mean_boarding_per_stop_service_opportunity, color="#4C78A8", height=.62)
        ax.set_title(f"{scope}: 지속·반복 1단계 정류장")
        ax.set_xlabel("서비스기회당 승차"); ax.grid(axis="x", alpha=.2); ax.set_axisbelow(True)
        for bar, row in zip(ax.patches, data.itertuples(index=False)):
            ax.text(bar.get_width(), bar.get_y() + bar.get_height()/2, f"  {row.mean_boarding_per_stop_service_opportunity:.2f} / {row.first_priority_month_count}개월", va="center", fontsize=8)
    fig.suptitle("2025 서울 정류장 A안: 지속·반복 잠재 우선 점검 신호", y=1.02, fontsize=14)
    fig.tight_layout(); fig.savefig(RESULT / "08_A안_정류장_지속반복_우선점검.png", dpi=180, bbox_inches="tight"); plt.close(fig)


def main() -> None:
    ANALYSIS.mkdir(parents=True, exist_ok=True); TABLEAU.mkdir(parents=True, exist_ok=True)
    gu_monthly, gu_summary = gu_data()
    route_monthly, route_summary = route_data()
    stop_monthly = stop_monthly_data()
    stop_annual = stop_summary(stop_monthly)
    gu_monthly.to_csv(ANALYSIS / "자치구_수요서비스기회_A안_월별_2025.csv", index=False, encoding="utf-8-sig")
    gu_summary.to_csv(ANALYSIS / "자치구_수요서비스기회_A안_종합_2025.csv", index=False, encoding="utf-8-sig")
    route_monthly.to_csv(ANALYSIS / "노선_수요서비스기회_A안_월별_2025.csv", index=False, encoding="utf-8-sig")
    route_summary.to_csv(ANALYSIS / "노선_수요서비스기회_A안_종합_2025.csv", index=False, encoding="utf-8-sig")
    stop_monthly.to_csv(ANALYSIS / "정류장_수요서비스기회_A안_월별_2025.csv", index=False, encoding="utf-8-sig")
    stop_annual.to_csv(ANALYSIS / "정류장_수요서비스기회_A안_종합_2025.csv", index=False, encoding="utf-8-sig")
    # Curated review list: the full table remains the source of record; this file
    # only exposes recurrent first-tier signals for an efficient human inspection.
    stop_annual.loc[stop_annual.first_priority_month_count.ge(3)].to_csv(
        ANALYSIS / "정류장_A안_우선점검_지속반복_2025.csv", index=False, encoding="utf-8-sig"
    )
    centers = pd.read_csv(TABLEAU / "자치구_종합비교_2025.csv", encoding="utf-8-sig")[['gu_name', 'map_longitude', 'map_latitude']].drop_duplicates()
    gu_summary.merge(centers, on="gu_name", how="left", validate="many_to_one").to_csv(TABLEAU / "자치구_수요서비스기회_A안_지도_2025.csv", index=False, encoding="utf-8-sig")
    qa = pd.DataFrame([
        ("gu_monthly_rows", len(gu_monthly)), ("gu_annual_rows", len(gu_summary)),
        ("route_monthly_rows", len(route_monthly)), ("route_annual_rows", len(route_summary)),
        ("stop_monthly_rows", len(stop_monthly)), ("stop_annual_rows", len(stop_annual)),
        ("stop_zero_service_with_boarding", int(stop_monthly.zero_service_with_boarding_flag.sum())),
        ("stop_missing_name", int(stop_annual.stop_name.isna().sum())),
    ], columns=["check_item", "value"])
    qa.to_csv(ROOT / "data" / "qa" / "A안_수요서비스기회_품질검사_2025.csv", index=False, encoding="utf-8-sig")
    write_readme_summary(gu_summary, route_summary, stop_annual)
    make_result_charts(gu_summary, stop_annual)
    print(f"완료: 자치구 {len(gu_summary):,}, 노선 {len(route_summary):,}, 정류장 {len(stop_annual):,} 행")


if __name__ == "__main__":
    main()
