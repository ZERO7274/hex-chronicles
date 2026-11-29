import random
from collections import Counter

import pytest

from config import load_config
from ruler import apply_succession, new_ruler, roll_reign_turns, roll_tier
from state import RIVER, GameState, Nation, Tile


@pytest.fixture
def cfg():
    return load_config()


def make_state(cfg, seed=1):
    tiles = [
        Tile(id=0, r=0, c=0, owner=0, core=0, stability=7.0),
        Tile(id=1, r=0, c=1, owner=0, core=1, stability=7.0),      # 비코어
        Tile(id=2, r=0, c=2, owner=0, core=0, stability=1.5),      # 하한 근처
        Tile(id=3, r=0, c=3, owner=1, core=1, stability=7.0, terrain=RIVER),  # 다른 나라
    ]
    nations = {0: Nation(id=0, name="A", capital=0, momentum=0.8),
               1: Nation(id=1, name="B", capital=3, momentum=0.4)}
    return GameState(rows=1, cols=4, tiles=tiles, nations=nations, cfg=cfg,
                     seed=seed, rng=random.Random(seed), turn=100)


def test_reign_turns_positive_int(cfg):
    rng = random.Random(0)
    for _ in range(1000):
        t = roll_reign_turns(rng, cfg)
        assert isinstance(t, int)
        assert t >= 1


def test_reign_mean_about_21_years(cfg):
    rng = random.Random(0)
    n = 20000
    years = [roll_reign_turns(rng, cfg) / cfg["game"]["turns_per_year"] for _ in range(n)]
    mean = sum(years) / n
    assert 19.5 < mean < 23.0          # 이론값 exp(mu + sigma²/2) ≈ 21.2
    median = sorted(years)[n // 2]
    assert 15.5 < median < 19.0        # 이론값 exp(mu) ≈ 17.2


def test_reign_deterministic(cfg):
    a = [roll_reign_turns(random.Random(42), cfg) for _ in range(5)]
    b = [roll_reign_turns(random.Random(42), cfg) for _ in range(5)]
    assert a == b


def test_tier_distribution(cfg):
    rng = random.Random(0)
    n = 20000
    counts = Counter(roll_tier(rng, cfg) for _ in range(n))
    assert set(counts) <= {0, 1, 2, 3, 4}
    for tier, p in enumerate(cfg["ruler"]["tier_probs"]):
        assert abs(counts[tier] / n - p) < 0.015


def test_new_ruler(cfg):
    s = make_state(cfg)
    r = new_ruler(s, s.nations[0])
    assert r.id == 0 and s.next_ruler_id == 1
    assert r.nation_id == 0
    assert r.start_turn == 100 and r.end_turn > 100
    assert r.admin_mod == cfg["ruler"]["tier_mods"][r.admin_tier]
    assert r.war_mod == cfg["ruler"]["tier_mods"][r.war_tier]
    assert s.nations[0].ruler is r
    assert s.rulers == [r]
    r2 = new_ruler(s, s.nations[1])
    assert r2.id == 1 and len(s.rulers) == 2


def test_succession_effects(cfg):
    s = make_state(cfg)
    new_ruler(s, s.nations[0])
    old = s.nations[0].ruler
    drop = cfg["ruler"]["succession_stability_drop"]
    extra = cfg["ruler"]["succession_noncore_extra"]
    keep = cfg["ruler"]["succession_momentum_keep"]

    r = apply_succession(s, s.nations[0])

    assert r is not old and s.nations[0].ruler is r
    assert s.tiles[0].stability == pytest.approx(7.0 - drop)
    assert s.tiles[1].stability == pytest.approx(7.0 - drop - extra)
    assert s.tiles[2].stability == pytest.approx(cfg["tile"]["stability_min"])   # 하한
    assert s.tiles[3].stability == pytest.approx(7.0)                          # 다른 나라는 그대로
    assert s.nations[0].momentum == pytest.approx(0.8 * keep)
    assert s.nations[1].momentum == pytest.approx(0.4)
