"""조회 CLI의 SQL 쿼리.  ✍️ 직접 작성 모듈 (데이터베이스 과목)

- 각 쿼리는 문자열 하나다. 값은 이름 있는 매개변수로 받는다:  :game_id  :nation_id  :step
- 테이블 구조는 src/db.py 의 SCHEMA를 본다. (games, nations, rulers, tiles, tile_snapshots,
  nation_turns, wars, events, evo_individuals)
- 결과 열 이름과 순서는 각 설명에 적힌 그대로 맞춘다 (AS로 이름 붙이기). 테스트가 열 이름을 확인한다.
- 테스트:  python -m pytest tests/test_queries.py
- 직접 실행:  python src/cli.py --db runs/game.db nations

GAMES는 형식을 보여 주기 위한 예시로 채워 두었다.

※ 지금 들어 있는 쿼리 7개는 AI(Claude)가 작성한 버전이다 (오픈소스소프트웨어 과제 제출 시점).
   데이터베이스 과목 제출본은 별도로 직접 작성한다.
"""

# ---------------------------------------------------------------- 예시

# 기록된 게임 목록.
# 열: game_id, seed, ai_setup, turns, created_at      정렬: game_id
GAMES = """
SELECT game_id, seed, ai_setup, turns, created_at
FROM games
ORDER BY game_id
"""

# ---------------------------------------------------------------- 쿼리 (현재: AI 작성 버전)

# 1. 국가 수명 순위  (매개변수: :game_id)
# 열: name, origin, founded_turn, destroyed_turn, lifespan
#   - lifespan = (멸망 턴, 아직 살아 있으면 그 게임의 마지막 턴 games.turns) − founded_turn
#   - 임시 반란 세력(origin = 'rebel')은 제외
# 정렬: lifespan 큰 순, 같으면 name 가나다순
NATION_LIFESPANS = """
SELECT n.name, n.origin, n.founded_turn, n.destroyed_turn,
       COALESCE(n.destroyed_turn, g.turns) - n.founded_turn AS lifespan
FROM nations n
JOIN games g ON g.game_id = n.game_id
WHERE n.game_id = :game_id AND n.origin != 'rebel'
ORDER BY lifespan DESC, n.name
"""

# 2. 전쟁 목록  (매개변수: :game_id)
# 열: war_id, attacker, defender, start_turn, end_turn, duration, result, is_rebellion
#   - attacker, defender는 국가 id가 아니라 국가 이름 (nations를 두 번 JOIN)
#   - duration = end_turn − start_turn (끝나지 않은 전쟁은 NULL 그대로)
# 정렬: start_turn, 같으면 war_id
WARS = """
SELECT w.war_id, a.name AS attacker, d.name AS defender, w.start_turn, w.end_turn,
       w.end_turn - w.start_turn AS duration, w.result, w.is_rebellion
FROM wars w
JOIN nations a ON a.game_id = w.game_id AND a.nation_id = w.attacker
JOIN nations d ON d.game_id = w.game_id AND d.nation_id = w.defender
WHERE w.game_id = :game_id
ORDER BY w.start_turn, w.war_id
"""

# 3. 국가별 전쟁 전적  (매개변수: :game_id)
# 열: name, wars, wins, losses, white
#   - 반란 진압전(is_rebellion = 1)과 끝나지 않은 전쟁(end_turn IS NULL)은 제외
#   - 승리: 공격자로 result = 'attacker' 이거나, 방어자로 result = 'defender'
#   - 패배: 그 반대.   white: result = 'white'
#   - 전쟁을 한 번이라도 한 나라만
# 정렬: wins 큰 순, 같으면 name
WAR_RECORD = """
WITH sides AS (
    SELECT attacker AS nation_id, result, 'attacker' AS side, war_id * 2 AS seen FROM wars
    WHERE game_id = :game_id AND is_rebellion = 0 AND end_turn IS NOT NULL
    UNION ALL
    SELECT defender, result, 'defender', war_id * 2 + 1 FROM wars
    WHERE game_id = :game_id AND is_rebellion = 0 AND end_turn IS NOT NULL
)
SELECT n.name,
       COUNT(*) AS wars,
       SUM(s.result = s.side) AS wins,
       SUM(s.result IN ('attacker', 'defender') AND s.result != s.side) AS losses,
       SUM(s.result = 'white') AS white
FROM sides s
JOIN nations n ON n.game_id = :game_id AND n.nation_id = s.nation_id
GROUP BY s.nation_id, n.name
ORDER BY wins DESC, n.name, MIN(s.seen)      -- 이름이 같은 나라(부활 등)는 전쟁에 먼저 나온 쪽부터
"""

# 4. 군주 내정 등급별 재위 중 국력 변화  (명군·암군 비교)  (매개변수: :game_id)
# 열: admin_tier, rulers, avg_reign, avg_power_change
#   - 재위 중 국력 변화 = (물러난 턴의 power_share) − (즉위한 턴의 power_share)
#     물러난 턴: rulers.end_turn, 아직 재위 중이면 games.turns
#     power_share는 nation_turns에서 (game_id, 그 턴, nation_id)로 찾는다
#   - 즉위한 턴과 물러난 턴의 기록이 둘 다 있는 군주만
#   - avg_reign = 재위 턴 수의 평균
# 정렬: admin_tier (0 암군 ~ 4 명군)
RULER_TIERS = """
SELECT r.admin_tier,
       COUNT(*) AS rulers,
       AVG(COALESCE(r.end_turn, g.turns) - r.start_turn) AS avg_reign,
       AVG(e.power_share - s.power_share) AS avg_power_change
FROM rulers r
JOIN games g ON g.game_id = r.game_id
JOIN nation_turns s ON s.game_id = r.game_id AND s.nation_id = r.nation_id AND s.turn = r.start_turn
JOIN nation_turns e ON e.game_id = r.game_id AND e.nation_id = r.nation_id
                   AND e.turn = COALESCE(r.end_turn, g.turns)
WHERE r.game_id = :game_id
GROUP BY r.admin_tier
ORDER BY r.admin_tier
"""

# 5. 시대별 최강국  (매개변수: :game_id, :step)
# 열: turn, name, power_share
#   - turn이 :step의 배수인 턴마다 (0턴은 모두 같으므로 제외), 그 턴 power_share가 가장 큰 나라 하나
#   - 동점이면 name이 가나다(알파벳)순으로 앞서는 나라
# 정렬: turn
# 힌트: 서브쿼리로 그 턴의 최댓값을 구하거나, 윈도 함수 ROW_NUMBER() OVER (PARTITION BY ...)를 쓴다
STRONGEST_BY_ERA = """
SELECT turn, name, power_share
FROM (
    SELECT t.turn, n.name, t.power_share,
           ROW_NUMBER() OVER (PARTITION BY t.turn ORDER BY t.power_share DESC, n.name) AS rk
    FROM nation_turns t
    JOIN nations n ON n.game_id = t.game_id AND n.nation_id = t.nation_id
    WHERE t.game_id = :game_id AND t.turn > 0 AND t.turn % :step = 0
)
WHERE rk = 1
ORDER BY turn
"""

# 6. 한 나라의 연대기  (매개변수: :game_id, :nation_id)
# 열: turn, type, other, tile_id
#   - events 중 nation_a 또는 nation_b가 :nation_id인 사건
#   - other = 상대 나라 이름 (상대가 없으면 NULL)
#   - type이 'war', 'peace', 'cede', 'rebellion', 'independence', 'destroyed',
#     'succession', 'capital_move' 인 것만
# 정렬: turn, 같으면 event_id
NATION_HISTORY = """
SELECT e.turn, e.type, o.name AS other, e.tile_id
FROM events e
LEFT JOIN nations o
       ON o.game_id = e.game_id
      AND o.nation_id = CASE WHEN e.nation_a = :nation_id THEN e.nation_b ELSE e.nation_a END
WHERE e.game_id = :game_id
  AND (e.nation_a = :nation_id OR e.nation_b = :nation_id)
  AND e.type IN ('war', 'peace', 'cede', 'rebellion', 'independence', 'destroyed',
                 'succession', 'capital_move')
ORDER BY e.turn, e.event_id
"""

# 7. 국가별 반란 통계  (매개변수: :game_id)
# 열: name, rebellions, suppressed, succeeded, success_rate
#   - 반란 = wars 중 is_rebellion = 1 이고 끝난 것.  나라 = 방어자(defender)
#   - suppressed: result = 'defender',  succeeded: result = 'attacker'
#   - success_rate = succeeded ÷ rebellions (0~1 실수)
# 정렬: rebellions 큰 순, 같으면 name
REBELLIONS = """
SELECT n.name,
       COUNT(*) AS rebellions,
       SUM(w.result = 'defender') AS suppressed,
       SUM(w.result = 'attacker') AS succeeded,
       1.0 * SUM(w.result = 'attacker') / COUNT(*) AS success_rate
FROM wars w
JOIN nations n ON n.game_id = w.game_id AND n.nation_id = w.defender
WHERE w.game_id = :game_id AND w.is_rebellion = 1 AND w.end_turn IS NOT NULL
GROUP BY w.defender, n.name
ORDER BY rebellions DESC, n.name
"""
