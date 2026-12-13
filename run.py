"""실행 파일: 시리얼 로그를 읽어 '보정 필요' 시점을 찾고 결과를 출력한다.

사용법
  python run.py                                   # 가상 로그로 실행
  python run.py 내로그.txt                          # 실제 시리얼 모니터 로그로 실행
  python run.py --check                           # 가상 로그 20개로 방법이 얼마나 믿을 만한지 검증

설정값(아래 SETTINGS)은 모두 '가정'입니다. 실제 로그를 구하면 바꿔야 합니다.
"""
import json
import statistics
import sys

from pdm.detector import analyze
from pdm.logparse import parse_log, select_moves
from pdm.simulate import L1_IN, make_virtual_log

SETTINGS = {
    "target": L1_IN,      # 감시할 동작: L1 9번 슬롯 '진입 완료' 이동 (메인 코드의 L1_IN 좌표)
    "base_n": 100,        # 처음 100회를 '정상'으로 보고 기준을 만든다
    "window": 20,         # 최근 20회 평균으로 추세를 본다
    "limit": 0.30,        # 경로 오차 관리 허용치(도). 펌웨어 정착 기준 0.3도와 같은 값으로 가정
    "plan_lead": 50,      # 허용치 초과가 50회 안으로 예상되면 '보정 필요'
}


def run(text):
    moves = parse_log(text)
    target = SETTINGS["target"]
    picked = select_moves(moves, target[0], target[1])
    ok = [m for m in picked if m["ok"]]
    values = [m["path_error_deg"] for m in ok]
    result = analyze(
        values,
        base_n=SETTINGS["base_n"],
        window=SETTINGS["window"],
        limit=SETTINGS["limit"],
        plan_lead=SETTINGS["plan_lead"],
    )
    failures = [
        {"move_index": i + 1, "reason": m["stop_reason"].split(":")[0], "retries": m["retries_after"]}
        for i, m in enumerate(picked) if m["ok"] is False
    ]
    return {
        "moves_total": len(moves),
        "moves_target": len(picked),
        "values": values,
        "arrive_ms": [m["arrive1_ms"] for m in ok],
        "read_max_ms": [m["read_max_ms"] for m in ok],
        "failures": failures,
        "result": result,
    }


def print_report(out):
    r = out["result"]
    b = r["baseline"]
    print("=" * 56)
    print(" 웨이퍼 이송 로봇 · 진입 동작 경로 오차 분석")
    print("=" * 56)
    print(f"읽은 팔 이동: {out['moves_total']}회 / 감시 동작(L1 진입): {out['moves_target']}회")
    print(f"정상 기준(처음 {b['n']}회): 평균 {b['mean']:.3f}도, 흔들림(σ) {b['std']:.3f}도")
    print(f"관리 허용치: {r['limit']:.2f}도")
    print("-" * 56)
    for c in r["spikes"]:
        print(f"[즉시 점검] {c}회차: 경로 오차가 갑자기 튐 ({out['values'][c - 1]:.3f}도)")
    for f in out["failures"]:
        print(f"[동작 실패] 감시 동작 {f['move_index']}번째 시도: {f['reason']} → 재시도 {f['retries']}회")
    w = r["drift_warning"]
    if w:
        print(f"[주의]      {w['cycle']}회차: 최근 {r['window']}회 평균이 평소 범위를 벗어남 (마모 시작 의심)")
    a = r["action_alarm"]
    if a:
        print(f"[보정 필요] {a['cycle']}회차: 추세대로면 약 {a['predicted_cross_cycle']}회차에 허용치 초과 예상")
    if r["first_over_limit"]:
        print(f"[실제]      {r['first_over_limit']}회차에 처음으로 허용치를 넘음")
    if r["lead_cycles"] is not None:
        print(f"→ 실제 초과보다 {r['lead_cycles']}회 먼저 '보정 필요'를 알림")
    print("=" * 56)


def check(seeds=range(1, 21)):
    """가상 로그를 seed만 바꿔 20번 만들고, 방법이 매번 잘 작동하는지 확인한다."""
    rows = []
    for seed in seeds:
        r = run(make_virtual_log(seed=seed))["result"]
        a, w = r["action_alarm"], r["drift_warning"]
        rows.append({
            "seed": seed,
            "warn": w and w["cycle"],
            "alarm": a and a["cycle"],
            "over": r["first_over_limit"],
            "lead": r["lead_cycles"],
            "bump_found": 200 in r["spikes"],
            "false_spikes": len([c for c in r["spikes"] if c != 200]),
        })
    leads = [x["lead"] for x in rows if x["lead"] is not None]
    summary = {
        "runs": len(rows),
        "alarm_before_over": sum(1 for x in rows if x["lead"] and x["lead"] > 0),
        "lead_min": min(leads), "lead_median": statistics.median(leads), "lead_max": max(leads),
        "warn_delay_min": min(x["warn"] for x in rows) - 151,
        "warn_delay_max": max(x["warn"] for x in rows) - 151,
        "bump_found": sum(x["bump_found"] for x in rows),
        "false_spikes_total": sum(x["false_spikes"] for x in rows),
        "runs_with_false_spike": sum(1 for x in rows if x["false_spikes"]),
    }
    return rows, summary


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--check":
        rows, s = check()
        for x in rows:
            print(x)
        print(s)
        with open("data/check.json", "w", encoding="utf-8") as f:
            json.dump({"rows": rows, "summary": s}, f, ensure_ascii=False, indent=1)
    else:
        if args:
            with open(args[0], encoding="utf-8", errors="replace") as f:
                text = f.read()
        else:
            text = make_virtual_log()
            print("※ 가상 로그로 실행합니다 (실제 측정값 아님).")
        out = run(text)
        print_report(out)
        with open("data/result.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
