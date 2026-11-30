import unittest
from pathlib import Path

import pandas as pd

from schema import Task
from time_scope import Scope, resolve


class TimeScopeTest(unittest.TestCase):
    def setUp(self):
        self.plan = Task(
            time_col='日期', need_sort=False, granularity='1D', id_col=None,
            target_cols=['销量甲'], past_covariates=[], known_future_covariates=[],
            prediction_length=28, cleaning_ops=[],
        )
        self.frame = pd.read_excel(
            Path(__file__).resolve().parents[1] / 'examples/case_01.xlsx',
            dtype=object,
        )

    def test_excel_range_includes_both_endpoints_in_either_timestamp_format(self):
        for start, end in [
            ('2024-01-01T00:00:00.000', '2024-03-20T00:00:00.000'),
            ('2024-01-01 00:00:00.000', '2024-03-20 00:00:00.000'),
            ('2024-01-01T00:00:00', '2024-03-20 00:00:00.000'),
        ]:
            with self.subTest(start=start, end=end):
                selected, info = resolve(
                    self.frame, self.plan, Scope(start=start, end=end, amount=28, unit='D'),
                )
                pd.testing.assert_frame_equal(selected, self.frame)
                self.assertEqual(info['rows'], 80)
                self.assertEqual(info['preview'][0]['日期'], '2024-01-01T00:00:00.000')
                self.assertEqual(info['granularity'], '1D')
                self.assertEqual(info['prediction_length'], 28)
                self.assertEqual(info['forecast_end'], '2024-04-17T00:00:00')

    def test_date_only_cutoff_includes_last_intraday_row(self):
        frame = pd.DataFrame({
            '日期': pd.date_range('2024-01-01', periods=49, freq='h'),
            '销量甲': range(49),
        })
        selected, info = resolve(
            frame, self.plan,
            Scope(start='2024-01-01', end='2024-01-02', amount=1, unit='D', order='desc'),
        )
        self.assertEqual(len(selected), 48)
        self.assertEqual(info['cutoff'], '2024-01-02T23:00:00')
        self.assertEqual(info['preview'][0]['日期'], '2024-01-02T23:00:00.000')

    def test_non_iso_date_strings_retain_lexical_order(self):
        frame = pd.DataFrame({
            '日期': ['2024/1/9', '2024/1/10', '2024/1/11'],
            '销量甲': [1, 2, 3],
        })
        _, info = resolve(frame, self.plan, Scope(amount=28, unit='D'))
        self.assertEqual([row['日期'] for row in info['preview']], ['2024/1/10', '2024/1/11', '2024/1/9'])

    def test_mixed_separators_filter_and_sort_by_time(self):
        frame = pd.DataFrame({
            '日期': ['2024-01-01T02:00:00.050', '2024-01-01 03:00:00.050000',
                   '2024-01-01 01:00:00.050000', '2024-01-01T00:00:00.050'],
            '销量甲': [2, 3, 1, 0],
        })
        selected, info = resolve(
            frame, self.plan,
            Scope(start='2024-01-01T01:00:00.05', end='2024-01-01T03:00:00.050',
                  amount=1, unit='steps'),
        )
        self.assertEqual(selected['销量甲'].tolist(), [2, 3, 1])
        self.assertEqual([row['销量甲'] for row in info['preview']], [1, 2, 3])
