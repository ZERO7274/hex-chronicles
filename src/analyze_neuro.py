"""신경 진화 결과 해석: 신경망이 어떤 처지에서 어느 가중치를 올리고 내리는가.

1. 진화한 신경망을 모든 나라에 넣고 게임 몇 판을 돌려, 나라마다 매 턴의 입력(처지)과 가중치 위치를 기록한다.
2. 입력마다 "보통 움직이는 폭"(10~90 백분위 차이)을 재고, 그만큼 입력이 움직일 때 가중치가 몇 배 바뀌는지 계산한다.
   선형 정책이면 연결 강도 × 입력 폭이다 (tanh 제한 전 값, 로그 척도 → 배율 = e^값).
3. 실제로 겪은 가중치의 폭 (5~95 백분위)도 함께 보여 준다.

  python src/analyze_neuro.py                         (runs/evo/neuro1/best.json)
  python src/analyze_neuro.py --spec runs/evo/neuro1/last.json --maps 4
결과: runs/analysis/<이름>/effects.md, effects.png, trace.png
"""
from __future__ import annotations

import impl_switch  # noqa: F401  (반드시 가장 먼저)

import argparse
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402

import neuro  # noqa: E402
from ai.heuristic import HeuristicAgent  # noqa: E402
from sim import run  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SEED0 = 500_001
FEATURE_LABELS = {"power_share": "국력 비중", "rank": "순위(아래일수록 큼)", "treasury": "국고", "at_war": "전쟁 수",
                  "war_score": "전쟁 점수", "threat": "최대 위협", "noncore": "비코어 비율",
                  "stability": "평균 안정도", "momentum": "기세"}
INK, INK2 = "#191919", "#666666"
# 발산형: 빨강(낮춤) — 회색(변화 없음) — 파랑(높임)  (데이터시각화 지침의 기본 발산 쌍)
DIVERGING = LinearSegmentedColormap.from_list("rb", ["#a82a2b", "#ec4647", "#efefef", "#338ced", "#1757ac"])


def collect(spec, maps: int, turns: int) -> list[tuple]:
    """모든 처음 나라에 신경망 AI를 넣고 기록을 모은다. 반환: [(지도, 나라, 턴, 입력, 위치)]."""
    from config import load_config
    slots = load_config()["map"]["nations"]
    rows = []
    for m in range(maps):
        agents = {}

        def factory(nid):
            if nid < slots:
                agents[nid] = neuro.NeuroAgent(spec[1], spec[2], trace=True)
                return agents[nid]
            return HeuristicAgent()

        run(SEED0 + m, turns, agent_factory=factory)
        for nid, a in agents.items():
            for turn, f, x in a.trace:
                rows.append((m, nid, turn, np.array(f), np.array(x)))
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description="신경 진화 결과 해석")
    p.add_argument("--spec", default=str(ROOT / "runs" / "evo" / "neuro1" / "best.json"))
    p.add_argument("--maps", type=int, default=3)
    p.add_argument("--turns", type=int, default=1200)
    p.add_argument("--name", default=None)
    args = p.parse_args()

    spec = neuro.load_spec(args.spec)
    _, genome, hidden = spec
    rows = collect(spec, args.maps, args.turns)
    F = np.array([r[3] for r in rows])
    X = np.array([r[4] for r in rows])
    lo, hi = np.percentile(F, 10, axis=0), np.percentile(F, 90, axis=0)
    span = hi - lo

    b = np.asarray(genome[:neuro.N_W])
    if hidden == 0:
        _, W, *_ = neuro.split(genome, 0)
        effect = W * span                                       # 입력이 보통 폭만큼 움직일 때 위치 변화 (로그)
    else:                                                       # 은닉층이 있으면 수치로: 한 입력만 lo → hi
        mid = np.median(F, axis=0)
        effect = np.zeros((neuro.N_W, neuro.N_F))
        for j in range(neuro.N_F):
            a, c = mid.copy(), mid.copy()
            a[j], c[j] = lo[j], hi[j]
            effect[:, j] = neuro.position(genome, hidden, c) - neuro.position(genome, hidden, a)
    effect = np.clip(effect, -neuro.ADJ * 2, neuro.ADJ * 2)

    out = ROOT / "runs" / "analysis" / (args.name or Path(args.spec).parent.name + "_" + Path(args.spec).stem)
    out.mkdir(parents=True, exist_ok=True)

    # 표
    base_w = neuro.decode_x(b)
    md = ["# 신경 진화 해석", "", f"- 대상: `{args.spec}`, 은닉 뉴런 {hidden}",
          f"- 기록: 지도 {args.maps}장 × {args.turns}턴, 모든 처음 나라가 이 AI, 나라·턴 {len(rows):,}개", "",
          "## 입력이 보통 움직이는 폭 (10~90 백분위)", "", "| 입력 | 10% | 90% |", "|---|---:|---:|"]
    md += [f"| {FEATURE_LABELS[f]} | {l:.2f} | {h:.2f} |" for f, l, h in zip(neuro.FEATURES, lo, hi)]
    md += ["", "## 가중치별: 기준값, 실제로 쓴 폭, 가장 크게 움직인 입력", "",
           "배율은 그 입력이 10%→90% 값으로 바뀔 때 가중치가 몇 배가 되는가 (aggression은 더하는 값).", "",
           "| 가중치 | 기준값 | 실제 폭 (5~95%) | 가장 큰 영향 | 둘째 |", "|---|---:|---|---|---|"]
    for k, name in enumerate(neuro.NAMES):
        xs = np.clip(X[:, k], -neuro.BOUND, neuro.BOUND)
        w5, w95 = (neuro.decode_x(np.where(np.arange(neuro.N_W) == k, q, b))[name] for q in np.percentile(xs, [5, 95]))
        order = np.argsort(-np.abs(effect[k]))[:2]

        def fx(j):
            e = effect[k, j]
            val = f"{'+' if e >= 0 else ''}{e * neuro.SIGNED_SCALE[name]:.1f}" if name in neuro.SIGNED_SCALE \
                else f"×{math.exp(e):.2f}"
            return f"{FEATURE_LABELS[neuro.FEATURES[j]]} {val}"

        md.append(f"| {name} | {base_w[name]:.3g} | {w5:.3g} ~ {w95:.3g} | {fx(order[0])} | {fx(order[1])} |")
    (out / "effects.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # 그림 1: 효과 지도
    plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False})
    fig, ax = plt.subplots(figsize=(9.5, 6.2))
    lim = max(0.05, float(np.abs(effect).max()))
    im = ax.imshow(effect, cmap=DIVERGING, norm=TwoSlopeNorm(0, -lim, lim), aspect="auto")
    ax.set_xticks(range(neuro.N_F), [FEATURE_LABELS[f] for f in neuro.FEATURES], rotation=35, ha="right",
                  color=INK2, fontsize=9)
    ax.set_yticks(range(neuro.N_W), neuro.NAMES, color=INK2, fontsize=9)
    for i in range(neuro.N_W):
        for j in range(neuro.N_F):
            if abs(effect[i, j]) >= 0.1:
                ax.text(j, i, f"{effect[i, j]:+.1f}", ha="center", va="center", fontsize=7.5,
                        color="white" if abs(effect[i, j]) > lim * 0.6 else INK)
    ax.set_title("처지가 바뀌면 가중치가 어떻게 바뀌나 (로그 척도: +1은 약 2.7배, aggression은 +1이 +20)", loc="left", fontsize=11,
                 fontweight="bold", color=INK)
    cb = fig.colorbar(im, ax=ax, shrink=0.8)
    cb.set_label("파랑: 높임 / 빨강: 낮춤", color=INK2)
    fig.tight_layout()
    fig.savefig(out / "effects.png", dpi=180)
    plt.close(fig)

    # 그림 2: 한 나라의 시간에 따른 주요 가중치
    top = np.argsort(-np.abs(effect).sum(axis=1))[:4]
    m0 = [r for r in rows if r[0] == 0]
    longest = max({r[1] for r in m0}, key=lambda nid: sum(1 for r in m0 if r[1] == nid))
    sel = [r for r in m0 if r[1] == longest]
    turns = [r[2] for r in sel]
    fig, axes = plt.subplots(len(top), 1, figsize=(9, 1.7 * len(top)), sharex=True)
    for ax, k in zip(np.atleast_1d(axes), top):
        name = neuro.NAMES[k]
        vals = [neuro.decode_x(np.where(np.arange(neuro.N_W) == k, r[4][k], b))[name] for r in sel]
        ax.plot(turns, vals, color="#257de0", lw=1.4)
        ax.axhline(base_w[name], color="#c2c2c2", lw=1, ls="--")
        ax.set_ylabel(name, color=INK2, fontsize=9)
        ax.grid(color="#e7e7e7", lw=0.6)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    np.atleast_1d(axes)[0].set_title(f"지도 {SEED0} 나라 {longest}: 영향이 큰 가중치 4개의 변화 (점선: 기준값)",
                                     loc="left", fontsize=10.5, fontweight="bold", color=INK)
    np.atleast_1d(axes)[-1].set_xlabel("턴", color=INK2)
    fig.tight_layout()
    fig.savefig(out / "trace.png", dpi=170)
    plt.close(fig)
    (out / "summary.json").write_text(json.dumps({"effect": effect.tolist(), "lo": lo.tolist(), "hi": hi.tolist()}),
                                      encoding="utf-8")
    print("\n".join(md))
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
