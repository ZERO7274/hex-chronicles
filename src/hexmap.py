from __future__ import annotations

from collections.abc import Callable
from collections import deque

Pos = tuple[int, int]


def neighbors(r: int, c: int, rows: int, cols: int) -> list[Pos]:
    if (r % 2 == 0):
        candidates = [(r - 1, c), (r - 1, c + 1), (r, c - 1), (r, c + 1), (r + 1, c), (r + 1, c + 1)]
    else:
        candidates = [(r - 1, c - 1), (r - 1, c), (r, c - 1), (r, c + 1), (r + 1, c - 1), (r + 1, c)]
    return [(r, c) for r, c in candidates if 0 <= r < rows and 0 <= c < cols]


def bfs_distances(
    start: Pos,
    rows: int,
    cols: int,
    passable: Callable[[Pos], bool] | None = None,
) -> dict[Pos, int]:
    dist = {start: 0}
    dq = deque([start])
    while (dq):
        pos = dq.popleft()

        for nb in neighbors(pos[0], pos[1], rows, cols):
            if nb in dist:
                continue
            elif passable and not passable(nb):
                continue
            else:
                dq.append(nb)
                dist[nb] = dist[pos] + 1
    return dist


def distance(a: Pos, b: Pos, rows: int, cols: int) -> int:
    dist = bfs_distances(a, rows, cols)
    return dist.get(b, -1)
