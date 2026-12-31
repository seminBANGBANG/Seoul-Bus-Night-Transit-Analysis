"""원본 공통 CSV(시간대가 열로 펼쳐진 형태)에서 자치구 결합 데이터를 만듭니다.

원본을 수정하지 않습니다. 원본을 10,000행씩 읽어 시간대별 값을 자치구에
집계한 뒤, 자치구 생활인구 기준 데이터에 결합합니다.
"""

from collections import defaultdict
from pathlib import Path

import pandas as pd


# ★ 여기만 바꾸세요: 팀원이 자기 컴퓨터의 원본 공통데이터 경로를 입력하는 곳
# 예: r"./main_merge_file(1-2-3).csv"
# Windows 경로 앞의 r은 역슬래시(\)를 안전하게 읽기 위한 표시입니다.
folder = Path(__file__).resolve().parent
common_raw_file = Path(r"여기에_본인_공통데이터_CSV_전체경로를_입력하세요")
population_file = folder / "data" / "자치구_생활인구_월_시간대_기준_2025.csv"
stop_map_file = folder / "data" / "정류장_자치구_매핑_2025.csv"
output_file = folder / "output" / "원본공통데이터_생활인구_자치구_결합.csv"

if not common_raw_file.is_file():
    raise FileNotFoundError(
        "공통데이터 CSV를 찾지 못했습니다. 코드 맨 위 common_raw_file에 "
        "CSV 파일명까지 포함한 전체 경로를 넣었는지 확인하세요:\n"
        f"{common_raw_file}"
    )


def id_to_string(series: pd.Series) -> pd.Series:
    """CSV에서 숫자로 읽힌 정류장 ID를 안전한 문자열 ID로 바꿉니다."""
    return pd.to_numeric(series, errors="coerce").round().astype("Int64").astype("string")


def passenger_column(hour: int, direction: str) -> str:
    """원본의 시간대별 승차·하차 컬럼명을 만듭니다."""
    hour_label = "00" if hour == 0 else str(hour)
    return f"{hour_label}시{direction}총승객수"


# 2. 생활인구 기준표와 정류장-자치구 매핑표를 읽습니다.
population = pd.read_csv(population_file, encoding="utf-8-sig", dtype={"gu_code": "string"})
stop_map = pd.read_csv(stop_map_file, encoding="utf-8-sig", dtype={"stop_id": "string", "gu_code": "string"})
stop_to_gu = (
    stop_map.loc[stop_map["mapping_status"].eq("matched"), ["stop_id", "gu_code", "gu_name"]]
    .drop_duplicates("stop_id")
    .set_index("stop_id")
)

# 3. 원본을 나누어 읽고, 각 시간대를 자치구 단위로 바로 합산합니다.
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

    # 원본의 24개 시간대 열을 하나씩 읽어 월·시간·자치구 합계로 바꿉니다.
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

# 4. 자치구별 버스 집계 결과를 표로 만들고 생활인구에 붙입니다.
bus_by_gu = pd.DataFrame(
    [
        {
            "year_month": key[0], "hour": key[1], "gu_code": key[2], "gu_name": key[3],
            "boarding_count": value[0], "alighting_count": value[1],
            "bus_operation_count": value[2], "common_record_count": value[3],
        }
        for key, value in totals.items()
    ]
)
result = population.merge(
    bus_by_gu,
    on=["year_month", "hour", "gu_code", "gu_name"],
    how="left",
    validate="one_to_one",
)

# 5. 결과와 정류장 ID 매핑 품질을 저장합니다.
output_file.parent.mkdir(exist_ok=True)
result.to_csv(output_file, index=False, encoding="utf-8-sig")
quality = pd.DataFrame(
    [
        ["source_raw_rows", input_rows],
        ["unique_source_stop_ids", len(all_stop_ids)],
        ["matched_stop_ids", len(matched_stop_ids)],
        ["unmatched_stop_ids", len(all_stop_ids - matched_stop_ids)],
        ["stop_id_mapping_rate", len(matched_stop_ids) / len(all_stop_ids) if all_stop_ids else 0],
        ["final_rows", len(result)],
        ["final_duplicate_keys", result.duplicated(["year_month", "hour", "gu_code"]).sum()],
    ],
    columns=["check_item", "value"],
)
quality_file = output_file.parent / "원본공통데이터_자치구_결합_품질검사.csv"
quality.to_csv(quality_file, index=False, encoding="utf-8-sig")

print(f"완료: 원본 {input_rows:,}행 → 자치구 결합 결과 {len(result):,}행")
print(f"정류장 ID 매핑률: {len(matched_stop_ids) / len(all_stop_ids):.2%}")
print(f"결과 파일: {output_file}")
print(f"품질검사 파일: {quality_file}")
