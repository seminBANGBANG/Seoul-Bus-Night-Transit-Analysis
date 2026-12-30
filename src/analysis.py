"""서울 심야버스 | 개인 방법론의 재현용 발췌·정리본.

출처: 방세민 협업일지 2026-09-04, 09-07의 방법론 설계,
심야 최종 분석.ipynb 29, 45셀 및 서울버스_심야_통합분석.ipynb
7, 9, 52, 57, 60, 69~70셀. 팀 통합본의 단독 저작을 주장하지 않는다.
입력은 로컬 파일로만 처리한다. 자료 배포 권한은 별도 확인한다.

실행: Python 3.13 / pandas 3.1.0, numpy 2.5.4, pyarrow 26.0.0, matplotlib
python analysis.py all_bus_detail.parquet --living living_population.csv
python analysis.py combined.csv --stops stops.csv --living living_population.csv
CSV는 2025년 팀 결합본의 CP949 열 구성, stops는 UTF-8 stop_id,gu_name,
living은 UTF-8 hour,gu_name,average_living_population 열을 사용한다.
생활인구 입력을 생략하면 7개 조건만 계산한다. --output-dir로 CSV와 차트의 저장 폴더를 지정한다.

공식 자료는 아래 페이지의 파일 또는 API 안내에서 직접 받는다.
승하차: https://data.seoul.go.kr/dataList/OA-12913/S/1/datasetView.do
운행: https://data.seoul.go.kr/dataList/OA-21220/S/1/datasetView.do
노선: https://data.seoul.go.kr/dataList/OA-21230/A/1/datasetView.do
정류장: https://data.seoul.go.kr/dataList/OA-21231/A/1/datasetView.do
생활인구: https://data.seoul.go.kr/dataList/OA-15439/S/1/datasetView.do
출처: 서울특별시·KT, 서울시 통신데이터.
공식 파일과 팀 결합본은 구조가 다르다. 월·노선·정류장·시간 키를 대조하고
서울 25개 자치구의 정류장 기준표를 준비한 뒤 결합한 CSV를 입력한다.
원본 결합 자료와 팀 코드는 이 파일에 포함하지 않는다.
"""
import argparse
import calendar
from pathlib import Path

import numpy as np
import pandas as pd

HOURS = [23, 0, 1, 2, 3, 4]
MEASURES = ["boarding_count", "alighting_count", "bus_operation_count"]
KEYS = ["year_month", "hour", "route_id", "stop_id", "gu_name", *MEASURES]


def require_columns(frame, columns, label):
    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"{label} 필수 열 누락: {', '.join(missing)}")


def read_months(path, stops, encoding):
    """팀 정제 Parquet 또는 시간대별 승하차·운행 결합 CSV를 월 단위로 읽는다."""
    if path.suffix.lower() == ".parquet":
        for month in range(202501, 202513):
            yield pd.read_parquet(path, filters=[("year_month", "=", month),
                                                ("hour", "in", HOURS)])
        return
    if stops is None:
        raise ValueError("CSV 입력에는 정류장 ID와 자치구 매핑이 필요합니다.")
    reference = pd.read_csv(stops, dtype=str)
    require_columns(reference, ["stop_id", "gu_name"], "정류장 기준표")
    reference["stop_id"] = reference.stop_id.str.strip().str.replace(r"^(-?\d+)\.0+$", r"\1", regex=True)
    reference["gu_name"] = reference.gu_name.str.strip()
    if reference.stop_id.isna().any() or reference.stop_id.eq("").any():
        raise ValueError("정류장 기준표의 ID가 비어 있습니다.")
    lookup = reference.set_index("stop_id")["gu_name"]
    if not lookup.index.is_unique:
        raise ValueError("정류장 ID 중복")
    # 서울 25개 자치구에 연결된 정류장만 포함한다.
    frame = pd.read_csv(path, encoding=encoding, dtype=str)
    required = ["사용년월", "정류장_ID", "노선_ID"]
    for hour in HOURS:
        label = "00" if hour == 0 else str(hour)
        required.extend([label + "시승차총승객수", label + "시하차총승객수", f"버스운행횟수_{hour:02d}시"])
    require_columns(frame, required, "결합 CSV")
    frame["정류장_ID"] = frame["정류장_ID"].str.strip().str.replace(r"^(-?\d+)\.0+$", r"\1", regex=True)
    if frame["정류장_ID"].isna().any() or frame["정류장_ID"].eq("").any():
        raise ValueError("결합 CSV의 정류장 ID가 비어 있습니다.")
    frame = frame.loc[frame["정류장_ID"].isin(lookup.dropna().index)]
    for month in range(202501, 202513):
        rows = frame.loc[frame["사용년월"].eq(str(month))]
        ids = rows["정류장_ID"].str.strip()
        parts = []
        for hour in HOURS:
            label = "00" if hour == 0 else str(hour)
            parts.append(pd.DataFrame({
                "year_month": month, "hour": hour,
                "route_id": rows["노선_ID"], "stop_id": ids,
                "gu_name": ids.map(lookup),
                "boarding_count": rows[label + "시승차총승객수"],
                "alighting_count": rows[label + "시하차총승객수"],
                "bus_operation_count": rows[f"버스운행횟수_{hour:02d}시"],
            }))
        yield pd.concat(parts, ignore_index=True)


def prepare(path, stops=None, encoding="cp949"):
    """셀 7. 수요 현황과 비율용 집계를 분리하고 배치 경계에 의존하지 않는다."""
    totals, parts, audit = [], [], []
    mapping = {}
    for month, frame in enumerate(read_months(path, stops, encoding), 202501):
        require_columns(frame, KEYS, f"{month} 입력")
        x = frame[KEYS].copy()
        for key in ["route_id", "stop_id"]:
            x[key] = x[key].astype("string").str.strip().str.replace(r"^(-?\d+)\.0+$", r"\1", regex=True)
        x["gu_name"] = x.gu_name.astype("string").str.strip()
        if x[["stop_id", "route_id", "gu_name"]].isna().any().any() or x[["stop_id", "route_id", "gu_name"]].eq("").any().any():
            raise ValueError(f"{month} 정류장 ID, 노선 ID 또는 자치구가 비어 있습니다.")
        pairs = x[["stop_id", "gu_name"]].drop_duplicates()
        if pairs.stop_id.duplicated().any():
            raise ValueError(f"{month} 동일 정류장에 여러 자치구가 연결되었습니다.")
        for stop_id, district in pairs.itertuples(index=False, name=None):
            if mapping.setdefault(stop_id, district) != district:
                raise ValueError(f"{month} 정류장 ID {stop_id}의 자치구가 이전 월과 다릅니다.")
        try:
            x[MEASURES] = x[MEASURES].apply(pd.to_numeric, errors="raise")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{month} 승차·하차·운행 값에 숫자가 아닌 항목이 있습니다.") from exc
        if (set(x.hour) != set(HOURS) or not x.year_month.eq(month).all()
                or x.drop(columns="gu_name").isna().any().any()
                or not np.isfinite(x[MEASURES].to_numpy(dtype=float)).all()
                or (x[MEASURES] < 0).any().any()):
            raise ValueError(f"{month} 심야 6시간, 월, 결측값, 음수 또는 무한대 값을 확인하세요.")
        clean = x.drop_duplicates(KEYS)
        bad = clean.boarding_count.gt(0) & clean.bus_operation_count.eq(0)
        audit.append([len(x), len(x) - len(clean), bad.sum()])
        totals.append(clean.groupby("hour")[MEASURES].sum())
        eligible = clean.loc[~bad]
        parts.append(eligible.groupby(["year_month", "stop_id", "gu_name"],
                                      dropna=False)[MEASURES].sum().reset_index())
    monthly = pd.concat(parts, ignore_index=True)
    if monthly.duplicated(["year_month", "stop_id"]).any():
        raise ValueError("동일 정류장의 자치구 매핑을 확인하세요.")
    return monthly, pd.concat(totals).groupby(level=0).sum(), np.sum(audit, axis=0)


def annual(monthly):
    """셀 9. 유효 월의 달력일수 합을 분모로 사용한다."""
    days = monthly.year_month.map(lambda m: calendar.monthrange(2025, int(m) % 100)[1])
    x = monthly.drop(columns="year_month").assign(days=days).groupby(["stop_id", "gu_name"], dropna=False).sum(numeric_only=True)
    x["일평균 승차"] = x.boarding_count / x.days
    x["일평균 운행"] = x.bus_operation_count / x.days
    x["회당 승차"] = x.boarding_count / x.bus_operation_count.replace(0, np.nan)
    return x.reset_index()


def select_candidates(frame):
    """통합 52셀의 A·B·C 산식. 단일 심야 범위만 처리하도록 정리했다."""
    x = frame.loc[frame.bus_operation_count.gt(0) & frame["회당 승차"].notna()].copy()
    demand = x["일평균 승차"]
    operation = x["일평균 운행"]
    pressure = x["회당 승차"]
    x["A안"] = (
        demand.ge(demand.quantile(0.75))
        & operation.le(operation.quantile(0.25))
        & pressure.ge(pressure.quantile(0.75))
    )
    x["B안 점수"] = demand.rank(pct=True) + (1 - operation.rank(pct=True)) + pressure.rank(pct=True)
    x["B안"] = x["B안 점수"].ge(x["B안 점수"].quantile(0.95))

    def stable_z(values):
        std = values.std(ddof=0)
        return (values - values.mean()) / std if std > 0 else pd.Series(0.0, index=values.index)

    demand_z = stable_z(np.log1p(demand))
    operation_z = stable_z(np.log1p(operation))
    x["C안 점수"] = demand_z - operation_z
    x["C안"] = x["C안 점수"].ge(x["C안 점수"].quantile(0.95))
    x["충족 기준 수"] = x[["A안", "B안", "C안"]].sum(axis=1)
    return x


def evaluate(monthly):
    frame = annual(monthly)
    all_stops = select_candidates(frame)
    selected = all_stops.loc[all_stops["충족 기준 수"].ge(2)].copy()
    ratio = monthly.boarding_count / monthly.bus_operation_count.replace(0, np.nan)
    groups = ratio.groupby(monthly.stop_id)
    cv = groups.std(ddof=1) / groups.mean().replace(0, np.nan)
    selected["CV"] = selected.stop_id.map(cv.where(groups.count().ge(6)))
    return frame, all_stops, selected


def living_means(living, districts):
    require_columns(living, ["hour", "gu_name", "average_living_population"], "생활인구")
    hours = pd.to_numeric(living.hour, errors="coerce")
    if hours.isna().any() or not hours.isin(range(24)).all():
        raise ValueError("생활인구 시간대는 0~23의 정수여야 합니다.")
    night = living.loc[hours.isin(HOURS), ["gu_name", "average_living_population"]].copy()
    night["gu_name"] = night.gu_name.astype("string").str.strip()
    values = pd.to_numeric(night.average_living_population, errors="coerce")
    if (night.gu_name.isna().any() or night.gu_name.eq("").any()
            or values.isna().any() or not np.isfinite(values.to_numpy(dtype=float)).all()
            or values.le(0).any()):
        raise ValueError("심야 생활인구에 자치구 누락, 결측값, 0 또는 음수·무한대가 있습니다.")
    means = values.groupby(night.gu_name).mean()
    missing = set(districts) - set(means.index)
    if missing:
        raise ValueError(f"생활인구 자료가 없는 자치구: {', '.join(sorted(missing))}")
    return means


def district_scores(frame, selected, living, weight=0.30, use_cv=True, use_living=False):
    """셀 69~70. 후보용 집계의 정류장 수를 분모로 유지한다."""
    g = selected.groupby("gu_name")
    total = frame.groupby("gu_name").stop_id.nunique()
    count = g.stop_id.nunique().reindex(total.index, fill_value=0)
    indicators = pd.concat([
        (count / total).rank(pct=True),
        g["B안 점수"].median().reindex(total.index).rank(pct=True),
        g["일평균 승차"].sum().reindex(total.index, fill_value=0).rank(pct=True),
        g.CV.median().reindex(total.index).rank(pct=True, ascending=False),
    ], axis=1).fillna(0)
    weights = np.array([weight, .30, .20, round(.50 - weight, 2) if use_cv else 0])
    if not use_cv:
        weights = weights / weights.sum()
    score = sum(w * indicators.iloc[:, i] for i, w in enumerate(weights))
    if use_living:
        if living is None:
            raise ValueError("생활인구 입력 필요")
        pop = living_means(living, total.index)
        usage = frame.groupby("gu_name")[["일평균 승차", "일평균 운행"]].sum().div(pop, axis=0)
        score = .8 * score + .1 * (usage["일평균 승차"].rank(pct=True)
                                   + usage["일평균 운행"].rank(pct=True, ascending=False))
    return score.where(count > 0).rank(method="min", ascending=False)


def jaccard(ids, other):
    """양쪽이 비어 있으면 유사도를 계산할 수 없다."""
    union = ids | other
    return len(ids & other) / len(union) if union else np.nan


def save_results(selected, ranks, output_dir):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    selected.to_csv(output_dir / "candidates.csv", index=False, encoding="utf-8-sig")
    ranks.to_csv(output_dir / "district_ranks.csv", index_label="gu_name", encoding="utf-8-sig")


def run(path, stops=None, living=None, encoding="cp949", output_dir=None):
    monthly, totals, audit = prepare(path, stops, encoding)
    frame, all_stops, selected = evaluate(monthly)
    operations = monthly.groupby("year_month").bus_operation_count.sum()
    suspect = operations[operations < .8 * operations.median()].index
    reduced, _, alternative = evaluate(monthly.loc[~monthly.year_month.isin(suspect)])
    ids, other = set(selected.stop_id), set(alternative.stop_id)
    print("심야 행·중복·비율 제외", audit, "분석 가능", len(all_stops))
    print("A·B·C", all_stops[["A안", "B안", "C안"]].sum().tolist(), "후보", len(ids))
    print("CV", selected.CV.median(), "의심 월", list(suspect), "Jaccard", jaccard(ids, other) if ids or other else "계산 불가")
    ranks = {str(w): district_scores(frame, selected, living, w) for w in [.30, .25, .35, .20, .40]}
    ranks["CV 제외"] = district_scores(frame, selected, living, use_cv=False)
    if living is not None:
        ranks["생활인구"] = district_scores(frame, selected, living, use_living=True)
    ranks["의심 월 제외"] = district_scores(reduced, alternative, living)
    print(pd.DataFrame(ranks).le(5).sum(axis=1).sort_values(ascending=False).head(6))
    ranks = pd.DataFrame(ranks)
    if output_dir is not None:
        save_results(selected, ranks, output_dir)
    return selected, totals, ranks


def plot_boardings(totals, path):
    import matplotlib.pyplot as plt
    hours = totals.reindex(HOURS).boarding_count / 365
    ax = hours.plot.bar(color="#E9A23B", title="2025 Seoul / nightly boardings")
    ax.set(xlabel="Hour", ylabel="Boardings per calendar day")
    ax.figure.tight_layout()
    ax.figure.savefig(path, dpi=160)
    plt.close(ax.figure)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--stops", type=Path)
    parser.add_argument("--living", type=Path)
    parser.add_argument("--encoding", default="cp949")
    parser.add_argument("--output-dir", type=Path, default=Path("results"))
    args = parser.parse_args()
    living = pd.read_csv(args.living) if args.living else None
    selected, totals, ranks = run(args.input, args.stops, living, args.encoding, args.output_dir)
    plot_boardings(totals, args.output_dir / "nightly-boardings.png")
