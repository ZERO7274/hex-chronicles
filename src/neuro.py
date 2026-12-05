"""신경 진화: 나라의 처지를 보고 휴리스틱 가중치 13개를 매 턴 조정하는 작은 신경망.  SPEC.md 14절의 확장.

고정 가중치 AI는 어떤 상황에서든 같은 성격으로 판단한다. 여기서는 매 턴

    x = b + ADJ · tanh( 신경망(f) / ADJ )          (가중치 13개의 로그 척도 위치, ±BOUND에서 자름)
    가중치 = decode(x)

로 가중치를 정한다. f는 그 나라의 처지(아래 FEATURES), b는 기준 위치, 신경망의 연결 강도와 b를 함께 진화시킨다.
연결 강도가 모두 0이면 b의 고정 가중치 AI와 같다. 그래서 고정 가중치 AI의 결과에서 출발할 수 있다.

- 판단 구조(무엇을 돈으로 환산하고 어떻게 비교하나)는 그대로이고, 가중치만 상황에 따라 바뀐다.
- 경과 턴·남은 턴은 입력에 넣지 않는다 (나라는 세상이 언제 끝나는지 모른다. 막판 전략 방지).
- 신경망(f) = W f  +  W2 tanh(W1 f + c1)
    W f        : 직통 연결 (입력마다 효과를 더한다)
    W2 tanh(…) : 은닉층 (hidden개 뉴런. 입력의 조합에 반응한다). hidden = 0 이면 직통만 = 선형 정책
  은닉층은 직통 옆에 덧붙인다. 그래서 은닉층의 둘째 층(W2)이 0이면 선형 정책과 같고,
  학습된 선형 정책(hidden = 0)의 유전자 뒤에 은닉층을 붙여 그대로 이어 학습할 수 있다 (extend_genome).
- 선형 정책도 진화 전략으로는 강력하다:
  H. Mania, A. Guy, B. Recht, "Simple random search of static linear policies is competitive
  for reinforcement learning", NeurIPS 2018.
"""
from __future__ import annotations

import math

import numpy as np

import military as mil
import war as war_mod
from ai.heuristic import HeuristicAgent, context, load_weights
from economy import national_power

DEFAULT = load_weights()
ROOT_CONFIG = __import__("pathlib").Path(__file__).resolve().parent.parent / "config"
NAMES = list(DEFAULT)
SIGNED_SCALE = {"aggression": 20.0}     # 부호 있는 가중치: 기본값 + 척도 × x (호전성은 수입×3 단위라 폭이 크다)
BOUND = 5.0                             # 최종 위치 x의 안전 범위 (범위 성능 시험으로 ±3 너머의 이득이 없음을 확인)
ADJ = 2.0                               # 상황별 조정의 최대 폭

FEATURES = ["power_share", "rank", "treasury", "at_war", "war_score", "threat", "noncore", "stability", "momentum",
            "threat_busy"]
N_W, N_F = len(NAMES), len(FEATURES)
OLD_N_F = 9                             # threat_busy를 더하기 전 (neuro1~3): 불러올 때 그 입력의 연결을 0으로 채운다


# ------------------------------------------------------------------ 가중치 ↔ 위치

def decode_x(x) -> dict[str, float]:
    x = np.clip(np.asarray(x, dtype=float), -BOUND, BOUND)
    return {k: float(DEFAULT[k] + SIGNED_SCALE[k] * xi) if k in SIGNED_SCALE else float(DEFAULT[k] * math.exp(xi))
            for k, xi in zip(NAMES, x)}


def encode_w(w: dict[str, float]) -> np.ndarray:
    return np.array([(w[k] - DEFAULT[k]) / SIGNED_SCALE[k] if k in SIGNED_SCALE else math.log(w[k] / DEFAULT[k])
                     for k in NAMES])


# ------------------------------------------------------------------ 유전자 배치

def genome_size(hidden: int, n_f: int = N_F) -> int:
    """[b (13)] [W 직통 (13×입력 수)] [W1 (hidden×입력 수)] [c1 (hidden)] [W2 (13×hidden)]"""
    return N_W + N_W * n_f + hidden * (n_f + 1 + N_W)


def upgrade_genome(genome, hidden: int) -> np.ndarray:
    """입력이 OLD_N_F개이던 유전자에 새 입력(threat_busy)의 연결을 0으로 끼워 넣는다. 행동은 원래와 완전히 같다."""
    g = np.asarray(genome, dtype=float)
    if len(g) == genome_size(hidden):
        return g
    assert len(g) == genome_size(hidden, OLD_N_F), "유전자 길이가 맞지 않는다"
    add = N_F - OLD_N_F
    i = N_W
    b = g[:i]
    w = g[i:i + N_W * OLD_N_F].reshape(N_W, OLD_N_F); i += N_W * OLD_N_F
    parts = [b, np.hstack([w, np.zeros((N_W, add))]).ravel()]
    if hidden:
        w1 = g[i:i + hidden * OLD_N_F].reshape(hidden, OLD_N_F); i += hidden * OLD_N_F
        parts += [np.hstack([w1, np.zeros((hidden, add))]).ravel(), g[i:]]
    return np.concatenate(parts)


def initial_genome(start: dict[str, float], hidden: int, rng: np.random.Generator | None = None) -> np.ndarray:
    """기준 위치 b = start 가중치, 나머지 0 (= start 고정 가중치 AI와 같은 행동).
    은닉층이 있으면 W1은 작게 무작위로 둔다 (모두 0이면 은닉 뉴런이 서로 구별되지 않는다). W2가 0이라 출력은 여전히 0."""
    g = np.zeros(genome_size(hidden))
    g[:N_W] = encode_w(start)
    return _init_hidden(g, hidden, rng)


def _init_hidden(g: np.ndarray, hidden: int, rng: np.random.Generator | None) -> np.ndarray:
    if hidden and rng is not None:
        i = N_W + N_W * N_F
        g[i:i + hidden * N_F] = rng.normal(0, 0.5, hidden * N_F)
    return g


def extend_genome(genome, hidden: int, rng: np.random.Generator | None = None) -> np.ndarray:
    """선형 정책(hidden = 0)의 유전자에 은닉층 hidden개를 붙인다. W2 = 0이라 행동은 원래와 완전히 같다."""
    g = np.asarray(genome, dtype=float)
    assert len(g) == genome_size(0), "선형 정책(hidden = 0)에서만 늘릴 수 있다"
    return _init_hidden(np.concatenate([g, np.zeros(genome_size(hidden) - len(g))]), hidden, rng)


def split(genome, hidden: int):
    """→ (b, W, W1, c1, W2). hidden = 0 이면 W1, c1, W2는 None."""
    g = np.asarray(genome, dtype=float)
    b = g[:N_W]
    i = N_W
    w = g[i:i + N_W * N_F].reshape(N_W, N_F); i += N_W * N_F
    if hidden == 0:
        return b, w, None, None, None
    w1 = g[i:i + hidden * N_F].reshape(hidden, N_F); i += hidden * N_F
    c1 = g[i:i + hidden]; i += hidden
    w2 = g[i:i + N_W * hidden].reshape(N_W, hidden)
    return b, w, w1, c1, w2


def network_weights(genome, hidden: int) -> np.ndarray:
    """L2 벌점 대상: 기준 위치 b를 뺀 신경망 연결 강도."""
    return np.asarray(genome, dtype=float)[N_W:]


def position(genome, hidden: int, f: np.ndarray) -> np.ndarray:
    b, w, w1, c1, w2 = split(genome, hidden)
    raw = w @ f
    if hidden:
        raw = raw + w2 @ np.tanh(w1 @ f + c1)
    return b + ADJ * np.tanh(raw / ADJ)


# ------------------------------------------------------------------ 처지 (입력)

def _shares(s, ctx) -> tuple[dict[int, float], dict[int, int]]:
    """턴마다 한 번: 살아 있는 나라(반란 세력 제외)의 국력 비중과 순위 (0 = 1위)."""
    cached = getattr(ctx, "_neuro_shares", None)
    if cached is None:
        power = {n.id: national_power(s, n.id) for n in s.nations.values() if n.alive and n.origin != "rebel"}
        whole = sum(power.values()) or 1.0
        share = {k: v / whole for k, v in power.items()}
        order = sorted(share, key=lambda k: (-share[k], k))
        cached = (share, {k: r for r, k in enumerate(order)})
        ctx._neuro_shares = cached
    return cached


def features(agent: HeuristicAgent, s, ctx, nid: int) -> np.ndarray:
    n = s.nations[nid]
    share, rank = _shares(s, ctx)
    alive = max(2, len(share))
    own = ctx.tiles[nid]
    wars = mil.wars_of(s, nid)
    threats = [agent.threat(s, ctx, nid, j) for j in ctx.nbrs[nid]]
    return np.array([
        math.sqrt(share.get(nid, 0.0)),                                      # 국력 비중 (제곱근: 작은 차이도 보이게)
        rank.get(nid, alive - 1) / (alive - 1),                              # 순위 (0 = 1위, 1 = 꼴찌)
        math.tanh(n.treasury / (10 * max(1.0, ctx.income[nid]))),           # 국고 (수입 10턴분 기준)
        min(len(wars), 2) / 2,                                               # 전쟁 수
        (sum(war_mod.score_for(s, w, nid) for w in wars) / len(wars) / 100) if wars else 0.0,   # 전쟁 점수
        math.tanh(math.log(max(threats))) if threats and max(threats) > 0 else -1.0,          # 최대 위협 (1 = 대등)
        sum(1 for t in own if t.core != nid) / len(own) if own else 0.0,    # 비코어 비율
        (sum(t.stability for t in own) / len(own) / 10) if own else 0.0,    # 평균 안정도
        min(1.0, n.momentum),                                                # 기세
        _threat_busy(agent, s, ctx, nid),                                    # 가장 위협적인 이웃이 다른 전쟁에 묶인 정도
    ])


def _threat_busy(agent: HeuristicAgent, s, ctx, nid: int) -> float:
    """전력 전체로 가장 위협적인 이웃의 전력 중 다른 전쟁에 묶인 비율 (0~1). 이웃이 없으면 0."""
    best, best_total = None, 0.0
    for j in ctx.nbrs[nid]:
        if s.nations[j].origin == "rebel":
            continue
        total = ctx.seen(s, nid, j, "manpower", ctx.manpower[j]) + ctx.seen(s, nid, j, "army", ctx.army[j])
        if best is None or total > best_total:
            best, best_total = j, total
    if best is None or best_total <= 0:
        return 0.0
    return min(1.0, agent.tied_up(s, ctx, nid, best) / best_total)


# ------------------------------------------------------------------ AI

class NeuroAgent(HeuristicAgent):
    name = "neuro"

    def __init__(self, genome, hidden: int = 0, trace: bool = False):
        super().__init__()
        self.genome = upgrade_genome(genome, hidden)
        self.hidden = hidden
        self.trace = [] if trace else None          # 분석용: (턴, 입력, 위치) 기록
        self._turn = None

    def _refresh(self, s, nid: int) -> None:
        if self._turn == s.turn:
            return
        ctx = context(s)
        f = features(self, s, ctx, nid)
        x = position(self.genome, self.hidden, f)
        self.w = decode_x(x)
        self._turn = s.turn
        if self.trace is not None:
            self.trace.append((s.turn, f.tolist(), np.clip(x, -BOUND, BOUND).tolist()))

    def act(self, s, nid):
        self._refresh(s, nid)
        return super().act(s, nid)

    def respond(self, s, nid, proposal):
        self._refresh(s, nid)
        return super().respond(s, nid, proposal)


def make_agent(spec):
    """평가 작업에서 쓰는 AI 명세 → AI.  None: 기본 휴리스틱,  dict: 고정 가중치,  ("neuro", 유전자, hidden): 신경 진화."""
    if spec is None:
        return HeuristicAgent()
    if isinstance(spec, dict):
        return HeuristicAgent(spec)
    kind, genome, hidden = spec
    assert kind == "neuro"
    return NeuroAgent(genome, hidden)


def load_spec(path) -> object:
    """파일 → AI 명세.  .toml: 고정 가중치,  .json: 신경 진화 ({"genome": [...], "hidden": h})."""
    from pathlib import Path
    import json
    path = Path(path)
    if path.suffix == ".json":
        d = json.loads(path.read_text(encoding="utf-8"))
        hidden = int(d["hidden"])
        return ("neuro", tuple(upgrade_genome(d["genome"], hidden)), hidden)   # 옛 입력 9개 유전자도 그대로 쓸 수 있게
    return load_weights(path)
