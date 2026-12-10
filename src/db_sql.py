"""기록 계층의 SQL: 스키마 정의(CREATE)와 기록(INSERT).  ✍️ 직접 작성 모듈 (데이터베이스 과목)

이 파일의 SQL을 src/db.py(파이썬 연결 코드)가 실행한다.
- ① 스키마: CREATE TABLE 9개 + CREATE INDEX 3개.  열 이름·순서·키를 설명 그대로 맞춘다.
- ② 기록:   INSERT/UPDATE 9개.  값은 이름 있는 매개변수(:game_id 등)로 받는다.

테스트:
  python -m pytest tests/test_db_sql.py      (스키마: 열, 기본키, 외래키, 인덱스 확인)
  python -m pytest tests/test_db.py          (기록: 실제로 게임을 기록해 보고 확인)
이 파일로 실행하려면 config/default.toml 의 [impl] db_sql = "mine" 으로 바꾼다.

표기:  INTEGER / REAL / TEXT 는 열 타입,  NN = NOT NULL,  PK = 기본키,  FK = 외래키
모든 CREATE 문에는 IF NOT EXISTS 를 붙인다 (같은 DB 파일에 여러 게임을 이어서 기록하므로).
"""

# ================================================================ ① 스키마

# 게임 한 판.
#   game_id INTEGER  PK, 자동 증가 (AUTOINCREMENT)
#   seed INTEGER NN,  ai_setup TEXT,  rows INTEGER NN,  cols INTEGER NN,
#   turns INTEGER (끝난 뒤 채움),  config_json TEXT NN,  created_at TEXT NN
# 번호 중복되면 학습에 문제 생겨서 AUTOINCREMENT 사용. 보고서용.
CREATE_GAMES = """
CREATE TABLE IF NOT EXISTS games
(
  game_id INTEGER PRIMARY KEY AUTOINCREMENT,
  seed INTEGER NOT NULL,
  ai_setup TEXT,
  rows INTEGER NOT NULL,
  cols INTEGER NOT NULL,
  turns INTEGER,
  config_json TEXT NOT NULL,
  created_at TEXT NOT NULL
)
"""

# 나라.  PK (game_id, nation_id).  game_id는 games(game_id) 참조
#   game_id INTEGER NN,  nation_id INTEGER NN,  name TEXT NN,
#   origin TEXT NN ('initial' / 'rebel' / 'independent' / 'revived'),
#   parent_nation INTEGER (반란으로 생겼으면 원래 나라),
#   founded_turn INTEGER NN,  destroyed_turn INTEGER (살아 있으면 NULL)
CREATE_NATIONS = """
CREATE TABLE IF NOT EXISTS nations
(
  game_id INTEGER NOT NULL,
  nation_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  origin TEXT NOT NULL,
  parent_nation INTEGER,
  founded_turn INTEGER NOT NULL,
  destroyed_turn INTEGER,
  PRIMARY KEY (game_id, nation_id),
  FOREIGN KEY (game_id) REFERENCES games(game_id)
)
"""

# 군주.  PK (game_id, ruler_id).  FK (game_id, nation_id) → nations
#   game_id INTEGER NN,  ruler_id INTEGER NN,  nation_id INTEGER NN,
#   start_turn INTEGER NN,  end_turn INTEGER (재위 중이면 NULL),
#   admin_tier INTEGER NN,  war_tier INTEGER NN  (0 암군 ~ 4 명군),
#   admin_mod REAL NN,  war_mod REAL NN
# nation_id가 기본 키가 아닌 이유. 보고서용.
CREATE_RULERS = """
CREATE TABLE IF NOT EXISTS rulers
(
  game_id INTEGER NOT NULL,
  ruler_id INTEGER NOT NULL,
  nation_id INTEGER NOT NULL,
  start_turn INTEGER NOT NULL,
  end_turn INTEGER,
  admin_tier INTEGER NOT NULL,
  war_tier INTEGER NOT NULL,
  admin_mod REAL NOT NULL,
  war_mod REAL NOT NULL,
  PRIMARY KEY (game_id, ruler_id),
  FOREIGN KEY (game_id, nation_id) REFERENCES nations(game_id, nation_id)
)
"""

# 타일 (바뀌지 않는 정보).  PK (game_id, tile_id).  game_id는 games 참조
#   game_id INTEGER NN,  tile_id INTEGER NN,  r INTEGER NN,  c INTEGER NN,  terrain TEXT NN
CREATE_TILES = """
CREATE TABLE IF NOT EXISTS tiles
(
  game_id INTEGER NOT NULL,
  tile_id INTEGER NOT NULL,
  r INTEGER NOT NULL,
  c INTEGER NOT NULL,
  terrain TEXT NOT NULL,
  PRIMARY KEY (game_id, tile_id),
  FOREIGN KEY (game_id) REFERENCES games(game_id)
)
"""

# 타일 상태 스냅샷 (1년마다).  PK (game_id, turn, tile_id).  FK (game_id, tile_id) → tiles
#   game_id INTEGER NN,  turn INTEGER NN,  tile_id INTEGER NN,
#   owner INTEGER,  core INTEGER,  dev INTEGER NN,  stability REAL NN,  occupied_by INTEGER
CREATE_TILE_SNAPSHOTS = """
CREATE TABLE IF NOT EXISTS tile_snapshots
(
  game_id INTEGER NOT NULL,
  turn INTEGER NOT NULL,
  tile_id INTEGER NOT NULL,
  owner INTEGER,
  core INTEGER,
  dev INTEGER NOT NULL,
  stability REAL NOT NULL,
  occupied_by INTEGER,
  PRIMARY KEY (game_id, turn, tile_id),
  FOREIGN KEY (game_id, tile_id) REFERENCES tiles(game_id, tile_id)
)
"""

# 턴별 국가 상태.  PK (game_id, turn, nation_id).  FK (game_id, nation_id) → nations
#   game_id INTEGER NN,  turn INTEGER NN,  nation_id INTEGER NN,  tiles INTEGER NN,
#   power REAL NN,  power_share REAL NN,  treasury REAL NN,  avg_stability REAL,
#   momentum REAL NN,  army REAL NN
CREATE_NATION_TURNS = """
CREATE TABLE IF NOT EXISTS nation_turns
(
  game_id INTEGER NOT NULL,
  turn INTEGER NOT NULL,
  nation_id INTEGER NOT NULL,
  tiles INTEGER NOT NULL,
  power REAL NOT NULL,
  power_share REAL NOT NULL,
  treasury REAL NOT NULL,
  avg_stability REAL,
  momentum REAL NOT NULL,
  army REAL NOT NULL,
  PRIMARY KEY (game_id, turn, nation_id),
  FOREIGN KEY (game_id, nation_id) REFERENCES nations(game_id, nation_id)
)
"""

# 전쟁.  PK (game_id, war_id).  game_id는 games 참조.
#   FK 두 개: (game_id, attacker) → nations,  (game_id, defender) → nations
#   game_id INTEGER NN,  war_id INTEGER NN,  attacker INTEGER NN,  defender INTEGER NN,
#   is_rebellion INTEGER NN (0/1),  start_turn INTEGER NN,  end_turn INTEGER,
#   result TEXT ('attacker' / 'defender' / 'white' / 'destroyed'),
#   casualties_attacker REAL NN,  casualties_defender REAL NN
CREATE_WARS = """
CREATE TABLE IF NOT EXISTS wars
(
  game_id INTEGER NOT NULL,
  war_id INTEGER NOT NULL,
  attacker INTEGER NOT NULL,
  defender INTEGER NOT NULL,
  is_rebellion INTEGER NOT NULL,
  start_turn INTEGER NOT NULL,
  end_turn INTEGER,
  result TEXT,
  casualties_attacker REAL NOT NULL,
  casualties_defender REAL NOT NULL,
  PRIMARY KEY (game_id, war_id),
  FOREIGN KEY (game_id) REFERENCES games(game_id),
  FOREIGN KEY (game_id, attacker) REFERENCES nations(game_id, nation_id),
  FOREIGN KEY (game_id, defender) REFERENCES nations(game_id, nation_id)
)
"""

# 사건.  PK (game_id, event_id).  game_id는 games 참조
#   game_id INTEGER NN,  event_id INTEGER NN,  turn INTEGER NN,  type TEXT NN,
#   nation_a INTEGER,  nation_b INTEGER,  tile_id INTEGER,  detail TEXT (JSON 문자열)
CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS events
(
  game_id INTEGER NOT NULL,
  event_id INTEGER NOT NULL,
  turn INTEGER NOT NULL,
  type TEXT NOT NULL,
  nation_a INTEGER,
  nation_b INTEGER,
  tile_id INTEGER,
  detail TEXT,
  PRIMARY KEY (game_id, event_id),
  FOREIGN KEY (game_id) REFERENCES games(game_id)
)
"""

# 진화 학습 개체 (나중에 오픈소스 과목에서 씀).  PK (run_id, generation, individual_id)
#   run_id TEXT NN,  generation INTEGER NN,  individual_id INTEGER NN,
#   weights_json TEXT NN,  fitness REAL
CREATE_EVO_INDIVIDUALS = """
CREATE TABLE IF NOT EXISTS evo_individuals
(
  run_id TEXT NOT NULL,
  generation INTEGER NOT NULL,
  individual_id INTEGER NOT NULL,
  weights_json TEXT NOT NULL,
  fitness REAL,
  PRIMARY KEY (run_id, generation, individual_id)
)
"""

# 인덱스 3개 (세미콜론으로 구분해 한 문자열에, 각각 IF NOT EXISTS):
#   idx_nation_turns_nation  ON nation_turns(game_id, nation_id, turn)   한 나라의 시간순 조회용
#   idx_events_type          ON events(game_id, type, turn)              사건 종류별 조회용
#   idx_rulers_nation        ON rulers(game_id, nation_id)               나라별 군주 조회용
CREATE_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_nation_turns_nation ON nation_turns(game_id, nation_id, turn);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(game_id, type, turn);
CREATE INDEX IF NOT EXISTS idx_rulers_nation ON rulers(game_id, nation_id);
"""

# ================================================================ ② 기록
# 아래 매개변수 이름은 db.py가 넘겨주는 이름 그대로다. 열 이름과 같다.

# 새 게임 한 줄 추가. game_id는 자동 증가, turns는 NULL.
#   매개변수: :seed :ai_setup :rows :cols :config_json :created_at
# SQL 인젝션. 매개변수를 쓰면 DB가 값을 항상 "값"으로만 다루니 안전합니다. 보고서용.
INSERT_GAME = """
INSERT INTO games (seed, ai_setup, rows, cols, config_json, created_at)
VALUES (:seed, :ai_setup, :rows, :cols, :config_json, :created_at)
"""

# 게임이 끝나면 진행한 턴 수를 채운다 (UPDATE).
#   매개변수: :turns :game_id
FINISH_GAME = """
UPDATE games
SET turns = :turns
WHERE game_id = :game_id
"""

# 타일 한 줄 추가.   매개변수: :game_id :tile_id :r :c :terrain
INSERT_TILE = """
INSERT INTO tiles (game_id, tile_id, r, c, terrain)
VALUES (:game_id, :tile_id, :r, :c, :terrain)
"""

# 아래 네 개는 같은 키의 행이 이미 있으면 새 값으로 바꾼다 (INSERT OR REPLACE).
# 나라·군주·전쟁은 게임 중에 값이 바뀌기 때문이다 (멸망, 퇴위, 종전).

# 매개변수: :game_id :nation_id :name :origin :parent_nation :founded_turn :destroyed_turn
UPSERT_NATION = """
INSERT OR REPLACE INTO nations (game_id, nation_id, name, origin, parent_nation, founded_turn, destroyed_turn)
VALUES (:game_id, :nation_id, :name, :origin, :parent_nation, :founded_turn, :destroyed_turn)
"""

# 매개변수: :game_id :ruler_id :nation_id :start_turn :end_turn :admin_tier :war_tier :admin_mod :war_mod
UPSERT_RULER = """
INSERT OR REPLACE INTO rulers (game_id, ruler_id, nation_id, start_turn, end_turn, admin_tier, war_tier, admin_mod, war_mod)
VALUES (:game_id, :ruler_id, :nation_id, :start_turn, :end_turn, :admin_tier, :war_tier, :admin_mod, :war_mod)
"""

# 매개변수: :game_id :war_id :attacker :defender :is_rebellion :start_turn :end_turn :result
#           :casualties_attacker :casualties_defender
UPSERT_WAR = """
INSERT OR REPLACE INTO wars (game_id, war_id, attacker, defender, is_rebellion, start_turn, end_turn, result, casualties_attacker, casualties_defender)
VALUES (:game_id, :war_id, :attacker, :defender, :is_rebellion, :start_turn, :end_turn, :result, :casualties_attacker, :casualties_defender)
"""

# 매개변수: :game_id :turn :tile_id :owner :core :dev :stability :occupied_by
UPSERT_SNAPSHOT = """
INSERT OR REPLACE INTO tile_snapshots (game_id, turn, tile_id, owner, core, dev, stability, occupied_by)
VALUES (:game_id, :turn, :tile_id, :owner, :core, :dev, :stability, :occupied_by)
"""

# 매개변수: :game_id :turn :nation_id :tiles :power :power_share :treasury :avg_stability :momentum :army
UPSERT_NATION_TURN = """
INSERT OR REPLACE INTO nation_turns (game_id, turn, nation_id, tiles, power, power_share, treasury, avg_stability, momentum, army)
VALUES (:game_id, :turn, :nation_id, :tiles, :power, :power_share, :treasury, :avg_stability, :momentum, :army)
"""

# 사건 한 줄 추가 (사건은 바뀌지 않으므로 그냥 INSERT).
#   매개변수: :game_id :event_id :turn :type :nation_a :nation_b :tile_id :detail
INSERT_EVENT = """
INSERT INTO events (game_id, event_id, turn, type, nation_a, nation_b, tile_id, detail)
VALUES (:game_id, :event_id, :turn, :type, :nation_a, :nation_b, :tile_id, :detail)
"""

# 진화 학습 개체 한 줄 추가. 같은 키(run_id, generation, individual_id)가 이미 있으면 새 값으로 바꾼다
# (학습을 중단했다가 이어서 돌리면 마지막 세대를 다시 기록할 수 있으므로).
#   매개변수: :run_id :generation :individual_id :weights_json :fitness
UPSERT_EVO_INDIVIDUAL = """
INSERT OR REPLACE INTO evo_individuals (run_id, generation, individual_id, weights_json, fitness)
VALUES (:run_id, :generation, :individual_id, :weights_json, :fitness)
"""
