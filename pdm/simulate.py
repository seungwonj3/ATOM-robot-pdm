"""가상 시리얼 로그 만들기.

※ 이 파일이 만드는 로그는 실제 로봇에서 측정한 값이 아닙니다(가상 데이터).
   대신 '형식'과 '좌표'는 실제 로봇 코드에서 그대로 가져왔습니다.
   - 출력 형식: robot.cpp 의 arm_interpolate_impl 이 찍는 ROBOT_CALL / INTERP_DONE 줄
   - 동작 순서: 메인 코드의 testL1() (L1 9번 슬롯 진입·탈출 시험, t 입력으로 반복)
   - 목표 좌표: 메인 코드의 L1_PRE, L1_MID1, L1_MID2, L1_IN, HOME 값

흉내 낸 상황 (모두 가정):
- 평소 진입 동작(L1_IN)의 경로 오차는 약 0.12도, 흔들림(표준편차) 0.02도.
- 151회차부터 J1 감속기 마모를 가정해 경로 오차가 매 회 0.0015도씩, 도착 시간이 매 회 1ms씩 늘어난다.
- 200회차에 한 번 포크가 카세트에 살짝 부딪혀 경로 오차가 튄다(돌발, 바로 정상 복귀).
- 230회차에 한 번 CAN 응답이 늦어 TIMEOUT → 재시도 1회 후 성공.
- 300회 반복은 실제로 약 2시간 분량이고, 마모 속도는 보여주기 위해 일부러 빠르게 잡았다(가속 시나리오).
"""
import random

# 메인 코드(최종 메인 코드.txt)의 실제 좌표 (J1, J2, J3)
L1_PRE = (-82.2240, -109.6128, 30.0)
L1_MID1 = (-82.6020, -84.9924, 55.0)
L1_MID2 = (-87.2064, -59.9076, 80.0)
L1_IN = (-94.8996, -36.4104, 97.0)
HOME = (0.0, -0.0252, 150.0)
IO_SPEED = 150
ARM_SPEED = 150
Z_SLOT9 = -84

# testL1() 한 번에 일어나는 팔 이동 순서: (이름, 목표, 속도, 평소 경로오차, 평소 도착시간ms)
SEQUENCE = [
    ("준비 위치", L1_PRE, ARM_SPEED, 0.15, 2300),
    ("진입 중1", L1_MID1, IO_SPEED, 0.08, 620),
    ("진입 중2", L1_MID2, IO_SPEED, 0.08, 640),
    ("진입 완료", L1_IN, IO_SPEED, 0.12, 900),
    ("탈출 중2", L1_MID2, IO_SPEED, 0.08, 880),
    ("탈출 중1", L1_MID1, IO_SPEED, 0.08, 650),
    ("탈출 완료", L1_PRE, IO_SPEED, 0.10, 630),
    ("원점 복귀", HOME, ARM_SPEED, 0.20, 2600),
]


def make_virtual_log(n_runs=300, wear_start=151, wear_deg=0.0015, wear_ms=1.0,
                     bump_run=200, bump_deg=0.15, timeout_run=230, seed=7):
    rng = random.Random(seed)  # seed 고정 → 매번 같은 로그
    out = ["※ 가상 로그입니다 (실제 측정값 아님). 형식은 robot.cpp 출력과 같습니다.", ""]
    call_no = 0

    def call_line(target, speed):
        nonlocal call_no
        call_no += 1
        j1, j2, j3 = target
        return f"ROBOT_CALL: arm_all_interpolation #{call_no}({j1:.4f}, {j2:.4f}, {j3:.4f}, {speed})"

    for run in range(1, n_runs + 1):
        out.append("")
        out.append(f"[시험] L1 9번 슬롯 진입/탈출, Z={Z_SLOT9}")
        wear = max(0, run - wear_start + 1)
        total_ms = 0
        for name, target, speed, base_err, base_ms in SEQUENCE:
            if name == "진입 완료" and run == timeout_run:
                # 실패 1회 → 메인 코드 attempt() 가 재시도
                out.append(call_line(target, speed))
                out.append("START_COMMAND_GAP_MS=3 LIMIT_MS=50")
                out.append("INTERP_START COMMAND_GAP_MS=3")
                out.append("INTERP_STOP: TIMEOUT: 30초 안에 목표 오차 0.3도 이하 및 위치 변화 0.05도 이하로 150ms 정착하지 못함")
                out.append("ARM_RECOVER: OK")
                out.append("[재시도 1] 팔 이동")
                total_ms += 30000
            out.append(call_line(target, speed))
            gap = rng.randint(2, 5)
            out.append(f"START_COMMAND_GAP_MS={gap} LIMIT_MS=50")
            out.append(f"INTERP_START COMMAND_GAP_MS={gap}")
            out.append(f"J3_COMMAND_DEG={round(target[2] * 180 / 300) * 300 / 180:.2f}")
            err = base_err + wear * wear_deg + rng.gauss(0, 0.02)
            if name == "진입 완료" and run == bump_run:
                err += bump_deg
            err = max(err, 0.0)
            arrive1 = int(base_ms + wear * wear_ms + rng.gauss(0, 15))
            arrive2 = int(base_ms * 0.97 + rng.gauss(0, 15))
            read_ms = rng.choice([5, 5, 6, 6, 6, 7, 7, 8])
            # 최종 위치는 정착 기준(0.3도) 안이므로 아주 조금만 다르다
            a1 = target[0] + rng.uniform(-0.004, 0.004)
            a2 = target[1] + rng.uniform(-0.004, 0.004)
            out.append(
                f"INTERP_DONE J1={a1:.3f} J2={a2:.3f} ARRIVE1_MS={arrive1} ARRIVE2_MS={arrive2}"
                f" SAMPLE_PATH_ERROR_DEG={err:.3f} PAIR_READ_MAX_MS={read_ms}"
            )
            total_ms += max(arrive1, arrive2) + 400
        out.append(f"[시험 완료] 소요 {total_ms / 1000 + 6:.1f}초  (다시: t 입력)")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    with open("data/virtual_serial_log.txt", "w", encoding="utf-8") as f:
        f.write(make_virtual_log())
    print("data/virtual_serial_log.txt 를 만들었습니다 (가상 데이터).")
