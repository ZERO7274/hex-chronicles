import random

import pytest

from config import load_config
from economy import (apply_bankruptcy, collect_income, develop, dev_cost, expand, national_power,
                     recover_manpower, stabilize, tile_income)
from state import RIVER, GameState, Nation, Ruler, Tile

# 테스트는 기본 설정이 바뀌어도 깨지지 않도록 수치를 고정한다
FIXED = {
    "economy": {"income_a": 0.5, "income_b": 1.0, "river_income_mult": 1.2,
                "dev_cost_d0": 10.0, "dev_cost_d1": 10.0, "stabilize_cost": 8.0, "expand_cost": 30.0,
                "manpower_recovery": 0.25, "bankrupt_stability_drop": 0.2},
    "tile": {"dev_min": 1, "dev_max": 10, "stability_min": 1, "stability_max": 10},
    "power": {"noncore_weight": 0.5},
}


@pytest.fixture
def cfg():
    return load_config(overrides=FIXED)


def ruler(admin_mod=0.0):
    return Ruler(id=0, nation_id=0, start_turn=0, end_turn=100,
                 admin_tier=2, war_tier=2, admin_mod=admin_mod, war_mod=0.0)


def nation(treasury=0.0, admin_mod=0.0):
    return Nation(id=0, name="A", capital=0, treasury=treasury, ruler=ruler(admin_mod))


def tile(**kw):
    base = dict(id=0, r=0, c=0, owner=0, core=0, dev=3, manpower_max=10,
                manpower=10.0, stability=10.0)
    base.update(kw)
    return Tile(**base)


# ---------- 수입 ----------

def test_income_basic(cfg):
    assert tile_income(tile(), nation(), cfg) == pytest.approx(0.5 + 3.0)


def test_income_manpower_and_stability(cfg):
    t = tile(manpower=5.0, stability=4.0)
    assert tile_income(t, nation(), cfg) == pytest.approx(0.5 + 1.0 * 3 * 0.5 * 0.4)


def test_income_admin_and_river(cfg):
    t = tile(terrain=RIVER, manpower_max=15, manpower=15.0)
    expected = (0.5 + 1.0 * 3 * 1.5 * 1.0) * 1.15 * 1.2
    assert tile_income(t, nation(admin_mod=0.15), cfg) == pytest.approx(expected)


def test_income_no_ruler(cfg):
    n = nation()
    n.ruler = None
    assert tile_income(tile(), n, cfg) == pytest.approx(3.5)


def test_income_occupied_is_zero(cfg):
    assert tile_income(tile(occupied_by=5), nation(), cfg) == 0


# ---------- 개발 ----------

def test_dev_cost(cfg):
    assert dev_cost(tile(dev=1), cfg) == pytest.approx(20.0)
    assert dev_cost(tile(dev=9), cfg) == pytest.approx(100.0)


def test_develop_success(cfg):
    t, n = tile(dev=1), nation(treasury=25.0)
    assert develop(t, n, cfg) is True
    assert t.dev == 2 and n.treasury == pytest.approx(5.0)


@pytest.mark.parametrize("kw,treasury", [
    ({"dev": 1}, 19.9),             # 돈 부족
    ({"dev": 10}, 1000.0),          # 최대치
    ({"owner": 1}, 1000.0),         # 남의 땅
    ({"occupied_by": 3}, 1000.0),   # 점령당함
])
def test_develop_fail(cfg, kw, treasury):
    t, n = tile(**kw), nation(treasury=treasury)
    before = (t.dev, n.treasury)
    assert develop(t, n, cfg) is False
    assert (t.dev, n.treasury) == before


# ---------- 안정화 ----------

def test_stabilize_success(cfg):
    t, n = tile(stability=4.0), nation(treasury=10.0)
    assert stabilize(t, n, cfg) is True
    assert t.stability == pytest.approx(5.0) and n.treasury == pytest.approx(2.0)


def test_stabilize_caps_at_max(cfg):
    t, n = tile(stability=9.5), nation(treasury=10.0)
    assert stabilize(t, n, cfg) is True
    assert t.stability == pytest.approx(10.0)


def test_stabilize_fail(cfg):
    for t, tr in [(tile(stability=10.0), 100.0), (tile(stability=3.0), 7.9),
                  (tile(stability=3.0, owner=2), 100.0), (tile(stability=3.0, occupied_by=1), 100.0)]:
        n = nation(treasury=tr)
        before = (t.stability, n.treasury)
        assert stabilize(t, n, cfg) is False
        assert (t.stability, n.treasury) == before


# ---------- 확장 ----------

def make_grid(cfg, treasury=50.0):
    """3×3 격자. (1,1)만 나라 0의 땅, (0,0)은 나라 1의 땅, 나머지는 빈 땅."""
    tiles = [Tile(id=r * 3 + c, r=r, c=c) for r in range(3) for c in range(3)]
    tiles[4].owner = tiles[4].core = 0
    tiles[0].owner = tiles[0].core = 1
    n0 = nation(treasury=treasury)
    n1 = Nation(id=1, name="B", capital=0)
    return GameState(rows=3, cols=3, tiles=tiles, nations={0: n0, 1: n1}, cfg=cfg,
                     seed=0, rng=random.Random(0))


def test_expand_success(cfg):
    s = make_grid(cfg)
    t = s.tile_at(1, 2)                      # (1,1)의 오른쪽 이웃
    assert expand(s, t, s.nations[0]) is True
    assert t.owner == 0 and t.core == 0 and t.core_progress == 0
    assert s.nations[0].treasury == pytest.approx(20.0)


def test_expand_odd_row_neighbor(cfg):
    # (1,1)은 홀수 행 → 위 이웃은 (0,0), (0,1). (0,1)은 빈 땅이므로 확장 가능
    s = make_grid(cfg)
    assert expand(s, s.tile_at(0, 1), s.nations[0]) is True


@pytest.mark.parametrize("pos,treasury", [
    ((0, 2), 100.0),    # (1,1)과 맞닿지 않음 (홀수 행이라 위 이웃은 (0,0),(0,1)뿐)
    ((0, 0), 100.0),    # 이미 남의 땅
    ((1, 1), 100.0),    # 이미 내 땅
    ((1, 2), 29.9),     # 돈 부족
])
def test_expand_fail(cfg, pos, treasury):
    s = make_grid(cfg, treasury=treasury)
    t = s.tile_at(*pos)
    before = (t.owner, t.core, s.nations[0].treasury)
    assert expand(s, t, s.nations[0]) is False
    assert (t.owner, t.core, s.nations[0].treasury) == before


# ---------- 인력 ----------

def test_recover_manpower(cfg):
    t = tile(manpower=3.0)
    recover_manpower(t, cfg)
    assert t.manpower == pytest.approx(3.25)


def test_recover_manpower_capped_by_drafted(cfg):
    t = tile(manpower=3.9, drafted=6.0)
    recover_manpower(t, cfg)
    assert t.manpower == pytest.approx(4.0)
    recover_manpower(t, cfg)
    assert t.manpower == pytest.approx(4.0)


def test_recover_manpower_full(cfg):
    t = tile(manpower=10.0)
    recover_manpower(t, cfg)
    assert t.manpower == pytest.approx(10.0)


# ---------- 국가 단위 ----------

def make_state(cfg):
    tiles = [tile(id=0, c=0, dev=3), tile(id=1, c=1, dev=2, core=1),
             tile(id=2, c=2, dev=5, occupied_by=1), tile(id=3, c=3, owner=1, core=1, dev=4)]
    n0 = nation(treasury=0.0)
    n1 = Nation(id=1, name="B", capital=3)
    return GameState(rows=1, cols=4, tiles=tiles, nations={0: n0, 1: n1}, cfg=cfg,
                     seed=0, rng=random.Random(0))


def test_collect_income(cfg):
    s = make_state(cfg)
    got = collect_income(s, s.nations[0])
    expected = (0.5 + 3.0) + (0.5 + 2.0) + 0.0   # 점령된 타일은 0
    assert got == pytest.approx(expected)
    assert s.nations[0].treasury == pytest.approx(expected)


def test_bankruptcy(cfg):
    s = make_state(cfg)
    s.tiles[0].stability = 1.1
    s.nations[0].treasury = -1.0
    assert apply_bankruptcy(s, s.nations[0]) is True
    assert s.tiles[0].stability == pytest.approx(1.0)
    assert s.tiles[1].stability == pytest.approx(9.8)
    assert s.tiles[3].stability == pytest.approx(10.0)   # 다른 나라


def test_no_bankruptcy(cfg):
    s = make_state(cfg)
    assert apply_bankruptcy(s, s.nations[0]) is False
    assert s.tiles[0].stability == pytest.approx(10.0)


def test_national_power(cfg):
    s = make_state(cfg)
    # 타일0 코어 3, 타일1 비코어 2×0.5, 타일2 코어 5 (점령당해도 소유는 유지)
    assert national_power(s, 0) == pytest.approx(3 + 1.0 + 5)
    assert national_power(s, 1) == pytest.approx(4)
