"""경제: 타일 수입, 개발, 안정화, 인력 회복, 국고 파산, 국력.  ✍️ 직접 작성 모듈

SPEC.md 4절, 7절(국력). 설정값은 cfg["economy"], cfg["tile"], cfg["power"]에 있다.
테스트: tests/test_economy.py  →  python -m pytest tests/test_economy.py
"""
from __future__ import annotations

from state import RIVER, GameState, Nation, Tile


def tile_income(tile: Tile, nation: Nation, cfg: dict) -> float:
    """nation이 이 타일에서 이번 턴에 얻는 수입.

    수입 = (A + B × dev × (manpower / 10) × (stability / 10)) × (1 + 내정 보정) × 지형 배율
      - A, B: cfg["economy"]["income_a"], ["income_b"]
      - 내정 보정: nation.ruler.admin_mod (군주가 없으면 0)
      - 지형 배율: 강가면 cfg["economy"]["river_income_mult"], 평야면 1
    적에게 점령된 타일(tile.occupied_by가 None이 아님)은 0을 돌려준다.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def dev_cost(tile: Tile, cfg: dict) -> float:
    """현재 dev에서 1 올리는 비용 = D0 + D1 × dev."""
    # TODO(직접 작성)
    raise NotImplementedError


def develop(tile: Tile, nation: Nation, cfg: dict) -> bool:
    """개발을 시도한다. 성공하면 국고에서 비용을 빼고 dev += 1, True를 돌려준다.

    실패 조건 (아무것도 바꾸지 않고 False):
      - 내 타일이 아님 (tile.owner != nation.id)
      - 점령당한 상태
      - 이미 dev_max
      - 국고 < 비용
    """
    # TODO(직접 작성)
    raise NotImplementedError


def stabilize(tile: Tile, nation: Nation, cfg: dict) -> bool:
    """안정화를 시도한다. 성공하면 비용을 빼고 stability += 1 (상한 stability_max), True.

    실패 조건은 develop과 같고, '이미 dev_max' 대신 '이미 stability_max'.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def expand(state: GameState, tile: Tile, nation: Nation) -> bool:
    """빈 땅으로 확장을 시도한다. 성공하면 비용(cfg["economy"]["expand_cost"])을 빼고 True.

    성공하면 tile.owner와 tile.core를 nation.id로 바꾸고, core_progress는 0으로 둔다.
    실패 조건 (아무것도 바꾸지 않고 False):
      - 빈 땅이 아님 (tile.owner가 None이 아님)
      - 내 영토와 맞닿아 있지 않음 (이웃 중에 tile.owner == nation.id인 칸이 없음)
      - 국고 < 비용
    힌트: hexmap.neighbors와 state.tile_at을 쓴다.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def recover_manpower(tile: Tile, cfg: dict) -> None:
    """인력을 manpower_recovery만큼 회복한다.

    상한은 manpower_max - drafted (군대에 나가 있는 인력은 해산 전까지 회복되지 않는다).
    이미 상한 이상이면 그대로 둔다.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def collect_income(state: GameState, nation: Nation) -> float:
    """nation 소유 타일 전부의 수입을 국고에 더하고, 더한 총액을 돌려준다."""
    # TODO(직접 작성)
    raise NotImplementedError


def apply_bankruptcy(state: GameState, nation: Nation) -> bool:
    """국고가 0 미만이면 소유 타일 전부의 안정도를 bankrupt_stability_drop만큼 낮춘다(하한 유지).

    적용했으면 True, 국고가 0 이상이라 아무 일도 없었으면 False.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def national_power(state: GameState, nation_id: int) -> float:
    """국력 = Σ dev × (코어면 1, 아니면 cfg["power"]["noncore_weight"]).  소유 타일 기준."""
    # TODO(직접 작성)
    raise NotImplementedError
