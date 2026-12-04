"""SQLite 기록 계층: 시뮬레이션 상태를 DB에 기록하는 파이썬 연결 코드.  SPEC.md 15절.

SQL 문(CREATE, INSERT)은 전부 db_sql 모듈에 있다. 이 파일은 "언제, 어떤 값을" 넣을지만 정한다.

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

import db_sql as sql
from economy import national_power
from state import GameState

TABLES = [sql.CREATE_GAMES, sql.CREATE_NATIONS, sql.CREATE_RULERS, sql.CREATE_TILES,
          sql.CREATE_TILE_SNAPSHOTS, sql.CREATE_NATION_TURNS, sql.CREATE_WARS, sql.CREATE_EVENTS,
          sql.CREATE_EVO_INDIVIDUALS]


def _check(statement: str) -> str:
    if "TODO" in statement:
        raise NotImplementedError("src/db_sql.py 에 아직 작성되지 않은 SQL이 있습니다. "
                                  "config/default.toml 의 [impl] db_sql 을 확인하세요.")
    return statement


def connect(path: str | Path, create_indexes: bool = True) -> sqlite3.Connection:
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA foreign_keys = ON")
    for create in TABLES:
        conn.execute(_check(create))
    if create_indexes:
        conn.executescript(_check(sql.CREATE_INDEXES))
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

    def _many(self, statement: str, rows: list[dict]) -> None:
        if rows:
            self.conn.executemany(_check(statement), rows)

    # ------------------------------------------------------------ 내부

    def _sync_nations(self, s: GameState) -> None:
        self._many(sql.UPSERT_NATION, [
            {"game_id": self.game_id, "nation_id": n.id, "name": n.name, "origin": n.origin,
             "parent_nation": n.parent, "founded_turn": n.founded_turn, "destroyed_turn": n.destroyed_turn}
            for n in s.nations.values()])

    def _sync_rulers(self, s: GameState) -> None:
        current = {n.ruler.id for n in s.nations.values() if n.ruler is not None and n.alive}
        for r in s.rulers:
            if r.id not in current and r.id not in self._ruler_end:
                self._ruler_end[r.id] = s.turn
        self._many(sql.UPSERT_RULER, [
            {"game_id": self.game_id, "ruler_id": r.id, "nation_id": r.nation_id, "start_turn": r.start_turn,
             "end_turn": self._ruler_end.get(r.id), "admin_tier": r.admin_tier, "war_tier": r.war_tier,
             "admin_mod": r.admin_mod, "war_mod": r.war_mod}
            for r in s.rulers])

    def _sync_wars(self, s: GameState) -> None:
        self._many(sql.UPSERT_WAR, [
            {"game_id": self.game_id, "war_id": w.id, "attacker": w.attacker, "defender": w.defender,
             "is_rebellion": int(w.is_rebellion), "start_turn": w.start_turn, "end_turn": w.end_turn,
             "result": w.result, "casualties_attacker": w.casualties.get(w.attacker, 0.0),
             "casualties_defender": w.casualties.get(w.defender, 0.0)}
            for w in s.wars.values()])

    def _flush_events(self, s: GameState) -> None:
        new = s.events[self._event_pos:]
        self._many(sql.INSERT_EVENT, [
            {"game_id": self.game_id, "event_id": self._event_pos + i, "turn": e["turn"], "type": e["type"],
             "nation_a": e["a"], "nation_b": e["b"], "tile_id": e["tile"],
             "detail": json.dumps(e["detail"], ensure_ascii=False)}
            for i, e in enumerate(new)])
        self._event_pos = len(s.events)

    def _snapshot(self, s: GameState) -> None:
        self._many(sql.UPSERT_SNAPSHOT, [
            {"game_id": self.game_id, "turn": s.turn, "tile_id": t.id, "owner": t.owner, "core": t.core,
             "dev": t.dev, "stability": t.stability, "occupied_by": t.occupied_by}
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
            rows.append({"game_id": self.game_id, "turn": s.turn, "nation_id": n.id, "tiles": len(own),
                         "power": power[n.id], "power_share": power[n.id] / total, "treasury": n.treasury,
                         "avg_stability": sum(t.stability for t in own) / len(own) if own else None,
                         "momentum": n.momentum, "army": army[n.id]})
        self._many(sql.UPSERT_NATION_TURN, rows)

    # ------------------------------------------------------------ 공개

    def start_game(self, s: GameState, ai_setup: str = "") -> int:
        cur = self.conn.execute(_check(sql.INSERT_GAME), {
            "seed": s.seed, "ai_setup": ai_setup, "rows": s.rows, "cols": s.cols,
            "config_json": json.dumps(s.cfg, ensure_ascii=False),
            "created_at": datetime.now().isoformat(timespec="seconds")})
        self.game_id = cur.lastrowid
        self._many(sql.INSERT_TILE, [
            {"game_id": self.game_id, "tile_id": t.id, "r": t.r, "c": t.c, "terrain": t.terrain}
            for t in s.tiles])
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
        self.conn.execute(_check(sql.FINISH_GAME), {"turns": s.turn, "game_id": self.game_id})
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
