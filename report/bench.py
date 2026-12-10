"""성능 측정 (보고서 Evaluation 장).  [AI 작성: 보고서 자료 생성용]

실험 1. 인덱스 유무에 따른 조회 시간과 실행 계획 (EXPLAIN QUERY PLAN)
  - runs/game.db 를 임시 폴더에 복사하고, 데이터를 --copies 배로 불린다 (게임 번호만 바꿔 복제).
  - 같은 DB에서 인덱스를 모두 지운 판과, db_sql.CREATE_INDEXES 로 다시 만든 판을 비교한다.
  - 측정 대상: queries.py 의 SELECT(직접 작성, TODO는 건너뜀) + 인덱스별 대표 조회 3개(AI 작성, 표에 표시).
  - 두 판의 파일 크기도 비교한다 (인덱스가 차지하는 공간).

실험 2. 기록(INSERT) 방식에 따른 쓰기 시간
  - 무작위 AI로 게임 한 판을 돌리며, 기록 계층이 실행하는 SQL과 값을 그대로 녹화한다.
  - 녹화한 것을 새 DB 파일에 여러 방식으로 다시 실행한다:
      executemany 대 한 줄씩 execute,  50턴마다 커밋 대 매 턴 커밋 대 문장마다 자동 커밋,  인덱스 유무
  - SQL 문 자체는 db_sql 의 INSERT (직접 작성)이다.

  python report/bench.py                     (기본: 복제 10배, 기록 300턴)
  python report/bench.py --copies 5 --turns 200

결과: report/out/bench.md (표, 실행 계획),  report/out/bench.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

from _common import DEFAULT_DB, OUT, sql_source

import db
import db_sql as sql
import queries
from ai.random_ai import RandomAgent
from sim import run

# 인덱스마다 그 인덱스가 겨냥하는 대표 조회 (측정용, AI 작성)
PROBES = [
    ("idx_nation_turns_nation", "한 나라의 턴별 국고·국력",
     "SELECT turn, treasury, power FROM nation_turns WHERE game_id = :game_id AND nation_id = :nation_id ORDER BY turn"),
    ("idx_events_type", "한 게임의 선전포고 사건",
     "SELECT turn, nation_a, nation_b FROM events WHERE game_id = :game_id AND type = 'war' ORDER BY turn"),
    ("idx_rulers_nation", "한 나라의 역대 군주",
     "SELECT ruler_id, start_turn, end_turn, admin_tier FROM rulers WHERE game_id = :game_id AND nation_id = :nation_id"),
]
QUERY_NAMES = ["GAMES", "NATION_LIFESPANS", "WARS", "WAR_RECORD", "RULER_TIERS",
               "STRONGEST_BY_ERA", "NATION_HISTORY", "REBELLIONS"]
TABLES = ["games", "nations", "rulers", "tiles", "tile_snapshots", "nation_turns", "wars", "events"]


def timed(conn, statement, params, min_total=0.3, min_reps=5, max_reps=300) -> float:
    """중앙값(ms). 한 번 먼저 실행해 캐시를 데운 뒤 여러 번 잰다."""
    conn.execute(statement, params).fetchall()
    times = []
    while len(times) < min_reps or (sum(times) < min_total and len(times) < max_reps):
        t = time.perf_counter()
        conn.execute(statement, params).fetchall()
        times.append(time.perf_counter() - t)
    return statistics.median(times) * 1000


def plan(conn, statement, params) -> list[str]:
    return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + statement, params)]


# ------------------------------------------------------------------ 실험 1

def build_copies(src: Path, dst: Path, copies: int) -> None:
    shutil.copyfile(src, dst)
    conn = sqlite3.connect(dst)
    maxg = conn.execute("SELECT MAX(game_id) FROM games").fetchone()[0]
    for k in range(1, copies):
        for t in TABLES:
            cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t})")]
            sel = ", ".join(f'"{c}" + {k * maxg}' if c == "game_id" else f'"{c}"' for c in cols)
            conn.execute(f"INSERT INTO {t} SELECT {sel} FROM {t} WHERE game_id <= {maxg}")
    conn.commit()
    conn.close()


def set_indexes(path: Path, on: bool) -> None:
    conn = sqlite3.connect(path)
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")]
    for n in names:
        conn.execute(f'DROP INDEX "{n}"')
    if on:
        conn.executescript(sql.CREATE_INDEXES)
    conn.commit()
    conn.execute("VACUUM")
    conn.close()


def experiment_reads(src: Path, workdir: Path, copies: int) -> dict:
    base = workdir / "base.db"
    build_copies(src, base, copies)
    paths = {"off": workdir / "idx_off.db", "on": workdir / "idx_on.db"}
    shutil.copyfile(base, paths["off"])
    shutil.copyfile(base, paths["on"])
    set_indexes(paths["off"], False)
    set_indexes(paths["on"], True)
    conns = {k: sqlite3.connect(p) for k, p in paths.items()}
    c = conns["on"]
    counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    game = 1
    nation = c.execute("SELECT nation_id FROM nation_turns WHERE game_id = ? GROUP BY nation_id "
                       "ORDER BY COUNT(*) DESC, nation_id LIMIT 1", (game,)).fetchone()[0]
    params = {"game_id": game, "nation_id": nation, "step": 100}

    cases = [(f"[대표 조회] {desc}", f"인덱스 {idx}", s) for idx, desc, s in PROBES]
    for name in QUERY_NAMES:
        s = getattr(queries, name)
        if "TODO" not in s:
            cases.append((f"queries.{name}", "직접 작성한 조회", s))
    results = []
    for label, kind, s in cases:
        row = {"label": label, "kind": kind, "sql": " ".join(s.split())}
        for k, conn in conns.items():
            row[f"ms_{k}"] = timed(conn, s, params)
            row[f"plan_{k}"] = plan(conn, s, params)
        row["speedup"] = row["ms_off"] / row["ms_on"] if row["ms_on"] else None
        results.append(row)
    for conn in conns.values():
        conn.close()
    return {"copies": copies, "counts": counts, "params": params, "results": results,
            "size_off": paths["off"].stat().st_size, "size_on": paths["on"].stat().st_size}


# ------------------------------------------------------------------ 실험 2

class _Tap:
    """연결을 감싸서, 기록 계층이 실행하는 SQL과 값을 그대로 녹화한다."""
    def __init__(self, conn, ops):
        self._conn, self._ops = conn, ops

    def execute(self, statement, params=()):
        self._ops.append(("one", statement, params))
        return self._conn.execute(statement, params)

    def executemany(self, statement, rows):
        rows = list(rows)
        self._ops.append(("many", statement, rows))
        return self._conn.executemany(statement, rows)

    def __getattr__(self, name):
        return getattr(self._conn, name)


class TapRecorder(db.Recorder):
    def __init__(self):
        super().__init__(":memory:")
        self.ops: list = []
        self.conn = _Tap(self.conn, self.ops)

    def record_turn(self, s):
        self.ops.append(("turn",))
        super().record_turn(s)


def replay(ops, path: Path, many: bool, commit_every: int, indexes: bool, max_turns: int | None) -> dict:
    if path.exists():
        path.unlink()
    conn = db.connect(path, indexes)
    conn.commit()
    if commit_every == 0:
        conn.isolation_level = None            # 자동 커밋: 문장 하나가 트랜잭션 하나
    rows = turns = 0
    t = time.perf_counter()
    for op in ops:
        if op[0] == "turn":
            turns += 1
            if max_turns and turns > max_turns:
                break
            if commit_every and turns % commit_every == 0:
                conn.commit()
            continue
        kind, statement, params = op
        if kind == "one":
            conn.execute(statement, params)
            rows += 1
        elif many:
            conn.executemany(statement, params)
            rows += len(params)
        else:
            for r in params:
                conn.execute(statement, r)
            rows += len(params)
    if commit_every:
        conn.commit()
    elapsed = time.perf_counter() - t
    conn.close()
    return {"seconds": elapsed, "rows": rows, "turns": min(turns, max_turns or turns)}


def experiment_writes(workdir: Path, turns: int, seed: int) -> dict:
    rec = TapRecorder()
    run(seed, turns, agent_factory=lambda nid: RandomAgent(), recorder=rec, ai_setup="random")
    ops = rec.ops
    rec.close()
    auto_turns = max(5, turns // 10)
    strategies = [
        ("A", "executemany, 50턴마다 커밋, 인덱스 있음 (현재 설계)", True, 50, True, None, 3),
        ("B", "한 줄씩 execute, 50턴마다 커밋, 인덱스 있음", False, 50, True, None, 3),
        ("C", "executemany, 매 턴 커밋, 인덱스 있음", True, 1, True, None, 3),
        ("D", f"한 줄씩 execute, 문장마다 자동 커밋, 인덱스 있음 (앞 {auto_turns}턴만)", False, 0, True, auto_turns, 1),
        ("E", "executemany, 50턴마다 커밋, 인덱스 없음", True, 50, False, None, 3),
    ]
    results = []
    for key, desc, many, every, idx, limit, reps in strategies:
        runs = [replay(ops, workdir / f"write_{key}.db", many, every, idx, limit) for _ in range(reps)]
        best = sorted(runs, key=lambda r: r["seconds"])[len(runs) // 2]
        best.update(key=key, desc=desc, rows_per_sec=best["rows"] / best["seconds"])
        results.append(best)
    return {"turns": turns, "seed": seed, "results": results}


# ------------------------------------------------------------------ 보고

def to_md(reads: dict, writes: dict) -> str:
    out = ["# 성능 측정", "", f"- 실행한 SQL: {sql_source()}",
           f"- 측정 환경: Python {os.sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}",
           f"- 측정 일시: {time.strftime('%Y-%m-%d %H:%M')}", "",
           "## 실험 1. 인덱스 유무에 따른 조회 시간", "",
           f"runs/game.db 의 데이터를 게임 번호만 바꿔 {reads['copies']}배로 복제한 DB에서 측정했다. "
           f"매개변수: game_id={reads['params']['game_id']}, nation_id={reads['params']['nation_id']}, step=100. "
           "시간은 여러 번 실행한 중앙값이다.", "",
           "| 테이블 | 행 수 |", "|---|---:|"]
    out += [f"| {t} | {n:,} |" for t, n in reads["counts"].items()]
    mb = lambda b: f"{b / 1024 / 1024:.1f} MB"           # noqa: E731
    out += ["", f"DB 파일 크기: 인덱스 없음 {mb(reads['size_off'])}, 인덱스 있음 {mb(reads['size_on'])} "
            f"(인덱스 {mb(reads['size_on'] - reads['size_off'])})", "",
            "| 조회 | 인덱스 없음 (ms) | 인덱스 있음 (ms) | 배율 |", "|---|---:|---:|---:|"]
    for r in reads["results"]:
        out.append(f"| {r['label']} | {r['ms_off']:.3f} | {r['ms_on']:.3f} | {r['speedup']:.1f}× |")
    out += ["", "[대표 조회]는 각 인덱스가 겨냥하는 조회로, 측정을 위해 AI가 작성했다. "
            "queries.* 는 직접 작성한 CLI 조회다.", "", "### 실행 계획 (EXPLAIN QUERY PLAN)", ""]
    for r in reads["results"]:
        out += [f"**{r['label']}**", "", "```sql", r["sql"], "```", "",
                "인덱스 없음:", "```", *r["plan_off"], "```", "인덱스 있음:", "```", *r["plan_on"], "```", ""]
    out += ["## 실험 2. 기록 방식에 따른 쓰기 시간", "",
            f"무작위 AI 게임(seed {writes['seed']}, {writes['turns']}턴)을 기록할 때 실행되는 SQL과 값을 녹화해, "
            "새 DB 파일에 방식만 바꿔 다시 실행했다. 실행한 INSERT 문은 db_sql 의 것이다.", "",
            "| 방식 | 설명 | 턴 | 행 수 | 시간 (s) | 초당 행 수 |", "|---|---|---:|---:|---:|---:|"]
    for r in writes["results"]:
        out.append(f"| {r['key']} | {r['desc']} | {r['turns']} | {r['rows']:,} | {r['seconds']:.3f} | "
                   f"{r['rows_per_sec']:,.0f} |")
    return "\n".join(out) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description="성능 측정")
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("--copies", type=int, default=10)
    p.add_argument("--turns", type=int, default=300)
    p.add_argument("--seed", type=int, default=7)
    args = p.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    print(f"SQL: {sql_source()}")
    with tempfile.TemporaryDirectory(prefix="hexbench_") as tmp:
        work = Path(tmp)
        print(f"실험 1: 데이터 {args.copies}배 복제, 인덱스 유무 비교 ...")
        reads = experiment_reads(Path(args.db), work, args.copies)
        print(f"실험 2: {args.turns}턴 기록 녹화 후 방식별 재실행 ...")
        writes = experiment_writes(work, args.turns, args.seed)
    (OUT / "bench.json").write_text(json.dumps({"reads": reads, "writes": writes}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    md = to_md(reads, writes)
    (OUT / "bench.md").write_text(md, encoding="utf-8")
    print(f"저장: {OUT / 'bench.md'}")


if __name__ == "__main__":
    main()
