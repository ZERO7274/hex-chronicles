"""범위 성능 시험: 학습에서 허용 범위 끝(±3)에 붙었던 가중치를 더 밀면 실제로 더 강해지는가.

cma1 의 대표 해(분포 평균)를 기준으로, 범위 끝에 붙었던 가중치 하나만 x = 3(지금 범위 끝), 5, 8 로 옮긴다.
각 변형을 학습에 쓰지 않은 지도에서 기준 휴리스틱과 반반 섞어 붙인다 (evolve.check 와 같은 방식).
모든 변형이 같은 지도·같은 자리에서 뛰므로, x=3 과의 차이는 짝 비교로 본다 (지도 운이 상쇄됨).

  python src/range_test.py
  python src/range_test.py --maps 12 --run cma1
결과: runs/range_test/<run>.json, .md
"""
from __future__ import annotations

import impl_switch  # noqa: F401  (반드시 가장 먼저)

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np

import evolve
from config import load_config

ROOT = Path(__file__).resolve().parent.parent
SEED0 = 400_001
LEVELS = [3, 5, 8]


def main() -> None:
    p = argparse.ArgumentParser(description="범위 끝에 붙은 가중치를 더 밀면 강해지는가")
    p.add_argument("--run", default="cma1")
    p.add_argument("--maps", type=int, default=12)
    p.add_argument("--turns", type=int, default=1200)
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = p.parse_args()

    state = json.loads((ROOT / "runs" / "evo" / args.run / "state.json").read_text(encoding="utf-8"))
    mean = np.array(state["optimizer"]["mean"])
    pinned = [k for k, x in zip(evolve.NAMES, mean) if abs(x) >= evolve.X_BOUND - 0.1]
    print(f"범위 끝(±{evolve.X_BOUND})에 붙은 가중치: {', '.join(pinned)}")

    evolve.X_BOUND = 99.0                                 # 이 시험에서는 자르지 않는다
    base_x = np.clip(mean, -3, 3)                          # cma1 이 실제로 쓴 값 (±3에서 잘린 것)
    variants = {"cma1 (x=3)": base_x}
    for k in pinned:
        i = evolve.NAMES.index(k)
        for lv in LEVELS[1:]:
            x = base_x.copy()
            x[i] = np.sign(mean[i]) * lv
            variants[f"{k} x={'+' if mean[i] > 0 else '-'}{lv}"] = x

    slots = load_config()["map"]["nations"]
    seeds = list(range(SEED0, SEED0 + args.maps))
    runner = evolve.Runner(args.workers)
    t0 = time.time()
    try:
        base = evolve.baseline(runner, seeds, args.turns, slots)
        tasks, owner = [], []
        for name, x in variants.items():
            w = evolve.decode(x)
            for seed in seeds:
                for parity in (0, 1):
                    mine = [slot % 2 == parity for slot in range(slots)]
                    tasks.append((seed, [w if m else None for m in mine], args.turns))
                    owner.append((name, seed, mine))
        print(f"변형 {len(variants)}개 × 지도 {len(seeds)} × 2판 = {len(tasks)}판 ...", flush=True)
        results = runner.map(tasks)
    finally:
        runner.close()

    gains: dict[str, dict] = {name: {} for name in variants}       # (seed, slot) → 기준 대비
    alive: dict[str, list] = {name: [] for name in variants}
    for (name, seed, mine), r in zip(owner, results):
        for slot in range(slots):
            if mine[slot]:
                gains[name][(seed, slot)] = r["mean"][slot] - base[seed][slot]
                alive[name].append(r["alive"][slot])
    ref = gains["cma1 (x=3)"]
    rows = []
    for name in variants:
        g = np.array(list(gains[name].values()))
        d = np.array([gains[name][k] - ref[k] for k in ref])
        rows.append({"variant": name, "gain": float(g.mean()), "gain_se": float(g.std(ddof=1) / np.sqrt(len(g))),
                     "diff": float(d.mean()), "diff_se": float(d.std(ddof=1) / np.sqrt(len(d))),
                     "survival": float(np.mean(alive[name]))})

    out = ROOT / "runs" / "range_test"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.run}.json").write_text(json.dumps({"seeds": seeds, "turns": args.turns, "rows": rows},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# 범위 성능 시험", "",
          f"- 기준: {args.run} 대표 해. 범위 끝에 붙었던 가중치 하나만 x=5, 8로 옮김 (x=3이 원래 범위 끝)",
          f"- 학습에 쓰지 않은 지도 {len(seeds)}장 (시드 {SEED0}~), 지도마다 짝수/홀수 자리를 바꾼 두 판, {args.turns}턴",
          "- 기준 대비: 같은 지도·같은 자리의 기준 휴리스틱보다 게임 평균 국력 비중이 얼마나 큰가",
          "- x=3과의 차이: 같은 지도·같은 자리에서 짝지은 차이 (±는 표준오차)", "",
          "| 변형 | 기준 대비 | x=3과의 차이 | 생존율 |", "|---|---:|---:|---:|"]
    md += [f"| {r['variant']} | {r['gain']:+.4f} ± {r['gain_se']:.4f} | {r['diff']:+.4f} ± {r['diff_se']:.4f} | "
           f"{r['survival']:.0%} |" for r in rows]
    (out / f"{args.run}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\n{time.time() - t0:.0f}초.  저장: {out}")


if __name__ == "__main__":
    main()
