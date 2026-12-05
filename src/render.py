"""기록된 게임을 지도로 그리기 (PNG 한 장 또는 300년 진행 GIF).  SPEC.md 16절 시각화.

DB의 tiles(지형), tile_snapshots(1년마다 주인·점령·dev), nations(이름·출신)를 읽어 육각 지도를 그린다.
시뮬레이터를 다시 돌리지 않고 기록만으로 재생한다.

  python src/render.py --db runs/game.db --game 1 --turn 600            (PNG 한 장)
  python src/render.py --db runs/game.db --game 1 --gif --step 20       (20턴 = 5년마다 한 장면)
  python src/render.py --db runs/game.db --game 1 --sheet 0 300 600 900 1200   (여러 시점을 한 장에)
  python src/render.py --db runs/maps.db --game 1 2 3 --gif           (여러 게임을 나란히: 같은 지도, 다른 AI)
결과: docs/img/ 아래
"""
from __future__ import annotations

import argparse
import colorsys
import io
import math
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import RegularPolygon  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img"
INK, INK2, EMPTY, RIVER_EDGE, EDGE = "#191919", "#666666", "#ececec", "#338ced", "#ffffff"
R = 1 / math.sqrt(3)                     # 육각형 반지름 (가로 폭 = 1)

plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False})


def nation_color(nid: int, origin: str) -> str:
    """나라마다 고정된 색: 황금각으로 색상을 고르게 흩고, 채도·명도를 번갈아 바꿔 이웃 번호끼리도 구별되게."""
    if origin == "rebel":
        return "#5a5a5a"
    h = (nid * 0.618034) % 1.0
    s = (0.55, 0.70, 0.45)[nid % 3]
    v = (0.85, 0.70, 0.95)[(nid // 3) % 3]
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def center(r: int, c: int) -> tuple[float, float]:
    """짝수 행이 반 칸 오른쪽으로 밀린 배치 (hexmap 과 같음). 0행이 위."""
    return c + (0.5 if r % 2 == 0 else 0.0), -r * 1.5 * R


class Game:
    def __init__(self, conn: sqlite3.Connection, game: int):
        self.conn, self.game = conn, game
        self.rows, self.cols, self.turns, self.seed, self.ai_setup = conn.execute(
            "SELECT rows, cols, turns, seed, ai_setup FROM games WHERE game_id = ?", (game,)).fetchone()
        self.tiles = {tid: (r, c, terrain) for tid, r, c, terrain in conn.execute(
            "SELECT tile_id, r, c, terrain FROM tiles WHERE game_id = ? ORDER BY tile_id", (game,))}
        self.nations = {nid: (name, origin) for nid, name, origin in conn.execute(
            "SELECT nation_id, name, origin FROM nations WHERE game_id = ?", (game,))}
        self.snap_turns = [t for (t,) in conn.execute(
            "SELECT DISTINCT turn FROM tile_snapshots WHERE game_id = ? ORDER BY turn", (game,))]

    def snapshot(self, turn: int) -> dict[int, tuple]:
        """turn 이하의 가장 가까운 스냅샷: tile_id → (owner, occupied_by, dev)."""
        t = max(x for x in self.snap_turns if x <= turn)
        return t, {tid: (o, occ, dev) for tid, o, occ, dev in self.conn.execute(
            "SELECT tile_id, owner, occupied_by, dev FROM tile_snapshots WHERE game_id = ? AND turn = ?",
            (self.game, t))}


def draw(ax, g: Game, turn: int, title: bool = True, labels: bool = True, prefix: str = "") -> None:
    t, snap = g.snapshot(turn)
    owned: dict[int, list] = {}
    for tid, (r, c, terrain) in g.tiles.items():
        owner, occ, dev = snap[tid]
        x, y = center(r, c)
        fill = EMPTY if owner is None else nation_color(owner, g.nations[owner][1])
        ax.add_patch(RegularPolygon((x, y), 6, radius=R * 0.98, orientation=0, facecolor=fill,
                                    edgecolor=RIVER_EDGE if terrain == "river" else EDGE,
                                    linewidth=2.2 if terrain == "river" else 0.8, zorder=1))
        if occ is not None:                                   # 점령: 안쪽에 점령국 색
            ax.add_patch(RegularPolygon((x, y), 6, radius=R * 0.45, orientation=0,
                                        facecolor=nation_color(occ, g.nations[occ][1]), edgecolor=INK,
                                        linewidth=0.6, zorder=2))
        if owner is not None:
            owned.setdefault(owner, []).append((x, y))
    if labels:
        for nid, pts in owned.items():
            if len(pts) < 4 or g.nations[nid][1] == "rebel":
                continue
            mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            lx, ly = min(pts, key=lambda p: (p[0] - mx) ** 2 + (p[1] - my) ** 2)
            ax.text(lx, ly, g.nations[nid][0], ha="center", va="center", fontsize=7.5, color="white",
                    fontweight="bold", zorder=3, path_effects=[pe.withStroke(linewidth=2.2, foreground=INK)])
    ax.set_xlim(-0.7, g.cols + 0.7)
    ax.set_ylim(-(g.rows - 1) * 1.5 * R - 0.8, 0.8)
    ax.set_aspect("equal")
    ax.axis("off")
    if title:
        alive = len([n for n in owned if g.nations[n][1] != "rebel"])
        top = max(owned, key=lambda n: len(owned[n])) if owned else None
        top_txt = f" · 최대: {g.nations[top][0]} ({len(owned[top])}칸)" if top is not None else ""
        ax.set_title(f"{prefix}{t // 4}년 ({t}턴) · 나라 {alive}개{top_txt}", loc="left", fontsize=10, color=INK)


def footer(fig) -> None:
    fig.text(0.01, 0.01, "색: 나라 · 안쪽 작은 육각형: 전쟁 중 점령 · 파란 테두리: 강가 · 회색: 빈 땅 / 반란 세력",
             fontsize=7.5, color=INK2)


AI_LABELS = {"baseline": "기준 AI", "heuristic": "기준 AI", "cma1": "진화 AI (cma1)", "neuro1": "신경 진화 AI",
             "random": "무작위 AI"}


def label(g: Game) -> str:
    return AI_LABELS.get(g.ai_setup, g.ai_setup) + " · "


def frame(games: list[Game], turn: int, size: tuple[float, float]):
    """여러 게임을 세로로 쌓은 한 장면 (게임이 하나면 제목에 AI 이름을 붙이지 않는다)."""
    n = len(games)
    fig, axes = plt.subplots(n, 1, figsize=(size[0], size[1] * n + 0.1))
    for ax, g in zip(fig.axes, games):
        draw(ax, g, turn, prefix=label(g) if n > 1 else "")
    footer(fig)
    fig.tight_layout(rect=(0, 0.05 / n, 1, 1))
    return fig


def main() -> None:
    p = argparse.ArgumentParser(description="기록된 게임을 지도로 그리기")
    p.add_argument("--db", default=str(ROOT / "runs" / "game.db"))
    p.add_argument("--game", type=int, nargs="+", default=[1], help="게임 번호 (여러 개면 나란히)")
    p.add_argument("--turn", type=int, default=None, help="PNG 한 장 (기본: 마지막 턴)")
    p.add_argument("--gif", action="store_true", help="게임 전체 진행 GIF")
    p.add_argument("--step", type=int, default=20, help="GIF 장면 간격 (턴)")
    p.add_argument("--frame-ms", type=int, default=180, help="GIF 장면 하나를 보여 주는 시간 (밀리초)")
    p.add_argument("--sheet", type=int, nargs="+", default=None, help="여러 시점을 한 장에 (턴 목록)")
    p.add_argument("--name", default=None, help="파일 이름 앞부분 (기본: map_game<번호>)")
    args = p.parse_args()

    conn = sqlite3.connect(args.db)
    games = [Game(conn, k) for k in args.game]
    g = games[0]
    OUT.mkdir(parents=True, exist_ok=True)
    stem = args.name or "map_game" + "_".join(str(k) for k in args.game)
    size = (g.cols * 0.42 + 0.6, g.rows * 0.42 * 1.5 * R + 0.9)

    if args.sheet:                                   # 행: 게임, 열: 시점 (게임이 하나면 3열로 접는다)
        n = len(args.sheet)
        if len(games) == 1:
            cols = min(n, 3)
            cells = [(g, turn) for turn in args.sheet]
        else:
            cols = n
            cells = [(gg, turn) for gg in games for turn in args.sheet]
        rows = math.ceil(len(cells) / cols)
        fig, axes = plt.subplots(rows, cols, figsize=(size[0] * cols, size[1] * rows + 0.3))
        for ax in fig.axes:
            ax.axis("off")
        for ax, (gg, turn) in zip(fig.axes, cells):
            draw(ax, gg, turn, prefix=label(gg) if len(games) > 1 else "")
        footer(fig)
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        path = OUT / f"{stem}_sheet.png"
        fig.savefig(path, dpi=160)
    elif args.gif:
        from PIL import Image
        frames = []
        turns = list(range(0, g.turns + 1, args.step))
        if turns[-1] != g.turns:
            turns.append(g.turns)
        for turn in turns:
            fig = frame(games, turn, size)
            buf = io.BytesIO()
            fig.savefig(buf, dpi=110, format="png")
            plt.close(fig)
            buf.seek(0)
            frames.append(Image.open(buf).convert("P", palette=Image.ADAPTIVE, colors=128))
        durations = [args.frame_ms] * (len(frames) - 1) + [2500]  # 마지막 장면은 오래 보여 준다
        path = OUT / f"{stem}.gif"
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    else:
        turn = g.turns if args.turn is None else args.turn
        fig = frame(games, turn, size)
        path = OUT / f"{stem}_t{turn}.png"
        fig.savefig(path, dpi=170)
    print(f"저장: {path}")


if __name__ == "__main__":
    main()
