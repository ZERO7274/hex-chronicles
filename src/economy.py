"""경제: 타일 수입, 개발, 안정화, 인력 회복, 국고 파산, 국력.  ✍️ 직접 작성 모듈

SPEC.md 4절, 7절(국력). 설정값은 cfg["economy"], cfg["tile"], cfg["power"]에 있다.
테스트: tests/test_economy.py  →  python -m pytest tests/test_economy.py
"""
from __future__ import annotations

from state import RIVER, GameState, Nation, Tile
from hexmap import neighbors

def tile_income(tile: Tile, nation: Nation, cfg: dict) -> float:
    A = cfg["economy"]["income_a"]
    B = cfg["economy"]["income_b"]
    bonus = nation.ruler.admin_mod if nation.ruler else 0
    river = cfg["economy"]["river_income_mult"] if tile.terrain == RIVER else 1
    income = (A + B * tile.dev * tile.manpower / 10 * tile.stability / 10) * (1 + bonus) * river
    if tile.occupied_by is not None:
        return 0
    return income


def dev_cost(tile: Tile, cfg: dict) -> float:
    cost = cfg["economy"]["dev_cost_d0"] + cfg["economy"]["dev_cost_d1"] * tile.dev
    return cost


def develop(tile: Tile, nation: Nation, cfg: dict) -> bool:
    # TODO(직접 작성)
    cost = dev_cost(tile, cfg)
    if tile.owner == nation.id and tile.occupied_by is None and tile.dev < cfg["tile"]["dev_max"] and nation.treasury >= cost:
        tile.dev = tile.dev + 1
        nation.treasury = nation.treasury - cost
        return True
    return False


def stabilize(tile: Tile, nation: Nation, cfg: dict) -> bool:
    cost = cfg["economy"]["stabilize_cost"]
    if tile.owner == nation.id and tile.occupied_by is None and tile.stability < cfg["tile"]["stability_max"] and nation.treasury >= cost:
        tile.stability = min(cfg["tile"]["stability_max"], tile.stability + 1)
        nation.treasury = nation.treasury - cost
        return True
    return False


def expand(state: GameState, tile: Tile, nation: Nation) -> bool:
    if tile.owner is None:
        for r, c in neighbors(tile.r, tile.c, state.rows, state.cols):
            nb = state.tile_at(r, c)
            if nb.owner == nation.id:
                if nation.treasury >= state.cfg["economy"]["expand_cost"]:
                    tile.owner = nation.id
                    tile.core = nation.id
                    tile.core_progress = 0
                    nation.treasury = nation.treasury - state.cfg["economy"]["expand_cost"]
                    return True
    return False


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

    for t in state.tiles_of(nation.id):
        t.stability = max(state.cfg["tile"]["stability_min"], t.stability - state.cfg["economy"]["bankrupt_stability_drop"])
    return True


def national_power(state: GameState, nation_id: int) -> float:
    total = 0
    for t in state.tiles_of(nation_id):
        if t.core == nation_id:
            total = total + t.dev
        else:
            total = total + t.dev * state.cfg["power"]["noncore_weight"]
    return total
