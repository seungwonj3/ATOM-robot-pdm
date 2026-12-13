"""detector.py 테스트.

기대값은 모두 손으로 계산한 숫자(리터럴)를 씁니다.
코드와 같은 방법으로 다시 계산하면, 둘 다 틀려도 테스트가 통과해 버리기 때문입니다.
"""
import unittest

from pdm.detector import (
    Baseline,
    make_baseline,
    rolling_mean,
    fit_trend,
    predict_cross,
    analyze,
)


class MakeBaselineTest(unittest.TestCase):
    def test_mean_std_and_limits(self):
        # 값 2, 4, 4, 4, 5, 5, 7, 9 → 평균 5, 표본표준편차 약 2.138
        b = make_baseline([2, 4, 4, 4, 5, 5, 7, 9])
        self.assertAlmostEqual(b.mean, 5.0)
        self.assertAlmostEqual(b.std, 2.13809, places=4)
        self.assertAlmostEqual(b.ucl, 5.0 + 3 * 2.13809, places=3)

    def test_needs_at_least_two_points(self):
        with self.assertRaises(ValueError):
            make_baseline([0.3])
        with self.assertRaises(ValueError):
            make_baseline([])

    def test_zero_spread_gets_floor(self):
        # 값이 전부 같으면 표준편차 0 → 아주 작은 흔들림도 '이상'이 되므로 최소값을 둔다
        b = make_baseline([0.2, 0.2, 0.2], min_std=0.01)
        self.assertAlmostEqual(b.std, 0.01)


class RollingMeanTest(unittest.TestCase):
    def test_window_of_three(self):
        # 앞의 두 칸은 값이 3개가 안 모였으므로 None
        self.assertEqual(rolling_mean([1, 2, 3, 4, 5], 3), [None, None, 2.0, 3.0, 4.0])

    def test_bad_window(self):
        with self.assertRaises(ValueError):
            rolling_mean([1, 2, 3], 0)


class TrendTest(unittest.TestCase):
    def test_exact_line(self):
        # y = 0.5 + 0.01x 위의 점들 → 기울기 0.01, 절편 0.5
        xs = [0, 10, 20, 30]
        ys = [0.5, 0.6, 0.7, 0.8]
        slope, intercept = fit_trend(xs, ys)
        self.assertAlmostEqual(slope, 0.01)
        self.assertAlmostEqual(intercept, 0.5)

    def test_predict_cross(self):
        # 0.5 + 0.01x = 1.0 → x = 50
        self.assertAlmostEqual(predict_cross(0.01, 0.5, 1.0), 50.0)

    def test_flat_or_falling_trend_never_crosses(self):
        self.assertIsNone(predict_cross(0.0, 0.5, 1.0))
        self.assertIsNone(predict_cross(-0.01, 0.5, 1.0))


def _series(normal_n, ramp_n, base=0.30, step=0.01):
    """정상 구간(약간 흔들림) 뒤에 오차가 매 회 step씩 커지는 구간을 붙인 데이터."""
    wobble = [0.02, -0.02, 0.01, -0.01]
    errors = [base + wobble[i % 4] for i in range(normal_n)]
    errors += [base + step * (i + 1) for i in range(ramp_n)]
    return errors


class AnalyzeTest(unittest.TestCase):
    def test_flat_data_raises_no_alarm(self):
        result = analyze(_series(80, 0), base_n=40, window=10, limit=1.0)
        self.assertEqual(result["spikes"], [])
        self.assertIsNone(result["drift_warning"])
        self.assertIsNone(result["action_alarm"])

    def test_alarms_come_before_limit_is_crossed(self):
        # 81회부터 매 회 0.01mm씩 커짐 → 0.30+0.01k > 1.0 은 k=71, 즉 151회에 처음 넘음
        errors = _series(80, 100)
        result = analyze(errors, base_n=40, window=10, limit=1.0, plan_lead=50)
        self.assertEqual(result["first_over_limit"], 151)

        warn = result["drift_warning"]
        self.assertIsNotNone(warn)
        self.assertGreater(warn["cycle"], 80)   # 정상 구간에서는 울리면 안 됨
        self.assertLess(warn["cycle"], 151)

        alarm = result["action_alarm"]
        self.assertIsNotNone(alarm)
        self.assertGreaterEqual(alarm["cycle"], warn["cycle"])
        # 남은 회차가 50 이하로 예측될 때 울린다 → 실제 초과(151회)보다 약 50회 전
        self.assertAlmostEqual(alarm["cycle"], 101, delta=10)
        self.assertAlmostEqual(alarm["predicted_cross_cycle"], 151, delta=10)
        self.assertEqual(result["lead_cycles"], 151 - alarm["cycle"])
        # 계속 커지는 구간의 점들은 '한 번 튄 값'이 아니므로 spike로 세면 안 된다
        self.assertEqual(result["spikes"], [])

    def test_single_spike_is_not_a_drift(self):
        # 한 번 튄 값(예: 웨이퍼 미끄러짐)은 '즉시 점검'이지 '마모 진행'이 아니다
        errors = _series(80, 0)
        errors[60] = 0.95
        result = analyze(errors, base_n=40, window=10, limit=1.0)
        self.assertEqual(result["spikes"], [61])  # 회차는 1부터 센다
        self.assertIsNone(result["drift_warning"])

    def test_spike_during_drift_is_still_a_spike(self):
        # 마모로 오차가 커지는 중에 한 번 크게 튄 값도 따로 잡아야 하고,
        # 그 한 번을 '허용치 첫 초과'로 세면 안 된다
        errors = _series(80, 100)
        errors[109] = errors[109] + 0.6   # 110회: 0.59 → 1.19
        result = analyze(errors, base_n=40, window=10, limit=1.0)
        self.assertEqual(result["spikes"], [110])
        self.assertEqual(result["first_over_limit"], 151)

    def test_baseline_longer_than_data_is_rejected(self):
        with self.assertRaises(ValueError):
            analyze([0.3] * 10, base_n=40, window=10, limit=1.0)

    def test_window_longer_than_baseline_is_rejected(self):
        with self.assertRaises(ValueError):
            analyze(_series(80, 0), base_n=10, window=20, limit=1.0)

    def test_limit_must_be_above_normal_level(self):
        # 허용치가 평소 오차보다 낮으면 설정 실수 → 조용히 넘어가지 말고 알린다
        with self.assertRaises(ValueError):
            analyze(_series(80, 0), base_n=40, window=10, limit=0.1)


if __name__ == "__main__":
    unittest.main()
