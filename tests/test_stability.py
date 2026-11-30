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
