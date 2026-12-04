import pytest

from military import (army_upkeep, assign, apply_losses, disband, front_tiles, merge,
                      resolve_war, split, start_recruit, stop_recruit, target_tiles,
                      tick_movement, tick_recruitment)
from state import ATTACK, DEFEND, Army
from war import declare


def put_army(s, owner, comp, front, stance=ATTACK, location=None):
    """출신 구성 comp={타일id: 병력}으로 전선에 도착한 군대를 바로 만든다."""
    for tid, n in comp.items():
        s.tiles[tid].manpower -= n
        s.tiles[tid].drafted += n
    army = Army(id=s.next_army_id, owner=owner, location=location if location is not None else next(iter(comp)),
                composition=dict(comp), front=front, stance=stance)
    s.next_army_id += 1
    s.armies[army.id] = army
    return army


# ---------------------------------------------------------------- 모집

def test_recruit_needs_war(line):
    s = line([0, 0, 1])
    assert start_recruit(s, 0, 0) is None


def test_recruit_radius_grows_each_turn(line):
    s = line([0, 0, 0, 0, 0, 1])
    declare(s, 0, 1)
    army = start_recruit(s, 0, 0)
    assert army.size == pytest.approx(20)             # 거리 1 이내: 타일 0, 1
    assert s.tiles[0].manpower == 0 and s.tiles[0].drafted == 10
    tick_recruitment(s)
    assert army.size == pytest.approx(30)             # 거리 2: 타일 2 추가
    stop_recruit(army)
    tick_recruitment(s)
    assert army.size == pytest.approx(30)
    assert s.tiles[5].manpower == 10                  # 적국 인력은 건드리지 않음


def test_recruit_does_not_pass_occupied_tile(line):
    s = line([0, 0, 0, 0, 1])
    declare(s, 0, 1)
    s.tiles[1].occupied_by = 1
    army = start_recruit(s, 0, 0)
    tick_recruitment(s)
    assert army.size == pytest.approx(10)             # 타일 1이 막혀 타일 2 이후로 못 감
    assert army.recruiting is False


# ---------------------------------------------------------------- 전선과 이동

def test_front_and_targets(line):
    s = line([0, 0, 0, 1, 1, 1])
    assert [t.id for t in front_tiles(s, 0, 1)] == [2]
    assert [t.id for t in target_tiles(s, 0, 1)] == [3]
    s.tiles[3].occupied_by = 0
    assert [t.id for t in front_tiles(s, 0, 1)] == [3]
    assert [t.id for t in target_tiles(s, 0, 1)] == [4]
    assert [t.id for t in target_tiles(s, 1, 0)] == [3]   # 빼앗긴 땅 탈환 대상


def test_assign_takes_time(line):
    s = line([0, 0, 0, 1, 1])
    declare(s, 0, 1)
    army = put_army(s, 0, {0: 10}, front=None)
    assert assign(s, army, 1, stance=DEFEND)
    assert army.transit == 1 and army.stance == DEFEND    # 거리 2 ÷ 속도 2
    tick_movement(s)
    assert army.transit == 0 and army.location == 2


def test_assign_cannot_cross_foreign_land(line):
    s = line([0, 1, 0, 0, 2])          # 0번 칸은 1번 나라 땅 너머의 떨어진 영토
    declare(s, 0, 2)
    stranded = put_army(s, 0, {0: 5}, front=None)
    assert not assign(s, stranded, 2)
    assert stranded.front is None
    home = put_army(s, 0, {2: 5}, front=None)
    assert assign(s, home, 2) and home.dest == 3


def test_assign_at_front_is_instant(line):
    s = line([0, 0, 0, 1, 1])
    army = put_army(s, 0, {2: 10}, front=None)
    assert assign(s, army, 1)
    assert army.transit == 0


# ---------------------------------------------------------------- 전투와 점령

def test_combat_casualties_and_occupation(line):
    s = line([0, 0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    a = put_army(s, 0, {0: 10, 1: 10, 2: 10}, front=1, stance=ATTACK)
    b = put_army(s, 1, {5: 10}, front=0, stance=DEFEND)
    resolve_war(s, war)
    # 전투력 A 30, B 10×1.25 = 12.5
    assert a.size == pytest.approx(30 - 30 * 0.1 * 12.5 / 42.5)
    assert b.size == pytest.approx(10 - 10 * 0.1 * 30 / 42.5)
    assert s.tiles[5].drafted == pytest.approx(b.size)          # 전사자는 drafted에서도 빠짐
    assert war.casualties[1] == pytest.approx(10 * 0.1 * 30 / 42.5)
    # 30 ≥ 12.5 × 1.2 → 타일 3 점령, 약탈, 안정도 하락
    t = s.tiles[3]
    assert t.occupied_by == 0 and t.owner == 1
    assert s.nations[0].treasury == pytest.approx(4.0) and t.dev == 1 and t.stability == pytest.approx(5.0)


def test_defend_bonus_blocks_occupation(line):
    s = line([0, 0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    put_army(s, 0, {0: 10, 1: 1}, front=1, stance=ATTACK)        # 11 < 12.5 × 1.2
    put_army(s, 1, {5: 10}, front=0, stance=DEFEND)
    resolve_war(s, war)
    assert all(t.occupied_by is None for t in s.tiles)


def test_defend_stance_never_advances(line):
    s = line([0, 0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    put_army(s, 0, {0: 10, 1: 10, 2: 10}, front=1, stance=DEFEND)
    put_army(s, 1, {5: 5}, front=0, stance=ATTACK)
    resolve_war(s, war)
    assert all(t.occupied_by is None for t in s.tiles)


def test_uncontested_advance(line):
    s = line([0, 0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    a = put_army(s, 0, {0: 10}, front=1)
    resolve_war(s, war)
    assert s.tiles[3].occupied_by == 0 and a.size == pytest.approx(10)
    resolve_war(s, war)
    assert s.tiles[4].occupied_by == 0


def test_army_in_transit_does_not_fight(line):
    s = line([0, 0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    a = put_army(s, 0, {0: 10}, front=1)
    a.transit = 2
    resolve_war(s, war)
    assert s.tiles[3].occupied_by is None


def test_liberation_has_no_plunder(line):
    s = line([0, 0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    s.tiles[2].occupied_by = 1
    put_army(s, 0, {0: 10}, front=1)
    resolve_war(s, war)
    assert s.tiles[2].occupied_by is None
    assert s.nations[0].treasury == 0 and s.tiles[2].dev == 2


# ---------------------------------------------------------------- 손실, 해산, 분할, 합병

def test_losses_and_disband(line):
    s = line([0, 0, 1])
    army = put_army(s, 0, {0: 10, 1: 10}, front=1)
    assert apply_losses(s, army, 0.25) == pytest.approx(5.0)
    assert s.tiles[0].drafted == pytest.approx(7.5)
    disband(s, army)
    assert army.id not in s.armies
    assert s.tiles[0].manpower == pytest.approx(7.5) and s.tiles[0].drafted == pytest.approx(0)


def test_split_and_merge(line):
    s = line([0, 0, 1])
    a = put_army(s, 0, {0: 10, 1: 10}, front=1)
    b = split(s, a, 0.25)
    assert b.size == pytest.approx(5) and a.size == pytest.approx(15)
    assert b.composition[0] == pytest.approx(2.5) and b.front == 1
    assert army_upkeep(s, 0) == pytest.approx(20 * 0.05)
    assert merge(s, a, b)
    assert a.size == pytest.approx(20) and b.id not in s.armies
    assert split(s, a, 1.0) is None
