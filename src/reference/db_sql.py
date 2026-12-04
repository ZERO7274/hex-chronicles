"""[AI 참고 구현] 기록 계층의 SQL (스키마 정의, 기록용 INSERT).

src/db_sql.py(직접 작성할 파일)와 같은 SQL을 같은 동작으로 작성한 버전이다.
어느 쪽을 쓸지는 config/default.toml의 [impl] db_sql 로 정한다.
"""

# ---------------------------------------------------------------- 스키마

CREATE_GAMES = """
CREATE TABLE IF NOT EXISTS games (
    game_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    seed        INTEGER NOT NULL,
    ai_setup    TEXT,
    rows        INTEGER NOT NULL,
    cols        INTEGER NOT NULL,
    turns       INTEGER,
    config_json TEXT NOT NULL,
    created_at  TEXT NOT NULL
)"""

CREATE_NATIONS = """
CREATE TABLE IF NOT EXISTS nations (
    game_id        INTEGER NOT NULL REFERENCES games(game_id),
    nation_id      INTEGER NOT NULL,
    name           TEXT NOT NULL,
    origin         TEXT NOT NULL,
    parent_nation  INTEGER,
    founded_turn   INTEGER NOT NULL,
    destroyed_turn INTEGER,
    PRIMARY KEY (game_id, nation_id)
)"""

CREATE_RULERS = """
CREATE TABLE IF NOT EXISTS rulers (
    game_id     INTEGER NOT NULL,
    ruler_id    INTEGER NOT NULL,
    nation_id   INTEGER NOT NULL,
    start_turn  INTEGER NOT NULL,
    end_turn    INTEGER,
    admin_tier  INTEGER NOT NULL,
    war_tier    INTEGER NOT NULL,
    admin_mod   REAL NOT NULL,
    war_mod     REAL NOT NULL,
    PRIMARY KEY (game_id, ruler_id),
    FOREIGN KEY (game_id, nation_id) REFERENCES nations(game_id, nation_id)
)"""

CREATE_TILES = """
CREATE TABLE IF NOT EXISTS tiles (
    game_id  INTEGER NOT NULL REFERENCES games(game_id),
    tile_id  INTEGER NOT NULL,
    r        INTEGER NOT NULL,
    c        INTEGER NOT NULL,
    terrain  TEXT NOT NULL,
    PRIMARY KEY (game_id, tile_id)
)"""

CREATE_TILE_SNAPSHOTS = """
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
)"""

CREATE_NATION_TURNS = """
CREATE TABLE IF NOT EXISTS nation_turns (
    game_id       INTEGER NOT NULL,
    turn          INTEGER NOT NULL,
    nation_id     INTEGER NOT NULL,
    tiles         INTEGER NOT NULL,
    power         REAL NOT NULL,
    power_share   REAL NOT NULL,
    treasury      REAL NOT NULL,
    avg_stability REAL,
    momentum      REAL NOT NULL,
    army          REAL NOT NULL,
    PRIMARY KEY (game_id, turn, nation_id),
    FOREIGN KEY (game_id, nation_id) REFERENCES nations(game_id, nation_id)
)"""

CREATE_WARS = """
CREATE TABLE IF NOT EXISTS wars (
    game_id      INTEGER NOT NULL REFERENCES games(game_id),
    war_id       INTEGER NOT NULL,
    attacker     INTEGER NOT NULL,
    defender     INTEGER NOT NULL,
    is_rebellion INTEGER NOT NULL,
    start_turn   INTEGER NOT NULL,
    end_turn     INTEGER,
    result       TEXT,
    casualties_attacker REAL NOT NULL,
    casualties_defender REAL NOT NULL,
    PRIMARY KEY (game_id, war_id),
    FOREIGN KEY (game_id, attacker) REFERENCES nations(game_id, nation_id),
    FOREIGN KEY (game_id, defender) REFERENCES nations(game_id, nation_id)
)"""

CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS events (
    game_id   INTEGER NOT NULL REFERENCES games(game_id),
    event_id  INTEGER NOT NULL,
    turn      INTEGER NOT NULL,
    type      TEXT NOT NULL,
    nation_a  INTEGER,
    nation_b  INTEGER,
    tile_id   INTEGER,
    detail    TEXT,
    PRIMARY KEY (game_id, event_id)
)"""

CREATE_EVO_INDIVIDUALS = """
CREATE TABLE IF NOT EXISTS evo_individuals (
    run_id        TEXT NOT NULL,
    generation    INTEGER NOT NULL,
    individual_id INTEGER NOT NULL,
    weights_json  TEXT NOT NULL,
    fitness       REAL,
    PRIMARY KEY (run_id, generation, individual_id)
)"""

CREATE_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_nation_turns_nation ON nation_turns(game_id, nation_id, turn);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(game_id, type, turn);
CREATE INDEX IF NOT EXISTS idx_rulers_nation ON rulers(game_id, nation_id);
"""

# ---------------------------------------------------------------- 기록

INSERT_GAME = """
INSERT INTO games (seed, ai_setup, rows, cols, turns, config_json, created_at)
VALUES (:seed, :ai_setup, :rows, :cols, NULL, :config_json, :created_at)"""

FINISH_GAME = """
UPDATE games SET turns = :turns WHERE game_id = :game_id"""

INSERT_TILE = """
INSERT INTO tiles (game_id, tile_id, r, c, terrain)
VALUES (:game_id, :tile_id, :r, :c, :terrain)"""

UPSERT_NATION = """
INSERT OR REPLACE INTO nations (game_id, nation_id, name, origin, parent_nation, founded_turn, destroyed_turn)
VALUES (:game_id, :nation_id, :name, :origin, :parent_nation, :founded_turn, :destroyed_turn)"""

UPSERT_RULER = """
INSERT OR REPLACE INTO rulers (game_id, ruler_id, nation_id, start_turn, end_turn,
                               admin_tier, war_tier, admin_mod, war_mod)
VALUES (:game_id, :ruler_id, :nation_id, :start_turn, :end_turn,
        :admin_tier, :war_tier, :admin_mod, :war_mod)"""

UPSERT_WAR = """
INSERT OR REPLACE INTO wars (game_id, war_id, attacker, defender, is_rebellion, start_turn, end_turn,
                             result, casualties_attacker, casualties_defender)
VALUES (:game_id, :war_id, :attacker, :defender, :is_rebellion, :start_turn, :end_turn,
        :result, :casualties_attacker, :casualties_defender)"""

INSERT_EVENT = """
INSERT INTO events (game_id, event_id, turn, type, nation_a, nation_b, tile_id, detail)
VALUES (:game_id, :event_id, :turn, :type, :nation_a, :nation_b, :tile_id, :detail)"""

UPSERT_SNAPSHOT = """
INSERT OR REPLACE INTO tile_snapshots (game_id, turn, tile_id, owner, core, dev, stability, occupied_by)
VALUES (:game_id, :turn, :tile_id, :owner, :core, :dev, :stability, :occupied_by)"""

UPSERT_NATION_TURN = """
INSERT OR REPLACE INTO nation_turns (game_id, turn, nation_id, tiles, power, power_share,
                                     treasury, avg_stability, momentum, army)
VALUES (:game_id, :turn, :nation_id, :tiles, :power, :power_share,
        :treasury, :avg_stability, :momentum, :army)"""


UPSERT_EVO_INDIVIDUAL = """
INSERT OR REPLACE INTO evo_individuals (run_id, generation, individual_id, weights_json, fitness)
VALUES (:run_id, :generation, :individual_id, :weights_json, :fitness)"""
