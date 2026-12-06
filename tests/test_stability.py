import pytest

from military import controller
from state import ATTACK, DEFEND, Army, Nation
from stability import (rebellion_chance, resolve_rebellions, start_rebellion, tick_core,
                       tick_momentum, update_rebel_stance)


def unrest(s, ids, stab=2.0):
    for i in ids:
        s.tiles[i].stability = stab


# ---------------------------------------------------------------- 기세, 코어

def test_momentum_decay(line):
    s = line([0, 1])
    s.nations[0].momentum = 0.012
    tick_momentum(s)
    assert s.nations[0].momentum == pytest.approx(0.007)
    tick_momentum(s)
    tick_momentum(s)
    assert s.nations[0].momentum == 0.0


def test_core_progress(line):
    s = line([0, 0, 1])
    s.tiles[1].core = 1                       # 0이 소유한 비코어 타일
    for _ in range(79):
        tick_core(s)
    assert s.tiles[1].core == 1 and s.tiles[1].core_progress == pytest.approx(79 * 0.0125)
    tick_core(s)
    assert s.tiles[1].core == 0 and s.tiles[1].core_progress == 0


def test_core_progress_faster_with_momentum_and_paused_when_occupied(line):
    s = line([0, 0, 1])
    s.tiles[1].core = 1
    s.nations[0].momentum = 1.0
    tick_core(s)
    assert s.tiles[1].core_progress == pytest.approx(0.025)
    s.tiles[1].occupied_by = 1
    tick_core(s)
    assert s.tiles[1].core_progress == pytest.approx(0.025)


# ---------------------------------------------------------------- 반란 확률

def test_rebellion_chance(line):
    s = line([0, 0, 1])
    t = s.tiles[1]
    t.stability = 4.0
    assert rebellion_chance(s, t) == 0
    t.stability = 1.0
    assert rebellion_chance(s, t) == pytest.approx(0.02)
    t.stability = 2.5
    assert rebellion_chance(s, t) == pytest.approx(0.01)
    s.nations[0].momentum = 1.0
    assert rebellion_chance(s, t) == pytest.approx(0.005)
    s.tiles[0].stability = 1.0
    assert rebellion_chance(s, s.tiles[0]) == 0         # 수도는 반란 없음


# ---------------------------------------------------------------- 반란 진행

def test_rebellion_starts_with_connected_group(line):
    s = line([0, 0, 0, 0, 0])
    unrest(s, [2, 3])
    s.tiles[4].stability = 8.0
    war = start_rebellion(s, s.tiles[2])
    rebels = s.nations[war.attacker]
    assert rebels.origin == "rebel" and rebels.parent == 0 and war.is_rebellion
    assert [t.id for t in s.tiles if t.occupied_by == rebels.id] == [2, 3]
    assert s.tiles[2].manpower == 0 and s.tiles[3].manpower == 0
    army = next(a for a in s.armies.values() if a.owner == rebels.id)
    assert army.size == pytest.approx(20) and army.front == 0 and army.stance == DEFEND
    assert controller(s.tiles[4]) == 0


def test_rebel_group_neighbors_then_same_core(line):
    s = line([0, 0, 0, 0, 0, 0, 0])
    cores = {1: 1, 2: 2, 3: 2, 4: 1, 5: 2, 6: 2}
    for i, c in cores.items():
        s.tiles[i].core = c
    unrest(s, [1, 2, 3, 4, 6])
    s.tiles[5].stability = 8.0                  # 문턱 이상이면 가세하지 않고 길도 끊긴다
    war = start_rebellion(s, s.tiles[1])
    held = [t.id for t in s.tiles if t.occupied_by == war.attacker]
    # 1 (시작) + 옆 칸 2 (코어 달라도) + 2와 같은 코어로 이어진 3. 4는 코어 2 땅을 거쳐야 해서 빠짐
    assert held == [1, 2, 3] and war.rebel_core == 1


def test_rebel_stance(line):
    s = line([0, 0, 0, 0, 0])
    unrest(s, [3, 4])
    war = start_rebellion(s, s.tiles[3])
    rebel_army = next(a for a in s.armies.values() if a.owner == war.attacker)
    update_rebel_stance(s)
    assert rebel_army.stance == ATTACK            # 소유국 병력이 없으면 밀고 나간다
    s.armies[99] = Army(id=99, owner=0, location=2, composition={1: 10.0, 2: 10.0},
                        front=war.attacker, stance=DEFEND)
    update_rebel_stance(s)
    assert rebel_army.stance == DEFEND            # 20 < 1.2 × (20 × 1.25)


def test_rebellion_suppressed(line):
    s = line([0, 0, 0, 0])
    unrest(s, [2, 3])
    war = start_rebellion(s, s.tiles[2])
    rid = war.attacker
    for t in s.tiles:
        t.occupied_by = None                            # 소유국이 모두 되찾음
    resolve_rebellions(s)
    assert war.result == "defender" and not s.nations[rid].alive
    assert not any(a.owner == rid for a in s.armies.values())


def test_rebellion_independence(line):
    s = line([0, 0, 0, 0])
    unrest(s, [2, 3])
    war = start_rebellion(s, s.tiles[2])
    rid = war.attacker
    s.turn = 19
    resolve_rebellions(s)
    assert war.active                                    # 아직 20턴 안 됨
    s.turn = 20
    resolve_rebellions(s)
    r = s.nations[rid]
    assert war.result == "attacker" and r.alive and r.origin == "independent"
    assert [t.id for t in s.tiles if t.owner == rid] == [2, 3]
    assert all(s.tiles[i].core == rid and s.tiles[i].occupied_by is None for i in (2, 3))
    assert all(s.tiles[i].stability == 10.0 for i in (2, 3))         # 새 정권의 안정도
    assert r.treasury == 50.0
    assert r.ruler is not None and s.tiles[r.capital].owner == rid
    assert s.truces[(0, rid)] == 40
    assert s.armies == {}


def test_rebellion_returns_to_living_core(line):
    s = line([0, 0, 0, 1])
    s.tiles[1].core = s.tiles[2].core = 1               # 0이 차지한 1의 옛 땅
    unrest(s, [1, 2])
    war = start_rebellion(s, s.tiles[1])
    s.turn = 20
    resolve_rebellions(s)
    assert s.tiles[1].owner == 1 and s.tiles[2].owner == 1
    assert not s.nations[war.attacker].alive


def test_rebellion_revives_dead_core(line):
    s = line([0, 0, 0, 0])
    s.nations[1] = Nation(id=1, name="Old", capital=1, alive=False, destroyed_turn=5)
    for i in (1, 2):
        s.tiles[i].core = 1
    unrest(s, [1, 2])
    war = start_rebellion(s, s.tiles[1])
    s.turn = 20
    resolve_rebellions(s)
    new = s.tiles[1].owner
    n = s.nations[new]
    assert new not in (0, 1, war.attacker)
    assert n.origin == "revived" and n.parent == 1 and n.name == "Old" and n.alive
    assert s.tiles[1].core == new and s.tiles[2].core == new and n.ruler is not None
    assert n.treasury == 50.0 and s.tiles[1].stability == 10.0


def test_rebellion_takes_defectors_from_owner_army(line):
    """반란 땅 출신 병사 중 불만 깊이만큼 반란군으로 넘어간다. 안정도 2, 문턱 4, 최저 1 → (4−2)/(4−1) = 2/3. 다른 땅 출신은 그대로."""
    from state import Army
    s = line([0, 0, 0, 0, 0])
    unrest(s, [2, 3])
    s.armies[0] = Army(id=0, owner=0, location=0, composition={2: 6.0, 0: 4.0}, front=None)
    s.tiles[2].manpower, s.tiles[2].drafted = 4.0, 6.0
    s.next_army_id = 1
    war = start_rebellion(s, s.tiles[2])
    rebel_army = next(a for a in s.armies.values() if a.owner == war.attacker)
    assert s.armies[0].composition[2] == pytest.approx(2.0) and s.armies[0].composition[0] == 4.0
    assert rebel_army.composition[2] == pytest.approx(4.0 + 4.0)   # 남은 인력 4 + 이탈 4
    assert s.tiles[2].drafted == pytest.approx(10.0)               # 소속만 바뀜: 최대 인력 10을 넘지 않음


def test_rebels_reinforce_from_recovered_manpower(line):
    """반란군이 쥔 땅에서 회복된 인력은 매 턴 반란군으로 들어간다. 그 땅 출신 + 남은 인력은 최대 인력을 넘지 않는다."""
    from economy import recover_manpower
    from stability import reinforce_rebels
    s = line([0, 0, 0, 0, 0])
    unrest(s, [2])
    war = start_rebellion(s, s.tiles[2])
    army = next(a for a in s.armies.values() if a.owner == war.attacker)
    army.composition[2] = 7.0                     # 전사 3
    s.tiles[2].drafted = 7.0
    recover_manpower(s.tiles[2], s.cfg)           # 0.25 회복
    reinforce_rebels(s)
    assert army.composition[2] == pytest.approx(7.25)
    assert s.tiles[2].manpower == 0.0 and s.tiles[2].drafted == pytest.approx(7.25)


def test_war_exhaustion_grows_in_war_and_heals_in_peace(line):
    """전쟁 중: 피로도 += 기본 + 점령당한 비율 × 계수, 내 땅 안정도 −= 계수 × 피로도. 평화: 피로도가 줄어든다."""
    from stability import tick_exhaustion
    from war import declare, make_peace
    s = line([0, 0, 1, 1])
    war = declare(s, 0, 1)
    s.tiles[2].occupied_by = 0                       # 1번 나라 땅의 절반이 점령됨
    tick_exhaustion(s)
    assert s.nations[0].exhaustion == pytest.approx(0.01)
    assert s.nations[1].exhaustion == pytest.approx(0.01 + 0.02 * 0.5)
    assert s.tiles[0].stability == pytest.approx(7.0 - 0.05 * 0.01)
    assert s.tiles[3].stability == pytest.approx(7.0 - 0.05 * 0.02)
    assert s.tiles[2].stability == pytest.approx(7.0)                 # 점령된 땅은 그대로
    s.nations[1].exhaustion = 0.03
    make_peace(s, war)
    tick_exhaustion(s)
    assert s.nations[1].exhaustion == pytest.approx(0.01)
    assert s.tiles[3].stability == pytest.approx(7.0 - 0.05 * 0.02)  # 평화 때는 안정도를 깎지 않는다


def test_war_exhaustion_is_capped_and_floored(line):
    from stability import tick_exhaustion
    from war import declare
    s = line([0, 1])
    declare(s, 0, 1)
    s.nations[0].exhaustion = 0.995
    s.tiles[0].stability = 1.02
    tick_exhaustion(s)
    assert s.nations[0].exhaustion == pytest.approx(1.0)                 # 상한
    assert s.tiles[0].stability == pytest.approx(1.0)                    # 바닥(1) 밑으로는 안 내림


def test_war_exhaustion_grows_faster_with_more_wars(line):
    from stability import tick_exhaustion
    from war import declare
    s = line([1, 0, 2])
    declare(s, 1, 0)
    declare(s, 2, 0)
    tick_exhaustion(s)
    assert s.nations[0].exhaustion == pytest.approx(0.02)                # 전쟁 둘: 두 배
    assert s.nations[1].exhaustion == pytest.approx(0.01)


def test_noncore_land_loses_stability_by_ruler_quality(line):
    """정복지 유지 부담: 코어가 아닌 내 땅만 매 턴 안정도가 떨어지고, 명군일수록 덜 떨어진다 (1 − 2 × 내정 보정)."""
    from state import Ruler
    from stability import tick_noncore
    s = line([0, 0, 1, 1])
    s.cfg["stability"]["noncore_decay"] = 0.1
    s.tiles[1].core = 1                                   # 0번 나라가 빼앗은 땅 (아직 1번의 코어)
    s.tiles[2].core = 0                                   # 1번 나라가 빼앗은 땅
    s.nations[0].ruler = Ruler(0, 0, 0, 99, 4, 2, 0.3, 0.0)     # 명군
    s.nations[1].ruler = Ruler(1, 1, 0, 99, 0, 2, -0.3, 0.0)    # 암군
    tick_noncore(s)
    assert s.tiles[0].stability == pytest.approx(7.0)                     # 코어는 그대로
    assert s.tiles[1].stability == pytest.approx(7.0 - 0.1 * 0.4)
    assert s.tiles[2].stability == pytest.approx(7.0 - 0.1 * 1.6)


def test_ai_values_conquest_less_with_upkeep(line):
    from ai.heuristic import HeuristicAgent, context
    s = line([0, 0, 1, 1])
    a = HeuristicAgent()
    before = a._tile_value(s, context(s), 0, s.tiles[2])
    s.cfg["stability"]["noncore_decay"] = 0.05
    after = a._tile_value(s, context(s), 0, s.tiles[2])
    expect = 0.05 * s.cfg["economy"]["stabilize_cost"] / s.cfg["stability"]["core_rate"]
    assert before - after == pytest.approx(expect * (1 - min(0.9, a.w["invest_risk"] * a.border_risk(s, context(s), 0, s.tiles[2]))))
