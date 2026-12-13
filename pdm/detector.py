"""좌표 오차 데이터에서 '보정이 필요해지는 시점'을 미리 찾는 코드.

사용한 방법은 세 가지뿐입니다. 모두 면접에서 손으로 설명할 수 있는 수준입니다.

1. 기준 만들기 (SPC, 통계적 공정 관리)
   처음 정상 구간의 오차로 평균과 표준편차(σ)를 구합니다.
   평균 + 3σ 를 넘는 값은 "평소라면 거의 안 나오는 값"으로 봅니다.

2. 이상 감지 두 종류
   - 튀는 값(spike): 한 번만 평균+3σ를 넘고 바로 돌아온 값. 웨이퍼 미끄러짐 같은 돌발 상황.
     → "즉시 점검" 대상. 추세 계산에서는 뺍니다.
   - 서서히 커짐(drift): 최근 N회 오차의 평균(이동평균)이 기준을 넘는 상태.
     이동평균의 관리 한계는 평균 + 3σ/√N 입니다(X-bar 관리도와 같은 원리).
     → 벨트 늘어짐, 기어 유격 같은 마모 신호. "보정 계획" 대상.

3. 언제 허용치를 넘을지 예측 (선형 회귀)
   drift 경고가 뜨면, 최근 N회 오차에 직선을 맞춰서
   "이 속도로 커지면 몇 회차에 허용치를 넘는가"를 계산합니다.
"""
from dataclasses import dataclass
import math
import statistics


@dataclass
class Baseline:
    mean: float  # 정상 구간 오차 평균 (mm)
    std: float   # 정상 구간 오차 표준편차 σ (mm)
    ucl: float   # 상한 관리 한계 = 평균 + 3σ (mm)


def make_baseline(values, min_std=0.001):
    """정상 구간 값들로 평균, 표준편차, 관리 한계를 구한다."""
    if len(values) < 2:
        raise ValueError("기준을 만들려면 값이 2개 이상 필요합니다.")
    mean = statistics.mean(values)
    # 값이 전부 똑같으면 σ=0 이 되어 아주 작은 흔들림도 이상으로 잡히므로 최소값을 둔다
    std = max(statistics.stdev(values), min_std)
    return Baseline(mean=mean, std=std, ucl=mean + 3 * std)


def rolling_mean(values, window):
    """최근 window개 값의 평균. 값이 덜 모인 앞부분은 None."""
    if window < 1:
        raise ValueError("window는 1 이상이어야 합니다.")
    out = []
    for i in range(len(values)):
        if i + 1 < window:
            out.append(None)
        else:
            recent = values[i + 1 - window : i + 1]
            out.append(sum(recent) / window)
    return out


def fit_trend(xs, ys):
    """최소제곱법으로 직선 y = slope * x + intercept 를 맞춘다."""
    slope, intercept = statistics.linear_regression(xs, ys)
    return slope, intercept


def predict_cross(slope, intercept, limit):
    """직선이 limit에 닿는 x(회차)를 돌려준다. 줄어들거나 평평하면 None."""
    if slope <= 0:
        return None
    return (limit - intercept) / slope


def analyze(errors, base_n=50, window=20, limit=1.0, confirm=3, plan_lead=50, min_fit=None):
    """오차 목록(1회차부터 순서대로)을 분석해 경고 결과를 돌려준다.

    errors    : 각 이송 회차의 위치 오차 (mm)
    base_n    : 기준을 만들 때 쓸 처음 정상 구간의 회차 수
    window    : 이동평균에 쓸 최근 회차 수
    limit     : 허용 오차 (mm). 이 값을 넘으면 불량 이송으로 본다
    confirm   : 이동평균이 몇 회 연속 한계를 넘어야 '주의'를 낼지 (잡음에 속지 않으려고)
    plan_lead : 예측상 허용치 초과까지 남은 회차가 이 값 이하가 되면 '보정 필요'를 낸다
    min_fit   : 추세선을 믿기 위해 필요한 최소 데이터 수 (기본 window의 2배).
                점이 너무 적으면 흔들림 때문에 기울기가 크게 틀릴 수 있어서

    경고는 두 단계입니다.
    - 주의(drift_warning): 이동평균이 평소 수준을 벗어남 → 마모가 시작된 것 같다
    - 보정 필요(action_alarm): 추세대로라면 plan_lead회 안에 허용치를 넘는다 → 보정 일정 잡기
    """
    n = len(errors)
    if base_n >= n:
        raise ValueError("기준 구간(base_n)이 전체 데이터보다 길거나 같습니다.")
    if min_fit is None:
        min_fit = 2 * window
    if window > base_n:
        raise ValueError("이동평균 구간(window)은 기준 구간(base_n)보다 길 수 없습니다.")
    base = make_baseline(errors[:base_n])
    if limit <= base.ucl:
        raise ValueError(
            f"허용치 {limit}mm가 평소 오차의 관리 한계 {base.ucl:.3f}mm보다 낮습니다. 설정을 확인하세요."
        )
    jump = 3 * base.std  # '갑자기 튀었다'고 볼 크기

    # 1) 튀는 값 찾기
    #    직전 window회의 평균(= 최근 평소 수준)보다 3σ 넘게 높고, 다음 회에 다시 3σ 넘게 내려온 값.
    #    기준을 '처음 평균'이 아니라 '최근 수준'으로 잡아야, 마모로 오차가 커지는 중에도 잡을 수 있다.
    #    (다음 값을 봐야 하므로 실제 장비에서는 1회 늦게 판정되고, 마지막 회차는 판정 보류)
    cleaned = list(errors)  # 튀는 값을 최근 수준으로 바꿔 둔 추세 계산용 목록
    spikes = []
    for i in range(base_n, n):
        level = sum(cleaned[i - window : i]) / window
        is_jump = errors[i] > level + jump
        back_next = (i + 1 < n) and (errors[i + 1] < errors[i] - jump)
        if is_jump and back_next:
            spikes.append(i + 1)  # 회차는 1부터
            cleaned[i] = level

    # 2) 주의: 이동평균이 평균 + 3σ/√window 를 confirm회 연속 넘으면
    rmean = rolling_mean(cleaned, window)
    mean_limit = base.mean + 3 * base.std / math.sqrt(window)
    drift_warning = None
    streak = 0
    for i in range(base_n, n):
        streak = streak + 1 if rmean[i] > mean_limit else 0
        if streak >= confirm:
            drift_warning = {"cycle": i + 1, "rolling_mean": rmean[i]}
            break

    # 3) 보정 필요: 주의가 뜬 뒤부터 매 회차, 추세선으로 허용치 초과 회차를 예측
    #    직선은 '주의 직전 window회 ~ 지금'까지의 데이터로 맞춘다(마모가 시작된 구간).
    #    추세선은 '평균'이라서, 실제 값은 그 위아래로 σ만큼 흔들린다.
    #    그래서 '추세선 + 3σ'가 허용치에 닿는 회차를 예측한다 → 흔들림 때문에 먼저 튀어나오는 불량까지 대비.
    target = limit - 3 * base.std
    predictions = []
    action_alarm = None
    if drift_warning:
        start = drift_warning["cycle"] - window  # 0부터 세는 위치
        for i in range(drift_warning["cycle"] - 1, n):
            xs = list(range(start + 1, i + 2))  # 회차 번호
            ys = cleaned[start : i + 1]
            if len(ys) < min_fit:
                continue  # 아직 점이 모자라 예측하지 않음
            slope, intercept = fit_trend(xs, ys)
            cross = predict_cross(slope, intercept, target)
            if cross is None:
                continue
            cycle = i + 1
            predictions.append({"cycle": cycle, "predicted_cross_cycle": round(cross)})
            if action_alarm is None and cross - cycle <= plan_lead:
                action_alarm = {
                    "cycle": cycle,
                    "predicted_cross_cycle": round(cross),
                    "slope_per_cycle": slope,
                    "intercept": intercept,
                    "fit_start_cycle": start + 1,
                }

    spike_set = set(spikes)
    first_over = next(
        (i + 1 for i, e in enumerate(errors) if e > limit and (i + 1) not in spike_set), None
    )
    lead = None
    if action_alarm and first_over:
        lead = first_over - action_alarm["cycle"]

    return {
        "baseline": {"mean": base.mean, "std": base.std, "ucl": base.ucl, "n": base_n},
        "mean_limit": mean_limit,
        "limit": limit,
        "window": window,
        "plan_lead": plan_lead,
        "rolling_mean": rmean,
        "spikes": spikes,
        "drift_warning": drift_warning,
        "predictions": predictions,
        "action_alarm": action_alarm,
        "first_over_limit": first_over,
        "lead_cycles": lead,
    }
