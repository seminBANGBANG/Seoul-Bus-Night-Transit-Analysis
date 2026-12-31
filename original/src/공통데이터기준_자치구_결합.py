"""원본 공통데이터를 기준으로 자치구 생활인구를 결합합니다.

원본 CSV는 수정하지 않습니다. 원본의 정류장별 기록을 먼저
월 + 시간 + 자치구 단위로 집계하고, 그 결과에 생활인구를 붙입니다.
"""

from collections import defaultdict
from pathlib import Path

import pandas as pd


# ★ 여기만 바꾸세요: 원본 공통데이터 경로입니다. 각자 이 한 줄만 자기 파일 위치로 바꿉니다.
# 예: Path(r"./main_merge_file(1-2-3).csv")
common_raw_file = Path(
    r"여기에_본인_공통데이터_CSV_전체경로를_입력하세요"
)

# 2. 아래 세 파일은 이 작업공간에 포함된 기준 파일입니다. 수정하지 않습니다.
folder = Path(__file__).resolve().parent
population_file = folder / "data" / "자치구_생활인구_월_시간대_기준_2025.csv"
stop_map_file = folder / "data" / "정류장_자치구_매핑_2025.csv"
output_file = folder / "output" / "공통데이터_기준_생활인구_자치구_결합.csv"
quality_file = folder / "output" / "공통데이터_기준_자치구_결합_품질검사.csv"


def id_to_string(series: pd.Series) -> pd.Series:
    """숫자로 읽힌 정류장 ID를 매핑용 문자열 ID로 안전하게 바꿉니다."""
    return pd.to_numeric(series, errors="coerce").round().astype("Int64").astype("string")


def passenger_column(hour: int, direction: str) -> str:
    """원본의 시간대별 승차 또는 하차 컬럼명을 만듭니다."""
    hour_label = "00" if hour == 0 else str(hour)
    return f"{hour_label}시{direction}총승객수"


if not common_raw_file.is_file():
    raise FileNotFoundError(
        "공통데이터 파일을 찾지 못했습니다. 코드 맨 위 common_raw_file의 경로를 확인하세요:\n"
        f"{common_raw_file}"
    )

# 3. 기준 파일을 읽습니다.
population = pd.read_csv(population_file, encoding="utf-8-sig", dtype={"gu_code": "string"})
stop_map = pd.read_csv(stop_map_file, encoding="utf-8-sig", dtype={"stop_id": "string", "gu_code": "string"})
stop_to_gu = (
    stop_map.loc[stop_map["mapping_status"].eq("matched"), ["stop_id", "gu_code", "gu_name"]]
    .drop_duplicates("stop_id")
    .set_index("stop_id")
)

# 4. 원본 공통데이터를 나누어 읽고, 월 + 시간 + 자치구별로 먼저 합산합니다.
totals = defaultdict(lambda: [0.0, 0.0, 0.0, 0])
all_stop_ids: set[str] = set()
matched_stop_ids: set[str] = set()
input_rows = 0

for chunk in pd.read_csv(common_raw_file, encoding="cp949", chunksize=10_000, low_memory=False):
    input_rows += len(chunk)
    chunk["stop_id"] = id_to_string(chunk["정류장_ID"])
    chunk["gu_code"] = chunk["stop_id"].map(stop_to_gu["gu_code"])
    chunk["gu_name"] = chunk["stop_id"].map(stop_to_gu["gu_name"])
    chunk["year_month"] = pd.to_numeric(chunk["사용년월"], errors="raise").astype("int64")

    all_stop_ids.update(chunk["stop_id"].dropna().astype(str).unique())
    matched_stop_ids.update(chunk.loc[chunk["gu_code"].notna(), "stop_id"].astype(str).unique())
    chunk = chunk.loc[chunk["gu_code"].notna()].copy()

    for hour in range(24):
        boarding_column = passenger_column(hour, "승차")
        alighting_column = passenger_column(hour, "하차")
        operation_column = f"버스운행횟수_{hour:02d}시"
        for column in [boarding_column, alighting_column, operation_column]:
            chunk[column] = pd.to_numeric(chunk[column], errors="coerce").fillna(0)

        grouped = chunk.groupby(["year_month", "gu_code", "gu_name"], as_index=False).agg(
            boarding_count=(boarding_column, "sum"),
            alighting_count=(alighting_column, "sum"),
            bus_operation_count=(operation_column, "sum"),
            common_record_count=("stop_id", "size"),
        )
        for row in grouped.itertuples(index=False):
            key = (int(row.year_month), hour, str(row.gu_code), str(row.gu_name))
            value = totals[key]
            value[0] += float(row.boarding_count)
            value[1] += float(row.alighting_count)
            value[2] += float(row.bus_operation_count)
            value[3] += int(row.common_record_count)

bus_by_gu = pd.DataFrame(
    [
        {
            "year_month": key[0], "hour": key[1], "gu_code": key[2], "gu_name": key[3],
            "boarding_count": value[0], "alighting_count": value[1],
            "bus_operation_count": value[2], "common_record_count": value[3],
        }
        for key, value in totals.items()
    ]
).sort_values(["year_month", "hour", "gu_code"]).reset_index(drop=True)

# 5. 핵심: 공통데이터 집계표를 기준으로 생활인구를 왼쪽 결합합니다.
keys = ["year_month", "hour", "gu_code", "gu_name"]
result = bus_by_gu.merge(population, on=keys, how="left", validate="one_to_one")

# 6. 결과와 품질검사표를 저장합니다.
output_file.parent.mkdir(exist_ok=True)
result.to_csv(output_file, index=False, encoding="utf-8-sig")
quality = pd.DataFrame(
    [
        ["source_raw_rows", input_rows],
        ["unique_source_stop_ids", len(all_stop_ids)],
        ["matched_stop_ids", len(matched_stop_ids)],
        ["unmatched_stop_ids", len(all_stop_ids - matched_stop_ids)],
        ["stop_id_mapping_rate", len(matched_stop_ids) / len(all_stop_ids) if all_stop_ids else 0],
        ["bus_base_rows", len(bus_by_gu)],
        ["final_rows", len(result)],
        ["final_duplicate_keys", result.duplicated(["year_month", "hour", "gu_code"]).sum()],
        ["living_population_unmatched_rows", result["average_living_population"].isna().sum()],
    ],
    columns=["check_item", "value"],
)
quality.to_csv(quality_file, index=False, encoding="utf-8-sig")

print(f"완료: 원본 {input_rows:,}행 → 공통데이터 기준 결과 {len(result):,}행")
print(f"정류장 ID 매핑률: {len(matched_stop_ids) / len(all_stop_ids):.2%}")
print(f"생활인구 미결합 행: {result['average_living_population'].isna().sum():,}")
print(f"결과 파일: {output_file}")
print(f"품질검사 파일: {quality_file}")
