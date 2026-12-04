"""src/db_sql.py 의 스키마(CREATE TABLE, CREATE INDEX)를 확인한다.

열 이름·순서·타입·NOT NULL·기본키·외래키·인덱스가 설명대로인지 SQLite에 직접 물어본다.
INSERT 문은 tests/test_db.py 가 실제 게임을 기록하며 확인한다.
"""
import sqlite3

import pytest

import db_sql as sql

# 테이블 → [(열, 타입, NOT NULL)],  기본키 열 순서,  외래키 [(내 열들, 참조 테이블, 참조 열들)]
SPEC = {
    "games": ([("game_id", "INTEGER", 0), ("seed", "INTEGER", 1), ("ai_setup", "TEXT", 0),
               ("rows", "INTEGER", 1), ("cols", "INTEGER", 1), ("turns", "INTEGER", 0),
               ("config_json", "TEXT", 1), ("created_at", "TEXT", 1)],
              ["game_id"], []),
    "nations": ([("game_id", "INTEGER", 1), ("nation_id", "INTEGER", 1), ("name", "TEXT", 1),
                 ("origin", "TEXT", 1), ("parent_nation", "INTEGER", 0), ("founded_turn", "INTEGER", 1),
                 ("destroyed_turn", "INTEGER", 0)],
                ["game_id", "nation_id"], [(("game_id",), "games", ("game_id",))]),
    "rulers": ([("game_id", "INTEGER", 1), ("ruler_id", "INTEGER", 1), ("nation_id", "INTEGER", 1),
                ("start_turn", "INTEGER", 1), ("end_turn", "INTEGER", 0), ("admin_tier", "INTEGER", 1),
                ("war_tier", "INTEGER", 1), ("admin_mod", "REAL", 1), ("war_mod", "REAL", 1)],
               ["game_id", "ruler_id"], [(("game_id", "nation_id"), "nations", ("game_id", "nation_id"))]),
    "tiles": ([("game_id", "INTEGER", 1), ("tile_id", "INTEGER", 1), ("r", "INTEGER", 1),
               ("c", "INTEGER", 1), ("terrain", "TEXT", 1)],
              ["game_id", "tile_id"], [(("game_id",), "games", ("game_id",))]),
    "tile_snapshots": ([("game_id", "INTEGER", 1), ("turn", "INTEGER", 1), ("tile_id", "INTEGER", 1),
                        ("owner", "INTEGER", 0), ("core", "INTEGER", 0), ("dev", "INTEGER", 1),
                        ("stability", "REAL", 1), ("occupied_by", "INTEGER", 0)],
                       ["game_id", "turn", "tile_id"], [(("game_id", "tile_id"), "tiles", ("game_id", "tile_id"))]),
    "nation_turns": ([("game_id", "INTEGER", 1), ("turn", "INTEGER", 1), ("nation_id", "INTEGER", 1),
                      ("tiles", "INTEGER", 1), ("power", "REAL", 1), ("power_share", "REAL", 1),
                      ("treasury", "REAL", 1), ("avg_stability", "REAL", 0), ("momentum", "REAL", 1),
                      ("army", "REAL", 1)],
                     ["game_id", "turn", "nation_id"],
                     [(("game_id", "nation_id"), "nations", ("game_id", "nation_id"))]),
    "wars": ([("game_id", "INTEGER", 1), ("war_id", "INTEGER", 1), ("attacker", "INTEGER", 1),
              ("defender", "INTEGER", 1), ("is_rebellion", "INTEGER", 1), ("start_turn", "INTEGER", 1),
              ("end_turn", "INTEGER", 0), ("result", "TEXT", 0), ("casualties_attacker", "REAL", 1),
              ("casualties_defender", "REAL", 1)],
             ["game_id", "war_id"],
             [(("game_id",), "games", ("game_id",)),
              (("game_id", "attacker"), "nations", ("game_id", "nation_id")),
              (("game_id", "defender"), "nations", ("game_id", "nation_id"))]),
    "events": ([("game_id", "INTEGER", 1), ("event_id", "INTEGER", 1), ("turn", "INTEGER", 1),
                ("type", "TEXT", 1), ("nation_a", "INTEGER", 0), ("nation_b", "INTEGER", 0),
                ("tile_id", "INTEGER", 0), ("detail", "TEXT", 0)],
               ["game_id", "event_id"], [(("game_id",), "games", ("game_id",))]),
    "evo_individuals": ([("run_id", "TEXT", 1), ("generation", "INTEGER", 1), ("individual_id", "INTEGER", 1),
                         ("weights_json", "TEXT", 1), ("fitness", "REAL", 0)],
                        ["run_id", "generation", "individual_id"], []),
}

INDEXES = {
    "idx_nation_turns_nation": ("nation_turns", ["game_id", "nation_id", "turn"]),
    "idx_events_type": ("events", ["game_id", "type", "turn"]),
    "idx_rulers_nation": ("rulers", ["game_id", "nation_id"]),
}

CREATES = {
    "games": "CREATE_GAMES", "nations": "CREATE_NATIONS", "rulers": "CREATE_RULERS",
    "tiles": "CREATE_TILES", "tile_snapshots": "CREATE_TILE_SNAPSHOTS",
    "nation_turns": "CREATE_NATION_TURNS", "wars": "CREATE_WARS", "events": "CREATE_EVENTS",
    "evo_individuals": "CREATE_EVO_INDIVIDUALS",
}


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    yield c
    c.close()


def foreign_keys(conn, table):
    groups = {}
    for fid, _seq, ref, frm, to, *_ in conn.execute(f"PRAGMA foreign_key_list({table})"):
        g = groups.setdefault(fid, ([], ref, []))
        g[0].append(frm)
        g[2].append(to)
    return sorted((tuple(a), r, tuple(b)) for a, r, b in groups.values())


@pytest.mark.parametrize("table", list(SPEC))
def test_create_table(conn, table):
    statement = getattr(sql, CREATES[table])
    assert "TODO" not in statement, f"{CREATES[table]} 를 아직 작성하지 않았습니다"
    conn.execute(statement)
    conn.execute(statement)                                  # IF NOT EXISTS: 두 번 실행해도 오류 없음
    columns, pk, fks = SPEC[table]
    info = conn.execute(f"PRAGMA table_info({table})").fetchall()   # (cid, name, type, notnull, default, pk)
    assert [(c[1], c[2].upper(), c[3]) for c in info] == columns
    assert [c[1] for c in sorted((c for c in info if c[5]), key=lambda c: c[5])] == pk
    assert foreign_keys(conn, table) == sorted(fks)


def test_games_id_autoincrement(conn):
    assert "TODO" not in sql.CREATE_GAMES
    conn.execute(sql.CREATE_GAMES)
    conn.execute("INSERT INTO games (seed, rows, cols, config_json, created_at) VALUES (1, 1, 1, '{}', 'x')")
    conn.execute("INSERT INTO games (seed, rows, cols, config_json, created_at) VALUES (2, 1, 1, '{}', 'x')")
    assert [r[0] for r in conn.execute("SELECT game_id FROM games")] == [1, 2]
    assert "AUTOINCREMENT" in sql.CREATE_GAMES.upper()


def test_indexes(conn):
    assert "TODO" not in sql.CREATE_INDEXES
    for statement in (sql.CREATE_NATION_TURNS, sql.CREATE_EVENTS, sql.CREATE_RULERS,
                      sql.CREATE_NATIONS, sql.CREATE_GAMES):
        conn.execute(statement)
    conn.executescript(sql.CREATE_INDEXES)
    conn.executescript(sql.CREATE_INDEXES)                   # IF NOT EXISTS
    for name, (table, cols) in INDEXES.items():
        got = [r[2] for r in conn.execute(f"PRAGMA index_info({name})")]
        assert got == cols, f"{name} 의 열이 다릅니다"
        assert name in [r[1] for r in conn.execute(f"PRAGMA index_list({table})")]


def test_foreign_key_is_enforced(conn):
    """외래키가 실제로 지켜지는지: 없는 나라를 공격자로 넣으면 거부되어야 한다."""
    for name in ("CREATE_GAMES", "CREATE_NATIONS", "CREATE_WARS"):
        assert "TODO" not in getattr(sql, name)
        conn.execute(getattr(sql, name))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("INSERT INTO games (seed, rows, cols, config_json, created_at) VALUES (1, 1, 1, '{}', 'x')")
    conn.execute("INSERT INTO nations VALUES (1, 0, 'A', 'initial', NULL, 0, NULL)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO wars VALUES (1, 0, 0, 99, 0, 0, NULL, NULL, 0, 0)")
