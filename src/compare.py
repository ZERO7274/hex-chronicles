"""비교 실험: 기준 휴리스틱 세계 / 진화 AI 세계 / 반반 섞인 세계.  SPEC.md 16절.

학습에도, 학습 중 확인에도 쓰지 않은 지도(시드 200001~)에서 세 가지 세계를 돌리고 비교한다.
  baseline : 처음 나라 모두 기준 휴리스틱 (config/ai_default.toml)
  evolved  : 처음 나라 모두 진화 AI (config/ai_evolved.toml)
  mixed    : 짝수 자리 진화 / 홀수 자리 기준, 그리고 자리를 바꾼 판. 지도마다 두 판
게임 중 새로 생긴 나라(독립·부활)는 어느 세계에서나 기준 휴리스틱이다.

지표 (판마다 계산해 평균 ± 표준오차)
  살아남은 처음 나라 수, 마지막에 살아 있는 나라 수, 최강국이 바뀐 횟수(1년 단위),
  마지막 최강국 비중, 국력 집중도(HHI = Σ 비중²), 전쟁 수, 반란 수
  섞인 세계: 진화·기준 각각의 게임 평균 국력 비중과 생존율

  python src/compare.py                      (지도 20장)
  python src/compare.py --maps 5 --turns 300 (빠른 확인)
결과: runs/compare/<이름>/results.json, summary.md
"""
from __future__ import annotations

import impl_switch  # noqa: F401  (반드시 가장 먼저)

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from neuro import load_spec, make_agent
from config import load_config
from economy import national_power
from sim import run

ROOT = Path(__file__).resolve().parent.parent
SEED0 = 200_001


class WorldTracker:
    """턴마다 살아 있는 모든 나라의 국력 비중을 보고 지표를 누적한다."""

    def __init__(self, slots: int, every: int = 4, half: int | None = None):
        self.slots, self.every, self.half = slots, every, half
        self.total = [0.0] * slots
        self.turns = 0
        self.leader = None
        self.leader_changes = 0
        self.leader_changes_late = 0          # 후반(half 이후) 최강국 교체
        self.owners_half: list | None = None  # half 턴의 타일 주인 (후반 영토 변화 측정용)
        self.final: dict[int, float] = {}

    def start_game(self, s, ai_setup: str = "") -> None:
        pass

    def record_turn(self, s) -> None:
        power = {n.id: national_power(s, n.id) for n in s.nations.values() if n.alive and n.origin != "rebel"}
        whole = sum(power.values()) or 1.0
        shares = {k: v / whole for k, v in power.items()}
        for i in range(self.slots):
            self.total[i] += shares.get(i, 0.0)
        self.turns += 1
        if s.turn % self.every == 0 and shares:
            top = max(shares, key=lambda k: (shares[k], -k))
            if self.leader is not None and top != self.leader:
                self.leader_changes += 1
                if self.half is not None and s.turn > self.half:
                    self.leader_changes_late += 1
            self.leader = top
        if self.half is not None and s.turn == self.half:
            self.owners_half = [t.owner for t in s.tiles]
        self.final = shares

    def finish(self, s) -> None:
        pass


def play(task: tuple) -> dict:
    world, seed, slot_weights, turns, *rest = task
    mask = rest[0] if rest else [w is not None for w in slot_weights]     # 자리마다 "진화 AI인가"
    slots = len(slot_weights)
    tracker = WorldTracker(slots, half=turns // 2)
    s = run(seed, turns, agent_factory=lambda nid: make_agent(slot_weights[nid] if nid < slots else None),
            recorder=tracker, ai_setup=world)
    alive = [n for n in s.nations.values() if n.alive and n.origin != "rebel"]
    shares = sorted(tracker.final.values(), reverse=True)
    return {
        "world": world, "seed": seed, "evolved": list(mask),
        "mean_share": [t / max(1, tracker.turns) for t in tracker.total],
        "alive_initial": [s.nations[i].alive for i in range(slots)],
        "n_alive_initial": sum(s.nations[i].alive for i in range(slots)),
        "n_alive": len(alive),
        "leader_changes": tracker.leader_changes,
        "top_share": shares[0] if shares else 0.0,
        "hhi": float(sum(x * x for x in shares)),
        "wars": sum(1 for w in s.wars.values() if not w.is_rebellion),
        "rebellions": sum(1 for w in s.wars.values() if w.is_rebellion),
        # 역사가 멈췄는가: 후반 절반 동안 주인이 바뀐 타일 비율, 후반의 최강국 교체 횟수
        "late_change": (sum(a != t.owner for a, t in zip(tracker.owners_half, s.tiles)) / len(s.tiles)
                        if tracker.owners_half else 0.0),
        "leader_changes_late": tracker.leader_changes_late,
    }


def mean_se(xs) -> tuple[float, float]:
    xs = np.asarray(xs, dtype=float)
    return float(xs.mean()), float(xs.std(ddof=1) / np.sqrt(len(xs))) if len(xs) > 1 else 0.0


METRICS = [("n_alive_initial", "살아남은 처음 나라 수"), ("n_alive", "마지막에 살아 있는 나라"),
           ("leader_changes", "최강국 교체 횟수"), ("top_share", "마지막 최강국 비중"),
           ("hhi", "국력 집중도 HHI"), ("wars", "전쟁 수"), ("rebellions", "반란 수"),
           ("late_change", "후반 절반 동안 주인이 바뀐 타일 비율"), ("leader_changes_late", "후반 절반의 최강국 교체")]


def _rel(path) -> str:
    p = Path(path).resolve()
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def summarize(results: list[dict], args, weights_path: Path) -> tuple[dict, str]:
    by = {w: [r for r in results if r["world"] == w] for w in ("baseline", "evolved", "mixed")}
    summary = {w: {k: mean_se([r[k] for r in rs]) for k, _ in METRICS} for w, rs in by.items()}
    # 섞인 세계: 진화 자리와 기준 자리 비교 (같은 지도, 같은 자리에서 서로 바꿔 둔 두 판)
    ev_share, bs_share, ev_alive, bs_alive, paired = [], [], [], [], []
    for r in by["mixed"]:
        for i, is_ev in enumerate(r["evolved"]):
            (ev_share if is_ev else bs_share).append(r["mean_share"][i])
            (ev_alive if is_ev else bs_alive).append(r["alive_initial"][i])
    twin = {}
    for r in by["mixed"]:
        for i, is_ev in enumerate(r["evolved"]):
            twin.setdefault((r["seed"], i), {})[is_ev] = r["mean_share"][i]
    paired = [v[True] - v[False] for v in twin.values() if len(v) == 2]
    summary["mixed_detail"] = {
        "evolved_mean_share": mean_se(ev_share), "baseline_mean_share": mean_se(bs_share),
        "paired_gain": mean_se(paired), "paired_win_rate": float(np.mean([g > 0 for g in paired])),
        "evolved_survival": float(np.mean(ev_alive)), "baseline_survival": float(np.mean(bs_alive))}

    A = "진화"
    B = Path(args.against).stem if args.against else "기준"
    fmt = lambda m: f"{m[0]:.3f} ± {m[1]:.3f}"                    # noqa: E731  비중·집중도
    cnt = lambda m: f"{m[0]:.1f} ± {m[1]:.1f}"                     # noqa: E731  개수
    md = ["# 비교 실험", "",
          f"- 지도 {args.maps}장 (시드 {SEED0}~{SEED0 + args.maps - 1}, 학습·확인에 쓰지 않음), 판마다 {args.turns}턴",
          f"- 진화 AI: `{_rel(weights_path)}`",
          f"- 상대 AI: `{_rel(args.against)}`" if args.against
          else "- 상대 AI: 기준 휴리스틱 (config/ai_default.toml)",
          f"- 구현: {impl_switch.CHOICES}", f"- 일시: {time.strftime('%Y-%m-%d %H:%M')}", "",
          "## 세계별 지표 (판 평균 ± 표준오차)", "",
          f"| 지표 | 모두 {B} | 모두 {A} | 반반 |", "|---|---:|---:|---:|"]
    for k, label in METRICS:
        f = fmt if k in ("top_share", "hhi", "late_change") else cnt
        md.append(f"| {label} | {f(summary['baseline'][k])} | {f(summary['evolved'][k])} | {f(summary['mixed'][k])} |")
    d = summary["mixed_detail"]
    md += ["", f"## 반반 세계: {A} AI 대 {B} AI", "",
           f"같은 지도·같은 자리에서 {A}와 {B}를 바꿔 둔 두 판을 짝지어 비교했다.", "",
           f"| 지표 | {A} | {B} |", "|---|---:|---:|",
           f"| 게임 평균 국력 비중 | {fmt(d['evolved_mean_share'])} | {fmt(d['baseline_mean_share'])} |",
           f"| {args.turns // 4}년 생존율 | {d['evolved_survival']:.0%} | {d['baseline_survival']:.0%} |", "",
           f"짝 비교 ({A} − {B}): 평균 {fmt(d['paired_gain'])}, {A} 쪽이 큰 자리 {d['paired_win_rate']:.0%}"]
    return summary, "\n".join(md) + "\n"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="기준 / 진화 / 섞인 세계 비교")
    p.add_argument("--weights", default=str(ROOT / "config" / "ai_evolved.toml"),
                   help="비교할 AI: .toml(고정 가중치) 또는 .json(신경 진화 best.json)")
    p.add_argument("--maps", type=int, default=20)
    p.add_argument("--turns", type=int, default=1200)
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    p.add_argument("--name", default=None, help="결과 폴더 이름 (기본: 가중치 파일 이름)")
    p.add_argument("--against", default=None,
                   help="상대 AI 파일 (기본: 기준 휴리스틱). 예: 신경 진화 대 cma1 을 직접 맞붙일 때 config/ai_evolved.toml")
    args = p.parse_args(argv)

    weights_path = Path(args.weights).resolve()
    evolved = load_spec(weights_path)            # .toml 고정 가중치 또는 .json 신경 진화
    other = load_spec(Path(args.against).resolve()) if args.against else None   # None = 기준 휴리스틱
    slots = load_config()["map"]["nations"]
    seeds = list(range(SEED0, SEED0 + args.maps))
    tasks = []
    for seed in seeds:
        tasks.append(("baseline", seed, [other] * slots, args.turns, [False] * slots))
        tasks.append(("evolved", seed, [evolved] * slots, args.turns, [True] * slots))
        for parity in (0, 1):
            mask = [i % 2 == parity for i in range(slots)]
            tasks.append(("mixed", seed, [evolved if m else other for m in mask], args.turns, mask))
    print(f"{len(tasks)}판 ({args.maps}지도 × 4) × {args.turns}턴, 병렬 {args.workers} ...", flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(args.workers) as pool:
        results = list(pool.map(play, tasks))
    summary, md = summarize(results, args, weights_path)
    out = ROOT / "runs" / "compare" / (args.name or weights_path.stem)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({"summary": summary, "games": results}, ensure_ascii=False),
                                      encoding="utf-8")
    (out / "summary.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"{time.time() - t0:.0f}초.  저장: {out}")


if __name__ == "__main__":
    main()
