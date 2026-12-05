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
    last_declare_turn: int = -1    # 선포는 턴당 1회
    origin: str = "initial"        # initial / rebel / revived
    parent: int | None = None      # 반란으로 생긴 나라라면 원래 나라
    exhaustion: float = 0.0        # 전쟁 피로도: 전쟁 중 쌓이고 평화 때 줄어든다. 전쟁 중 안정도를 깎는다


ATTACK = "attack"
DEFEND = "defend"


@dataclass
class Army:
    id: int
    owner: int
    location: int                                   # 현재 위치 타일 id
    composition: dict[int, float] = field(default_factory=dict)   # 출신 타일 id → 병력
    front: int | None = None                        # 배치된 전선 (상대 국가 id)
    dest: int | None = None                         # 이동 목적지 타일 id
    transit: int = 0                                # 도착까지 남은 턴 (0이면 전선에 있음)
    stance: str = ATTACK
    recruiting: bool = False
    recruit_center: int | None = None
    recruit_radius: int = 0

    @property
    def size(self) -> float:
        return sum(self.composition.values())


@dataclass
class War:
    id: int
    attacker: int
    defender: int
    start_turn: int
    is_rebellion: bool = False
    rebel_core: int | None = None                   # 반란 땅의 코어 국가 (성공 시 행선지 판단)
    casualties: dict[int, float] = field(default_factory=dict)   # 국가 id → 누적 사상자
    end_turn: int | None = None
    result: str | None = None                       # "attacker" / "defender" / "white"

    @property
    def active(self) -> bool:
        return self.end_turn is None

    def other(self, nation_id: int) -> int:
        return self.defender if nation_id == self.attacker else self.attacker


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
    armies: dict[int, Army] = field(default_factory=dict)
    next_army_id: int = 0
    wars: dict[int, War] = field(default_factory=dict)  # 끝난 전쟁도 기록으로 남김
    next_war_id: int = 0
    truces: dict[tuple[int, int], int] = field(default_factory=dict)  # (작은 id, 큰 id) → 휴전 종료 턴
    trades: set[frozenset] = field(default_factory=set)               # 교역 중인 쌍
    spies: dict[tuple[int, int], float] = field(default_factory=dict) # (보낸 나라, 대상) → 쌓인 정확도
    cooldowns: dict[tuple, int] = field(default_factory=dict)         # (종류, 제안자, 대상) → 재제안 가능 턴
    events: list[dict] = field(default_factory=list)                  # DB에 기록할 사건

    def log(self, type: str, a: int | None = None, b: int | None = None,
            tile: int | None = None, **detail) -> None:
        self.events.append({"turn": self.turn, "type": type, "a": a, "b": b,
                            "tile": tile, "detail": detail})

    def tid(self, r: int, c: int) -> int:
        return r * self.cols + c

    def tile_at(self, r: int, c: int) -> Tile:
        return self.tiles[self.tid(r, c)]

    def tiles_of(self, nation_id: int) -> list[Tile]:
        return [t for t in self.tiles if t.owner == nation_id]
