"""포화 시험: 가중치를 얼마나 크게(작게) 하면 더 바꿔도 AI 행동이 똑같아지는가.

진화 학습의 안전 범위를 감으로 정하지 않기 위한 실험이다.
같은 시드의 게임은 완전히 재현되므로, 가중치 하나만 바꿔 돌린 두 판의 사건 기록과 지도가
한 턴도 다르지 않으면 그 사이의 값들은 행동이 같다 (= 그 구간에 더 나은 값이 있을 수 없다).

방법: 기준점(기본 가중치 또는 학습된 가중치)에서 가중치 하나를 로그 척도로 x = ±3, ±5, ±8, ±12 로 바꿔
      처음 나라가 모두 그 가중치를 쓰는 게임을 지도 여러 장에서 돌린다.
      이웃한 두 값(예: 5와 8)의 결과가 모든 지도에서 같으면 "그 구간에서 포화".
      aggression(부호 있는 가중치)은 로그 대신 기준값 + x.

  python src/saturation.py                                     (기준점: config/ai_evolved.toml)
  python src/saturation.py --base config/ai_default.toml --name default
결과: runs/saturation/<이름>.json, .md
"""
from __future__ import annotations

import impl_switch  # noqa: F401  (반드시 가장 먼저)

import argparse
import hashlib
import json
import math
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ai.heuristic import HeuristicAgent, load_weights
from evolve import SIGNED
from sim import run

ROOT = Path(__file__).resolve().parent.parent
LEVELS = [3, 5, 8, 12]
SEED0 = 300_001


def signature(s) -> str:
    """게임 결과의 지문: 모든 사건(턴, 종류, 나라, 타일)과 마지막 지도 주인."""
    h = hashlib.sha1()
    for e in s.events:
        h.update(repr((e["turn"], e["type"], e["a"], e["b"], e["tile"])).encode())
    h.update(repr([t.owner for t in s.tiles]).encode())
    return h.hexdigest()


def play(task: tuple) -> tuple:
    key, name, sign, level, seed, weights, turns = task
    try:
        s = run(seed, turns, agent_factory=lambda nid: HeuristicAgent(weights))
    except (OverflowError, ZeroDivisionError, ValueError) as e:       # 극단값에서 계산이 깨지는 경우도 결과다
        return key, name, sign, level, seed, f"ERROR {type(e).__name__}: {e}"
    return key, name, sign, level, seed, signature(s)


def shifted(base: dict, default: dict, name: str, x: float) -> dict:
    """기준점에서 가중치 하나를 '기본값 기준 x' 위치로 옮긴다 (evolve.decode 와 같은 척도)."""
    w = dict(base)
    w[name] = default[name] + x if name in SIGNED else default[name] * math.exp(x)
    return w


def main() -> None:
    p = argparse.ArgumentParser(description="가중치 포화 시험")
    p.add_argument("--base", default=str(ROOT / "config" / "ai_evolved.toml"))
    p.add_argument("--name", default="evolved")
    p.add_argument("--maps", type=int, default=3)
    p.add_argument("--turns", type=int, default=400)
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = p.parse_args()

    default = load_weights()
    base = load_weights(args.base)
    seeds = list(range(SEED0, SEED0 + args.maps))
    tasks = []
    for name in default:
        for sign in (1, -1):
            for level in LEVELS:
                w = shifted(base, default, name, sign * level)
                for seed in seeds:
                    tasks.append((f"{name}{'+' if sign > 0 else '-'}{level}", name, sign, level, seed, w, args.turns))
    print(f"{len(tasks)}판 (가중치 {len(default)} × 방향 2 × 단계 {len(LEVELS)} × 지도 {len(seeds)}) × {args.turns}턴 ...",
          flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(args.workers) as pool:
        results = list(pool.map(play, tasks, chunksize=2))

    sig = {(n, sg, lv, sd): h for _, n, sg, lv, sd, h in results}
    rows = []
    for name in default:
        row = {"name": name}
        for sign in (1, -1):
            # 이웃한 두 단계의 결과가 모든 지도에서 같은지
            same = [all(sig[(name, sign, a, sd)] == sig[(name, sign, b, sd)] for sd in seeds)
                    for a, b in zip(LEVELS, LEVELS[1:])]
            # 포화가 시작되는 단계: 그 단계부터 끝까지 모두 같아지는 첫 단계
            start = None
            for i in range(len(same)):
                if all(same[i:]):
                    start = LEVELS[i]
                    break
            errors = sorted({lv for lv in LEVELS for sd in seeds if sig[(name, sign, lv, sd)].startswith("ERROR")})
            row["+" if sign > 0 else "-"] = {"pairs_same": same, "saturated_from": start, "error_levels": errors}
        rows.append(row)

    out = ROOT / "runs" / "saturation"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.name}.json").write_text(json.dumps({"base": args.base, "levels": LEVELS, "seeds": seeds,
                                                       "turns": args.turns, "rows": rows}, ensure_ascii=False,
                                                      indent=1), encoding="utf-8")
    pair_names = [f"{a}→{b}" for a, b in zip(LEVELS, LEVELS[1:])]

    def cell(d):
        marks = " ".join("=" if s else "≠" for s in d["pairs_same"])
        sat = f"±{d['saturated_from']}부터 포화" if d["saturated_from"] else "**12까지도 변함**"
        err = f", **±{','.join(map(str, d['error_levels']))}에서 계산 오류**" if d["error_levels"] else ""
        return f"{marks}  ({sat}{err})"

    md = ["# 포화 시험", "",
          f"- 기준점: `{Path(args.base).resolve().relative_to(ROOT).as_posix()}`, 지도 {len(seeds)}장 × {args.turns}턴, "
          "처음 나라가 모두 같은 가중치",
          f"- 단계 쌍: {', '.join(pair_names)} (로그 척도, aggression은 더하기). "
          "`=` 모든 지도에서 사건 기록과 지도가 완전히 같음, `≠` 하나라도 다름", "",
          "| 가중치 | 키우는 쪽 (+) | 줄이는 쪽 (−) |", "|---|---|---|"]
    md += [f"| {r['name']} | {cell(r['+'])} | {cell(r['-'])} |" for r in rows]
    (out / f"{args.name}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\n{time.time() - t0:.0f}초.  저장: {out}")


if __name__ == "__main__":
    main()
