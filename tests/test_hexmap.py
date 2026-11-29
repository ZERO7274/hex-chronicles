import random

from hexmap import bfs_distances, distance, neighbors

ROWS, COLS = 10, 20


def test_corner_even_row():
    assert set(neighbors(0, 0, ROWS, COLS)) == {(0, 1), (1, 0), (1, 1)}


def test_interior_odd_row():
    assert set(neighbors(1, 1, ROWS, COLS)) == {(0, 0), (0, 1), (1, 0), (1, 2), (2, 0), (2, 1)}


def test_interior_even_row():
    assert set(neighbors(2, 5, ROWS, COLS)) == {(1, 5), (1, 6), (2, 4), (2, 6), (3, 5), (3, 6)}


def test_right_edge_even_row():
    # 짝수 행은 오른쪽으로 밀려 있어서 오른쪽 끝에서 위·아래 오른쪽 이웃이 잘린다
    assert set(neighbors(4, COLS - 1, ROWS, COLS)) == {(3, COLS - 1), (4, COLS - 2), (5, COLS - 1)}


def test_left_edge_odd_row():
    assert set(neighbors(3, 0, ROWS, COLS)) == {(2, 0), (3, 1), (4, 0)}


def test_all_neighbors_in_bounds_and_unique():
    for r in range(ROWS):
        for c in range(COLS):
            nb = neighbors(r, c, ROWS, COLS)
            assert len(nb) == len(set(nb))
            assert (r, c) not in nb
            for (nr, nc) in nb:
                assert 0 <= nr < ROWS and 0 <= nc < COLS


def test_neighbor_relation_is_symmetric():
    for r in range(ROWS):
        for c in range(COLS):
            for (nr, nc) in neighbors(r, c, ROWS, COLS):
                assert (r, c) in neighbors(nr, nc, ROWS, COLS)


def test_bfs_basic():
    d = bfs_distances((0, 0), ROWS, COLS)
    assert d[(0, 0)] == 0
    assert d[(1, 0)] == 1
    assert d[(1, 1)] == 1
    assert d[(2, 1)] == 2
    assert d[(0, 3)] == 3
    assert len(d) == ROWS * COLS


def test_bfs_passable():
    allowed = {(0, 0), (0, 1), (0, 2), (1, 2)}
    d = bfs_distances((0, 0), ROWS, COLS, passable=lambda p: p in allowed)
    # (0,1)의 아래 이웃에 (1,2)가 있으므로 (1,2)는 거리 2
    assert d == {(0, 0): 0, (0, 1): 1, (0, 2): 2, (1, 2): 2}


def test_bfs_passable_exact():
    # (0,1) 짝수 행 → 아래 이웃 (1,1), (1,2). 따라서 (1,2)는 거리 2
    allowed = {(0, 0), (0, 1), (1, 2)}
    d = bfs_distances((0, 0), ROWS, COLS, passable=lambda p: p in allowed)
    assert d == {(0, 0): 0, (0, 1): 1, (1, 2): 2}


def test_distance_symmetric_and_triangle():
    rng = random.Random(0)
    for _ in range(30):
        a = (rng.randrange(ROWS), rng.randrange(COLS))
        b = (rng.randrange(ROWS), rng.randrange(COLS))
        m = (rng.randrange(ROWS), rng.randrange(COLS))
        assert distance(a, b, ROWS, COLS) == distance(b, a, ROWS, COLS)
        assert distance(a, b, ROWS, COLS) <= distance(a, m, ROWS, COLS) + distance(m, b, ROWS, COLS)


def test_distance_same_row():
    assert distance((5, 2), (5, 9), ROWS, COLS) == 7
