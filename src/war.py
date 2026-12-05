"""전쟁: 선포, 전쟁 점수, 강화(할양·배상금·백지), 휴전, 멸망.  SPEC.md 7절."""
from __future__ import annotations

from collections.abc import Iterable

from military import adjacent, disband_all, war_between, wars_of
from state import GameState, Tile, War


def _pair(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


def total_dev(state: GameState, nid: int) -> int:
    return sum(t.dev for t in state.tiles if t.owner == nid)


def bordering(state: GameState, a: int, b: int) -> bool:
    """a의 소유 타일과 b의 소유 타일이 맞닿아 있는가 (점령과 무관하게 소유 기준)."""
    return any(n.owner == b for t in state.tiles if t.owner == a for n in adjacent(state, t))


def in_truce(state: GameState, a: int, b: int) -> bool:
    return state.turn < state.truces.get(_pair(a, b), -1)


def can_declare(state: GameState, a: int, b: int) -> bool:
    na, nb = state.nations.get(a), state.nations.get(b)
    return (
        na is not None and nb is not None and a != b
        and na.alive and nb.alive
        and na.last_declare_turn != state.turn
        and war_between(state, a, b) is None
        and not in_truce(state, a, b)
        and bordering(state, a, b)
    )


def declare(state: GameState, a: int, b: int, is_rebellion: bool = False) -> War | None:
    """a가 b에게 선전포고. 반란(is_rebellion)은 인접·휴전·횟수 조건을 보지 않는다."""
    if not is_rebellion and not can_declare(state, a, b):
        return None
    war = War(id=state.next_war_id, attacker=a, defender=b, start_turn=state.turn,
              is_rebellion=is_rebellion, casualties={a: 0.0, b: 0.0})
    state.next_war_id += 1
    state.wars[war.id] = war
    if not is_rebellion:
        state.nations[a].last_declare_turn = state.turn
    if frozenset((a, b)) in state.trades:          # 교역 자동 파기 (기록에도 남긴다)
        state.trades.discard(frozenset((a, b)))
        state.log("trade_end", a, b, reason="war")
    state.log("war", a, b, war_id=war.id, rebellion=is_rebellion)
    return war


# ---------------------------------------------------------------- 전쟁 점수


def war_score(state: GameState, war: War) -> float:
    """공격자 기준 전쟁 점수 (-100 ~ 100).

    점령 몫: (공격자가 점령한 방어자 dev ÷ 방어자 총 dev − 반대 방향) × 100
    전투 몫: battle_score_weight × (방어자 사상자 − 공격자 사상자) ÷ 양측 사상자 합
    전부 점령: 한쪽이 상대 땅을 모두 점령하고 있으면 전투 결과·역점령과 무관하게 ±100 (항복)
    """
    a, b = war.attacker, war.defender
    all_a, all_b = _holds_all(state, a, b), _holds_all(state, b, a)
    if all_a != all_b:
        return 100.0 if all_a else -100.0
    occ_a = sum(t.dev for t in state.tiles if t.owner == b and t.occupied_by == a)
    occ_b = sum(t.dev for t in state.tiles if t.owner == a and t.occupied_by == b)
    occ = 100 * occ_a / max(1, total_dev(state, b)) - 100 * occ_b / max(1, total_dev(state, a))
    ca, cb = war.casualties.get(a, 0.0), war.casualties.get(b, 0.0)
    battle = state.cfg["war"]["battle_score_weight"] * (cb - ca) / (ca + cb) if ca + cb > 0 else 0.0
    return max(-100.0, min(100.0, occ + battle))


def _holds_all(state: GameState, side: int, other: int) -> bool:
    """side가 other의 땅을 모두 점령 중인가."""
    own = [t for t in state.tiles if t.owner == other]
    return bool(own) and all(t.occupied_by == side for t in own)


def score_for(state: GameState, war: War, nid: int) -> float:
    s = war_score(state, war)
    return s if nid == war.attacker else -s


def demand_cost(state: GameState, loser: int, tiles: Iterable[Tile], reparations: float) -> float:
    """요구에 필요한 전쟁 점수: 할양 타일 dev 비중 × 100 + 배상금 ÷ 점수당 배상금."""
    cede = 100 * sum(t.dev for t in tiles) / max(1, total_dev(state, loser))
    return cede + reparations / state.cfg["war"]["reparation_per_point"]


def valid_demand(state: GameState, war: War, winner: int, tiles: list[Tile], reparations: float) -> bool:
    loser = war.other(winner)
    if winner not in (war.attacker, war.defender) or reparations < 0:
        return False
    if any(t.owner != loser or t.occupied_by != winner for t in tiles):
        return False   # 내가 점령 중인 상대 땅만 요구할 수 있다
    return demand_cost(state, loser, tiles, reparations) <= max(0.0, score_for(state, war, winner)) + 1e-9


# ---------------------------------------------------------------- 강화와 멸망


def _fix_capital(state: GameState, nid: int) -> None:
    nation = state.nations[nid]
    if not nation.alive or state.tiles[nation.capital].owner == nid:
        return
    own = [t for t in state.tiles if t.owner == nid]
    if not own:
        destroy(state, nid)
        return
    nation.capital = max(own, key=lambda t: (t.dev, t.occupied_by is None, -t.id)).id
    state.log("capital_move", nid, None, nation.capital)


def make_peace(state: GameState, war: War, winner: int | None = None,
               tiles: list[Tile] | None = None, reparations: float = 0.0, force: bool = False) -> bool:
    """강화를 적용한다. winner가 None이면 백지 강화. 요구가 전쟁 점수를 넘으면 False.
    force: 항복(capitulate). 점수와 무관하게 winner가 점령 중인 땅을 넘긴다."""
    tiles = tiles or []
    if not war.active:
        return False
    if winner is None and (tiles or reparations):
        return False
    if winner is not None and not force and not valid_demand(state, war, winner, tiles, reparations):
        return False
    if force and any(t.owner != war.other(winner) or t.occupied_by != winner for t in tiles):
        return False

    a, b = war.attacker, war.defender
    cfg = state.cfg["war"]
    if winner is not None:
        loser = war.other(winner)
        size_ratio = total_dev(state, loser) / max(1, total_dev(state, winner))   # 할양 전 체급 (총 dev)
        for t in tiles:
            t.owner, t.occupied_by, t.core_progress = winner, None, 0.0
            state.log("cede", winner, loser, t.id)
        state.nations[loser].treasury -= reparations
        state.nations[winner].treasury += reparations
        # 기세: 체급비의 거듭제곱 (3제곱이면 비슷한 상대 = 기본값, 절반 = 1/8, 1.5배 = 3.4배)
        w, lo = state.nations[winner], state.nations[loser]
        gain = cfg["momentum_gain"] * min(4.0, size_ratio) ** cfg["momentum_exponent"]
        w.momentum = min(cfg["momentum_max"], w.momentum + gain)
        lo.momentum = max(0.0, lo.momentum - cfg["momentum_loss"])

    # 남은 점령지는 원래 주인에게 돌아간다
    for t in state.tiles:
        if (t.owner == a and t.occupied_by == b) or (t.owner == b and t.occupied_by == a):
            t.occupied_by = None

    war.end_turn = state.turn
    war.result = "white" if winner is None else ("attacker" if winner == a else "defender")
    if not war.is_rebellion:
        state.truces[_pair(a, b)] = state.turn + cfg["truce_turns"]
    state.log("peace", a, b, war_id=war.id, result=war.result,
              ceded=[t.id for t in tiles], reparations=reparations)

    # 해산: 이 전선의 군대, 그리고 더 이상 전쟁이 없으면 전부
    for side in (a, b):
        disband_all(state, side, front=war.other(side))
        if not wars_of(state, side):
            disband_all(state, side)
    for side in (a, b):
        _fix_capital(state, side)
    return True


def capitulate(state: GameState, nid: int) -> bool:
    """내 땅이 모두 적국에 점령당하면 항복한다. 여러 나라가 나눠 점령한 경우도 (점령국마다 자기가 점령한 땅을 받는다).

    한 나라가 다 점령하면 전쟁 점수 100(항복)으로 이미 끝나지만, 나눠 점령하면 어느 쪽도 100이 안 되어
    땅도 수입도 없는 나라가 모든 강화를 거부한 채 수십 년 버텼다. 반란군이 점령한 땅이 있으면 반란 처리에 맡긴다.
    """
    nation = state.nations.get(nid)
    if nation is None or not nation.alive or nation.origin == "rebel":
        return False
    own = [t for t in state.tiles if t.owner == nid]
    wars = {w.other(nid): w for w in wars_of(state, nid) if not w.is_rebellion}
    if not own or any(t.occupied_by is None or t.occupied_by not in wars for t in own):
        return False
    for occupier, war in sorted(wars.items()):
        if not war.active:
            continue
        taken = [t for t in own if t.occupied_by == occupier]
        if taken:
            make_peace(state, war, occupier, taken, force=True)
        else:
            make_peace(state, war)
    return True


def destroy(state: GameState, nid: int) -> None:
    """영토가 없어진 나라를 멸망시킨다. 남은 전쟁은 백지로 끝나고 군대는 해산된다."""
    nation = state.nations[nid]
    if not nation.alive:
        return
    nation.alive = False
    nation.destroyed_turn = state.turn
    for war in wars_of(state, nid):
        war.end_turn, war.result = state.turn, "destroyed"
        other = war.other(nid)
        disband_all(state, other, front=nid)
        if not wars_of(state, other):
            disband_all(state, other)
    disband_all(state, nid)
    for t in state.tiles:
        if t.occupied_by == nid:
            t.occupied_by = None
    for pair in sorted((p for p in state.trades if nid in p), key=sorted):
        state.trades.discard(pair)
        a, b = sorted(pair)
        state.log("trade_end", a, b, reason="destroyed")
    state.log("destroyed", nid)
