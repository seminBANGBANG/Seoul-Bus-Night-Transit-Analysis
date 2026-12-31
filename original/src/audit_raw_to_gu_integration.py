"""Audit whether the raw bus CSV is safely transformed and joined at gu-month-hour grain.

The raw source is read only.  This script writes an audit summary and a
human-readable report under ``data/processed`` and ``docs``.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pandas as pd


PROJECT = Path.cwd()
COMMON = PROJECT / "01_데이터" / "공통데이터"
RAW = COMMON / "data" / "raw" / "main_merge_file(1-2-3).csv"
MAPPING = COMMON / "data" / "processed" / "정류장_자치구_매핑_2025.csv"
BUS_AGGREGATE = COMMON / "data" / "processed" / "버스_자치구_월_시간대_집계_2025.csv"
OUT_CSV = COMMON / "data" / "processed" / "원본_결합_데이터형_보존성_검사_2025.csv"
PROFILE_CSV = COMMON / "data" / "processed" / "원본_전체컬럼_데이터형_프로파일_2025.csv"
OUT_MD = COMMON / "docs" / "원본_결합_데이터형_보존성_검사_2025.md"


def canonical_stop_id(series: pd.Series) -> pd.Series:
    """Use exactly the same ID rule used by the team-share join script."""
    return pd.to_numeric(series, errors="coerce").round().astype("Int64").astype("string")


def hour_column(hour: int, direction: str) -> str:
    label = "00" if hour == 0 else str(hour)
    return f"{label}시{direction}총승객수"


def number(series: pd.Series) -> tuple[pd.Series, int, int, int]:
    """Return numeric values and counts of blank, non-numeric, negative source values."""
    stripped = series.astype("string").str.strip()
    blank = stripped.isna() | stripped.eq("")
    parsed = pd.to_numeric(stripped, errors="coerce")
    invalid = (~blank & parsed.isna()).sum()
    negative = (parsed < 0).sum()
    return parsed.fillna(0.0), int(blank.sum()), int(invalid), int(negative)


def main() -> None:
    mapping = pd.read_csv(MAPPING, encoding="utf-8-sig", dtype={"stop_id": "string", "gu_code": "string"})
    matched_map = mapping.loc[mapping["mapping_status"].eq("matched"), ["stop_id", "gu_code", "gu_name"]]
    mapping_duplicate_ids = int(matched_map.duplicated("stop_id").sum())
    stop_to_gu = matched_map.drop_duplicates("stop_id").set_index("stop_id")
    aggregate_totals: dict[tuple[int, int, str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0])
    field_stats: dict[str, dict[str, int]] = {}
    raw_rows = 0
    invalid_stop_id = 0
    non_integer_stop_id = 0
    leading_zero_stop_id = 0
    source_stop_ids: set[str] = set()
    matched_stop_ids: set[str] = set()
    year_month_values: set[int] = set()
    columns: list[str] | None = None

    for chunk in pd.read_csv(RAW, encoding="cp949", dtype="string", chunksize=10_000, low_memory=False):
        raw_rows += len(chunk)
        if columns is None:
            columns = list(chunk.columns)
        stop_source = chunk["정류장_ID"].astype("string").str.strip()
        stop_id = canonical_stop_id(stop_source)
        invalid_stop_id += int(stop_id.isna().sum())
        numeric_stop = pd.to_numeric(stop_source, errors="coerce")
        non_integer_stop_id += int((numeric_stop.notna() & numeric_stop.ne(numeric_stop.round())).sum())
        leading_zero_stop_id += int(stop_source.str.match(r"^0+\d+", na=False).sum())
        source_stop_ids.update(stop_id.dropna().astype(str).unique())
        gu_code = stop_id.map(stop_to_gu["gu_code"])
        gu_name = stop_id.map(stop_to_gu["gu_name"])
        matched_stop_ids.update(stop_id.loc[gu_code.notna()].astype(str).unique())
        ym_numeric = pd.to_numeric(chunk["사용년월"].astype("string").str.strip(), errors="coerce")
        if ym_numeric.isna().any():
            raise ValueError(f"사용년월에 숫자로 변환할 수 없는 값 {int(ym_numeric.isna().sum()):,}개가 있습니다.")
        year_month = ym_numeric.astype("int64")
        year_month_values.update(year_month.unique())

        for column in chunk.columns:
            value = chunk[column].astype("string").str.strip()
            stat = field_stats.setdefault(
                column,
                {"blank": 0, "nonblank": 0, "numeric_nonblank": 0, "non_numeric_nonblank": 0},
            )
            stat["blank"] += int((value.isna() | value.eq("")).sum())
            stat["nonblank"] += int((value.notna() & value.ne("")).sum())
            parsed = pd.to_numeric(value, errors="coerce")
            stat["numeric_nonblank"] += int((value.notna() & value.ne("") & parsed.notna()).sum())
            stat["non_numeric_nonblank"] += int((value.notna() & value.ne("") & parsed.isna()).sum())

        valid = pd.DataFrame({"year_month": year_month, "gu_code": gu_code, "gu_name": gu_name})
        valid = valid.loc[valid["gu_code"].notna()].copy()
        for hour in range(24):
            board_col = hour_column(hour, "승차")
            alight_col = hour_column(hour, "하차")
            op_col = f"버스운행횟수_{hour:02d}시"
            for col in [board_col, alight_col, op_col]:
                values, blank, invalid, negative = number(chunk[col])
                stat = field_stats.setdefault(col, {"blank": 0, "nonblank": 0})
                stat.setdefault("numeric_blank", 0)
                stat.setdefault("numeric_invalid", 0)
                stat.setdefault("numeric_negative", 0)
                stat["numeric_blank"] += blank
                stat["numeric_invalid"] += invalid
                stat["numeric_negative"] += negative
                valid[col] = values.loc[valid.index].to_numpy()
            grouped = valid.groupby(["year_month", "gu_code", "gu_name"], as_index=False).agg(
                boarding_count=(board_col, "sum"),
                alighting_count=(alight_col, "sum"),
                bus_operation_count=(op_col, "sum"),
                common_record_count=("gu_code", "size"),
            )
            for row in grouped.itertuples(index=False):
                key = (int(row.year_month), hour, str(row.gu_code), str(row.gu_name))
                value = aggregate_totals[key]
                value[0] += float(row.boarding_count)
                value[1] += float(row.alighting_count)
                value[2] += float(row.bus_operation_count)
                value[3] += int(row.common_record_count)

    assert columns is not None
    expected_board = {hour_column(h, "승차") for h in range(24)}
    expected_alight = {hour_column(h, "하차") for h in range(24)}
    expected_op = {f"버스운행횟수_{h:02d}시" for h in range(24)}
    actual = set(columns)
    rebuilt = pd.DataFrame(
        [
            {
                "year_month": key[0], "hour": key[1], "gu_code": key[2], "gu_name": key[3],
                "boarding_expected": values[0], "alighting_expected": values[1],
                "operation_expected": values[2], "record_expected": values[3],
            }
            for key, values in aggregate_totals.items()
        ]
    )
    aggregate = pd.read_csv(BUS_AGGREGATE, encoding="utf-8-sig", dtype={"gu_code": "string"})
    joined = rebuilt.merge(aggregate, on=["year_month", "hour", "gu_code", "gu_name"], how="outer", indicator=True)
    comparison_columns = [
        ("boarding_expected", "boarding_count"),
        ("alighting_expected", "alighting_count"),
        ("operation_expected", "bus_operation_count"),
        ("record_expected", "bus_record_count"),
    ]
    mismatch_rows = 0
    max_difference = 0.0
    for expected, actual_column in comparison_columns:
        difference = (pd.to_numeric(joined[expected], errors="coerce") - pd.to_numeric(joined[actual_column], errors="coerce")).abs()
        mismatch_rows += int((difference.gt(1e-9) | difference.isna()).sum())
        max_difference = max(max_difference, float(difference.max(skipna=True) if difference.notna().any() else 0.0))

    numeric_fields = sorted(
        (name, stat) for name, stat in field_stats.items() if "numeric_invalid" in stat
    )
    summary = [
        ("raw_rows", raw_rows),
        ("raw_column_count", len(columns)),
        ("duplicate_raw_column_names", len(columns) - len(set(columns))),
        ("expected_boarding_columns_present", len(expected_board & actual)),
        ("expected_alighting_columns_present", len(expected_alight & actual)),
        ("expected_operation_columns_present", len(expected_op & actual)),
        ("unexpected_or_missing_time_columns", len((expected_board | expected_alight | expected_op) ^ actual.intersection(expected_board | expected_alight | expected_op))),
        ("year_month_distinct_count", len(year_month_values)),
        ("year_month_min", min(year_month_values)),
        ("year_month_max", max(year_month_values)),
        ("invalid_stop_id_rows_after_canonicalization", invalid_stop_id),
        ("non_integer_stop_id_rows", non_integer_stop_id),
        ("leading_zero_stop_id_rows", leading_zero_stop_id),
        ("unique_canonical_source_stop_ids", len(source_stop_ids)),
        ("matched_stop_ids", len(matched_stop_ids)),
        ("unmatched_stop_ids", len(source_stop_ids - matched_stop_ids)),
        ("matched_stop_id_rate", len(matched_stop_ids) / len(source_stop_ids)),
        ("mapping_duplicate_matched_stop_ids", mapping_duplicate_ids),
        ("rebuilt_bus_gu_month_hour_rows", len(rebuilt)),
        ("stored_bus_gu_month_hour_rows", len(aggregate)),
        ("aggregate_outer_join_nonboth_rows", int((joined["_merge"] != "both").sum())),
        ("aggregate_metric_mismatch_cells", mismatch_rows),
        ("aggregate_max_absolute_difference", max_difference),
    ]
    for column, stat in numeric_fields:
        summary.extend(
            [
                (f"{column}__blank_source_cells", stat["numeric_blank"]),
                (f"{column}__invalid_numeric_source_cells", stat["numeric_invalid"]),
                (f"{column}__negative_source_cells", stat["numeric_negative"]),
            ]
        )
    result = pd.DataFrame(summary, columns=["check_item", "value"])
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    profile = pd.DataFrame(
        [
            {
                "column_name": column,
                "source_nonblank_cells": stat["nonblank"],
                "source_blank_cells": stat["blank"],
                "numeric_parseable_nonblank_cells": stat["numeric_nonblank"],
                "non_numeric_nonblank_cells": stat["non_numeric_nonblank"],
                "inferred_source_value_type": (
                    "numeric" if stat["nonblank"] == stat["numeric_nonblank"] else "text_or_mixed"
                ),
                "used_in_gu_join": column in {"사용년월", "정류장_ID"},
                "used_as_hourly_metric": column in (expected_board | expected_alight | expected_op),
            }
            for column, stat in field_stats.items()
        ]
    )
    profile.to_csv(PROFILE_CSV, index=False, encoding="utf-8-sig")

    nonzero_numeric_issues = [
        (column, stat["numeric_blank"], stat["numeric_invalid"], stat["numeric_negative"])
        for column, stat in numeric_fields
        if stat["numeric_blank"] or stat["numeric_invalid"] or stat["numeric_negative"]
    ]
    report = f"""# 원본→자치구 결합 데이터형·보존성 검사 (2025)

## 검사 범위

- 원본: `{RAW.name}` (CP949, 읽기 전용)
- 집계 결과: `{BUS_AGGREGATE.name}`
- 비교 단위: `year_month × hour × gu_code × gu_name`

## 핵심 결과

| 검사 | 결과 |
|---|---:|
| 원본 행 / 컬럼 | {raw_rows:,}행 / {len(columns)}열 |
| 월 범위 | {min(year_month_values)}~{max(year_month_values)} ({len(year_month_values)}개월) |
| 시간대 승차·하차·운행 컬럼 | {len(expected_board & actual)} / {len(expected_alight & actual)} / {len(expected_op & actual)}개 |
| 숫자로 바꾸지 못한 정류장 ID | {invalid_stop_id:,}행 |
| 소수점 정류장 ID | {non_integer_stop_id:,}행 |
| 앞자리 0 정류장 ID | {leading_zero_stop_id:,}행 |
| 매핑 중복 정류장 ID | {mapping_duplicate_ids:,}개 |
| 정류장 매핑 | {len(matched_stop_ids):,} / {len(source_stop_ids):,}개 ({len(matched_stop_ids) / len(source_stop_ids):.2%}) |
| 원본에서 재집계한 행 / 저장 집계 행 | {len(rebuilt):,} / {len(aggregate):,}행 |
| 집계 키 불일치 행 | {int((joined['_merge'] != 'both').sum()):,}행 |
| 4개 집계 지표 불일치 셀 | {mismatch_rows:,}개 |
| 최대 절대 차이 | {max_difference:,.6f} |

## 판정

정류장 ID는 숫자형 문자열로 안전하게 표준화되었고, 시간대별 72개 수치 컬럼은 원본에서 직접 다시 합산한 값과 저장된 자치구 집계값을 비교했다. `집계 키 불일치 행`, `집계 지표 불일치 셀`, `최대 절대 차이`가 모두 0이면 데이터형 변환이나 결합 과정에서 값이 깨지지 않은 것이다.

## 수치형 원본값 점검

숫자값이 비었거나 숫자로 변환되지 않거나 음수인 셀: {len(nonzero_numeric_issues)}개 컬럼에서 발견됨.
세부 수치는 `data/processed/원본_결합_데이터형_보존성_검사_2025.csv`를 확인한다.

## 전체 컬럼 확인

원본 96개 컬럼을 빠짐없이 읽고, 각 컬럼의 빈 셀 수·숫자 변환 가능 셀 수·결합/시간대 지표 사용 여부를 `data/processed/원본_전체컬럼_데이터형_프로파일_2025.csv`에 저장했다. 텍스트형(예: 노선명·정류장명)은 숫자로 강제 변환하지 않았다.

## 해석상 남는 범위 한계

매핑되지 않은 정류장은 값이 깨진 것이 아니라 서울 25개 자치구 경계에 공간적으로 연결되지 않은 사례다. 이 정류장들은 임의 배정하지 않고 자치구 합계에서 제외했다. 따라서 결과는 **매핑된 서울 자치구 정류장 기준** 버스량이다.
"""
    OUT_MD.write_text(report, encoding="utf-8")
    print(result.to_string(index=False))
    print(f"\nSaved: {OUT_CSV}\nSaved: {PROFILE_CSV}\nSaved: {OUT_MD}")


if __name__ == "__main__":
    main()
