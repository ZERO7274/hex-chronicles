"""ER 다이어그램과 테이블 설명표 만들기.  [AI 작성: 보고서 자료 생성용]

db_sql 의 CREATE 문을 빈 메모리 DB에 실행한 뒤, SQLite에 열·키·외래키를 물어보고 그린다.
그래서 그림은 손으로 옮긴 것이 아니라 실제로 작성한 스키마 그대로다.

  python report/er_diagram.py

결과 (report/out/):
  er_diagram.png / er_diagram.svg   보고서에 넣을 그림
  er_diagram.mmd                    Mermaid 문법 (GitHub·VS Code에서 바로 보임)
  schema.md                         테이블별 열·타입·NOT NULL·키 표
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict

from _common import MONO_FONT, OUT, setup_matplotlib, sql_source

import db_sql as sql

TABLES = ["games", "nations", "rulers", "tiles", "tile_snapshots", "nation_turns",
          "wars", "events", "evo_individuals"]
CREATES = ["CREATE_GAMES", "CREATE_NATIONS", "CREATE_RULERS", "CREATE_TILES", "CREATE_TILE_SNAPSHOTS",
           "CREATE_NATION_TURNS", "CREATE_WARS", "CREATE_EVENTS", "CREATE_EVO_INDIVIDUALS"]

# 그림 배치: 표 → (열, 줄).  관계선이 짧고 겹치지 않도록 정했다.
GRID = {
    "tile_snapshots": (0, 0), "events": (1, 0), "wars": (2, 0), "evo_individuals": (3, 0),
    "tiles": (0, 1), "games": (1, 1), "nations": (2, 1), "nation_turns": (3, 1),
    "rulers": (2, 2),
}
DESCRIPTION = {
    "games": "게임 한 판", "nations": "나라", "rulers": "군주", "tiles": "타일 (고정 정보)",
    "tile_snapshots": "타일 상태 (1년마다)", "nation_turns": "턴별 국가 상태", "wars": "전쟁",
    "events": "사건", "evo_individuals": "진화 학습 개체",
}


def read_schema():
    conn = sqlite3.connect(":memory:")
    for name in CREATES:
        statement = getattr(sql, name)
        if "TODO" in statement:
            raise SystemExit(f"{name} 가 아직 작성되지 않았습니다 (src/db_sql.py)")
        conn.execute(statement)
    schema = {}
    for t in TABLES:
        cols = [{"name": c[1], "type": c[2].upper(), "nn": bool(c[3]), "pk": c[5]}
                for c in conn.execute(f"PRAGMA table_info({t})")]
        groups = defaultdict(lambda: {"from": [], "to": [], "ref": None})
        for fid, _seq, ref, frm, to, *_ in conn.execute(f"PRAGMA foreign_key_list({t})"):
            groups[fid]["from"].append(frm)
            groups[fid]["to"].append(to)
            groups[fid]["ref"] = ref
        fks = [groups[k] for k in sorted(groups)]
        fk_cols = {c for g in fks for c in g["from"]}
        for c in cols:
            c["fk"] = c["name"] in fk_cols
        schema[t] = {"cols": cols, "fks": fks}
    conn.close()
    return schema


def key_mark(c) -> str:
    return ",".join(m for m, on in (("PK", c["pk"]), ("FK", c["fk"])) if on)


# ------------------------------------------------------------------ 그림

BOX_W = 3.0
LINE_H = 0.19
TITLE_H = 0.42
GAP_X = 1.0
GAP_Y = 1.15


def layout(schema):
    heights = {t: TITLE_H + LINE_H * (len(s["cols"]) + 0.6) for t, s in schema.items()}
    n_rows = max(r for _, r in GRID.values()) + 1
    row_h = [max(heights[t] for t, (_, r) in GRID.items() if r == row) for row in range(n_rows)]
    row_y = [sum(row_h[:i]) + GAP_Y * i for i in range(n_rows)]
    boxes = {}
    for t, (col, row) in GRID.items():
        boxes[t] = (col * (BOX_W + GAP_X), row_y[row], BOX_W, heights[t])   # x, y(위), w, h
    width = max(x + w for x, _, w, _ in boxes.values())
    height = max(y + h for _, y, _, h in boxes.values())
    return boxes, width, height


def border_point(box, toward):
    """상자 중심에서 toward 방향으로 나가는 선이 상자 테두리와 만나는 점."""
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    sx = (w / 2) / abs(dx) if dx else float("inf")
    sy = (h / 2) / abs(dy) if dy else float("inf")
    s = min(sx, sy)
    return cx + dx * s, cy + dy * s


def draw(schema, path_png, path_svg):
    plt = setup_matplotlib()
    boxes, width, height = layout(schema)
    margin = 0.4
    fig = plt.figure(figsize=(width + 2 * margin, height + 2 * margin + 0.3))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-margin, width + margin)
    ax.set_ylim(height + margin, -margin - 0.3)
    ax.axis("off")

    line_color = "#5b6472"
    # 관계선 (먼저 그려서 상자 뒤로 가게)
    pair_count = defaultdict(int)
    edges = []
    for child, s in schema.items():
        for fk in s["fks"]:
            pair = tuple(sorted((child, fk["ref"])))
            edges.append((child, fk, pair_count[pair]))
            pair_count[pair] += 1
    for child, fk, k in edges:
        parent = fk["ref"]
        n = pair_count[tuple(sorted((child, parent)))]
        cb, pb = boxes[child], boxes[parent]
        cc = (cb[0] + cb[2] / 2, cb[1] + cb[3] / 2)
        pc = (pb[0] + pb[2] / 2, pb[1] + pb[3] / 2)
        # 같은 두 표 사이에 선이 여럿이면 옆으로 벌린다
        off = (k - (n - 1) / 2) * 0.9
        dx, dy = pc[0] - cc[0], pc[1] - cc[1]
        length = (dx * dx + dy * dy) ** 0.5
        ox, oy = -dy / length * off, dx / length * off
        cc2, pc2 = (cc[0] + ox, cc[1] + oy), (pc[0] + ox, pc[1] + oy)
        a = border_point(cb, (cc2[0] + dx, cc2[1] + dy))
        a = (a[0] + ox, a[1] + oy) if n > 1 else a
        b = border_point(pb, (pc2[0] - dx, pc2[1] - dy))
        b = (b[0] + ox, b[1] + oy) if n > 1 else b
        ax.plot([a[0], b[0]], [a[1], b[1]], color=line_color, lw=1.3, zorder=1)
        # 카디널리티: 부모 쪽 1, 자식 쪽 N
        for (px, py), (qx, qy), label in ((b, a, "1"), (a, b, "N")):
            t = 0.22 / max(((qx - px) ** 2 + (qy - py) ** 2) ** 0.5, 1e-9)
            ax.text(px + (qx - px) * t + 0.08, py + (qy - py) * t - 0.08, label, fontsize=10,
                    fontweight="bold", color="#b4472b", ha="left", va="bottom", zorder=4)
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        ax.text(mx, my, ", ".join(fk["from"]), fontsize=7.5, family=MONO_FONT, ha="center", va="center",
                color="#333", zorder=3,
                bbox=dict(boxstyle="round,pad=0.18", fc="white", ec=line_color, lw=0.6))

    # 표 상자
    for t, (x, y, w, h) in boxes.items():
        ax.add_patch(plt.Rectangle((x, y), w, h, fc="white", ec="#2f3a4a", lw=1.4, zorder=2))
        ax.add_patch(plt.Rectangle((x, y), w, TITLE_H, fc="#2f3a4a", ec="#2f3a4a", lw=1.4, zorder=2))
        ax.text(x + 0.12, y + TITLE_H / 2, t, color="white", fontsize=11, fontweight="bold",
                family=MONO_FONT, va="center", zorder=3)
        ax.text(x + w - 0.12, y + TITLE_H / 2, DESCRIPTION.get(t, ""), color="#d8dee8", fontsize=8,
                ha="right", va="center", zorder=3)
        for i, c in enumerate(schema[t]["cols"]):
            cy = y + TITLE_H + LINE_H * (i + 0.8)
            if c["pk"]:
                ax.add_patch(plt.Rectangle((x + 0.03, cy - LINE_H / 2), w - 0.06, LINE_H,
                                           fc="#fbf1d9", ec="none", zorder=2))
            mark = key_mark(c)
            ax.text(x + 0.1, cy, mark, fontsize=7.5, family=MONO_FONT, fontweight="bold",
                    color="#b4472b" if c["pk"] else "#2c6e9b", va="center", zorder=3)
            ax.text(x + 0.62, cy, c["name"], fontsize=8.5, family=MONO_FONT, va="center", zorder=3,
                    fontweight="bold" if c["pk"] else "normal")
            ax.text(x + 2.25, cy, c["type"], fontsize=7.5, family=MONO_FONT, color="#555", va="center", zorder=3)
            if c["nn"]:
                ax.text(x + w - 0.1, cy, "NN", fontsize=7, family=MONO_FONT, color="#777",
                        ha="right", va="center", zorder=3)

    ax.text(-margin + 0.1, -margin - 0.15,
            "PK 기본키 · FK 외래키 · NN NOT NULL · 선 위 글자는 외래키 열 · 1 : N 관계",
            fontsize=8.5, color="#444", va="center")
    fig.savefig(path_png, dpi=200)
    fig.savefig(path_svg)
    plt.close(fig)


# ------------------------------------------------------------------ 글

def mermaid(schema) -> str:
    lines = ["erDiagram"]
    for child, s in schema.items():
        for fk in s["fks"]:
            lines.append(f'    {fk["ref"]} ||--o{{ {child} : "{", ".join(fk["from"])}"')
    for t, s in schema.items():
        lines.append(f"    {t} {{")
        for c in s["cols"]:
            mark = key_mark(c)
            lines.append(f"        {c['type']} {c['name']}" + (f" {mark}" if mark else "")
                         + (' "NOT NULL"' if c["nn"] else ""))
        lines.append("    }")
    return "\n".join(lines) + "\n"


def schema_md(schema) -> str:
    out = ["# 스키마 요약", "", f"생성에 쓴 SQL: {sql_source()}", ""]
    for t, s in schema.items():
        out += [f"## {t} ({DESCRIPTION.get(t, '')})", "",
                "| 열 | 타입 | NOT NULL | 키 |", "|---|---|---|---|"]
        for c in s["cols"]:
            out.append(f"| {c['name']} | {c['type']} | {'O' if c['nn'] or c['pk'] else ''} | {key_mark(c)} |")
        pk = [c["name"] for c in sorted((c for c in s["cols"] if c["pk"]), key=lambda c: c["pk"])]
        out += ["", f"- 기본키: ({', '.join(pk)})"]
        for fk in s["fks"]:
            out.append(f"- 외래키: ({', '.join(fk['from'])}) → {fk['ref']}({', '.join(fk['to'])})")
        out.append("")
    return "\n".join(out)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    schema = read_schema()
    draw(schema, OUT / "er_diagram.png", OUT / "er_diagram.svg")
    (OUT / "er_diagram.mmd").write_text(mermaid(schema), encoding="utf-8")
    (OUT / "schema.md").write_text(schema_md(schema), encoding="utf-8")
    print(f"SQL: {sql_source()}")
    print(f"저장: {OUT / 'er_diagram.png'}, er_diagram.svg, er_diagram.mmd, schema.md")


if __name__ == "__main__":
    main()
