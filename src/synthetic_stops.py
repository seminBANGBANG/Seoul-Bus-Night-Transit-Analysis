"""분석 과정을 실행해 볼 수 있는 가상 심야 버스 기록. 실제 정류장이나 자치구와 관계없다."""
import calendar

import numpy as np
import pandas as pd

HOURS = [23, 0, 1, 2, 3, 4]


def make_monthly_records(seed=2025, stops=600, districts=10):
    """월, 시간, 노선, 정류장별 승하차와 운행 누계를 만든다. 12개 월의 표를 순서대로 돌려준다."""
    rng = np.random.default_rng(seed)
    district = np.array([f'가상{number + 1:02d}구' for number in rng.integers(0, districts, stops)])
    demand = rng.lognormal(.2, .8, stops)
    supply = rng.lognormal(1.2, .55, stops)
    # 일부 자치구에는 승차가 많고 운행이 적은 정류장이 더 자주 나오게 한다.
    crowded = rng.random(stops) < np.where(np.isin(district, ['가상02구', '가상05구', '가상07구']), .16, .04)
    demand[crowded] *= 3
    supply[crowded] *= .45

    hour_share = np.array([.46, .24, .08, .05, .06, .11])
    parts = []
    for month in range(1, 13):
        days = calendar.monthrange(2025, month)[1]
        # 1월과 12월은 수집이 덜 된 상황을 가정한다.
        coverage = .6 if month in [1, 12] else 1
        level = rng.lognormal(0, .25, stops)
        for hour, share in zip(HOURS, hour_share):
            operation = rng.poisson(supply * share * days * coverage)
            boarding = rng.poisson(demand * share * days * coverage * level)
            parts.append(pd.DataFrame({
                'year_month': 202500 + month, 'hour': hour,
                'route_id': 'route1', 'stop_id': [f'stop{number:03d}' for number in range(stops)],
                'gu_name': district, 'boarding_count': boarding,
                'alighting_count': rng.poisson(demand * share * days * coverage),
                'bus_operation_count': operation,
            }))
    records = pd.concat(parts, ignore_index=True)
    # 완전히 같은 행이 다시 들어온 상황을 만든다.
    repeated = records.sample(120, random_state=seed)
    return pd.concat([records, repeated], ignore_index=True)


def make_living_population(records, seed=2025):
    """자치구와 시간대별 가상 생활인구."""
    rng = np.random.default_rng(seed)
    rows = [(hour, district, float(level * rng.uniform(.9, 1.1)))
            for district, level in zip(sorted(records['gu_name'].unique()), rng.uniform(80_000, 300_000, 100))
            for hour in range(24)]
    return pd.DataFrame(rows, columns=['hour', 'gu_name', 'average_living_population'])
