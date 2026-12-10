# SELECT 문법 요약표

쿼리 7개에 필요한 문법만 모았다. 예제는 과제와 상관없는 학교·축구 테이블이다.

```
students (year, student_id, class_no, name)      -- 학생
classes  (year, class_no, teacher)               -- 반
scores   (year, student_id, subject, score)      -- 시험 점수
matches  (match_id, home, away, result)          -- 축구 경기. home/away는 팀 번호, result는 'home'/'away'/'draw'
teams    (team_id, name)
```

---

## 0. 실행 순서부터 알면 쉽다

쓰는 순서와 SQLite가 처리하는 순서가 다르다.

| 쓰는 순서 | 처리 순서 | 하는 일 |
|---|---|---|
| SELECT | 5 | 어떤 열을 보여 줄지 |
| FROM / JOIN | 1 | 어느 테이블에서, 어떻게 붙여서 |
| WHERE | 2 | 행 거르기 (묶기 전) |
| GROUP BY | 3 | 묶기 |
| HAVING | 4 | 묶은 결과 거르기 |
| ORDER BY | 6 | 정렬 |

**막히면 "FROM부터" 생각한다.** 필요한 정보가 어느 테이블들에 있는지 → 어떻게 붙일지 → 무엇을 거를지 → 무엇으로 묶을지 → 무엇을 보여 줄지.

---

## 1. 기본: SELECT, AS, WHERE, ORDER BY

```sql
SELECT name, class_no AS ban          -- AS: 결과 열에 이름 붙이기 (테스트가 열 이름을 확인한다)
FROM students
WHERE year = :year AND class_no <> 3  -- <> 는 "같지 않다"
ORDER BY class_no DESC, name          -- DESC 큰 순. 쉼표 뒤는 "같으면 이걸로"
```

- 계산한 열도 AS로 이름을 붙인다: `score - 50 AS diff`
- 문자열은 작은따옴표: `'rebel'`
- **NULL 비교는 `=`가 아니라 `IS NULL` / `IS NOT NULL`**. `x = NULL`은 항상 거짓 취급이다.

### IN: 여러 값 중 하나

```sql
WHERE subject IN ('math', 'english', 'science')
```

### AND와 OR를 섞을 때는 괄호

```sql
WHERE year = 2024 AND (home = 3 OR away = 3)   -- ✅
WHERE year = 2024 AND home = 3 OR away = 3     -- ❌ AND가 먼저 묶여서 뜻이 달라진다
```

---

## 2. NULL 다루기: COALESCE

`COALESCE(a, b)`: a가 NULL이 아니면 a, NULL이면 b.

```sql
SELECT name, COALESCE(nickname, name) AS shown   -- 별명이 없으면 이름
```

- **NULL이 섞인 계산은 결과도 NULL이다.** `NULL - 10` → NULL. 일부러 NULL로 남기고 싶을 때는 그대로 두면 된다.

---

## 3. JOIN: 테이블 붙이기

```sql
SELECT s.name, c.teacher
FROM students AS s
JOIN classes AS c
  ON c.year = s.year AND c.class_no = s.class_no
```

- **ON에는 키를 전부 쓴다.** classes의 키가 (year, class_no)라서 둘 다 맞춰야 한다. 하나만 쓰면 다른 해의 같은 반까지 붙어서 행이 늘어난다.
  → 과제에서는 거의 모든 JOIN에 **game_id 맞추기**가 들어간다.
- 별명(s, c)을 붙이면 `s.name`처럼 어느 테이블 열인지 밝힐 수 있다. 같은 이름의 열이 양쪽에 있으면 꼭 필요하다.

### 같은 테이블을 두 번 붙이기

경기마다 홈팀 이름과 원정팀 이름이 둘 다 필요하면 teams를 **두 번**, 다른 별명으로 붙인다.

```sql
SELECT m.match_id, h.name AS home_team, a.name AS away_team
FROM matches AS m
JOIN teams AS h ON h.team_id = m.home
JOIN teams AS a ON a.team_id = m.away
```

### LEFT JOIN: 짝이 없어도 남기기

```sql
SELECT s.name, c.teacher
FROM students AS s
LEFT JOIN classes AS c ON ...
```

- `JOIN`은 짝이 없는 행을 **버린다**. `LEFT JOIN`은 왼쪽 행을 남기고 오른쪽 열을 **NULL**로 채운다.
- "상대가 없으면 NULL"처럼 비어 있을 수 있는 짝에는 LEFT JOIN.

---

## 4. 집계: GROUP BY와 COUNT / SUM / AVG

```sql
SELECT class_no, COUNT(*) AS students, AVG(score) AS avg_score
FROM scores JOIN students USING (year, student_id)   -- USING: 같은 이름 열로 붙일 때 줄여 쓰기
WHERE year = 2024
GROUP BY class_no
ORDER BY avg_score DESC
```

- GROUP BY 하면 묶음마다 결과가 **한 줄**이 된다.
- SELECT에는 **묶은 열이나 집계 함수만** 쓴다.
- `COUNT(*)` 행 수, `COUNT(열)` NULL이 아닌 값의 수, `SUM`, `AVG`, `MAX`, `MIN`
- 결과 열 별명은 ORDER BY에서 쓸 수 있다 (`ORDER BY avg_score`).

### HAVING: 묶은 뒤 거르기

```sql
GROUP BY class_no
HAVING COUNT(*) >= 30        -- 30명 이상인 반만. WHERE는 묶기 전이라 COUNT를 못 쓴다
```

---

## 5. CASE: 조건에 따라 값 고르기

```sql
SELECT name,
       CASE WHEN score >= 90 THEN 'A'
            WHEN score >= 80 THEN 'B'
            ELSE 'C' END AS grade
```

### ⭐ 조건에 맞는 것만 세기: SUM(CASE ...)

집계에서 가장 많이 쓰는 기술이다. 맞으면 1, 아니면 0을 만들어 더한다.

```sql
SELECT subject,
       COUNT(*) AS total,
       SUM(CASE WHEN score >= 60 THEN 1 ELSE 0 END) AS passed,
       SUM(CASE WHEN score <  60 THEN 1 ELSE 0 END) AS failed
FROM scores
GROUP BY subject
```

### "상대편" 고르기

경기에서 3번 팀의 상대: 내가 home이면 away, 아니면 home.

```sql
CASE WHEN m.home = 3 THEN m.away ELSE m.home END
```

이렇게 만든 값으로 JOIN할 수도 있다: `LEFT JOIN teams AS t ON t.team_id = CASE ... END`

---

## 6. 나눗셈 주의: 정수 ÷ 정수 = 정수

```sql
SELECT 3 / 4         -- 0   (소수점 버림)
SELECT 3 * 1.0 / 4   -- 0.75
SELECT CAST(3 AS REAL) / 4   -- 0.75
```

비율을 구할 때는 한쪽을 실수로 바꾼다.

---

## 7. 한 행이 두 역할을 할 때: UNION ALL

경기마다 팀이 홈 또는 원정으로 나온다. "팀별 전적"을 내려면, 경기 한 줄을 **홈팀 입장 한 줄 + 원정팀 입장 한 줄**로 펼친 뒤 묶으면 쉽다.

```sql
SELECT home AS team, CASE WHEN result = 'home' THEN 1 ELSE 0 END AS win FROM matches
UNION ALL
SELECT away AS team, CASE WHEN result = 'away' THEN 1 ELSE 0 END AS win FROM matches
```

- `UNION ALL`: 두 SELECT 결과를 위아래로 이어 붙인다. 열 개수와 순서가 같아야 한다.
- (`UNION`은 중복 행을 지운다. 집계용으로는 `UNION ALL`을 쓴다.)

이렇게 펼친 결과를 다시 묶으려면 **서브쿼리**나 **WITH**를 쓴다 (아래).

---

## 8. 서브쿼리와 WITH

### FROM 안의 서브쿼리: 중간 결과를 테이블처럼

```sql
SELECT team, COUNT(*) AS games, SUM(win) AS wins
FROM ( ...위의 UNION ALL... ) AS r
GROUP BY team
```

### WITH: 중간 결과에 이름 붙이기 (같은 것, 더 읽기 쉬움)

```sql
WITH r AS (
    SELECT ... UNION ALL SELECT ...
)
SELECT team, COUNT(*) AS games, SUM(win) AS wins
FROM r
GROUP BY team
```

WITH 여러 개는 쉼표로: `WITH a AS (...), b AS (...) SELECT ...`

### 값 하나를 돌려주는 서브쿼리

```sql
SELECT name, score
FROM scores AS s
WHERE score = (SELECT MAX(score) FROM scores AS s2
               WHERE s2.subject = s.subject)      -- 바깥 행의 과목에서 최고점
```

괄호 안에서 바깥 테이블(s)의 값을 쓸 수 있다 (상관 서브쿼리).

---

## 9. 그룹마다 1등 하나 고르기: ROW_NUMBER()

"과목마다 최고점 학생 하나, 동점이면 이름순"

```sql
WITH ranked AS (
    SELECT subject, name, score,
           ROW_NUMBER() OVER (PARTITION BY subject
                              ORDER BY score DESC, name) AS rn
    FROM scores JOIN students USING (year, student_id)
)
SELECT subject, name, score
FROM ranked
WHERE rn = 1
```

- `PARTITION BY subject`: 과목마다 따로
- `ORDER BY score DESC, name`: 그 안에서 점수 큰 순, 같으면 이름순으로 1, 2, 3… 번호
- 번호가 1인 행만 남기면 과목별 1등. **동점 처리까지 한 번에** 된다.
- (MAX 서브쿼리 방식은 동점이면 두 줄이 나올 수 있다.)

---

## 10. 배수만 고르기: `%`

```sql
WHERE turn % 100 = 0       -- 100의 배수
WHERE turn % :step = 0 AND turn > 0
```

---

## 11. 같은 테이블에서 두 시점 값 붙이기

"학생마다 1학기 점수와 2학기 점수의 차이"처럼, 한 테이블에서 **조건이 다른 두 행**을 한 줄에 놓으려면 그 테이블을 **두 번 JOIN**한다.

```sql
SELECT s.name, b.score - a.score AS change
FROM students AS s
JOIN scores AS a ON a.student_id = s.student_id AND a.term = 1
JOIN scores AS b ON b.student_id = s.student_id AND b.term = 2
```

- ON 안에 "어느 시점인지" 조건을 넣는다.
- 그냥 JOIN이라서 **둘 중 하나라도 기록이 없으면 그 학생은 빠진다.** "둘 다 있는 것만"이 필요할 때 딱 맞다.
- 시점이 다른 열에서 오면(예: 끝난 학기가 NULL이면 마지막 학기) ON 안에서 COALESCE를 쓸 수 있다.

---

## 쿼리별로 필요한 것 (답이 아니라 지도)

| 쿼리 | 볼 절 | 생각할 점 |
|---|---|---|
| 1. NATION_LIFESPANS | 1, 2, 3 | 살아 있는 나라의 "마지막 턴"은 games에 있다 |
| 6. NATION_HISTORY | 1(IN, 괄호), 3(LEFT JOIN), 5(상대편) | 상대가 없을 수 있다 |
| 2. WARS | 3(두 번 JOIN) | NULL 계산은 그대로 둔다 |
| 7. REBELLIONS | 4, 5(SUM CASE), 6(나눗셈) | 나라는 방어자 쪽 |
| 3. WAR_RECORD | 7, 8, 4, 5 | 전쟁 한 줄을 공격자·방어자 두 줄로 펼친다 |
| 5. STRONGEST_BY_ERA | 9 또는 8, 10 | 동점이면 이름순 |
| 4. RULER_TIERS | 11, 2, 4 | 즉위 턴과 물러난 턴, 두 시점의 nation_turns |

추천 순서는 위에서 아래로. 하나씩 확인한다:

```powershell
python -m pytest tests/test_queries.py -q -k nation_lifespans
```

`-k` 뒤 이름: `nation_lifespans`, `nation_history`, `wars`, `rebellions`, `war_record`, `strongest_by_era`, `ruler_tiers`

### 디버깅 요령

- **결과를 눈으로 보기**: 테스트보다 CLI가 빠를 때가 많다. `python src/cli.py --db runs/game.db wars`
- **행 수가 너무 많으면** JOIN의 ON에 game_id 등 키가 빠졌을 가능성이 크다.
- **행이 사라지면** JOIN 짝이 없어서 버려진 것. LEFT JOIN이 필요한지 본다.
- **비율이 0만 나오면** 정수 나눗셈 (6절).
