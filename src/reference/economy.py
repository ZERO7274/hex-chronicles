"""[AI 참고 구현] 경제: 타일 수입, 개발, 안정화, 확장, 인력 회복, 국고 파산, 국력.

src/economy.py(직접 작성할 파일)와 같은 함수를 같은 동작으로 구현한 버전이다.
어느 쪽을 쓸지는 config/default.toml의 [impl] use 로 정한다.
"""
from __future__ import annotations

from hexmap import neighbors
from state import RIVER, GameState, Nation, Tile


def tile_income(tile: Tile, nation: Nation, cfg: dict) -> float:
    """수입 = (A + B × dev × 인력/10 × 안정도/10) × (1 + 내정 보정) × 지형 배율. 점령된 타일은 0."""
    if tile.occupied_by is not None:
        return 0.0
    e = cfg["economy"]
    admin = nation.ruler.admin_mod if nation.ruler else 0.0
    terrain = e["river_income_mult"] if tile.terrain == RIVER else 1.0
    base = e["income_a"] + e["income_b"] * tile.dev * tile.manpower / 10 * tile.stability / 10
    return base * (1 + admin) * terrain


def dev_cost(tile: Tile, cfg: dict) -> float:
    """현재 dev에서 1 올리는 비용 = D0 + D1 × dev."""
    return cfg["economy"]["dev_cost_d0"] + cfg["economy"]["dev_cost_d1"] * tile.dev


def _usable(tile: Tile, nation: Nation) -> bool:
    return tile.owner == nation.id and tile.occupied_by is None


def develop(tile: Tile, nation: Nation, cfg: dict) -> bool:
    cost = dev_cost(tile, cfg)
    if not _usable(tile, nation) or tile.dev >= cfg["tile"]["dev_max"] or nation.treasury < cost:
        return False
    nation.treasury -= cost
    tile.dev += 1
    return True


def stabilize(tile: Tile, nation: Nation, cfg: dict) -> bool:
    cost = cfg["economy"]["stabilize_cost"]
    top = cfg["tile"]["stability_max"]
    if not _usable(tile, nation) or tile.stability >= top or nation.treasury < cost:
        return False
    nation.treasury -= cost
    tile.stability = min(top, tile.stability + 1)
    return True


def expand(state: GameState, tile: Tile, nation: Nation) -> bool:
    cost = state.cfg["economy"]["expand_cost"]
    if tile.owner is not None or nation.treasury < cost:
        return False
    if not any(state.tile_at(r, c).owner == nation.id
               for r, c in neighbors(tile.r, tile.c, state.rows, state.cols)):
        return False
    tile.owner = tile.core = nation.id
    tile.core_progress = 0.0
    nation.treasury -= cost
    return True


def recover_manpower(tile: Tile, cfg: dict) -> None:
    cap = tile.manpower_max - tile.drafted
    if tile.manpower < cap:
        tile.manpower = min(cap, tile.manpower + cfg["economy"]["manpower_recovery"])


def collect_income(state: GameState, nation: Nation) -> float:
    total = sum(tile_income(t, nation, state.cfg) for t in state.tiles_of(nation.id))
    nation.treasury += total
    return total


def apply_bankruptcy(state: GameState, nation: Nation) -> bool:
    if nation.treasury >= 0:
        return False
    drop = state.cfg["economy"]["bankrupt_stability_drop"]
    lowest = state.cfg["tile"]["stability_min"]
    for t in state.tiles_of(nation.id):
        t.stability = max(lowest, t.stability - drop)
    return True


def national_power(state: GameState, nation_id: int) -> float:
    w = state.cfg["power"]["noncore_weight"]
    return sum(t.dev * (1.0 if t.is_core else w) for t in state.tiles_of(nation_id))
