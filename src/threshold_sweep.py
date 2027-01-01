"""최종 심야 판정표의 기준을 재현하고 B, C의 임계값만 변경한다.

이번 포트폴리오 후속 검증용으로 2027년 1월에 추가했다. 프로젝트 당시 팀 분석이나 발표 결과에 포함되지 않는다.
"""
import argparse
import json
from itertools import product
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

def select_candidates(x):
    """분석 저장소에서는 기존 함수를 사용한다. 단독 실행은 같은 공식으로 계산한다."""
    if Path(__file__).with_name("analysis.py").is_file():
        if __package__:
            from .analysis import select_candidates as original
        else:
            from analysis import select_candidates as original
        return original(x)
    # 원본 src/analysis.py와 동등한 판정식. 집계 완료 표만 허용한다.
    def z(v):
        std = v.std(ddof=0)
        return (v - v.mean()) / std if std > 0 else pd.Series(0., index=v.index)
    y = x.copy()
    d, o, r = (x[col] for col in ["일평균 승차", "일평균 운행", "회당 승차"])
    y["A안"] = (d >= d.quantile(.75)) & (o <= o.quantile(.25)) & (r >= r.quantile(.75))
    y["B안 점수"] = d.rank(pct=True) + (1 - o.rank(pct=True)) + r.rank(pct=True)
    y["C안 점수"] = z(np.log1p(d)) - z(np.log1p(o))
    for k in ["B안", "C안"]:
        score = y[k + " 점수"]
        y[k] = score >= score.quantile(.95)
    y["충족 기준 수"] = y[["A안", "B안", "C안"]].sum(axis=1)
    return y

FILES = ("13_ABC_전체판정.csv", "17_최종후보정류장.csv")


def tables(path, encoding="utf-8-sig"):
    def read(stream):
        data = pd.read_csv(stream, dtype={"stop_id": "string"}, encoding=encoding)
        if "시간대" in data:
            data = data[data["시간대"].eq("심야")].copy()
        ids = data.stop_id.str.strip()
        if data.empty or ids.isna().any() or ids.eq("").any() or ids.duplicated().any():
            raise ValueError("심야 정류장 키 중복·누락 또는 빈 입력")
        data["stop_id"] = ids
        return data

    if path.is_dir():
        return tuple(read(path / name) for name in FILES)
    values = []
    with ZipFile(path) as z:
        for name in FILES:
            matches = [f for f in z.infolist() if f.filename.replace(chr(92), "/").endswith(
                ("서울버스_심야_통합_실행패키지/output/" + name, "output/" + name))
                or f.filename == name]
            if len(matches) != 1:
                raise ValueError("검증할 CSV가 유일하지 않음. 정확한 output 폴더 지정 필요")
            with z.open(matches[0]) as stream:
                values.append(read(stream))
    return tuple(values)


def overlap(base, chosen):
    common = len(base & chosen)
    union = len(base | chosen)
    return dict(n=len(chosen), common=common, added=len(chosen - base),
                dropped=len(base - chosen), retention=common / len(base) if base else None,
                jaccard=common / union if union else None)


def sweep(frame, expected_ids, official=True):
    x = frame.rename(columns={"운행": "bus_operation_count"}) if "bus_operation_count" not in frame else frame.copy()
    if x.stop_id.isna().any() or not x.stop_id.is_unique:
        raise ValueError("정류장별 한 행 필요")
    cols = ["일평균 승차", "일평균 운행", "회당 승차", "bus_operation_count"]
    if not np.isfinite(x[cols]).all().all() or x[cols].lt(0).any().any() or x.bus_operation_count.eq(0).any():
        raise ValueError("분석 가능 정류장의 수요·운행 값 확인 필요")
    # 원본 분석과 같은 백분위, log1p, 모집단 표준편차, 분위수 동점 포함
    y = select_candidates(x).set_index("stop_id")
    for col in ["A안", "B안", "C안"]:
        if col in x:
            prior = x.set_index("stop_id")[col].astype(str).str.lower().map(
                {"true": True, "false": False, "1": True, "0": False})
            if prior.isna().any() or not prior.eq(y[col]).all():
                raise ValueError(f"{col} 이전 판정과 불일치")
    a, b, c = [set(y.index[y[k]]) for k in ("A안", "B안", "C안")]
    base = (a & b) | (b & c) | (c & a)
    top = a & b & c
    if base != set(expected_ids):
        raise ValueError("기준 5% 후보 ID 불일치")
    if official and tuple(map(len, (y, a, b, c, base, top))) != (10547, 34, 528, 528, 353, 34):
        raise ValueError("최종 심야 분석과 다른 표본 또는 다른 버전")
    def take(k, pct):
        v = y[k + "안 점수"]
        return set(y.index[v >= v.quantile(1 - pct / 100)])
    rows, stable, stable_top = [], base.copy(), top.copy()
    for i, j in product((3, 5, 10), repeat=2):
        bi, cj = take("B", i), take("C", j)
        chosen = (a & bi) | (bi & cj) | (a & cj)
        highest = a & bi & cj
        rows.append({"B_pct": i, "C_pct": j, "A_n": len(a), "B_n": len(bi), "C_n": len(cj),
                     "two_plus": overlap(base, chosen), "three": overlap(top, highest)})
        stable &= chosen
        stable_top &= highest
    return {"baseline_verified": True, "n": len(y),
            "without_A_B_C_respectively": [len(b & c), len(a & c), len(a & b)],
            "all_nine_candidates": len(stable), "all_nine_priority": len(stable_top),
            "scenarios": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="output 폴더 또는 원본 ZIP")
    p.add_argument("--encoding", default="utf-8-sig")
    args = p.parse_args()
    full, ref = tables(args.source, args.encoding)
    print(json.dumps(sweep(full, ref.stop_id), indent=2, allow_nan=False))
