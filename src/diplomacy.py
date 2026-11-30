"""외교와 정보: 교역, 첩자, 정보 정확도, 인식된 값.  SPEC.md 11절."""
from __future__ import annotations

import math
import random
import zlib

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
    state.log("trade_end", a, b)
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


def noise_factor(state: GameState, observer: int, target: int, stat: str,
                 acc: float | None = None) -> float:
    """(관찰국, 대상국, 항목, 정보 주기)마다 고정된 오차 배율.

    정보 추정치는 info_period 턴(기본 4턴 = 1년)마다 새로 뽑는다. 그 사이에는 같은 오차가 유지된다.
    acc를 주면 정확도를 다시 계산하지 않는다 (AI가 턴마다 미리 계산해 둔 값을 쓸 때).
    """
    if observer == target:
        return 1.0
    if acc is None:
        acc = accuracy(state, observer, target)
    period = state.turn // state.cfg["diplomacy"]["info_period"]
    key = f"{state.seed}:{period}:{observer}:{target}:{stat}".encode()
    spread = state.cfg["diplomacy"]["info_noise"] * (1 - acc)
    return 1 + random.Random(zlib.crc32(key)).uniform(-spread, spread)


def perceive(state: GameState, observer: int, target: int, stat: str, true_value: float,
             acc: float | None = None) -> float:
    """인식된 값 = 실제 값 × 오차 배율.  stat 예: treasury, income, manpower, dev, army, war."""
    return true_value * noise_factor(state, observer, target, stat, acc)
