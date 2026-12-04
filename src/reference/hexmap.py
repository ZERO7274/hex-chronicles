"""[AI 참고 구현] 육각 격자 이웃과 BFS 거리.

src/hexmap.py(직접 작성할 파일)와 같은 함수를 같은 동작으로 구현한 버전이다.
어느 쪽을 쓸지는 config/default.toml의 [impl] use 로 정한다.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable

Pos = tuple[int, int]

_EVEN = [(-1, 0), (-1, 1), (0, -1), (0, 1), (1, 0), (1, 1)]
_ODD = [(-1, -1), (-1, 0), (0, -1), (0, 1), (1, -1), (1, 0)]


def neighbors(r: int, c: int, rows: int, cols: int) -> list[Pos]:
    """(r, c)의 이웃 중 지도 안에 있는 좌표만 리스트로 돌려준다."""
    offsets = _EVEN if r % 2 == 0 else _ODD
    return [(r + dr, c + dc) for dr, dc in offsets
            if 0 <= r + dr < rows and 0 <= c + dc < cols]


def bfs_distances(
    start: Pos,
    rows: int,
    cols: int,
    passable: Callable[[Pos], bool] | None = None,
) -> dict[Pos, int]:
    """start에서 도달 가능한 모든 칸까지의 거리를 {좌표: 거리}로 돌려준다. start는 거리 0."""
    dist = {start: 0}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        for nb in neighbors(cur[0], cur[1], rows, cols):
            if nb in dist:
                continue
            if passable is not None and not passable(nb):
                continue
            dist[nb] = dist[cur] + 1
            queue.append(nb)
    return dist


def distance(a: Pos, b: Pos, rows: int, cols: int) -> int:
    """a에서 b까지의 거리. (막힌 칸 없음 가정)"""
    return bfs_distances(a, rows, cols)[b]
