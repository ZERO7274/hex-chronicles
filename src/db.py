"""SQLite 기록 계층.  SPEC.md 15절.

사용법:
    rec = Recorder("runs/game.db")
    rec.start_game(state, ai_setup="random")
    for 매 턴:  ... ; rec.record_turn(state)
    rec.finish(state)

- 턴마다 nation_turns, 새 사건(events), 바뀐 국가·군주·전쟁을 기록한다.
- 타일 스냅샷은 snapshot_every 턴마다 (기본 4턴 = 1년).
- detail=False이면 games·nations·rulers·wars만 기록한다 (진화 학습용, 빠름).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from economy import national_power
from state import GameState

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    game_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    seed        INTEGER NOT NULL,
    ai_setup    TEXT,
    rows        INTEGER NOT NULL,
    cols        INTEGER NOT NULL,
    turns       INTEGER,                 -- 실제 진행한 턴 수 (finish에서 채움)
    config_json TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nations (
    game_id        INTEGER NOT NULL REFERENCES games(game_id),
    nation_id      INTEGER NOT NULL,
    name           TEXT NOT NULL,
    origin         TEXT NOT NULL,        -- initial / rebel / revived
    parent_nation  INTEGER,
    founded_turn   INTEGER NOT NULL,
    destroyed_turn INTEGER,
    PRIMARY KEY (game_id, nation_id)
);
CREATE TABLE IF NOT EXISTS rulers (
    game_id     INTEGER NOT NULL,
    ruler_id    INTEGER NOT NULL,
    nation_id   INTEGER NOT NULL,
    start_turn  INTEGER NOT NULL,
    end_turn    INTEGER,                 -- 실제로 물러난 턴 (재위 중이면 NULL)
    admin_tier  INTEGER NOT NULL,        -- 0 암군 ~ 4 명군
    war_tier    INTEGER NOT NULL,
    admin_mod   REAL NOT NULL,
    war_mod     REAL NOT NULL,
    PRIMARY KEY (game_id, ruler_id),
    FOREIGN KEY (game_id, nation_id) REFERENCES nations(game_id, nation_id)
);
CREATE TABLE IF NOT EXISTS tiles (
    game_id  INTEGER NOT NULL REFERENCES games(game_id),
    tile_id  INTEGER NOT NULL,
    r        INTEGER NOT NULL,
    c        INTEGER NOT NULL,
    terrain  TEXT NOT NULL,
    PRIMARY KEY (game_id, tile_id)
);
CREATE TABLE IF NOT EXISTS tile_snapshots (
    game_id     INTEGER NOT NULL,
    turn        INTEGER NOT NULL,
    tile_id     INTEGER NOT NULL,
    owner       INTEGER,
    core        INTEGER,
    dev         INTEGER NOT NULL,
    stability   REAL NOT NULL,
    occupied_by INTEGER,
    PRIMARY KEY (game_id, turn, tile_id),
    FOREIGN KEY (game_id, tile_id) REFERENCES tiles(game_id, tile_id)
);
CREATE TABLE IF NOT EXISTS nation_turns (
    game_id       INTEGER NOT NULL,
    turn          INTEGER NOT NULL,
    nation_id     INTEGER NOT NULL,
    tiles         INTEGER NOT NULL,
    power         REAL NOT NULL,         -- Σ dev × (코어 1 / 비코어 α)
    power_share   REAL NOT NULL,         -- 전체 국력 중 비중
    treasury      REAL NOT NULL,
    avg_stability REAL,
    momentum      REAL NOT NULL,
    army          REAL NOT NULL,
    PRIMARY KEY (game_id, turn, nation_id),
    FOREIGN KEY (game_id, nation_id) REFERENCES nations(game_id, nation_id)
);
CREATE TABLE IF NOT EXISTS wars (
    game_id      INTEGER NOT NULL REFERENCES games(game_id),
    war_id       INTEGER NOT NULL,
    attacker     INTEGER NOT NULL,
    defender     INTEGER NOT NULL,
    is_rebellion INTEGER NOT NULL,
    start_turn   INTEGER NOT NULL,
    end_turn     INTEGER,
    result       TEXT,                   -- attacker / defender / white / destroyed
    casualties_attacker REAL NOT NULL,
    casualties_defender REAL NOT NULL,
    PRIMARY KEY (game_id, war_id),
    FOREIGN KEY (game_id, attacker) REFERENCES nations(game_id, nation_id),
    FOREIGN KEY (game_id, defender) REFERENCES nations(game_id, nation_id)
);
CREATE TABLE IF NOT EXISTS events (
    game_id   INTEGER NOT NULL REFERENCES games(game_id),
    event_id  INTEGER NOT NULL,
    turn      INTEGER NOT NULL,
    type      TEXT NOT NULL,             -- war / peace / occupy / cede / rebellion / destroyed / succession ...
    nation_a  INTEGER,
    nation_b  INTEGER,
    tile_id   INTEGER,
    detail    TEXT,                      -- JSON
    PRIMARY KEY (game_id, event_id)
);
CREATE TABLE IF NOT EXISTS evo_individuals (
    run_id        TEXT NOT NULL,
    generation    INTEGER NOT NULL,
    individual_id INTEGER NOT NULL,
    weights_json  TEXT NOT NULL,
    fitness       REAL,
    PRIMARY KEY (run_id, generation, individual_id)
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_nation_turns_nation ON nation_turns(game_id, nation_id, turn);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(game_id, type, turn);
CREATE INDEX IF NOT EXISTS idx_rulers_nation ON rulers(game_id, nation_id);
"""


def connect(path: str | Path, create_indexes: bool = True) -> sqlite3.Connection:
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    if create_indexes:
        conn.executescript(INDEXES)
    return conn


class Recorder:
    def __init__(self, path: str | Path = ":memory:", snapshot_every: int = 4,
                 detail: bool = True, create_indexes: bool = True):
        self.conn = connect(path, create_indexes)
        self.snapshot_every = snapshot_every
        self.detail = detail
        self.game_id: int | None = None
        self._event_pos = 0
        self._ruler_end: dict[int, int] = {}     # 물러난 군주 id → 턴

    # ------------------------------------------------------------ 내부

    def _sync_nations(self, s: GameState) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO nations VALUES (?,?,?,?,?,?,?)",
            [(self.game_id, n.id, n.name, n.origin, n.parent, n.founded_turn, n.destroyed_turn)
             for n in s.nations.values()])

    def _sync_rulers(self, s: GameState) -> None:
        current = {n.ruler.id for n in s.nations.values() if n.ruler is not None and n.alive}
        for r in s.rulers:
            if r.id not in current and r.id not in self._ruler_end:
                self._ruler_end[r.id] = s.turn
        self.conn.executemany(
            "INSERT OR REPLACE INTO rulers VALUES (?,?,?,?,?,?,?,?,?)",
            [(self.game_id, r.id, r.nation_id, r.start_turn, self._ruler_end.get(r.id),
              r.admin_tier, r.war_tier, r.admin_mod, r.war_mod) for r in s.rulers])

    def _sync_wars(self, s: GameState) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO wars VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(self.game_id, w.id, w.attacker, w.defender, int(w.is_rebellion), w.start_turn,
              w.end_turn, w.result, w.casualties.get(w.attacker, 0.0), w.casualties.get(w.defender, 0.0))
             for w in s.wars.values()])

    def _flush_events(self, s: GameState) -> None:
        new = s.events[self._event_pos:]
        self.conn.executemany(
            "INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
            [(self.game_id, self._event_pos + i, e["turn"], e["type"], e["a"], e["b"], e["tile"],
              json.dumps(e["detail"], ensure_ascii=False)) for i, e in enumerate(new)])
        self._event_pos = len(s.events)

    def _snapshot(self, s: GameState) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO tile_snapshots VALUES (?,?,?,?,?,?,?,?)",
            [(self.game_id, s.turn, t.id, t.owner, t.core, t.dev, t.stability, t.occupied_by)
             for t in s.tiles])

    def _nation_turns(self, s: GameState) -> None:
        alive = [n for n in s.nations.values() if n.alive]
        power = {n.id: national_power(s, n.id) for n in alive}
        total = sum(power.values()) or 1.0
        army = {n.id: 0.0 for n in alive}
        for a in s.armies.values():
            if a.owner in army:
                army[a.owner] += a.size
        rows = []
        for n in alive:
            own = s.tiles_of(n.id)
            avg_stab = sum(t.stability for t in own) / len(own) if own else None
            rows.append((self.game_id, s.turn, n.id, len(own), power[n.id], power[n.id] / total,
                         n.treasury, avg_stab, n.momentum, army[n.id]))
        self.conn.executemany("INSERT OR REPLACE INTO nation_turns VALUES (?,?,?,?,?,?,?,?,?,?)", rows)

    # ------------------------------------------------------------ 공개

    def start_game(self, s: GameState, ai_setup: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO games (seed, ai_setup, rows, cols, turns, config_json, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (s.seed, ai_setup, s.rows, s.cols, None, json.dumps(s.cfg, ensure_ascii=False),
             datetime.now().isoformat(timespec="seconds")))
        self.game_id = cur.lastrowid
        self.conn.executemany("INSERT INTO tiles VALUES (?,?,?,?,?)",
                              [(self.game_id, t.id, t.r, t.c, t.terrain) for t in s.tiles])
        self._event_pos = len(s.events)
        self._sync_nations(s)
        self._sync_rulers(s)
        if self.detail:
            self._snapshot(s)
            self._nation_turns(s)
        self.conn.commit()
        return self.game_id

    def record_turn(self, s: GameState) -> None:
        self._sync_nations(s)       # 반란·부활로 새 나라가 생길 수 있으므로 먼저
        self._sync_rulers(s)
        self._sync_wars(s)
        if self.detail:
            self._flush_events(s)
            self._nation_turns(s)
            if s.turn % self.snapshot_every == 0:
                self._snapshot(s)
        if s.turn % 50 == 0:
            self.conn.commit()

    def finish(self, s: GameState) -> None:
        self.record_turn(s)
        if self.detail and s.turn % self.snapshot_every != 0:
            self._snapshot(s)
        self.conn.execute("UPDATE games SET turns = ? WHERE game_id = ?", (s.turn, self.game_id))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
