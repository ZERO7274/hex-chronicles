"""학습·비교 실험 그래프 (README용 PNG).  SPEC.md 16절.

  python src/viz.py                          (runs/evo/cma1, ga1 과 runs/compare/ai_evolved, ga1)
  python src/viz.py --runs cma1 ga1 --compare ai_evolved ga1

결과: docs/img/
  learning_curve.png   세대별 확인 점수 (학습에 안 쓴 지도에서 기준 AI 대비 평균 국력 비중 차이)
  worlds.png           모두 기준 / 모두 진화 / 반반 세계의 지표 비교 (작은 그림 여러 개)
  weights.png          기본 가중치 대비 진화 가중치 배율 (로그 눈금)
"""
from __future__ import annotations

import argparse
import json
import tomllib
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img"

# 색: 검증된 기본 범주 팔레트의 앞 칸부터 고정 순서로 (데이터시각화 지침의 기본 팔레트)
SERIES = ["#257de0", "#f47230", "#00b894"]       # 1 CMA-ES(=진화 AI)  2 GA  3 반반 세계
BASE = "#9a9a9a"                                   # 기준 AI는 비교 대상이라 중립 회색
INK, INK2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
LABELS = {"cma": "CMA-ES", "ga": "GA"}

plt.rcParams.update({
    "font.family": "Malgun Gothic", "axes.unicode_minus": False, "font.size": 10,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.6, "axes.axisbelow": True, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
    "axes.titlecolor": INK, "axes.titlesize": 11, "axes.titleweight": "bold", "legend.frameon": False,
})


def load_run(run_id: str) -> tuple[str, list[dict]]:
    d = ROOT / "runs" / "evo" / run_id
    algo = json.loads((d / "state.json").read_text(encoding="utf-8"))["args"]["algo"]
    hist = [json.loads(l) for l in (d / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    return algo, hist


def learning_curve(runs: list[str]) -> None:
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    ax.axhline(0, color=AXIS, lw=1)
    for i, run_id in enumerate(runs):
        algo, hist = load_run(run_id)
        pts = [(h["gen"] + 1, h["check"]["gain"], h["check"]["gain_se"]) for h in hist if "check" in h]
        x = [0] + [p[0] for p in pts]
        y = [0.0] + [p[1] for p in pts]                  # 0세대 = 기본 가중치 그대로 = 기준과 같음
        se = [0.0] + [p[2] for p in pts]
        c = SERIES[i]
        ax.fill_between(x, [a - b for a, b in zip(y, se)], [a + b for a, b in zip(y, se)], color=c, alpha=0.12, lw=0)
        ax.plot(x, y, color=c, lw=2, marker="o", ms=4.5, mec=SURFACE, mew=1.5, label=LABELS.get(algo, algo))
        ax.set_xlim(-2, x[-1] * 1.22)
        ax.annotate(f"{LABELS.get(algo, algo)}  {y[-1]:+.3f}", (x[-1], y[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", color=INK, fontsize=9)
    ax.text(ax.get_xlim()[1], 0.001, "기준 AI와 같음 ", color=INK2, fontsize=8.5, va="bottom", ha="right")
    ax.set_xlabel("세대")
    ax.set_ylabel("기준 AI 대비 평균 국력 비중 차이")
    ax.set_title("학습 곡선: 학습에 쓰지 않은 지도 6장에서 확인 (띠: ±1 표준오차)", loc="left")
    if len(runs) > 1:
        ax.legend(loc="upper left", ncol=len(runs))
    fig.tight_layout()
    fig.savefig(OUT / "learning_curve.png", dpi=180)
    plt.close(fig)


PANELS = [("n_alive_initial", "살아남은 처음 나라 수", "{:.1f}"),
          ("rebellions", "반란 수", "{:.0f}"),
          ("wars", "전쟁 수", "{:.0f}"),
          ("top_share", "마지막 최강국의 국력 비중", "{:.2f}")]
WORLDS = [("baseline", "모두 기준"), ("evolved", "모두 진화"), ("mixed", "반반")]


def worlds(name: str) -> None:
    summary = json.loads((ROOT / "runs" / "compare" / name / "results.json").read_text(encoding="utf-8"))["summary"]
    fig, axes = plt.subplots(1, len(PANELS), figsize=(10.5, 3.3))
    for ax, (key, title, fmt) in zip(axes, PANELS):
        vals = [summary[w][key] for w, _ in WORLDS]
        xs = range(len(WORLDS))
        ax.bar(xs, [v[0] for v in vals], width=0.62, color=[BASE, SERIES[0], SERIES[2]],
               yerr=[v[1] for v in vals], ecolor=INK2, capsize=3, error_kw={"lw": 1})
        for x, (m, s) in zip(xs, vals):
            ax.text(x, m + s, fmt.format(m), ha="center", va="bottom", fontsize=9, color=INK)
        ax.set_xticks(list(xs), [label for _, label in WORLDS])
        ax.set_title(title, loc="left", fontsize=10)
        ax.grid(axis="x", visible=False)
        ax.margins(y=0.15)
    d = summary["mixed_detail"]
    fig.suptitle(f"세 가지 세계 비교 (지도 20장 × 1200턴, 막대: 평균 ± 표준오차).   반반 세계에서 같은 자리 짝 비교: "
                 f"진화 AI가 더 큰 자리 {d['paired_win_rate']:.0%}",
                 x=0.01, ha="left", fontsize=10.5, color=INK, fontweight="bold")
    fig.tight_layout()
    fig.savefig(OUT / "worlds.png", dpi=180)
    plt.close(fig)


def weights(runs: list[str]) -> None:
    default = tomllib.loads((ROOT / "config" / "ai_default.toml").read_text(encoding="utf-8"))["weights"]
    names = [k for k in default if k != "aggression"]          # 기본값이 0이라 배율로 못 그린다
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    ax.axvline(1, color=AXIS, lw=1)
    offs = [-0.15, 0.15]
    notes = []
    for i, run_id in enumerate(runs):
        algo, hist = load_run(run_id)
        rep = hist[-1]["representative"]
        ratios = [rep[k] / default[k] for k in names]
        ys = [j + offs[i % 2] for j in range(len(names))]
        ax.scatter(ratios, ys, s=42, color=SERIES[i], edgecolor=SURFACE, linewidth=1.5, zorder=3,
                   label=LABELS.get(algo, algo))
        notes.append(f"{LABELS.get(algo, algo)} aggression {rep['aggression']:+.2f}")
    ax.set_xscale("log")
    ax.set_xlim(1 / 25, 25)
    ax.set_xticks([0.05, 0.2, 1, 5, 20], ["×0.05", "×0.2", "×1", "×5", "×20"])
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.axvspan(1 / 25, 0.0498, color=GRID, alpha=0.6, lw=0)
    ax.axvspan(20.09, 25, color=GRID, alpha=0.6, lw=0)
    ax.set_title("진화한 가중치 ÷ 기본 가중치 (회색 띠: 허용 범위 밖)" if len(runs) > 1
                 else f"{LABELS.get(algo, algo)}로 진화한 가중치 ÷ 기본 가중치 (회색 띠: 허용 범위 밖)", loc="left")
    ax.text(0.99, -0.12, "기본값 0인 aggression(호전성): " + ", ".join(notes), transform=ax.transAxes,
            ha="right", fontsize=8.5, color=INK2)
    if len(runs) > 1:
        ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=len(runs), handletextpad=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "weights.png", dpi=180)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description="README용 그래프")
    p.add_argument("--runs", nargs="+", default=["cma1", "ga1"])
    p.add_argument("--compare", default="ai_evolved", help="worlds.png 에 쓸 비교 실험 이름")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    runs = [r for r in args.runs if (ROOT / "runs" / "evo" / r / "history.jsonl").exists()]
    learning_curve(runs)
    weights(runs)
    worlds(args.compare)
    print(f"저장: {OUT}  (학습 기록 {', '.join(runs)})")


if __name__ == "__main__":
    main()
