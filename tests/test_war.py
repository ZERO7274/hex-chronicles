import pytest

from state import Army
from war import can_declare, declare, make_peace, score_for, war_score


def occupy(s, ids, by):
    for i in ids:
        s.tiles[i].occupied_by = by


# ---------------------------------------------------------------- 선포

def test_declare_rules(line):
    s = line([1, 0, 2])
    assert can_declare(s, 0, 1)
    assert declare(s, 0, 1) is not None
    assert not can_declare(s, 0, 1)          # 이미 전쟁 중
    assert not can_declare(s, 0, 2)          # 턴당 1회
    s.turn += 1
    assert can_declare(s, 0, 2)


def test_declare_needs_border(line):
    s = line([0, None, 1])
    assert not can_declare(s, 0, 1)
    assert declare(s, 0, 1) is None


def test_declare_cancels_trade(line):
    s = line([0, 1])
    s.trades.add(frozenset((0, 1)))
    declare(s, 0, 1)
    assert frozenset((0, 1)) not in s.trades
    ends = [e for e in s.events if e["type"] == "trade_end"]
    assert len(ends) == 1 and ends[0]["detail"]["reason"] == "war"     # 기록에도 남는다 (예전에는 조용히 사라짐)


# ---------------------------------------------------------------- 전쟁 점수

def test_war_score(line):
    s = line([0, 0, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2], 0)
    assert war_score(s, war) == pytest.approx(50)           # 방어자 dev 4 중 2
    assert score_for(s, war, 1) == pytest.approx(-50)
    war.casualties = {0: 10.0, 1: 30.0}
    assert war_score(s, war) == pytest.approx(50 + 30 * 20 / 40)
    occupy(s, [3], 0)
    assert war_score(s, war) == pytest.approx(100)          # 상한


def test_full_occupation_is_100(line):
    s = line([0, 0, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2], 0)
    s.tiles[1].occupied_by = 1                              # 서로 한 칸씩
    war.casualties = {0: 40.0, 1: 0.0}                      # 전투는 0번 완패 (−30)
    assert war_score(s, war) == pytest.approx(50 - 50 - 30)
    occupy(s, [3], 0)                                       # 1번 땅을 모두 점령: 항복
    assert war_score(s, war) == pytest.approx(100)
    assert score_for(s, war, 1) == pytest.approx(-100)


# ---------------------------------------------------------------- 강화

def test_cede_peace(line):
    s = line([0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2], 0)                                       # 점수 100 × 2/6
    s.armies[0] = Army(id=0, owner=0, location=1, composition={1: 5.0}, front=1)
    s.tiles[1].manpower, s.tiles[1].drafted = 5.0, 5.0
    assert make_peace(s, war, winner=0, tiles=[s.tiles[2]])
    assert s.tiles[2].owner == 0 and s.tiles[2].occupied_by is None
    assert not war.active and war.result == "attacker"
    assert s.truces[(0, 1)] == 20
    assert s.armies == {} and s.tiles[1].manpower == pytest.approx(10)   # 해산 후 복귀
    assert s.nations[0].momentum == pytest.approx(0.2 * (6 / 4) ** 3)   # 상대가 1.5배: 기본값 × 1.5³


def test_demand_over_score_rejected(line):
    s = line([0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2], 0)
    assert not make_peace(s, war, winner=0, tiles=[s.tiles[2]], reparations=10)
    assert war.active and s.tiles[2].owner == 1 and s.tiles[2].occupied_by == 0
    assert not make_peace(s, war, winner=0, tiles=[s.tiles[3]])          # 점령 안 한 땅


def test_reparations(line):
    s = line([0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2], 0)
    assert make_peace(s, war, winner=0, reparations=60)                  # 30점 사용
    assert s.nations[0].treasury == pytest.approx(60) and s.nations[1].treasury == pytest.approx(-60)
    assert s.tiles[2].occupied_by is None                                # 점령지는 반환


def test_white_peace_and_truce(line):
    s = line([0, 0, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2], 0)
    assert not make_peace(s, war, winner=None, tiles=[s.tiles[2]])
    assert make_peace(s, war)
    assert war.result == "white" and s.tiles[2].occupied_by is None
    s.turn = 19
    assert not can_declare(s, 0, 1)
    s.turn = 20
    assert can_declare(s, 0, 1)


def test_ceding_capital_moves_it(line):
    s = line([0, 0, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2], 0)
    assert make_peace(s, war, winner=0, tiles=[s.tiles[2]])
    assert s.nations[1].capital == 3 and s.nations[1].alive


def test_ceding_everything_destroys(line):
    s = line([0, 0, 1, 1])
    war = declare(s, 0, 1)
    occupy(s, [2, 3], 0)
    assert make_peace(s, war, winner=0, tiles=[s.tiles[2], s.tiles[3]])
    assert not s.nations[1].alive and s.nations[1].destroyed_turn == 0
    assert any(e["type"] == "destroyed" for e in s.events)


def test_capitulate_when_split_occupied(line):
    """여러 나라가 나눠 점령해도 땅을 모두 잃으면 항복: 점령국마다 자기가 점령한 땅을 받는다 (점수와 무관)."""
    from war import capitulate
    s = line([0, 1, 1, 2])
    w1, w2 = declare(s, 0, 1), declare(s, 2, 1)
    s.turn += 1
    s.tiles[1].occupied_by, s.tiles[2].occupied_by = 0, 2
    w1.casualties = {0: 50.0, 1: 0.0}                      # 전투는 0번 완패: 점수로는 할양 못 함
    assert capitulate(s, 1)
    assert s.tiles[1].owner == 0 and s.tiles[2].owner == 2
    assert not s.nations[1].alive and not w1.active and not w2.active


def test_no_capitulation_while_land_remains(line):
    from war import capitulate
    s = line([0, 1, 1, 1])
    declare(s, 0, 1)
    s.tiles[1].occupied_by = 0
    assert not capitulate(s, 1) and s.nations[1].alive
