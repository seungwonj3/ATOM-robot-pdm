"""전체 흐름 테스트: 가상 로그 → 파서 → 분석 (실제 사용과 같은 길)."""
import unittest

from pdm.simulate import make_virtual_log
from run import run


class EndToEndTest(unittest.TestCase):
    def test_virtual_log_gives_early_alarm(self):
        out = run(make_virtual_log(seed=7))
        r = out["result"]
        self.assertEqual(out["moves_target"], 301)  # 300회 + TIMEOUT 실패 1회
        self.assertEqual(len(out["values"]), 300)
        self.assertIn(200, r["spikes"])             # 일부러 넣은 충돌(200회차)을 찾아야 함
        self.assertEqual(out["failures"][0]["reason"], "TIMEOUT")
        self.assertGreater(r["drift_warning"]["cycle"], 151)  # 마모 시작(151회) 전에 울리면 오경보
        self.assertGreater(r["lead_cycles"], 0)    # 실제 초과보다 먼저 알려야 함


if __name__ == "__main__":
    unittest.main()
