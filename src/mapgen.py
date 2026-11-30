"""시드 기반 지도 생성: 강 줄기, 수도 배치. 국가는 수도 1칸으로 시작하고 나머지는 빈 땅이다.

같은 시드와 같은 설정이면 항상 같은 지도가 나온다.
군주는 여기서 만들지 않는다 (sim.new_game에서 ruler 모듈로 즉위시킨다).
"""
from __future__ import annotations

import random

from hexmap import bfs_distances, neighbors
from state import PLAIN, RIVER, GameState, Nation, Tile

_SYL_A = ["Ar", "Bel", "Cor", "Dra", "El", "Fen", "Gal", "Har", "Ist", "Jor",
          "Kal", "Lor", "Mar", "Nor", "Os", "Pel", "Qua", "Ros", "Sel", "Tar",
          "Ul", "Val", "Wen", "Xan", "Yor", "Zel"]
_SYL_B = ["a", "ia", "on", "en", "or", "is", "um", "ar", "eth", "os"]
_SYL_C = ["", "d", "n", "th", "r", "s", "nia", "land", "mark", "heim"]


def _nation_name(rng: random.Random, used: set[str]) -> str:
    for _ in range(100):
        name = rng.choice(_SYL_A) + rng.choice(_SYL_B) + rng.choice(_SYL_C)
        if name not in used:
            used.add(name)
            return name
    name = f"Nation{len(used)}"
    used.add(name)
    return name


def _make_rivers(rng: random.Random, rows: int, cols: int, cfg: dict) -> set[tuple[int, int]]:
    """가장자리에서 반대편 가장자리 쪽으로 흐르는 강 줄기들. 각 줄기는 이웃으로 이어져 있다."""
    m = cfg["map"]
    river: set[tuple[int, int]] = set()
    for _ in range(m["river_count"]):
        for _attempt in range(20):
            if rng.random() < 0.5:   # 위 → 아래
                start = (0, rng.randrange(cols))
                end = (rows - 1, rng.randrange(cols))
            else:                    # 왼쪽 → 오른쪽
                start = (rng.randrange(rows), 0)
                end = (rng.randrange(rows), cols - 1)
            to_end = bfs_distances(end, rows, cols)
            path = [start]
            cur = start
            max_len = rng.randint(m["river_min_len"], m["river_max_len"])
            while cur != end and len(path) < max_len:
                nbs = neighbors(cur[0], cur[1], rows, cols)
                closer = [p for p in nbs if to_end[p] < to_end[cur]]
                same = [p for p in nbs if to_end[p] == to_end[cur] and p not in path]
                # 대체로 하류로, 가끔 옆으로 굽이친다
                options = closer if (not same or rng.random() < 0.75) else same
                cur = rng.choice(options)
                path.append(cur)
            if len(path) >= m["river_min_len"]:
                river.update(path)
                break
    return river


def _place_capitals(rng: random.Random, rows: int, cols: int, n: int, min_dist: int) -> list[tuple[int, int]]:
    all_pos = [(r, c) for r in range(rows) for c in range(cols)]
    while True:
        for _attempt in range(200):
            caps: list[tuple[int, int]] = []
            dists: list[dict] = []
            pool = all_pos[:]
            rng.shuffle(pool)
            for p in pool:
                if all(d[p] >= min_dist for d in dists):
                    caps.append(p)
                    dists.append(bfs_distances(p, rows, cols))
                    if len(caps) == n:
                        return caps
        min_dist -= 1   # 너무 빡빡하면 조건을 완화
        if min_dist < 1:
            raise ValueError("수도를 배치할 수 없습니다: 국가 수가 타일 수보다 많습니다")


def generate(seed: int, cfg: dict) -> GameState:
    rng = random.Random(seed)
    m, t = cfg["map"], cfg["tile"]
    rows, cols, n = m["rows"], m["cols"], m["nations"]

    river = _make_rivers(rng, rows, cols, cfg)

    # 각 국가는 수도 1칸만 가지고 시작한다. 나머지는 빈 땅(owner=None).
    caps = _place_capitals(rng, rows, cols, n, m["capital_min_dist"])
    owner = {p: i for i, p in enumerate(caps)}

    tiles: list[Tile] = []
    for r in range(rows):
        for c in range(cols):
            terrain = RIVER if (r, c) in river else PLAIN
            mp_max = t["manpower_max_river"] if terrain == RIVER else t["manpower_max_plain"]
            nid = owner.get((r, c))
            tiles.append(Tile(
                id=r * cols + c, r=r, c=c, terrain=terrain,
                owner=nid, core=nid,
                dev=t["capital_dev_initial"] if nid is not None else t["dev_initial"],
                manpower_max=mp_max, manpower=float(mp_max),
                stability=float(t["stability_initial"]),
            ))

    used: set[str] = set()
    nations = {
        i: Nation(id=i, name=_nation_name(rng, used), capital=caps[i][0] * cols + caps[i][1])
        for i in range(n)
    }
    return GameState(rows=rows, cols=cols, tiles=tiles, nations=nations,
                     cfg=cfg, seed=seed, rng=rng)
