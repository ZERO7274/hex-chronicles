import pytest

from config import load_config
from hexmap import bfs_distances
from mapgen import generate
from state import RIVER


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def snapshot(s):
    return [(t.terrain, t.owner, t.dev) for t in s.tiles], {i: (n.name, n.capital) for i, n in s.nations.items()}


def test_same_seed_same_map(cfg):
    assert snapshot(generate(7, cfg)) == snapshot(generate(7, cfg))


def test_different_seed_different_map(cfg):
    assert snapshot(generate(7, cfg)) != snapshot(generate(8, cfg))


@pytest.mark.parametrize("seed", range(10))
def test_map_validity(cfg, seed):
    s = generate(seed, cfg)
    rows, cols = s.rows, s.cols
    assert len(s.tiles) == rows * cols
    assert len(s.nations) == cfg["map"]["nations"]

    # 각 국가는 수도 1칸만 가지고, 나머지는 빈 땅
    capitals = {n.capital for n in s.nations.values()}
    for nid, nation in s.nations.items():
        cap = s.tiles[nation.capital]
        assert cap.owner == nid and cap.core == nid
        assert cap.dev == cfg["tile"]["capital_dev_initial"]
        assert [t.id for t in s.tiles if t.owner == nid] == [nation.capital]
    for t in s.tiles:
        if t.id not in capitals:
            assert t.owner is None and t.core is None and t.dev == cfg["tile"]["dev_initial"]

    # 수도끼리 너무 붙어 있지 않음 (최소 2칸 이상)
    caps = [s.tiles[i].pos for i in capitals]
    for i, a in enumerate(caps):
        d = bfs_distances(a, rows, cols)
        assert all(d[b] >= 2 for b in caps[i + 1:])

    # 강이 있고, 강가 인력 상한이 맞음
    river = [t for t in s.tiles if t.terrain == RIVER]
    assert len(river) >= cfg["map"]["river_min_len"]
    for t in s.tiles:
        expected = cfg["tile"]["manpower_max_river"] if t.terrain == RIVER else cfg["tile"]["manpower_max_plain"]
        assert t.manpower_max == expected and t.manpower == expected

