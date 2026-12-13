"""logparse.py 테스트.

아래 예시 로그는 robot.cpp 의 Serial.print 형식을 그대로 따라 썼습니다.
(arm_interpolate_impl 함수의 출력 순서와 소수점 자릿수 그대로)
"""
import unittest

from pdm.logparse import parse_log, select_moves

SAMPLE = """\
ROBOT_CALL: arm_all_interpolation #1(-82.2240, -109.6128, 30.0000, 150)
J1 V=1200 EXPECTED_DPS=43.20 ACC=220 DEC=220 JERK=3000
J2 V=1500 EXPECTED_DPS=54.00 ACC=220 DEC=220 JERK=3000
START_COMMAND_GAP_MS=3 LIMIT_MS=50
INTERP_START COMMAND_GAP_MS=3
J3_COMMAND_DEG=30.00
INTERP_DONE J1=-82.224 J2=-109.612 ARRIVE1_MS=1830 ARRIVE2_MS=1795 SAMPLE_PATH_ERROR_DEG=0.141 PAIR_READ_MAX_MS=7
ROBOT_CALL: arm_all_interpolation #2(-94.8996, -36.4104, 97.0000, 150)
START_COMMAND_GAP_MS=4 LIMIT_MS=50
INTERP_START COMMAND_GAP_MS=4
INTERP_STOP: TIMEOUT: 30초 안에 목표 오차 0.3도 이하 및 위치 변화 0.05도 이하로 150ms 정착하지 못함
ARM_RECOVER: OK
[재시도 1] 팔 이동
ROBOT_CALL: arm_all_interpolation #3(-94.8996, -36.4104, 97.0000, 150)
START_COMMAND_GAP_MS=2 LIMIT_MS=50
INTERP_START COMMAND_GAP_MS=2
J3_COMMAND_DEG=96.67
INTERP_DONE J1=-94.901 J2=-36.408 ARRIVE1_MS=905 ARRIVE2_MS=880 SAMPLE_PATH_ERROR_DEG=0.163 PAIR_READ_MAX_MS=6
  슬롯 9 완료 | 경과 0분 41초 | 완료 1장
ROBOT_CALL: arm_interpolate #1(-82.2240, -109.6128, 150)
INTERP_DONE J1=-82.226 J2=-109.610 ARRIVE1_MS=870 ARRIVE2_MS=0 SAMPLE_PATH_ERROR_DEG=0.090 PAIR_READ_MAX_MS=5
"""


class ParseLogTest(unittest.TestCase):
    def setUp(self):
        self.moves = parse_log(SAMPLE)

    def test_counts_every_move_call(self):
        self.assertEqual(len(self.moves), 4)

    def test_successful_move_fields(self):
        m = self.moves[0]
        self.assertTrue(m["ok"])
        self.assertEqual(m["kind"], "all")
        self.assertEqual(m["call_no"], 1)
        self.assertAlmostEqual(m["target_j1"], -82.2240)
        self.assertAlmostEqual(m["target_j3"], 30.0)
        self.assertEqual(m["speed"], 150)
        self.assertAlmostEqual(m["actual_j2"], -109.612)
        self.assertEqual(m["arrive1_ms"], 1830)
        self.assertAlmostEqual(m["path_error_deg"], 0.141)
        self.assertEqual(m["read_max_ms"], 7)
        # 최종 위치 오차 = |실제 - 목표|. J1: |-82.224 - (-82.2240)| = 0, J2: |-109.612 - (-109.6128)| = 0.0008
        self.assertAlmostEqual(m["final_error_deg"], 0.0008, places=6)

    def test_failed_move_keeps_reason(self):
        m = self.moves[1]
        self.assertFalse(m["ok"])
        self.assertTrue(m["stop_reason"].startswith("TIMEOUT"))
        self.assertIsNone(m["path_error_deg"])

    def test_retry_is_attached_to_failed_move(self):
        self.assertEqual(self.moves[1]["retries_after"], 1)
        self.assertEqual(self.moves[2]["retries_after"], 0)

    def test_interpolate_without_j3(self):
        m = self.moves[3]
        self.assertEqual(m["kind"], "interp")
        self.assertIsNone(m["target_j3"])
        self.assertEqual(m["speed"], 150)

    def test_garbage_lines_are_ignored(self):
        self.assertEqual(parse_log("hello\n\n>>> [로봇 준비 완료!]\n"), [])

    def test_done_without_call_is_ignored(self):
        # 로그를 중간부터 복사하면 첫 줄이 INTERP_DONE 일 수 있다 → 짝이 없으면 버림
        text = "INTERP_DONE J1=1.000 J2=2.000 ARRIVE1_MS=1 ARRIVE2_MS=1 SAMPLE_PATH_ERROR_DEG=0.1 PAIR_READ_MAX_MS=1\n"
        self.assertEqual(parse_log(text), [])

    def test_windows_line_endings(self):
        # 시리얼 모니터에서 복사하면 줄 끝이 \\r\\n 인 경우가 많다
        self.assertEqual(len(parse_log(SAMPLE.replace("\n", "\r\n"))), 4)


class SelectMovesTest(unittest.TestCase):
    def test_selects_by_target_pose(self):
        moves = parse_log(SAMPLE)
        sel = select_moves(moves, -94.8996, -36.4104)
        self.assertEqual([m["call_no"] for m in sel], [2, 3])

    def test_only_ok(self):
        moves = parse_log(SAMPLE)
        sel = select_moves(moves, -94.8996, -36.4104, only_ok=True)
        self.assertEqual([m["call_no"] for m in sel], [3])


if __name__ == "__main__":
    unittest.main()
