"""로봇 시리얼 모니터 로그를 읽어 '이동 1회 = 1줄' 표로 바꾸는 코드.

로봇 펌웨어(robot.cpp 의 arm_interpolate_impl)는 팔을 움직일 때마다 이런 줄을 출력합니다.

  ROBOT_CALL: arm_all_interpolation #3(-94.8996, -36.4104, 97.0000, 150)   ← 목표 J1, J2, J3, 속도
  INTERP_DONE J1=-94.901 J2=-36.408 ARRIVE1_MS=905 ARRIVE2_MS=880
              SAMPLE_PATH_ERROR_DEG=0.163 PAIR_READ_MAX_MS=6               ← 성공 시 측정값
  INTERP_STOP: TIMEOUT: ...                                                ← 실패 시 이유
  [재시도 1] 팔 이동                                                        ← 메인 코드의 재시도

각 값의 뜻
- ARRIVE1_MS / ARRIVE2_MS : J1/J2가 목표 근처에 도착하기까지 걸린 시간(ms)
- SAMPLE_PATH_ERROR_DEG   : 이동 중 직선 경로에서 가장 많이 벗어난 정도(도)
- PAIR_READ_MAX_MS        : 두 축 위치를 CAN으로 읽는 데 걸린 가장 긴 시간(ms)
"""
import re

CALL_RE = re.compile(
    r"ROBOT_CALL: arm_(all_interpolation|interpolate) #(\d+)\(([^)]*)\)"
)
DONE_RE = re.compile(
    r"INTERP_DONE J1=(-?[\d.]+) J2=(-?[\d.]+) ARRIVE1_MS=(\d+) ARRIVE2_MS=(\d+)"
    r" SAMPLE_PATH_ERROR_DEG=(-?[\d.]+) PAIR_READ_MAX_MS=(\d+)"
)
STOP_RE = re.compile(r"INTERP_(?:STOP|REJECT): (.*)")
RETRY_RE = re.compile(r"\[재시도 (\d+)\]")


def parse_log(text):
    """로그 문자열 → 이동 기록 목록(딕셔너리). 순서는 로그에 나온 순서."""
    moves = []
    current = None  # 결과(DONE/STOP)를 아직 못 받은 이동

    for raw in text.splitlines():
        line = raw.strip()

        m = CALL_RE.search(line)
        if m:
            kind = "all" if m.group(1) == "all_interpolation" else "interp"
            nums = [float(x) for x in m.group(3).split(",")]
            # arm_all_interpolation(j1, j2, j3, speed) / arm_interpolate(j1, j2, speed)
            j3 = nums[2] if kind == "all" else None
            current = {
                "kind": kind,
                "call_no": int(m.group(2)),
                "target_j1": nums[0],
                "target_j2": nums[1],
                "target_j3": j3,
                "speed": int(nums[-1]),
                "ok": None,
                "actual_j1": None,
                "actual_j2": None,
                "arrive1_ms": None,
                "arrive2_ms": None,
                "path_error_deg": None,
                "read_max_ms": None,
                "final_error_deg": None,
                "stop_reason": None,
                "retries_after": 0,
            }
            moves.append(current)
            continue

        m = DONE_RE.search(line)
        if m and current is not None and current["ok"] is None:
            a1, a2 = float(m.group(1)), float(m.group(2))
            current.update(
                ok=True,
                actual_j1=a1,
                actual_j2=a2,
                arrive1_ms=int(m.group(3)),
                arrive2_ms=int(m.group(4)),
                path_error_deg=float(m.group(5)),
                read_max_ms=int(m.group(6)),
                # 최종 위치 오차: 두 축 중 목표에서 더 많이 벗어난 쪽(도)
                final_error_deg=round(
                    max(abs(a1 - current["target_j1"]), abs(a2 - current["target_j2"])), 6
                ),
            )
            continue

        m = STOP_RE.search(line)
        if m and current is not None and current["ok"] is None:
            current.update(ok=False, stop_reason=m.group(1))
            continue

        m = RETRY_RE.search(line)
        if m and moves and moves[-1]["ok"] is False:
            moves[-1]["retries_after"] = int(m.group(1))

    return moves


def select_moves(moves, j1, j2, tol=0.01, only_ok=False):
    """목표 J1/J2가 같은(tol 도 이내) 이동만 골라낸다. 같은 동작끼리 비교해야 공정하니까."""
    out = []
    for m in moves:
        if abs(m["target_j1"] - j1) <= tol and abs(m["target_j2"] - j2) <= tol:
            if only_ok and not m["ok"]:
                continue
            out.append(m)
    return out
