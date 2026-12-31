# 원본 분석 코드

프로젝트 기간에 작성한 노트북 5개(코드 셀 127개)와 데이터 결합·분석 스크립트 13개를 저장된 결과와 함께 수록했다. 핵심 계산은 [정리본](../notebooks)에서 먼저 확인할 수 있다.

## 1. 최종 분석

| 노트북 | 내용 | 정리본 |
| --- | --- | --- |
| [01_서울버스_수요공급_최종분석_최종본](01_%EC%84%9C%EC%9A%B8%EB%B2%84%EC%8A%A4_%EC%88%98%EC%9A%94%EA%B3%B5%EA%B8%89_%EC%B5%9C%EC%A2%85%EB%B6%84%EC%84%9D_%EC%B5%9C%EC%A2%85%EB%B3%B8.ipynb) | 심야 분석에 앞서 수행한 전체 시간대 분석과 A·B·C 기준 설계 |  |
| [02_서울버스_심야_수요공급_최종분석](02_%EC%84%9C%EC%9A%B8%EB%B2%84%EC%8A%A4_%EC%8B%AC%EC%95%BC_%EC%88%98%EC%9A%94%EA%B3%B5%EA%B8%89_%EC%B5%9C%EC%A2%85%EB%B6%84%EC%84%9D.ipynb) | 동일 기준의 심야(23:00~04:59) 적용 | [01 후보 선정](../notebooks/01_candidate_selection.ipynb) |
| [심야 최종 분석](%EC%8B%AC%EC%95%BC%20%EC%B5%9C%EC%A2%85%20%EB%B6%84%EC%84%9D.ipynb) | 발표에 사용한 심야 분석 실행본 | [01 후보 선정](../notebooks/01_candidate_selection.ipynb) |

## 2. 데이터 결합

| 파일 | 내용 |
| --- | --- |
| [src/build_initial_integration](src/build_initial_integration.py) | 버스와 생활인구의 초기 결합 데이터 구축 |
| [src/prepare_gu_population_reference](src/prepare_gu_population_reference.py) | 자치구 생활인구 기준 테이블 생성 |
| [src/join_common_data_to_gu_reference](src/join_common_data_to_gu_reference.py) | 교체 가능한 공통 데이터의 자치구 결합 |
| [src/공통데이터기준_자치구_결합](src/%EA%B3%B5%ED%86%B5%EB%8D%B0%EC%9D%B4%ED%84%B0%EA%B8%B0%EC%A4%80_%EC%9E%90%EC%B9%98%EA%B5%AC_%EA%B2%B0%ED%95%A9.py) | 공통 데이터를 기준으로 한 자치구 결합과 품질 검사 |
| [src/생활인구기준_자치구_결합](src/%EC%83%9D%ED%99%9C%EC%9D%B8%EA%B5%AC%EA%B8%B0%EC%A4%80_%EC%9E%90%EC%B9%98%EA%B5%AC_%EA%B2%B0%ED%95%A9.py) | 생활인구를 기준으로 한 자치구 결합과 품질 검사 |
| [src/audit_raw_to_gu_integration](src/audit_raw_to_gu_integration.py) | 원본부터 자치구 집계까지의 정합성 감사 |

## 3. 분석 스크립트

| 파일 | 내용 |
| --- | --- |
| [src/01_최종_분석_함수](src/01_%EC%B5%9C%EC%A2%85_%EB%B6%84%EC%84%9D_%ED%95%A8%EC%88%98.py) | 최종 노트북의 공통 함수 |
| [src/analyze_demand_supply_signal_a](src/analyze_demand_supply_signal_a.py) | A 기준의 수요·운행 신호 선별 |
| [src/analyze_a_insights](src/analyze_a_insights.py) | A 기준 결과의 해석 |
| [src/analyze_gu_and_prepare_tableau](src/analyze_gu_and_prepare_tableau.py) | 자치구 분석과 시각화용 데이터 생성 |
| [src/analyze_night_vulnerability](src/analyze_night_vulnerability.py) | 자치구별 심야 이동 취약 가능성 분석 |
| [src/analyze_routes_citywide](src/analyze_routes_citywide.py) | 노선별 전체·심야 비교 |
| [src/prepare_night_only_notebook](src/prepare_night_only_notebook.py) | 심야 분석 노트북 생성과 실행 |

## 4. 이전 분석 (archive)

| 노트북 | 내용 |
| --- | --- |
| [archive/01_발표_중심_최종분석](archive/01_%EB%B0%9C%ED%91%9C_%EC%A4%91%EC%8B%AC_%EC%B5%9C%EC%A2%85%EB%B6%84%EC%84%9D.ipynb) | 발표 흐름에 맞춘 중간 정리본 |
| [archive/02_A안_수요서비스기회_전체분석_2025](archive/02_A%EC%95%88_%EC%88%98%EC%9A%94%EC%84%9C%EB%B9%84%EC%8A%A4%EA%B8%B0%ED%9A%8C_%EC%A0%84%EC%B2%B4%EB%B6%84%EC%84%9D_2025.ipynb) | A 기준 단독 분석 |

## 수록 기준

- **데이터** · 서울 공공데이터를 팀이 결합한 입력을 사용했다. 결합 데이터 파일은 용량과 재배포 조건을 고려해 포함하지 않았다.
- **역할 구분** · 팀원이 작성한 심야 탐색, N버스 시각화, 최종 통합 노트북은 포함하지 않았다.
- **실행** · 결합 데이터가 필요해 저장된 결과로 열람한다.
