"""외교와 정보: 교역, 첩자, 정보 정확도, 인식된 값.  SPEC.md 11절."""
from __future__ import annotations

import hashlib
import math

from military import war_between
from state import GameState
from war import bordering

# ---------------------------------------------------------------- 제안 재사용 대기


def on_cooldown(state: GameState, kind: str, a: int, b: int) -> bool:
    return state.turn < state.cooldowns.get((kind, a, b), -1)


def set_cooldown(state: GameState, kind: str, a: int, b: int) -> None:
    state.cooldowns[(kind, a, b)] = state.turn + state.cfg["diplomacy"]["proposal_cooldown"]


# ---------------------------------------------------------------- 교역


def trading(state: GameState, a: int, b: int) -> bool:
    return frozenset((a, b)) in state.trades


def can_trade(state: GameState, a: int, b: int) -> bool:
    """국경을 맞댄 나라끼리만, 전쟁 중이 아닐 때 교역할 수 있다."""
    na, nb = state.nations.get(a), state.nations.get(b)
    return (na is not None and nb is not None and a != b and na.alive and nb.alive
            and not trading(state, a, b) and war_between(state, a, b) is None
            and bordering(state, a, b))


def start_trade(state: GameState, a: int, b: int) -> bool:
    if not can_trade(state, a, b):
        return False
    state.trades.add(frozenset((a, b)))
    state.log("trade_start", a, b)
    return True


def cancel_trade(state: GameState, a: int, b: int) -> bool:
    pair = frozenset((a, b))
    if pair not in state.trades:
        return False
    state.trades.discard(pair)
    state.log("trade_end", a, b, reason="cancel")      # a가 파기한 쪽
    return True


def prune_trades(state: GameState) -> None:
    """국경이 더 이상 맞닿지 않게 된 교역은 끝난다 (영토 변화로)."""
    for pair in sorted(state.trades, key=sorted):
        a, b = sorted(pair)
        if not bordering(state, a, b):
            state.trades.discard(pair)
            state.log("trade_end", a, b, reason="no_border")


def trade_partners(state: GameState, nid: int) -> list[int]:
    return sorted(next(iter(p - {nid})) for p in state.trades if nid in p)


def trade_network(state: GameState, nid: int) -> set[int]:
    """교역으로 이어진 나라 전체 (자기 포함)."""
    seen, stack = {nid}, [nid]
    while stack:
        for p in trade_partners(state, stack.pop()):
            if p not in seen:
                seen.add(p)
                stack.append(p)
    return seen


def trade_income(state: GameState, nid: int, tile_incomes: dict[int, float]) -> float:
    """이번 턴 교역 수입 = Σ trade_income_frac × √(내 수입 × 상대 수입)  (교역 상대마다).

    양쪽이 같은 금액을 받는다. 상대가 가난하면 이득이 작아질 뿐 항상 양수다.
    tile_incomes: 국가 id → 그 나라 타일 수입 합 (경제 단계에서 미리 계산해 넘긴다).
    """
    frac = state.cfg["diplomacy"]["trade_income_frac"]
    mine = max(0.0, tile_incomes.get(nid, 0.0))
    return sum(frac * math.sqrt(mine * max(0.0, tile_incomes.get(p, 0.0)))
               for p in trade_partners(state, nid))


# ---------------------------------------------------------------- 첩자


def send_spy(state: GameState, owner: int, target: int) -> bool:
    if owner == target or (owner, target) in state.spies or not state.nations[target].alive:
        return False
    state.spies[(owner, target)] = 0.0
    state.log("spy_sent", owner, target)
    return True


def spy_upkeep(state: GameState, nid: int) -> float:
    return sum(1 for (o, _t) in state.spies if o == nid) * state.cfg["diplomacy"]["spy_upkeep"]


def tick_spies(state: GameState) -> None:
    """정확도를 쌓고, 일정 확률로 제거한다. 대상이 멸망했으면 철수."""
    cfg = state.cfg["diplomacy"]
    for key in sorted(state.spies):
        owner, target = key
        if not state.nations[target].alive or not state.nations[owner].alive:
            del state.spies[key]
        elif state.rng.random() < cfg["spy_catch"]:
            del state.spies[key]
            state.log("spy_caught", owner, target)
        else:
            state.spies[key] = min(cfg["spy_max"], state.spies[key] + cfg["spy_gain"])


# ---------------------------------------------------------------- 정보 정확도와 인식


def accuracy(state: GameState, observer: int, target: int) -> float:
    if observer == target:
        return 1.0
    cfg = state.cfg["diplomacy"]
    acc = cfg["acc_border"] if bordering(state, observer, target) else cfg["acc_far"]
    if target in trade_network(state, observer):
        acc += cfg["acc_trade"]
    acc += state.spies.get((observer, target), 0.0)
    return min(1.0, acc)


def _draw(state: GameState, period: int, observer: int, target: int, stat: str) -> float:
    """(지도, 정보 주기, 관찰국, 대상국, 항목)마다 고정된 −1~1 균등 난수."""
    key = f"{state.seed}:{period}:{observer}:{target}:{stat}".encode()
    h = int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "big")
    return 2.0 * h / 2 ** 64 - 1.0


def noise_factor(state: GameState, observer: int, target: int, stat: str,
                 acc: float | None = None) -> float:
    """인식 오차 배율 = 1 + 범위 × e,  범위 = info_noise × (1 − 정확도).

    e는 정보 주기(info_period 턴 = 1년)마다 새로 뽑는 난수의 최근 info_smooth개(5년) 평균이다.
    해마다 가장 오래된 하나만 바뀌므로 착각이 몇 년에 걸쳐 서서히 움직인다 (예전에는 해마다 따로 뽑아 출렁였다).
    평균은 퍼짐이 줄어드므로 √개수를 곱해 평소 크기를 균등 난수 하나와 같게 맞추고, ±1을 넘으면 자른다.
    오차는 실제 값에 곱하는 배율이라 누적되지 않고, 정확도가 오르면 범위는 바로 줄어든다.
    acc를 주면 정확도를 다시 계산하지 않는다 (AI가 턴마다 미리 계산해 둔 값을 쓸 때).
    """
    if observer == target:
        return 1.0
    if acc is None:
        acc = accuracy(state, observer, target)
    cfg = state.cfg["diplomacy"]
    period = state.turn // cfg["info_period"]
    # 같은 정보 주기 안에서는 같은 값: 한 번 계산해 저장해 두고 다시 쓴다 (속도). 주기가 바뀌면 비운다.
    period_cache = state.__dict__.get("_noise_cache")
    if period_cache is None or period_cache[0] != period:
        period_cache = (period, {})
        state._noise_cache = period_cache
    key = (observer, target, stat)
    e = period_cache[1].get(key)
    if e is None:
        k = max(1, int(cfg["info_smooth"]))
        e = sum(_draw(state, period - i, observer, target, stat) for i in range(k)) / math.sqrt(k)
        e = max(-1.0, min(1.0, e))
        period_cache[1][key] = e
    return 1 + cfg["info_noise"] * (1 - acc) * e


def perceive(state: GameState, observer: int, target: int, stat: str, true_value: float,
             acc: float | None = None) -> float:
    """인식된 값 = 실제 값 × 오차 배율.  stat 예: treasury, income, manpower, dev, army, war."""
    return true_value * noise_factor(state, observer, target, stat, acc)
