"""게임 상태 데이터: 타일, 군주, 국가, 전체 상태."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

PLAIN = "plain"
RIVER = "river"


@dataclass
class Tile:
    id: int
    r: int
    c: int
    terrain: str = PLAIN
    owner: int | None = None
    core: int | None = None
    dev: int = 1
    manpower_max: int = 10
    manpower: float = 10.0          # 집에 남아 있는 인력
    drafted: float = 0.0            # 군대에 나가 있는 인력 (해산 전까지 회복 안 됨)
    stability: float = 7.0
    core_progress: float = 0.0
    occupied_by: int | None = None

    @property
    def pos(self) -> tuple[int, int]:
        return (self.r, self.c)

    @property
    def is_core(self) -> bool:
        return self.owner is not None and self.core == self.owner


@dataclass
class Ruler:
    id: int
    nation_id: int
    start_turn: int
    end_turn: int                  # 이 턴이 되면 승계
    admin_tier: int                # 0~4 (암군~명군)
    war_tier: int
    admin_mod: float               # 예: +0.15
    war_mod: float


@dataclass
class Nation:
    id: int
    name: str
    capital: int                   # 수도 타일 id
    treasury: float = 0.0
    momentum: float = 0.0
    ruler: Ruler | None = None
    alive: bool = True
    founded_turn: int = 0
    destroyed_turn: int | None = None


@dataclass
class GameState:
    rows: int
    cols: int
    tiles: list[Tile]
    nations: dict[int, Nation]
    cfg: dict
    seed: int
    rng: random.Random
    turn: int = 0
    next_ruler_id: int = 0
    rulers: list[Ruler] = field(default_factory=list)   # 역대 군주 전체

    def tid(self, r: int, c: int) -> int:
        return r * self.cols + c

    def tile_at(self, r: int, c: int) -> Tile:
        return self.tiles[self.tid(r, c)]

    def tiles_of(self, nation_id: int) -> list[Tile]:
        return [t for t in self.tiles if t.owner == nation_id]
