"""기록된 게임을 SQL로 조회하는 CLI.

  python src/cli.py --db runs/game.db games
  python src/cli.py --db runs/game.db nations            (가장 최근 게임)
  python src/cli.py --db runs/game.db --game 2 wars
  python src/cli.py --db runs/game.db record
  python src/cli.py --db runs/game.db rulers
  python src/cli.py --db runs/game.db eras --step 100
  python src/cli.py --db runs/game.db history --nation 3
  python src/cli.py --db runs/game.db rebellions

쿼리 본문은 src/queries.py 에 있다.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import unicodedata
from pathlib import Path

import queries

COMMANDS = {
    "games":      (queries.GAMES,            "기록된 게임 목록"),
    "nations":    (queries.NATION_LIFESPANS, "국가 수명 순위"),
    "wars":       (queries.WARS,             "전쟁 목록"),
    "record":     (queries.WAR_RECORD,       "국가별 전쟁 전적"),
    "rulers":     (queries.RULER_TIERS,      "군주 내정 등급별 재위 중 국력 변화"),
    "eras":       (queries.STRONGEST_BY_ERA, "시대별 최강국"),
    "history":    (queries.NATION_HISTORY,   "한 나라의 연대기"),
    "rebellions": (queries.REBELLIONS,       "국가별 반란 통계"),
}


def run_query(conn: sqlite3.Connection, sql: str, params: dict) -> tuple[list[str], list[tuple]]:
    if "TODO" in sql:
        raise NotImplementedError("이 쿼리는 아직 작성되지 않았습니다 (src/queries.py)")
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return cols, cur.fetchall()


def _width(text: str) -> int:
    """한글처럼 넓은 글자는 2칸으로 센다 (표 정렬용)."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3f}"
    return str(v)


def print_table(cols: list[str], rows: list[tuple], limit: int | None = None) -> None:
    shown = rows if limit is None else rows[:limit]
    cells = [[_fmt(v) for v in r] for r in shown]
    widths = [max([_width(c)] + [_width(r[i]) for r in cells]) for i, c in enumerate(cols)]
    pad = lambda s, w: s + " " * (w - _width(s))       # noqa: E731
    print("  ".join(pad(c, w) for c, w in zip(cols, widths)))
    print("  ".join("-" * w for w in widths))
    for r in cells:
        print("  ".join(pad(v, w) for v, w in zip(r, widths)))
    if limit is not None and len(rows) > limit:
        print(f"... ({len(rows) - limit}줄 더 있음, --limit으로 조절)")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Hex Chronicles 기록 조회")
    p.add_argument("--db", required=True, help="SQLite 파일 (sim.py --db 로 만든 것)")
    p.add_argument("--game", type=int, default=None, help="게임 id (기본: 가장 최근 게임)")
    p.add_argument("--limit", type=int, default=30, help="최대 출력 줄 수 (0이면 전부)")
    sub = p.add_subparsers(dest="command", required=True)
    for name, (_, help_text) in COMMANDS.items():
        sp = sub.add_parser(name, help=help_text)
        if name == "eras":
            sp.add_argument("--step", type=int, default=100)
        if name == "history":
            sp.add_argument("--nation", type=int, required=True)
    args = p.parse_args(argv)

    if not Path(args.db).exists():
        print(f"DB 파일이 없습니다: {args.db}", file=sys.stderr)
        return 1
    conn = sqlite3.connect(args.db)
    game = args.game
    if game is None:
        row = conn.execute("SELECT MAX(game_id) FROM games").fetchone()
        game = row[0]
    params = {"game_id": game, "step": getattr(args, "step", None), "nation_id": getattr(args, "nation", None)}
    sql, title = COMMANDS[args.command]
    try:
        cols, rows = run_query(conn, sql, params)
    except NotImplementedError as e:
        print(e, file=sys.stderr)
        return 2
    if args.command != "games":
        print(f"[게임 {game}] {title}")
    print_table(cols, rows, None if args.limit == 0 else args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
