# 방법론과 원본 대응

## 분석과 검증

| 원본 근거 | 재현용 코드 | 변경 이유 |
|---|---|---|
| 팀 통합 5·7~10셀 | `read_months`, `prepare`, `annual` | 월별 필터, 정류장 매핑, 달력일수와 비율용 제외 절차를 함수화했다. 입력 위치를 인수로 받는다. |
| 심야 최종 분석 29셀, 팀 통합 52셀 | `select_candidates` | A·B·C 산식과 변수명을 유지하고 단일 심야 범위로 정리했다. 표준편차가 0인 경우 표준점수를 0으로 둔다. |
| 팀 통합 57·60셀 | `evaluate`, `run` | 유효값 6개월 이상일 때만 표본 CV를 계산한다. 의심 월 제외 후 후보를 다시 선정하고 ID 집합으로 비교한다. |
| 심야 최종 분석 45\~46셀, 팀 통합 69\~70셀 | `district_scores`, `run` | 자치구 지표별 순위, 가중치, 동점 처리와 8개 조건을 유지했다. |
| 팀 통합 12셀 | `plot_boardings` | 시간별 승차를 심야 순서로 놓고 달력일 기준 일평균으로 그린다. |

개인이 작성한 원본 노트북은 [original](../original)에 수록했다. 위 대응표는 개인 방법론과 팀 분석의 관계를 나타내며, 팀 통합 노트북과 팀원 코드, 결합 데이터는 포함하지 않았다.

## 입력 및 출처

- [시간대별 승하차](https://data.seoul.go.kr/dataList/OA-12913/S/1/datasetView.do) 공식 이용허락범위 제한 없음. [운행횟수](https://data.seoul.go.kr/dataList/OA-21220/S/1/datasetView.do) · [노선](https://data.seoul.go.kr/dataList/OA-21230/A/1/datasetView.do) · [정류장](https://data.seoul.go.kr/dataList/OA-21231/A/1/datasetView.do)은 수집 일지에 기록된 출처다. 원천 파일의 재배포 조건은 자료별로 확인해야 하며, 이 저장소는 집계 결과와 재현 코드만 제공한다.
- [자치구 생활인구](https://data.seoul.go.kr/dataList/OA-15439/S/1/datasetView.do) 분석 결과는 출처를 표시한다. 출처: 서울특별시·KT, 서울시 통신데이터.
- [정류장별 배차 이력](https://t-data.seoul.go.kr/dataprovide/trafficdataviewfile.do?data_id=68)은 후속 확인용이다. 본 분석에서는 실제 배차 간격을 계산하지 않았다.

공식 자료는 각 제공 페이지에서 직접 받는다. 공개 파일의 형식이 팀 결합본과 같다고 가정하지 않는다. 공식 자료만으로 팀 입력 전체를 만드는 과정은 미검증이다. 재현 검증에는 내부 원천 결합 CSV와 정제 Parquet을 썼다.

- Parquet은 `year_month, hour, route_id, stop_id, gu_name, boarding_count, alighting_count, bus_operation_count`를 사용한다. 서울 25개 자치구에 연결된 정류장 기준이다.
- CP949 결합 CSV는 사용년월·노선_ID·정류장_ID와 시간별 승차·하차·버스운행횟수 열을 사용한다. UTF-8 정류장 대응표의 `stop_id, gu_name`으로 범위를 제한한다. 464,151행 중 425,875행이 연결되어 심야 6시간으로 펼치면 2,555,250행이다.
- 생활인구 입력은 UTF-8 `hour, gu_name, average_living_population`을 사용한다. 외부 경계 지도는 재배포 조건이 확인될 때까지 제외한다.

## 수치와 시각화 대응

개인 분석자료의 노선 도식은 설명용이며, 대표 이미지는 7장에서 가져왔다. 월별 중복 제거 후 승차가 있고 운행이 0인 심야 기록은 2,869행이다. 비율 계산에서 제외하고 수요 현황에는 유지했다.

팀 발표자료는 실제 발표 파일이며, 5\~24쪽은 공통 방법과 주간 분석, 25\~41쪽은 심야 분석이다. 발표의 완전 중복 17,042행과 운행 0 기록 3,877행은 24시간 전체 기준이고, 이 저장소의 11,461행과 2,869행은 심야 6시간 기준이다. 분석 보고서 5쪽의 순위 계산 발췌는 재현 코드의 `select_candidates` 함수에 대응한다.
