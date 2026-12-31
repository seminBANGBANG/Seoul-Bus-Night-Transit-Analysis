import unittest

from src.analysis import evaluate
from src.synthetic_stops import make_living_population, make_monthly_records


class SyntheticStopsTest(unittest.TestCase):
    def test_records_cover_every_month_and_hour(self):
        records = make_monthly_records()
        self.assertEqual(records['year_month'].nunique(), 12)
        self.assertEqual(set(records['hour']), {23, 0, 1, 2, 3, 4})
        self.assertEqual(int(records.duplicated().sum()), 120)
        self.assertTrue(records['gu_name'].str.startswith('가상').all())

    def test_same_seed_gives_same_candidates(self):
        first, second = [make_monthly_records().drop_duplicates() for _ in range(2)]
        self.assertTrue(first.equals(second))
        columns = ['boarding_count', 'alighting_count', 'bus_operation_count']
        usable = first[~(first['boarding_count'].gt(0) & first['bus_operation_count'].eq(0))]
        monthly = usable.groupby(['year_month', 'stop_id', 'gu_name'])[columns].sum().reset_index()
        _, _, selected = evaluate(monthly)
        self.assertEqual(len(selected), 30)

    def test_living_population_is_positive(self):
        living = make_living_population(make_monthly_records())
        self.assertEqual(len(living), 240)
        self.assertTrue(living['average_living_population'].gt(0).all())


if __name__ == '__main__':
    unittest.main()
