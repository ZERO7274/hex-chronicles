"""육각 격자 이웃과 BFS 거리.  ✍️ 직접 작성 모듈

격자 규칙: 짝수 행이 오른쪽으로 반 칸 밀려 있다.
  짝수 행 (r, c): (r−1, c), (r−1, c+1), (r, c−1), (r, c+1), (r+1, c), (r+1, c+1)
  홀수 행 (r, c): (r−1, c−1), (r−1, c), (r, c−1), (r, c+1), (r+1, c−1), (r+1, c)

좌표는 (행, 열) 튜플로 다룬다. 행 0~rows-1, 열 0~cols-1.
테스트: tests/test_hexmap.py  →  python -m pytest tests/test_hexmap.py
"""
from __future__ import annotations

from collections.abc import Callable

Pos = tuple[int, int]


def neighbors(r: int, c: int, rows: int, cols: int) -> list[Pos]:
    """(r, c)의 이웃 중 지도 안에 있는 좌표만 리스트로 돌려준다. 순서는 상관없다."""
    # TODO(직접 작성): 행이 짝수인지 홀수인지에 따라 6방향 후보를 만들고,
    #                  지도 범위를 벗어난 좌표는 빼고 돌려준다.
    raise NotImplementedError


def bfs_distances(
    start: Pos,
    rows: int,
    cols: int,
    passable: Callable[[Pos], bool] | None = None,
) -> dict[Pos, int]:
    """start에서 도달 가능한 모든 칸까지의 거리(이동 횟수)를 {좌표: 거리}로 돌려준다.

    - start 자신은 거리 0으로 포함한다.
    - passable이 주어지면 passable(pos)가 True인 칸으로만 이동할 수 있다.
      (start는 passable 여부와 관계없이 포함한다.)
    """
    # TODO(직접 작성): collections.deque로 큐를 만들어 BFS를 구현한다.
    raise NotImplementedError


def distance(a: Pos, b: Pos, rows: int, cols: int) -> int:
    """a에서 b까지의 거리. (막힌 칸 없음 가정)"""
    # TODO(직접 작성): bfs_distances를 이용하면 한 줄로 된다.
    raise NotImplementedError
