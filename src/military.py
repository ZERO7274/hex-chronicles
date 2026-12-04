"""군사: 모집, 군대(분할·합병·이동), 전선, 전투, 점령, 해산.  SPEC.md 6절.

유닛을 타일 위에서 움직이지 않는다. 군대를 전선(상대 국가)에 배치하면
전투와 점령은 resolve_all()이 전쟁마다 자동으로 처리한다.
"""
from __future__ import annotations

import math

from hexmap import bfs_distances, neighbors
from state import ATTACK, DEFEND, Army, GameState, Tile, War

# ---------------------------------------------------------------- 조회


def controller(tile: Tile) -> int | None:
    """지금 이 타일을 실제로 쥐고 있는 국가 (점령자가 있으면 점령자)."""
    return tile.occupied_by if tile.occupied_by is not None else tile.owner


def adjacent(state: GameState, tile: Tile) -> list[Tile]:
    """이웃 타일. 지도는 바뀌지 않으므로 게임마다 한 번만 계산해 둔다 (속도). 돌려받은 목록은 고치지 말 것."""
    adj = state.__dict__.get("_adj_cache")
    if adj is None:
        adj = [[state.tile_at(r, c) for r, c in neighbors(t.r, t.c, state.rows, state.cols)] for t in state.tiles]
        assert all(t.id == i for i, t in enumerate(state.tiles))
        state._adj_cache = adj
    return adj[tile.id]


def active_wars(state: GameState) -> list[War]:
    """진행 중인 전쟁 (선포 순서).

    끝난 전쟁은 다시 시작되지 않고 state.wars에서 지워지지도 않으므로, 진행 중일 수 있는 전쟁 번호만
    기억해 두고 새로 생긴 전쟁만 더한다 (게임 후반에는 전쟁이 수백 개라 매번 전부 훑으면 느리다).
    """
    from itertools import islice
    wars = state.wars
    seen, cand = state.__dict__.get("_war_scan", (0, []))
    if len(wars) < seen:                                   # 안전장치: 전쟁이 지워진 경우 처음부터
        seen, cand = 0, []
    if len(wars) > seen:
        cand = cand + list(islice(wars, seen, None))
    cand = [i for i in cand if wars[i].active]
    state._war_scan = (len(wars), cand)
    return [wars[i] for i in cand]


def wars_of(state: GameState, nid: int) -> list[War]:
    return [w for w in active_wars(state) if nid in (w.attacker, w.defender)]


def at_war(state: GameState, nid: int) -> bool:
    return bool(wars_of(state, nid))


def war_between(state: GameState, a: int, b: int) -> War | None:
    for w in active_wars(state):
        if {w.attacker, w.defender} == {a, b}:
            return w
    return None


def front_tiles(state: GameState, a: int, b: int) -> list[Tile]:
    """a가 쥐고 있는 타일 중 b가 쥐고 있는 타일과 맞닿은 것 = a 쪽 전선."""
    return [t for t in state.tiles
            if controller(t) == a and any(controller(n) == b for n in adjacent(state, t))]


def target_tiles(state: GameState, a: int, b: int) -> list[Tile]:
    """a가 다음에 점령할 수 있는 타일: b가 쥐고 있고 a 쪽과 맞닿은 타일.

    a나 b의 소유가 아닌 타일(제3국 땅을 b가 점령 중인 경우)은 제외한다.
    """
    return [t for t in front_tiles(state, b, a) if t.owner in (a, b)]


def armies_of(state: GameState, nid: int) -> list[Army]:
    return [a for a in state.armies.values() if a.owner == nid]


def front_forces(state: GameState, a: int, b: int) -> list[Army]:
    """a의 군대 중 b 전선에 도착해 있는 것."""
    return [x for x in armies_of(state, a) if x.front == b and x.transit == 0 and x.size > 0]


def army_upkeep(state: GameState, nid: int) -> float:
    return sum(x.size for x in armies_of(state, nid)) * state.cfg["military"]["upkeep_per_troop"]


def combat_power(state: GameState, armies: list[Army], nid: int) -> float:
    """전투력 = Σ 병력 × (1 + 군주 전쟁 보정) × (1 + 기세) × 태세 보정."""
    nation = state.nations[nid]
    war_mod = nation.ruler.war_mod if nation.ruler else 0.0
    base = (1 + war_mod) * (1 + nation.momentum)
    bonus = state.cfg["military"]["defend_bonus"]
    return sum(x.size * base * (bonus if x.stance == DEFEND else 1.0) for x in armies)


# ---------------------------------------------------------------- 모집


def _own_free(state: GameState, nid: int):
    """nid 소유이면서 점령당하지 않은 칸만 지나가는 passable 함수."""
    def ok(p):
        t = state.tile_at(*p)
        return t.owner == nid and t.occupied_by is None
    return ok


def _draft(tile: Tile, army: Army) -> None:
    amount = tile.manpower
    if amount <= 0:
        return
    tile.manpower = 0.0
    tile.drafted += amount
    army.composition[tile.id] = army.composition.get(tile.id, 0.0) + amount


def _recruit_step(state: GameState, army: Army) -> None:
    """반경을 1 넓히고, 반경 안의 내 땅(점령 안 된 땅만 거쳐 닿는 칸) 인력을 전부 모은다."""
    center = state.tiles[army.recruit_center]
    if center.owner != army.owner or center.occupied_by is not None:
        army.recruiting = False
        return
    army.recruit_radius += 1
    dist = bfs_distances(center.pos, state.rows, state.cols, passable=_own_free(state, army.owner))
    for pos, d in dist.items():
        if d <= army.recruit_radius:
            _draft(state.tile_at(*pos), army)
    if army.recruit_radius >= max(dist.values()):
        army.recruiting = False     # 더 넓혀도 모을 땅이 없음


def start_recruit(state: GameState, nid: int, center_tile_id: int) -> Army | None:
    """전쟁 중일 때만 가능. 모집 타일에 군대를 만들고 거리 1 이내 인력을 바로 모은다."""
    center = state.tiles[center_tile_id]
    if not at_war(state, nid) or center.owner != nid or center.occupied_by is not None:
        return None
    army = Army(id=state.next_army_id, owner=nid, location=center_tile_id,
                recruiting=True, recruit_center=center_tile_id)
    state.next_army_id += 1
    state.armies[army.id] = army
    _recruit_step(state, army)
    return army


def stop_recruit(army: Army) -> None:
    army.recruiting = False


def tick_recruitment(state: GameState) -> None:
    for army in list(state.armies.values()):
        if army.recruiting:
            _recruit_step(state, army)


# ---------------------------------------------------------------- 군대 조작


def split(state: GameState, army: Army, fraction: float) -> Army | None:
    """army의 fraction 비율을 떼어 새 군대로 만든다. 출신 구성도 같은 비율로 나뉜다."""
    if not 0 < fraction < 1:
        return None
    new = Army(id=state.next_army_id, owner=army.owner, location=army.location,
               front=army.front, dest=army.dest, transit=army.transit, stance=army.stance)
    state.next_army_id += 1
    for tid, n in army.composition.items():
        new.composition[tid] = n * fraction
        army.composition[tid] = n * (1 - fraction)
    state.armies[new.id] = new
    return new


def merge(state: GameState, a: Army, b: Army) -> bool:
    """b를 a에 합친다. 이동 중이면 늦은 쪽에 맞춘다."""
    if a.owner != b.owner or a.id == b.id:
        return False
    for tid, n in b.composition.items():
        a.composition[tid] = a.composition.get(tid, 0.0) + n
    a.transit = max(a.transit, b.transit)
    a.recruiting = a.recruiting or b.recruiting
    if b.recruiting and a.recruit_center is None:
        a.recruit_center, a.recruit_radius = b.recruit_center, b.recruit_radius
    del state.armies[b.id]
    return True


def route_to_front(state: GameState, army: Army, enemy: int) -> tuple[int, int] | None:
    """army가 enemy 전선까지 갈 수 있는 가장 가까운 전선 타일: (거리, 타일 id).

    내가 쥐고 있는 땅(내 땅 + 내가 점령한 땅)만 지나갈 수 있다. 남의 땅을 가로지를 수 없으므로
    떨어진 영토에 있는 군대는 그 영토와 맞닿은 상대에게만 갈 수 있다. 길이 없으면 None.
    """
    fronts = front_tiles(state, army.owner, enemy)
    if not fronts:
        return None
    here = state.tiles[army.location]
    mine = lambda p: controller(state.tile_at(*p)) == army.owner     # noqa: E731
    dist = bfs_distances(here.pos, state.rows, state.cols, passable=mine)
    options = [(dist[f.pos], f.id) for f in fronts if f.pos in dist]
    return min(options) if options else None


def assign(state: GameState, army: Army, enemy: int, stance: str | None = None) -> bool:
    """army를 enemy 전선에 배치한다. 가장 가까운 내 전선 타일까지 (거리 ÷ 행군 속도) 턴이 걸린다.

    내 땅으로 이어진 길이 없으면 배치할 수 없다 (False).
    """
    route = route_to_front(state, army, enemy)
    if route is None:
        return False
    d, dest = route
    army.front, army.dest = enemy, dest
    army.transit = math.ceil(d / state.cfg["military"]["march_speed"])
    if army.transit == 0:
        army.location = dest
    if stance is not None:
        army.stance = stance
    return True


def tick_movement(state: GameState) -> None:
    for army in state.armies.values():
        if army.transit > 0:
            army.transit -= 1
            if army.transit == 0 and army.dest is not None:
                army.location = army.dest


def apply_losses(state: GameState, army: Army, fraction: float) -> float:
    """army 병력의 fraction만큼 전사. 출신 타일의 drafted도 같이 줄어든다 (돌아오지 않음)."""
    lost = 0.0
    for tid, n in army.composition.items():
        dead = n * fraction
        army.composition[tid] = n - dead
        tile = state.tiles[tid]
        tile.drafted = max(0.0, tile.drafted - dead)
        lost += dead
    return lost


def disband(state: GameState, army: Army) -> None:
    """생존자는 출신 타일 인력으로 바로 돌아간다."""
    for tid, n in army.composition.items():
        tile = state.tiles[tid]
        tile.drafted = max(0.0, tile.drafted - n)
        tile.manpower = min(tile.manpower_max - tile.drafted, tile.manpower + n)
    state.armies.pop(army.id, None)


def disband_all(state: GameState, nid: int, front: int | None = None) -> None:
    """nid의 군대를 해산한다. front를 주면 그 전선에 배치된 군대만."""
    for army in armies_of(state, nid):
        if front is None or army.front == front:
            disband(state, army)


# ---------------------------------------------------------------- 전투와 점령


def _pick_target(state: GameState, side: int, other: int) -> Tile | None:
    """점령 대상: 빼앗긴 내 땅을 먼저 되찾고, 그다음 dev가 높은 곳, 수도를 우선."""
    cands = target_tiles(state, side, other)
    if not cands:
        return None
    capital = state.nations[other].capital
    return max(cands, key=lambda t: (t.owner == side, t.dev, t.id == capital, state.rng.random()))


def occupy(state: GameState, side: int, tile: Tile) -> None:
    cfg_m, cfg_t = state.cfg["military"], state.cfg["tile"]
    if tile.owner == side:          # 내 땅 탈환
        tile.occupied_by = None
        state.log("liberate", side, None, tile.id)
        return
    tile.occupied_by = side
    loot = cfg_m["plunder_coef"] * tile.dev
    state.nations[side].treasury += loot
    tile.dev = max(cfg_t["dev_min"], tile.dev - 1)
    tile.stability = max(cfg_t["stability_min"], tile.stability - cfg_m["occupy_stability_drop"])
    state.log("occupy", side, tile.owner, tile.id, loot=loot)


def resolve_war(state: GameState, war: War) -> None:
    """한 전쟁의 이번 턴 전투와 점령."""
    cfg = state.cfg["military"]
    a, b = war.attacker, war.defender
    forces = {a: front_forces(state, a, b), b: front_forces(state, b, a)}
    power = {a: combat_power(state, forces[a], a), b: combat_power(state, forces[b], b)}

    if power[a] > 0 and power[b] > 0:
        total = power[a] + power[b]
        for side in (a, b):
            frac = cfg["base_loss"] * power[war.other(side)] / total
            lost = sum(apply_losses(state, x, frac) for x in forces[side])
            war.casualties[side] = war.casualties.get(side, 0.0) + lost

    for side in (a, b):
        other = war.other(side)
        if not any(x.stance == ATTACK for x in forces[side]) or power[side] <= 0:
            continue
        if power[other] == 0:
            times = cfg["uncontested_occupy"]
        elif power[side] >= power[other] * cfg["occupy_ratio"]:
            times = 1
        else:
            continue
        for _ in range(times):
            target = _pick_target(state, side, other)
            if target is None:
                break
            occupy(state, side, target)


def resolve_all(state: GameState) -> None:
    for war in active_wars(state):
        resolve_war(state, war)
