"""CLI 조회 결과를 보고서용으로 저장.  [AI 작성: 보고서 자료 생성용]

src/queries.py 의 SELECT 문(직접 작성)을 src/cli.py 와 똑같이 실행해 결과를 남긴다.
아직 TODO인 쿼리는 건너뛴다.

  python report/capture.py                          (runs/game.db 의 가장 최근 게임)
  python report/capture.py --db runs/game.db --game 1 --rows 15

결과 (report/out/queries/):
  <명령>.txt    터미널에 나오는 표 그대로 (CLI 출력과 같음)
  <명령>.png    보고서에 넣을 표 그림 (앞 --rows 줄)
  queries.md    명령어, SQL 본문, 결과를 한 파일에 모은 것
"""
from __future__ import annotations

import argparse
import contextlib
import io
import sqlite3
from pathlib import Path

from _common import DEFAULT_DB, OUT, ROOT, setup_matplotlib

import cli


def pick_nation(conn, game: int) -> int | None:
    """history 예시로 쓸 나라: 직접 작성한 NATION_HISTORY 결과가 가장 긴 나라."""
    sql = cli.COMMANDS["history"][0]
    if "TODO" in sql:
        return None
    ids = [r[0] for r in conn.execute("SELECT nation_id FROM nations WHERE game_id = ?", (game,))]
    counts = {nid: len(conn.execute(sql, {"game_id": game, "nation_id": nid, "step": None}).fetchall())
              for nid in ids}
    return max(counts, key=lambda k: (counts[k], -k)) if counts else None


def table_png(cols, rows, title, path: Path) -> None:
    plt = setup_matplotlib()
    cells = [[cli._fmt(v) for v in r] for r in rows] or [["(결과 없음)"] + [""] * (len(cols) - 1)]
    widths = [max([cli._width(c)] + [cli._width(r[i]) for r in cells]) for i, c in enumerate(cols)]
    total = sum(widths)
    fig_w = min(max(total * 0.085 + 0.6, 4.0), 12.0)
    table_h = 0.27 * (len(cells) + 1)
    fig_h = table_h + 0.4
    fig = plt.figure(figsize=(fig_w, fig_h))
    ax = fig.add_axes([0.01, 0.0, 0.98, table_h / fig_h])
    ax.axis("off")
    ax.set_title(title, fontsize=10, loc="left", pad=6)
    tbl = ax.table(cellText=cells, colLabels=cols, colWidths=[w / total for w in widths],
                   bbox=[0, 0, 1, 1], cellLoc="left", colLoc="left")
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(8.5)
    for (r, _c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#c9ced6")
        cell.set_linewidth(0.6)
        if r == 0:
            cell.set_facecolor("#2f3a4a")
            cell.get_text().set_color("white")
            cell.get_text().set_fontweight("bold")
        elif r % 2 == 0:
            cell.set_facecolor("#f3f5f8")
    fig.savefig(path, dpi=200, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description="CLI 조회 결과 캡처")
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("--game", type=int, default=None)
    p.add_argument("--rows", type=int, default=15, help="그림에 넣을 최대 줄 수")
    p.add_argument("--step", type=int, default=100)
    p.add_argument("--nation", type=int, default=None)
    args = p.parse_args()

    out = OUT / "queries"
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(args.db)
    try:
        args.db = Path(args.db).resolve().relative_to(ROOT).as_posix()   # 명령어 예시는 짧은 상대 경로로
    except ValueError:
        pass
    game = args.game or conn.execute("SELECT MAX(game_id) FROM games").fetchone()[0]
    nation = args.nation if args.nation is not None else pick_nation(conn, game)
    params = {"game_id": game, "step": args.step, "nation_id": nation}

    md = ["# 조회 결과", "", f"DB: `{args.db}`, 게임 {game}", ""]
    done, skipped = [], []
    for name, (sql, title) in cli.COMMANDS.items():
        if "TODO" in sql:
            skipped.append(name)
            continue
        command = f"python src/cli.py --db {args.db} --game {game} {name}"
        if name == "eras":
            command += f" --step {args.step}"
        if name == "history":
            if nation is None:
                skipped.append(name)
                continue
            command += f" --nation {nation}"
        cols, rows = cli.run_query(conn, sql, params)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.print_table(cols, rows, None)
        text = buf.getvalue()
        (out / f"{name}.txt").write_text(f"$ {command}\n{text}", encoding="utf-8")
        shown = rows[:args.rows]
        caption = f"{title}  (게임 {game}" + (f", 나라 {nation}" if name == "history" else "") \
            + (f", 전체 {len(rows)}줄 중 앞 {len(shown)}줄" if len(rows) > len(shown) else f", {len(rows)}줄") + ")"
        table_png(cols, shown, caption, out / f"{name}.png")
        md += [f"## {name}: {title}", "", "```powershell", command, "```", "", "```sql", sql.strip(), "```", "",
               f"결과 {len(rows)}줄" + (f" (앞 {args.rows}줄만 표시)" if len(rows) > args.rows else ""), "",
               "```", "\n".join(text.splitlines()[:args.rows + 2]), "```", ""]
        done.append(name)
    if skipped:
        md += ["## 아직 작성하지 않은 쿼리", "", ", ".join(skipped), ""]
    (out / "queries.md").write_text("\n".join(md), encoding="utf-8")
    print(f"저장: {out}  (완료 {len(done)}개: {', '.join(done) or '-'})")
    if skipped:
        print(f"건너뜀 (TODO): {', '.join(skipped)}")


if __name__ == "__main__":
    main()
