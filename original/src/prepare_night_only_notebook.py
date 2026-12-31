"""Create and execute a 23:00-04:59 night-only version of the final analysis notebook.

The source notebook and all raw inputs remain unchanged.  This script only builds a
separate derived notebook, then clears its old outputs so that a fresh Run All result
can be stored in the new file.
"""

from pathlib import Path

import nbformat


PACKAGE = Path(__file__).resolve().parent
SOURCE = PACKAGE / "01_서울버스_수요공급_최종분석_최종본.ipynb"
TARGET = PACKAGE / "02_서울버스_심야_수요공급_최종분석.ipynb"


def code(source: str) -> str:
    return source.strip() + "\n"


def replace_cell(cells, index: int, source: str) -> None:
    cells[index]["source"] = code(source)


nb = nbformat.read(SOURCE, as_version=4)
cells = nb.cells

replace_cell(
    cells,
    0,
    """# 서울시 심야 버스 수요·운행 대리지표 분석 — 정류장 후보에서 자치구 점검 대상까지

## 분석 요약

이 노트북은 2025년 서울시 버스의 정류장·월·시간대 자료 중 **심야 23:00~04:59**만 사용한다. 승차 수요에 비해 운행횟수 대리지표가 상대적으로 낮게 관측되는 정류장을 탐색하고, A·B·C 후보 기준, 월별 변동계수(CV), 연결 노선, 생활인구 맥락을 함께 검토해 자치구 우선 점검 대상을 제시한다.

**분석 질문**: 심야 23:00~04:59에 서울의 어느 정류장에서 승차 수요가 운행 기회에 비해 상대적으로 높게 관측되며, 그러한 후보가 집중된 자치구는 어디인가?

**해석 경계**: 운행횟수는 차량 정원, 실제 배차간격, 결행, 혼잡도나 미탑승 수요를 알 수 없는 공급 **대리지표**다. 결과는 증편이 필요하다는 확정 결론이 아니라, 배차·막차·혼잡도·현장자료를 추가로 확인할 **우선 점검 후보**다.

**시간대 기준**: 모든 분석 표본은 23:00, 00:00, 01:00, 02:00, 03:00, 04:00의 여섯 시간만 포함한다. 주간 자료는 후보 선정, 생활인구 비교, 자치구 점수, 민감도 분석에서 모두 제외한다.

분석 흐름: 심야 전체 현황 → 월별·시간대별 EDA → 정류장·노선 EDA → A·B·C 후보 → 월별 CV → 후보 정류장·노선 → 생활인구 보조 해석 → 자치구 종합평가 → 최종 점검 대상 5곳.""",
)

replace_cell(
    cells,
    3,
    """# 팀원이 수정할 값은 이 셀에만 모았습니다.
# 본 분석은 심야 23:00~04:59만 사용합니다. 원자료·캐시는 읽기 전용입니다.
PROJECT_ROOT = None
DATA_DIR = None
CACHE_DIR = "cache_심야분석"
OUTPUT_DIR = "output_심야분석"

ANALYSIS_YEAR = 2025
NIGHT_HOURS = [23, 0, 1, 2, 3, 4]
DAY_HOURS = []  # 원자료 캐시는 보존하되, 분석용 데이터셋은 심야만 필터링한다.
ANALYSIS_PERIODS = ["심야"]
BATCH_SIZE = 300_000
FORCE_REBUILD_CACHE = False
MIN_VALID_MONTHS = 6
MIN_ROUTE_OPERATION_COUNT = 365
MIN_STOP_OPERATION_COUNT = 365
TOP_N_DISTRICTS = 5
RANDOM_SEED = 2025

assert len(NIGHT_HOURS) == 6
assert len(set(NIGHT_HOURS)) == 6
assert all(0 <= hour <= 23 for hour in NIGHT_HOURS)
SETTINGS = {
    "analysis_year": ANALYSIS_YEAR,
    "analysis_period": "심야 단일 분석",
    "night_hours": NIGHT_HOURS,
    "excluded_hours": "05:00~22:59",
    "batch_size": BATCH_SIZE,
    "min_valid_months": MIN_VALID_MONTHS,
    "min_route_operation_count": MIN_ROUTE_OPERATION_COUNT,
    "min_stop_operation_count": MIN_STOP_OPERATION_COUNT,
    "top_n_districts": TOP_N_DISTRICTS,
    "random_seed": RANDOM_SEED,
}
display(pd.DataFrame(SETTINGS.items(), columns=["설정", "값"]))""",
)

# The raw-data cache remains reusable because its content is all 24 hours.  Filter it
# immediately after loading, and calculate completeness diagnostics for the actual
# six-hour analysis universe rather than for the former whole-day universe.
replace_cell(
    cells,
    9,
    """cache_started = time.perf_counter()
CACHE_FILES = build_or_load_cache(DETAIL_PATH, force=FORCE_REBUILD_CACHE)
quality = pd.read_csv(CACHE_FILES["qa"])
flow = pd.read_csv(CACHE_FILES["flow"])
monthly_stop = pd.read_parquet(CACHE_FILES["monthly_stop"])
monthly_candidate = pd.read_parquet(CACHE_FILES["monthly_candidate"])

# 원자료 캐시는 전 시간대를 보존한다. 분석 직후 심야 여섯 시간만 별도 필터링한다.
monthly_stop = monthly_stop.loc[monthly_stop["hour"].isin(NIGHT_HOURS)].copy()
monthly_candidate = monthly_candidate.loc[monthly_candidate["hour"].isin(NIGHT_HOURS)].copy()
assert set(monthly_stop["hour"].dropna().unique()).issubset(NIGHT_HOURS)
assert set(monthly_candidate["hour"].dropna().unique()).issubset(NIGHT_HOURS)

month_diagnostic = monthly_stop.groupby("year_month", as_index=False).agg(
    원자료행수=("stop_id", "size"),
    승차합계=("boarding_count", "sum"),
    하차합계=("alighting_count", "sum"),
    운행합계=("bus_operation_count", "sum"),
    고유시간대수=("hour", "nunique"),
    고유정류장수=("stop_id", "nunique"),
)
print(f"캐시 준비 시간: {time.perf_counter() - cache_started:.1f}초")
print("분석 시간대: 23:00~04:59 (주간 제외)")
display(quality.style.format({"전체 대비 비율": "{:.2%}"}))
display(flow.style.format({"승차 합계": "{:,.0f}", "하차 합계": "{:,.0f}", "운행횟수 합계": "{:,.0f}"}))
display(month_diagnostic[["year_month", "고유정류장수", "고유시간대수", "운행합계"]])""",
)

replace_cell(
    cells,
    11,
    """## 4. 심야 월별 자료 완전성 검사

날짜 단위 원자료가 아닌 월별 시간대 누계이므로, 월이 완전한 한 달인지 직접 확정할 수 없다. 분석에 실제 사용한 심야 23:00~04:59 자료에서 행 수·정류장 수·시간대 수·운행량이 중앙값의 80% 미만인 월을 **완전성 의심 월**로 표시하고, 전체 월 포함과 해당 월 제외 결과를 민감도 분석으로 비교한다.""",
)
replace_cell(
    cells,
    12,
    """month_diagnostic = month_diagnostic.sort_values("year_month").copy()
for column in ["원자료행수", "고유정류장수", "고유시간대수", "운행합계"]:
    baseline = month_diagnostic[column].median()
    month_diagnostic[f"{column}_중앙값비"] = month_diagnostic[column].div(baseline) if baseline else np.nan
completeness_columns = [
    "원자료행수_중앙값비", "고유정류장수_중앙값비",
    "고유시간대수_중앙값비", "운행합계_중앙값비",
]
month_diagnostic["완전성 의심"] = month_diagnostic[completeness_columns].lt(0.8).any(axis=1)
month_diagnostic["운행 전월 대비"] = month_diagnostic["운행합계"].pct_change()
suspect_months = month_diagnostic.loc[month_diagnostic["완전성 의심"], "year_month"].astype(str).tolist()
display(month_diagnostic)
print("심야 완전성 의심 월:", suspect_months if suspect_months else "없음")""",
)
replace_cell(
    cells,
    13,
    """fig, axes = plt.subplots(1, 2, figsize=(14, 4))
month_diagnostic.plot(x="year_month", y=["원자료행수", "고유정류장수", "고유시간대수"], marker="o", ax=axes[0])
axes[0].set(title="심야 월별 관측 범위", xlabel="연월", ylabel="개수")
month_diagnostic.plot(x="year_month", y=["승차합계", "하차합계", "운행합계"], marker="o", ax=axes[1])
axes[1].set(title="심야 월별 원자료 누계", xlabel="연월", ylabel="월 누계")
plt.tight_layout()
plt.show()
display(Markdown(
    f"**해석**: 심야 완전성 의심 월은 {', '.join(suspect_months) if suspect_months else '검출되지 않았습니다'}. "
    "이는 실제 이용 변화와 수집기간 차이를 구분하지 못하는 신호이므로, 뒤의 민감도 분석에서 포함·제외 결과를 함께 비교합니다."
))""",
)

# Filter all derived datasets to the night universe before assigning the one analysis label.
cells[15]["source"] = cells[15]["source"].replace(
    '    output["시간대"] = np.where(output["hour"].isin(NIGHT_HOURS), "심야", "주간")',
    '    output = output.loc[output["hour"].isin(NIGHT_HOURS)].copy()\n    output["시간대"] = "심야"',
).replace('`월 × 주간/심야 × 정류장`', '`월 × 심야 × 정류장`')

replace_cell(cells, 16, "## 6. 서울 전체 심야(23:00~04:59)·월별·시간대별 EDA")
cells[18]["source"] = cells[18]["source"].replace("월별 서울 전체 일평균", "월별 서울 전체 심야 일평균").replace("시간대별 서울 전체 일평균", "심야 시간대별 서울 전체 일평균")
cells[18]["source"] = cells[18]["source"].replace("**해석**: 전체 승차 기준", "**해석**: 심야 분석 범위에서 승차 기준")

replace_cell(
    cells,
    19,
    """night_summary = annual_candidate_all.groupby("시간대", as_index=False).agg(
    일평균승차=("일평균 승차", "sum"),
    일평균하차=("일평균 하차", "sum"),
    일평균운행=("일평균 운행", "sum"),
)
night_summary["회당 승차"] = safe_ratio(night_summary["일평균승차"], night_summary["일평균운행"])
display(night_summary)
ax = night_summary.set_index("시간대")[["일평균승차", "일평균하차", "일평균운행"]].plot(kind="bar", figsize=(7, 4), color=["#6b5b95", "#8a7db8", "#b0a5d8"])
ax.set(title="심야 23:00~04:59 서울 전체 일평균", xlabel="분석 시간대", ylabel="일평균 규모")
plt.tight_layout()
plt.show()
display(Markdown(
    f"**해석**: 심야 23:00~04:59 전체에서 일평균 승차는 {night_summary.iloc[0]['일평균승차']:,.0f}명, "
    f"운행기록은 {night_summary.iloc[0]['일평균운행']:,.0f}회입니다. 후보 기준은 이 심야 정류장 분포 안에서만 계산합니다."
))""",
)

replace_cell(cells, 20, cells[20]["source"].replace("## 7. 정류장 일반 EDA", "## 7. 심야 정류장 일반 EDA"))
cells[21]["source"] = cells[21]["source"].replace('for period in ["주간", "심야"]:', 'for period in ANALYSIS_PERIODS:')
replace_cell(
    cells,
    22,
    """night_concentration = annual_all.loc[annual_all["시간대"].eq("심야")].copy()
night_concentration["심야 승차 비율"] = night_concentration["일평균 승차"].div(night_concentration["일평균 승차"].sum())
display(night_concentration.nlargest(15, "일평균 승차")[[
    "stop_name", "ars_id", "gu_name", "일평균 승차", "일평균 운행", "회당 승차", "심야 승차 비율"
]].style.format({"심야 승차 비율": "{:.2%}"}))""",
)
cells[23]["source"] = cells[23]["source"].replace("## 8. 노선 일반 EDA", "## 8. 심야 연결 노선 일반 EDA")
cells[24]["source"] = cells[24]["source"].replace(
    '        x["시간대"] = np.where(x["hour"].isin(NIGHT_HOURS), "심야", "주간")',
    '        x = x.loc[x["hour"].isin(NIGHT_HOURS)].copy()\n        x["시간대"] = "심야"',
).replace('for period in ["주간", "심야"]:', 'for period in ANALYSIS_PERIODS:')
cells[25]["source"] = cells[25]["source"].replace("## 9. 정류장 수요·운행 관계와 회당 승차 분포", "## 9. 심야 정류장 수요·운행 관계와 회당 승차 분포")
replace_cell(
    cells,
    26,
    """subset = annual_candidate_all.loc[annual_candidate_all["회당 승차"].notna()]
fig, axes = plt.subplots(1, 2, figsize=(14, 4))
axes[0].scatter(subset["일평균 운행"], subset["일평균 승차"], s=8, alpha=0.3, color="#6b5b95")
clipped = subset["회당 승차"].clip(upper=subset["회당 승차"].quantile(0.99))
axes[1].hist(clipped, bins=40, color="#6b5b95", alpha=0.7)
axes[0].set(title="심야 정류장 승차와 운행 관계", xlabel="일평균 운행 (회/일)", ylabel="일평균 승차 (명/일)")
axes[1].set(title="심야 회당 승차 분포 (상위 1% 절단 표시)", xlabel="회당 승차 (명/회)", ylabel="정류장 수")
plt.tight_layout()
plt.show()
display(Markdown("**해석**: 산점도는 심야 시간대 안에서 승차와 운행의 관계를 탐색하는 그림이며, 한 점이 곧 공급 부족을 뜻하지는 않습니다. 회당 승차 분포의 긴 꼬리는 후보 기준을 여러 방법으로 교차 점검하는 이유입니다."))""",
)
cells[27]["source"] = cells[27]["source"].replace("A·B·C는 주간과 심야 각각의 분석 가능 정류장 분포 안에서 계산한다.", "A·B·C는 심야 23:00~04:59의 분석 가능 정류장 분포 안에서 계산한다.")
cells[28]["source"] = cells[28]["source"].replace('for period in ["주간", "심야"]:', 'for period in ANALYSIS_PERIODS:')
cells[30]["source"] = cells[30]["source"].replace("시간대별 방법론 후보 수", "심야 방법론별 후보 수")
cells[32]["source"] = cells[32]["source"].replace('for period in ["주간", "심야"]:', 'for period in ANALYSIS_PERIODS:')
replace_cell(
    cells,
    33,
    """subset = final_candidates.loc[final_candidates["시간대"].eq("심야")]
fig, axes = plt.subplots(1, 2, figsize=(14, 4))
axes[0].hist(subset["회당승차CV"].dropna(), bins=25, color="#6b5b95", alpha=0.7)
axes[1].scatter(subset["회당승차CV"], subset["회당 승차"], s=14, alpha=0.55, color="#6b5b95")
axes[0].set(title="심야 최종 후보의 회당 승차 CV 분포", xlabel="월별 회당 승차 CV", ylabel="후보 수")
axes[1].set(title="심야 후보 부담 수준과 월별 변동성", xlabel="월별 회당 승차 CV", ylabel="회당 승차")
plt.tight_layout()
plt.show()""",
)
cells[35]["source"] = cells[35]["source"].replace('for period in ["주간", "심야"]:', 'for period in ANALYSIS_PERIODS:')
cells[39]["source"] = cells[39]["source"].replace(
    '        x["시간대"] = np.where(x["hour"].isin(NIGHT_HOURS), "심야", "주간")',
    '        x = x.loc[x["hour"].isin(NIGHT_HOURS)].copy()\n        x["시간대"] = "심야"',
)
cells[40]["source"] = cells[40]["source"].replace("## 14. 생활인구 보조 분석", "## 14. 심야 생활인구 보조 분석")
cells[41]["source"] = cells[41]["source"].replace(
    'living_raw["시간대"] = np.where(living_raw["hour"].isin(NIGHT_HOURS), "심야", "주간")',
    'living_raw = living_raw.loc[living_raw["hour"].isin(NIGHT_HOURS)].copy()\nliving_raw["시간대"] = "심야"',
)
replace_cell(
    cells,
    42,
    """subset = living_context.loc[living_context["시간대"].eq("심야")]
fig, axis = plt.subplots(figsize=(7, 4))
axis.scatter(subset["생활인구 천명당 운행"], subset["생활인구 천명당 승차"], s=45, alpha=0.7, color="#6b5b95")
for _, row in subset.nlargest(5, "생활인구 천명당 승차").iterrows():
    axis.annotate(row["gu_name"], (row["생활인구 천명당 운행"], row["생활인구 천명당 승차"]), fontsize=8)
axis.set(title="심야 생활인구 맥락", xlabel="생활인구 천명당 일평균 운행", ylabel="생활인구 천명당 일평균 승차")
plt.tight_layout()
plt.show()""",
)
cells[43]["source"] = cells[43]["source"].replace("## 15. 자치구 종합평가와 민감도 분석", "## 15. 심야 자치구 종합평가와 민감도 분석")
cells[44]["source"] = cells[44]["source"].replace('for period in ["주간", "심야"]:', 'for period in ANALYSIS_PERIODS:')
replace_cell(
    cells,
    46,
    """subset = district_rank.loc[district_rank["시간대"].eq("심야")].head(TOP_N_DISTRICTS)
fig, axis = plt.subplots(figsize=(7, 4))
axis.barh(subset["gu_name"], subset["자치구 종합점수"], color="#6b5b95")
axis.invert_yaxis()
axis.set(title="심야 최종 점검 대상 자치구", xlabel="설계된 상대 종합점수", ylabel="자치구")
plt.tight_layout()
plt.show()
display(Markdown("**해석**: 여러 시나리오에서 상위 5위에 반복되는 자치구는 심야 기준에서 상대적으로 안정적인 점검 대상이고, 유지 횟수가 낮은 자치구는 가중치·월 선택에 민감한 결과로 해석합니다."))""",
)
replace_cell(
    cells,
    47,
    """## 16. 최종 결론: 심야 자치구 5곳과 후속 점검사항

아래 표는 심야 23:00~04:59의 기본 종합점수 기준 상위 5개 자치구를 정리한 것이다. 관련 정류장과 노선은 우선 확인에 도움이 되는 사례이며, 증편·노선변경의 확정 근거는 아니다.""",
)
cells[49]["source"] = cells[49]["source"].replace('for period in ["주간", "심야"]:', 'for period in ANALYSIS_PERIODS:').replace(
    '"주간·심야 시간 중복": bool(set(NIGHT_HOURS) & set(DAY_HOURS)),\n    "24시간 전체 포함": sorted(NIGHT_HOURS + DAY_HOURS) == list(range(24)),',
    '"심야 분석시간 수": len(NIGHT_HOURS),\n    "심야 외 시간 포함": bool(set(monthly_stop["hour"].dropna().unique()) - set(NIGHT_HOURS)),',
)

# Clear stale outputs before the executed version is generated.
for cell in cells:
    if cell.cell_type == "code":
        cell["outputs"] = []
        cell["execution_count"] = None

nbformat.write(nb, TARGET)
print(f"Created: {TARGET}")
