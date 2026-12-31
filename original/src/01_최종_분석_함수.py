"""최종 분석 노트북에서 사용하는 함수 모음.

노트북을 위에서 아래로 실행하면 이 파일을 불러와 분석한다.
입력 데이터는 읽기만 하고, 생성물은 이 폴더의 results에만 저장한다.
"""
from pathlib import Path
import os
import math

# 공유 폴더 안에 글꼴 캐시를 두어 Windows 사용자 폴더 권한에 의존하지 않는다.
os.environ.setdefault("MPLCONFIGDIR", str(Path.cwd() / ".matplotlib"))
import matplotlib
# Jupyter 밖에서 실행해도 그래프 창을 열지 않고 PNG 파일로 저장한다.
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

# Windows 한글 레이블이 네모로 보이지 않도록 설정한다.
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False


BASE = Path.cwd()
DATA = BASE / "data"
RESULTS = BASE / "results"
GU_FILE = DATA / "서울버스_생활인구_자치구_월_시간대_분석준비_2025.csv"
DETAIL_FILE = DATA / "서울버스_노선_정류장_월_시간대_분석준비_2025.parquet"
ROUTE_REF = DATA / "reference" / "노선_기준정보_2025.csv"
STOP_REF = DATA / "reference" / "서울_정류장_자치구_기준정보_2025.csv"
SCOPES = {"전체 시간대": None, "심야 23시~05시": {23, 0, 1, 2, 3, 4, 5}}


def check_input_files():
    """팀원이 실행 전 입력 파일이 있는지 확인할 때 사용한다."""
    rows = []
    for label, path in {
        "자치구 결합본": GU_FILE,
        "노선·정류장 상세층": DETAIL_FILE,
        "노선 기준정보": ROUTE_REF,
        "정류장 기준정보": STOP_REF,
    }.items():
        rows.append({"파일 역할": label, "경로": str(path), "존재": path.exists()})
    return pd.DataFrame(rows)


def add_basic_metrics(frame):
    """승차·하차는 보존하고, 합계 이용량과 일평균 지표를 추가한다."""
    out = frame.copy()
    out["stop_usage_count"] = out["boarding_count"] + out["alighting_count"]
    out["daily_average_stop_usage_count"] = out["stop_usage_count"] / out["calendar_day_count"]
    out["daily_average_bus_operation_count"] = out["bus_operation_count"] / out["calendar_day_count"]
    out["stop_usage_per_operation"] = out["stop_usage_count"].div(
        out["bus_operation_count"].where(out["bus_operation_count"].gt(0))
    )
    return out


def add_a_flags(frame, group_columns):
    """A안: 이용량 상위 25%, 운행횟수 하위 25%, 이용량/운행횟수 상위 25%."""
    out = frame.copy()
    grouped = out.groupby(group_columns, observed=True)
    out["A_이용량_상위25기준"] = grouped["daily_average_stop_usage_count"].transform(lambda x: x.quantile(0.75))
    out["A_운행횟수_하위25기준"] = grouped["daily_average_bus_operation_count"].transform(lambda x: x.quantile(0.25))
    out["A_압력_상위25기준"] = grouped["stop_usage_per_operation"].transform(lambda x: x.quantile(0.75))
    out["A_고이용량"] = out["daily_average_stop_usage_count"].ge(out["A_이용량_상위25기준"])
    out["A_저운행횟수"] = out["daily_average_bus_operation_count"].le(out["A_운행횟수_하위25기준"])
    out["A_고압력"] = out["stop_usage_per_operation"].ge(out["A_압력_상위25기준"])
    out["A안_후보"] = out[["A_고이용량", "A_저운행횟수", "A_고압력"]].all(axis=1)
    return out


def add_z_score(frame, group_columns):
    """로그 변환 후 Z점수로 이용량은 높고 운행횟수는 낮은 정도를 점수화한다."""
    out = frame.copy()
    out["log_stop_usage"] = np.log1p(out["daily_average_stop_usage_count"])
    out["log_operation"] = np.log1p(out["daily_average_bus_operation_count"])

    def z(value):
        sd = value.std(ddof=0)
        return (value - value.mean()) / sd if pd.notna(sd) and sd > 0 else pd.Series(0.0, index=value.index)

    grouped = out.groupby(group_columns, observed=True)
    out["Z_정류장_이용량"] = grouped["log_stop_usage"].transform(z)
    out["Z_운행횟수"] = grouped["log_operation"].transform(z)
    # 두 Z점수의 차이도 집단 안에서 한 번 더 표준화한다.
    # 이렇게 해야 B안의 1점 이상이 '불균형 점수가 같은 집단 평균보다 1표준편차 이상'이라는 뜻이 된다.
    out["B_불균형_원점수"] = out["Z_정류장_이용량"] - out["Z_운행횟수"]
    out["B_불균형_Z점수"] = grouped["B_불균형_원점수"].transform(z)
    out["B안_순위"] = grouped["B_불균형_Z점수"].rank(method="dense", ascending=False).astype(int)
    out["B안_후보"] = out["B_불균형_Z점수"].ge(1.0)
    out["교차확인"] = np.select(
        [out["A안_후보"] & out["B안_후보"], out["A안_후보"], out["B안_후보"]],
        ["A·B 공통 후보", "A안만 후보", "B안만 후보"],
        default="일반 사례",
    )
    return out


def make_gu_monthly():
    """자치구 결합본은 생활인구를 유지한 채 월별·전체/심야 표를 만든다."""
    raw = pd.read_csv(GU_FILE, dtype={"gu_code": "string"})
    all_parts = []
    for scope, hours in SCOPES.items():
        selected = raw if hours is None else raw.loc[raw["hour"].isin(hours)]
        x = selected.groupby(["year_month", "gu_code", "gu_name"], as_index=False).agg(
            boarding_count=("boarding_count", "sum"),
            alighting_count=("alighting_count", "sum"),
            bus_operation_count=("bus_operation_count", "sum"),
            average_living_population=("average_living_population", "mean"),
            calendar_day_count=("calendar_day_count", "first"),
        )
        x["analysis_scope"] = scope
        all_parts.append(x)
    monthly = add_basic_metrics(pd.concat(all_parts, ignore_index=True))
    monthly["daily_stop_usage_per_1000_living_population"] = (
        monthly["daily_average_stop_usage_count"] / monthly["average_living_population"] * 1000
    )
    return monthly


def aggregate_detail_monthly():
    """큰 Parquet를 한꺼번에 메모리에 올리지 않고, 배치별로 노선·정류장을 집계한다."""
    columns = ["year_month", "hour", "route_id", "stop_id", "gu_code", "gu_name", "boarding_count", "alighting_count", "bus_operation_count"]
    route_parts, stop_parts = [], []
    parquet = pq.ParquetFile(DETAIL_FILE)
    for batch in parquet.iter_batches(columns=columns, batch_size=300_000):
        x = batch.to_pandas()
        x["route_id"] = x["route_id"].astype("string")
        x["stop_id"] = x["stop_id"].astype("string")
        x["gu_code"] = x["gu_code"].astype("string")
        for scope, hours in SCOPES.items():
            y = x if hours is None else x.loc[x["hour"].isin(hours)]
            if y.empty:
                continue
            route = y.groupby(["year_month", "route_id"], as_index=False)[["boarding_count", "alighting_count", "bus_operation_count"]].sum()
            route["analysis_scope"] = scope
            route_parts.append(route)
            stop = y.groupby(["year_month", "gu_code", "gu_name", "stop_id"], as_index=False)[["boarding_count", "alighting_count", "bus_operation_count"]].sum()
            stop["analysis_scope"] = scope
            stop_parts.append(stop)
    route_monthly = pd.concat(route_parts, ignore_index=True).groupby(["analysis_scope", "year_month", "route_id"], as_index=False)[["boarding_count", "alighting_count", "bus_operation_count"]].sum()
    stop_monthly = pd.concat(stop_parts, ignore_index=True).groupby(["analysis_scope", "year_month", "gu_code", "gu_name", "stop_id"], as_index=False)[["boarding_count", "alighting_count", "bus_operation_count"]].sum()
    for x in (route_monthly, stop_monthly):
        x["calendar_day_count"] = pd.to_datetime(x["year_month"].astype(str) + "01").dt.days_in_month
    return route_monthly, stop_monthly


def make_annual(monthly, entity_columns):
    """월 누계는 먼저 연간 합계로 더하고, 분석 기간 일수로 나눠 연간 일평균을 만든다."""
    keys = ["analysis_scope", *entity_columns]
    annual = monthly.groupby(keys, as_index=False).agg(
        boarding_count=("boarding_count", "sum"),
        alighting_count=("alighting_count", "sum"),
        bus_operation_count=("bus_operation_count", "sum"),
        calendar_day_count=("calendar_day_count", "sum"),
    )
    annual = add_basic_metrics(annual)
    annual = add_a_flags(annual, ["analysis_scope"])
    annual = add_z_score(annual, ["analysis_scope"])
    return annual


def add_monthly_persistence(annual, monthly, entity_columns):
    """연간 후보가 월별 A안 신호에서도 몇 달 반복됐는지 붙인다."""
    x = monthly if "daily_average_stop_usage_count" in monthly.columns else add_basic_metrics(monthly)
    x = add_a_flags(x, ["analysis_scope", "year_month"])
    keys = ["analysis_scope", *entity_columns]
    repeat = x.groupby(keys, as_index=False).agg(
        A안_신호_월수=("A안_후보", "sum"),
        관측_월수=("year_month", "nunique"),
    )
    repeat["A안_월별반복"] = pd.cut(
        repeat["A안_신호_월수"],
        bins=[-1, 0, 2, 5, float("inf")],
        labels=["월별 A안 신호 없음", "일시형(1~2개월)", "반복형(3~5개월)", "지속형(6개월 이상)"],
    ).astype(str)
    return annual.merge(repeat, on=keys, how="left", validate="one_to_one")


def attach_names(route_annual, stop_annual):
    """ID만 있는 상세 결과에 기준정보의 사람이 읽을 이름을 붙인다."""
    route_ref = pd.read_csv(ROUTE_REF, dtype={"route_id": "string"})
    stop_ref = pd.read_csv(STOP_REF, dtype={"stop_id": "string"})
    route = route_annual.merge(route_ref, on="route_id", how="left", validate="many_to_one")
    keep = [x for x in ["stop_id", "stop_name", "ars_id", "longitude", "latitude"] if x in stop_ref.columns]
    stop = stop_annual.merge(stop_ref[keep], on="stop_id", how="left", validate="many_to_one")
    return route, stop


def make_top_bottom_table(frame, label_column, scope, n=10):
    """기술통계 설명용 상·하위 사례 표를 만든다."""
    x = frame.loc[frame["analysis_scope"].eq(scope)].copy()
    fields = ["daily_average_stop_usage_count", "daily_average_bus_operation_count", "stop_usage_per_operation"]
    rows = []
    for field in fields:
        for direction, ascending in [("상위", False), ("하위", True)]:
            part = x.sort_values(field, ascending=ascending).head(n).copy()
            part["비교지표"] = field
            part["구분"] = direction
            rows.append(part[[label_column, "비교지표", "구분", field]])
    return pd.concat(rows, ignore_index=True)


def candidate_summary(frame, label_column):
    columns = ["analysis_scope", label_column, "daily_average_stop_usage_count", "daily_average_bus_operation_count", "stop_usage_per_operation", "B_불균형_Z점수", "A안_후보", "B안_후보", "교차확인"]
    columns += [x for x in ["A안_신호_월수", "A안_월별반복"] if x in frame.columns]
    return frame.loc[frame["A안_후보"] | frame["B안_후보"], columns].sort_values(["analysis_scope", "B_불균형_Z점수"], ascending=[True, False])


def plot_distribution(frame, label, scope):
    """점 하나가 분석 단위 하나인 이용량-운행횟수 산점도를 만든다."""
    x = frame.loc[frame["analysis_scope"].eq(scope)].copy()
    color = x["교차확인"].map({"A·B 공통 후보": "#D1495B", "A안만 후보": "#F4A261", "B안만 후보": "#457B9D", "일반 사례": "#B8C4CE"})
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.scatter(x["daily_average_bus_operation_count"], x["daily_average_stop_usage_count"], c=color, alpha=0.75, s=45)
    ax.set_xscale("symlog")
    ax.set_yscale("symlog")
    ax.set_xlabel("일평균 운행횟수 (로그 눈금)")
    ax.set_ylabel("일평균 정류장 이용량 (로그 눈금)")
    ax.set_title(f"{label} · {scope}: 이용량과 운행횟수")
    for name, c in [("A·B 공통 후보", "#D1495B"), ("A안만 후보", "#F4A261"), ("B안만 후보", "#457B9D")]:
        ax.scatter([], [], c=c, label=name)
    ax.legend(frameon=False)
    ax.grid(alpha=0.2)
    fig.tight_layout()
    return fig


def plot_top10(frame, label_column, label, scope):
    """발표에서 바로 사용할 수 있는 이용량 상위 10개 막대그래프를 만든다."""
    x = frame.loc[frame["analysis_scope"].eq(scope)].nlargest(10, "daily_average_stop_usage_count").sort_values("daily_average_stop_usage_count")
    # 동명 정류장·노선도 구별할 수 있도록 ID를 함께 표시한다.
    id_column = next((col for col in ["stop_id", "route_id", "gu_code"] if col in x.columns), None)
    x["_display_label"] = x[label_column].fillna("이름 미상").astype(str)
    if id_column:
        x["_display_label"] = x["_display_label"] + " [" + x[id_column].astype(str) + "]"
    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.barh(x["_display_label"], x["daily_average_stop_usage_count"], color="#457B9D")
    ax.set_xlabel("일평균 정류장 이용량")
    ax.set_title(f"{label} · {scope}: 정류장 이용량 상위 10")
    ax.grid(axis="x", alpha=0.2)
    fig.tight_layout()
    return fig


def run_analysis():
    """노트북의 실행 셀에서 한 번 호출하는 전체 분석 함수."""
    RESULTS.mkdir(exist_ok=True)
    gu_monthly = make_gu_monthly()
    route_monthly, stop_monthly = aggregate_detail_monthly()
    gu_annual = make_annual(gu_monthly, ["gu_code", "gu_name"])
    route_annual = make_annual(route_monthly, ["route_id"])
    stop_annual = make_annual(stop_monthly, ["gu_code", "gu_name", "stop_id"])
    gu_annual = add_monthly_persistence(gu_annual, gu_monthly, ["gu_code", "gu_name"])
    route_annual = add_monthly_persistence(route_annual, route_monthly, ["route_id"])
    stop_annual = add_monthly_persistence(stop_annual, stop_monthly, ["gu_code", "gu_name", "stop_id"])
    route_annual, stop_annual = attach_names(route_annual, stop_annual)

    outputs = {"자치구": gu_annual, "노선": route_annual, "정류장": stop_annual}
    label_columns = {"자치구": "gu_name", "노선": "route_number", "정류장": "stop_name"}
    for unit, frame in outputs.items():
        frame.to_csv(RESULTS / f"{unit}_연간_분석결과.csv", index=False, encoding="utf-8-sig")
        candidate_summary(frame, label_columns[unit]).to_csv(RESULTS / f"{unit}_A_B_후보비교.csv", index=False, encoding="utf-8-sig")
        for scope in SCOPES:
            make_top_bottom_table(frame, label_columns[unit], scope).to_csv(RESULTS / f"{unit}_{scope}_기술통계_상하위10.csv", index=False, encoding="utf-8-sig")
            plot_distribution(frame, unit, scope).savefig(RESULTS / f"{unit}_{scope}_산점도.png", dpi=160, bbox_inches="tight")
            plot_top10(frame, label_columns[unit], unit, scope).savefig(RESULTS / f"{unit}_{scope}_이용량상위10.png", dpi=160, bbox_inches="tight")
            plt.close("all")
    return outputs
