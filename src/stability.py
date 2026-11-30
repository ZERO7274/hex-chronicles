"""기세 감소, 코어 전환, 반란.  SPEC.md 5절, 8절, 10절.

반란 처리 방식
- 반란이 일어나면 임시 반란 세력(새 국가, origin="rebel")이 생기고, 반란 타일을 점령한 상태로
  소유국과 전쟁(is_rebellion)에 들어간다. 독립에 성공하면 origin="independent"로 바뀐다.
  (AI와 경제 처리는 origin="rebel"인 임시 세력을 건너뛴다.)
- 반란군 병력 = 반란 타일들의 인력 전부. 기본은 수비, 소유국보다 충분히 강하면 공세.
- 소유국이 반란 타일을 모두 되찾으면 진압 → 반란 세력 소멸.
- 반란 세력이 rebel_hold_turns 동안 버티면 성공:
    · 코어가 소유국과 다르면 코어 주인에게 반환 (멸망한 나라면 새로 부활)
    · 코어가 소유국과 같으면 반란 세력이 독립국이 된다
"""
from __future__ import annotations

from hexmap import bfs_distances
from mapgen import _nation_name
from military import _draft, armies_of, combat_power, disband_all, front_forces, wars_of
from ruler import new_ruler
from state import ATTACK, DEFEND, Army, GameState, Nation, Tile, War
from war import _fix_capital, _pair, destroy

# ---------------------------------------------------------------- 기세, 코어


def tick_momentum(state: GameState) -> None:
    decay = state.cfg["stability"]["momentum_decay"]
    for n in state.nations.values():
        n.momentum = max(0.0, n.momentum - decay)


def tick_core(state: GameState) -> None:
    cfg = state.cfg["stability"]
    for t in state.tiles:
        if t.owner is None or t.core == t.owner or t.occupied_by is not None:
            continue
        m = state.nations[t.owner].momentum
        t.core_progress += cfg["core_rate"] * (1 + m * cfg["core_momentum_mult"])
        if t.core_progress >= 1.0 - 1e-9:      # 0.0125를 80번 더하면 0.99999…가 되는 부동소수점 오차 보정
            old = t.core
            t.core, t.core_progress = t.owner, 0.0
            state.log("core", t.owner, old, t.id)


# ---------------------------------------------------------------- 반란 발생


def rebellion_chance(state: GameState, tile: Tile) -> float:
    """타일의 이번 턴 반란 확률: 안정도가 낮을수록, 기세가 낮을수록 높다. 수도·점령지·빈 땅은 0."""
    if tile.owner is None or tile.occupied_by is not None:
        return 0.0
    nation = state.nations[tile.owner]
    if nation.origin == "rebel" or tile.id == nation.capital:
        return 0.0
    cfg = state.cfg["stability"]
    lo = state.cfg["tile"]["stability_min"]
    gap = cfg["rebel_threshold"] - tile.stability
    if gap <= 0:
        return 0.0
    base = cfg["rebel_base"] * gap / (cfg["rebel_threshold"] - lo)
    return base * (1 - min(1.0, nation.momentum) * cfg["rebel_momentum_reduce"])


def _rebel_group(state: GameState, tile: Tile) -> list[Tile]:
    """같은 소유국·같은 코어·안정도 기준 미만인 이어진 타일들 (수도·점령지 제외)."""
    thr = state.cfg["stability"]["rebel_threshold"]
    capital = state.nations[tile.owner].capital

    def ok(p):
        t = state.tile_at(*p)
        return (t.owner == tile.owner and t.core == tile.core and t.occupied_by is None
                and t.stability < thr and t.id != capital)
    dist = bfs_distances(tile.pos, state.rows, state.cols, passable=ok)
    return [state.tile_at(*p) for p in sorted(dist)]


def _new_nation(state: GameState, name: str, capital: int, origin: str, parent: int | None) -> Nation:
    nid = max(state.nations) + 1
    n = Nation(id=nid, name=name, capital=capital, origin=origin, parent=parent,
               founded_turn=state.turn)
    state.nations[nid] = n
    return n


def start_rebellion(state: GameState, tile: Tile) -> War | None:
    owner_id = tile.owner
    group = _rebel_group(state, tile)
    if not group:
        return None
    owner = state.nations[owner_id]
    rebels = _new_nation(state, f"{owner.name} 반란군", group[0].id, "rebel", owner_id)
    army = Army(id=state.next_army_id, owner=rebels.id, location=group[0].id,
                front=owner_id, stance=DEFEND)
    state.next_army_id += 1
    state.armies[army.id] = army
    for t in group:
        _draft(t, army)
        t.occupied_by = rebels.id
    war = War(id=state.next_war_id, attacker=rebels.id, defender=owner_id, start_turn=state.turn,
              is_rebellion=True, rebel_core=tile.core, casualties={rebels.id: 0.0, owner_id: 0.0})
    state.next_war_id += 1
    state.wars[war.id] = war
    state.log("rebellion", rebels.id, owner_id, tile.id, tiles=[t.id for t in group], war_id=war.id)
    return war


def roll_rebellions(state: GameState) -> list[War]:
    """타일마다 확률을 굴린다. 한 나라에서 한 턴에 반란은 최대 하나."""
    started, hit = [], set()
    for t in state.tiles:
        if t.owner in hit:
            continue
        p = rebellion_chance(state, t)
        if p > 0 and state.rng.random() < p:
            war = start_rebellion(state, t)
            if war:
                started.append(war)
                hit.add(t.owner)
    return started


def update_rebel_stance(state: GameState) -> None:
    """반란군 태세: 버티기만 하면 이기므로 기본은 수비.
    지금 소유국 전선 전투력(소유국 태세 보너스 포함)의 점령 배율 이상이면 공세로 나가 땅을 넓힌다."""
    ratio = state.cfg["military"]["occupy_ratio"]
    for war in state.wars.values():
        if not (war.active and war.is_rebellion):
            continue
        rebels, owner = war.attacker, war.defender
        mine = armies_of(state, rebels)
        raw = sum(a.size for a in mine)
        owner_power = combat_power(state, front_forces(state, owner, rebels), owner)
        stance = ATTACK if raw > 0 and raw >= ratio * owner_power else DEFEND
        for a in mine:
            a.stance = stance


# ---------------------------------------------------------------- 반란 종료


def _close(state: GameState, war: War, result: str) -> None:
    war.end_turn, war.result = state.turn, result
    owner = war.defender
    disband_all(state, owner, front=war.attacker)
    if not wars_of(state, owner):
        disband_all(state, owner)
    disband_all(state, war.attacker)


def _crown(state: GameState, nation: Nation, tiles: list[Tile]) -> None:
    nation.capital = max(tiles, key=lambda t: (t.dev, -t.id)).id
    new_ruler(state, nation)


def resolve_rebellions(state: GameState) -> None:
    hold = state.cfg["stability"]["rebel_hold_turns"]
    for war in [w for w in state.wars.values() if w.active and w.is_rebellion]:
        rebels, owner_id = state.nations[war.attacker], war.defender
        held = [t for t in state.tiles if t.occupied_by == rebels.id]

        if not held:                                         # 진압
            _close(state, war, "defender")
            state.log("rebellion_suppressed", rebels.id, owner_id, war_id=war.id)
            destroy(state, rebels.id)
            continue
        if state.turn - war.start_turn < hold:
            continue

        _close(state, war, "attacker")                       # 성공
        core = war.rebel_core
        if core is not None and core != owner_id and core in state.nations:
            target = state.nations[core]
            revived = not target.alive
            if revived:                                      # 멸망한 코어 주인 → 새 나라로 부활
                old = target
                target = _new_nation(state, old.name, held[0].id, "revived", old.id)
                for t in state.tiles:
                    if t.core == old.id:
                        t.core = target.id
            for t in held:
                t.owner, t.occupied_by, t.core_progress = target.id, None, 0.0
                t.stability = max(t.stability, state.cfg["stability"]["new_nation_stability"])
            if revived:
                target.treasury = state.cfg["stability"]["new_nation_treasury"]
                _crown(state, target, held)
            state.log("rebellion_return", target.id, owner_id, tiles=[t.id for t in held])
            destroy(state, rebels.id)
            new_id = target.id
        else:                                                # 독립
            rebels.origin = "independent"
            rebels.name = _nation_name(state.rng, {n.name for n in state.nations.values()})
            for t in held:
                t.owner, t.core, t.occupied_by, t.core_progress = rebels.id, rebels.id, None, 0.0
                t.stability = max(t.stability, state.cfg["stability"]["new_nation_stability"])
            rebels.treasury = state.cfg["stability"]["new_nation_treasury"]
            _crown(state, rebels, held)
            state.log("independence", rebels.id, owner_id, tiles=[t.id for t in held])
            new_id = rebels.id
        state.truces[_pair(new_id, owner_id)] = state.turn + state.cfg["war"]["truce_turns"]
        _fix_capital(state, owner_id)
