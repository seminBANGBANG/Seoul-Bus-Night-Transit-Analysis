# 서울시 심야버스 수요·공급 불균형 진단

**방세민 | 정류장 점검 기준 설계, 민감도 검증, 가설 2 발표 구성**

코드잇 데이터 분석 부트캠프 팀 프로젝트 · Python / pandas / 공공데이터

| 순서 | 자료 | 내용 |
| --- | --- | --- |
| 1 | [팀 발표 22장](deliverables/team-presentation.pdf) | 팀이 함께 낸 결론과 제안 (다시 편집한 자료) |
| 2 | [개인 발표 9장](deliverables/presentation.pdf) | 맡은 점검 기준을 다시 정리하고, 발표 뒤에 네 가지를 더 확인한 자료 |
| 3 | [원본 노트북](original/01_night_bus_analysis.ipynb) | 프로젝트 기간에 쓴 코드와 그때 저장한 실제 서울 자료의 결과 |

더 자세한 내용은 [분석보고서 7쪽](deliverables/analysis-report.pdf), [분석 방법](docs/methodology.md), [개인 기여 기록](docs/contribution-log.md)에 있습니다.

## 결론

**2025년 서울 심야(23:00~04:59)에 분석할 수 있는 정류장 10,547곳 중 353곳을 먼저 점검할 후보로 골랐고, 그중 34곳을 가장 먼저 확인하자고 제안했습니다.** 승차는 많은데 운행 기록은 상대적으로 적은 곳입니다.

![전체 버스 정류장 후보 353곳의 선정 기준과 교집합](docs/images/overview.png)

| 확인한 것 | 결과 |
| --- | --- |
| 353곳은 어떻게 나왔나 | 순위 기준(B)과 표준화 격차 기준(C)이 각각 528곳을 골랐고, 둘 다 고른 곳이 353곳입니다. |
| 34곳은 왜 먼저인가 | 승차·저운행·운행당 승차 조건(A)까지 모두 충족했고, 전부 353곳 안에 있습니다. |
| 자료가 덜 모인 달을 빼면 | 1월과 12월을 빼도 346곳이 남았습니다(Jaccard 0.9692). |
| 가중치를 바꾸면 | 강북·관악·마포는 여덟 조건 모두 상위 5위 안에 남았습니다. |

세 기준은 같은 승차와 운행 자료를 쓰므로 서로 독립된 검증은 아닙니다. 353곳은 증편 대상이 아니라 실제 배차와 현장을 먼저 확인할 곳입니다.

## 코드

| 파일 | 내용 | 자료 |
| --- | --- | --- |
| **원본** [심야버스 분석](original/01_night_bus_analysis.ipynb) | 전처리부터 A·B·C 기준, 월 제외 비교, 자치구 순위까지 전체 과정 | 실제 서울 자료 |
| **정리본** [우선 점검 정류장 선정](notebooks/01_candidate_selection.ipynb) | 원본의 핵심 계산을 발췌해 누구나 실행할 수 있게 다듬은 과정 | 가상 정류장 600곳 |
| **재현 코드** [src/analysis.py](src/analysis.py) | 실제 자료를 넣어 같은 후보를 다시 구하는 코드 | 실제 서울 자료 |

[![세 가지 후보 기준을 계산하는 코드와 가상 자료 결과](docs/images/code-cell.png)](notebooks/01_candidate_selection.ipynb)

정리본의 표와 위 이미지는 가상 자료의 결과이고, 결론의 수치는 실제 서울 자료의 결과입니다. 정리본에서 펼쳐 쓴 계산이 재현용 코드와 같은 후보를 고르는지도 확인합니다.

## 담당한 일

- **개인** · 월 누계의 일평균 보정, 세 가지 점검 기준과 자치구 순위 설계, 민감도 검증, 가설 2 발표와 대본
- **팀원** · 심야 탐색과 N버스 시각화, 코드 통합

처음 질문은 연착이 막차 환승 실패로 이어지는지였습니다. 월별 시간대 누계로는 실제 도착과 환승을 볼 수 없어, 정류장별 승차와 운행 기록을 비교하는 질문으로 바꿨습니다.

## 구조와 실행

```text
original/       프로젝트 때 쓴 원본 노트북
notebooks/      원본에서 발췌해 다듬은 정리본
src/            재현용 분석 코드, 가상 자료
tests/          후보 선정과 입력 검증
deliverables/   발표자료와 보고서
docs/           분석 방법과 개인 기여 기록
```

Python 3.13에서 저장소 루트를 기준으로 실행합니다.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests
jupyter nbconvert --to notebook --execute --inplace notebooks/*.ipynb
```

실제 자료는 따로 준비해야 합니다. [입력 형식과 공식 출처](docs/methodology.md)를 확인한 뒤 입력에 맞는 명령 하나를 실행하면 `results/`에 후보와 자치구 순위가 저장됩니다.

```bash
python src/analysis.py data/all_bus_detail.parquet --living data/living_population.csv
python src/analysis.py data/combined.csv --stops data/stops.csv --living data/living_population.csv
```

## 한계와 자료 출처

- 배차 간격, 막차, 결행, 차내 혼잡과 타지 못한 사람은 이 자료로 알 수 없습니다. 정책 효과도 측정하지 않았습니다.
- 전체 버스에서 추린 N버스와 별도 N버스 자료는 연간 승차가 7,616건 다릅니다. 이유를 확인하지 못해 두 자료의 비율을 섞지 않았습니다.
- 공식 원천데이터에서 팀 결합본을 만드는 전 과정은 다시 검증하지 못했습니다.
- 서울 열린데이터광장 [정류장별 시간대 승하차](https://data.seoul.go.kr/dataList/OA-12913/S/1/datasetView.do) · [자치구 생활인구](https://data.seoul.go.kr/dataList/OA-15439/S/1/datasetView.do). 출처: 서울특별시·KT, 서울시 통신데이터.

분석 방향과 의사결정은 직접 했고, 코드와 문서를 다듬는 데 AI 도구를 활용했습니다.
