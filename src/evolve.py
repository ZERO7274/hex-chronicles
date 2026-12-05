"""진화 학습: 휴리스틱 AI를 CMA-ES(또는 GA)로 최적화한다.  SPEC.md 14절.

학습 대상 (--model)
  fixed : 가중치 13개 (어떤 상황에서나 같은 값)
  neuro : 신경 진화. 나라의 처지를 보고 가중치를 매 턴 조정하는 작은 신경망 (src/neuro.py). 대각 CMA-ES

한 세대
  1. 최적화기가 후보를 낸다. 개체 수는 나라 수(config [map] nations, 지금 20)의 배수 (--popsize).
  2. 학습용 지도(시드) 중 --games 개를 고르고, 지도마다 개체들을 무작위로 나라 수만큼씩 묶어 한 판씩 돌린다.
     그래서 한 판으로 나라 수만큼 동시에 평가하고, 개체마다 여러 지도·여러 자리를 겪는다 (자리 돌리기).
  3. 적합도 = 평균 over 판 [ 그 판에서 내 나라의 게임 전체 평균 국력 비중
                            − 같은 지도·같은 자리에서 기준 휴리스틱이 낸 평균 국력 비중 ]
     기준 결과는 지도마다 한 번만 계산해 runs/evo/baseline_*.json 에 저장해 둔다.
     신경 진화는 선택할 때만 신경망 연결 강도의 L2 벌점(--l2 × Σ연결²)을 뺀다 (과적합 방지).
  4. --check-every 세대마다 대표 해(CMA-ES는 분포의 평균)를 학습에 쓰지 않은 지도에서
     기준 휴리스틱과 반반 섞어 붙여, 실제로 나아졌는지 확인한다. 확인 점수가 가장 좋았던 대표 해를 남긴다.

가중치 표현 (로그 척도): 양수 가중치는 기본값 × e^x, 부호가 있는 aggression은 기본값 + 척도 × x.
  "60을 ±10"이 아니라 "±몇 %"로 흔든다.
  - encoding v2 (새 학습): neuro.decode_x. 안전 범위 ±5, aggression 척도 20
  - encoding legacy (cma1, ga1): 안전 범위 ±3, aggression 척도 1. 이어 돌릴 때 그대로 쓴다

기록 (runs/evo/<run_id>/)
  state.json      최적화기 상태. --resume 으로 이어서 돌린다
  history.jsonl   세대별 요약 (적합도, 보폭, 대표 해 요약, 확인 결과)
  best.toml/json  확인 점수가 가장 좋았던 대표 해 (고정 가중치는 .toml, 신경 진화는 .json)
  last.toml/json  마지막 확인 때의 대표 해
  DB(--db)의 evo_individuals 테이블에 모든 개체와 적합도
  고정 가중치 학습은 끝나면 best.toml 을 config/ai_evolved.toml 로 복사한다 (--no-install 이면 안 함)

실행
  python src/evolve.py --run-id cma1 --gens 40
  python src/evolve.py --run-id cma1 --gens 60 --resume        (60세대까지 이어서)
  python src/evolve.py --run-id ga1 --algo ga --gens 40
  python src/evolve.py --run-id neuro1 --model neuro --popsize 30 --games 12 --train-seeds 60 \\
                       --sigma 0.3 --gens 100000 --stop-at 2026-12-04T09:15
  python src/evolve.py --run-id smoke --gens 1 --games 2 --turns 50 --train-seeds 2 --test-seeds 1
"""
from __future__ import annotations

import impl_switch  # noqa: F401  (반드시 가장 먼저)

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import db
import db_sql as sql
import optim
import neuro
from ai.heuristic import load_weights
from config import load_config
from economy import national_power
from neuro import make_agent
from sim import run

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs" / "evo"
EVOLVED = ROOT / "config" / "ai_evolved.toml"
DEFAULT = load_weights()
NAMES = list(DEFAULT)
SIGNED = {"aggression"}
X_BOUND = 3.0
TRAIN_SEED0 = 1          # 학습 지도: 1, 2, …
TEST_SEED0 = 100_001     # 확인 지도: 학습에 한 번도 쓰지 않는다


# ------------------------------------------------------------------ 가중치 ↔ 벡터

def decode(x) -> dict[str, float]:
    x = np.clip(np.asarray(x, dtype=float), -X_BOUND, X_BOUND)
    return {k: float(DEFAULT[k] + xi) if k in SIGNED else float(DEFAULT[k] * np.exp(xi))
            for k, xi in zip(NAMES, x)}


def encode(w: dict[str, float]) -> np.ndarray:
    return np.array([w[k] - DEFAULT[k] if k in SIGNED else np.log(w[k] / DEFAULT[k]) for k in NAMES])


# ------------------------------------------------------------------ 게임 한 판

class ShareTracker:
    """sim.run 의 recorder 자리에 넣어, 처음 나라들의 턴별 국력 비중을 누적한다 (DB 기록 없음)."""

    def __init__(self, slots: int):
        self.slots = slots
        self.total = [0.0] * slots
        self.turns = 0
        self.final = [0.0] * slots

    def _shares(self, s) -> list[float]:
        power = {n.id: national_power(s, n.id) for n in s.nations.values() if n.alive}
        whole = sum(power.values()) or 1.0
        return [power.get(i, 0.0) / whole for i in range(self.slots)]

    def start_game(self, s, ai_setup: str = "") -> None:
        pass

    def record_turn(self, s) -> None:
        shares = self._shares(s)
        for i, v in enumerate(shares):
            self.total[i] += v
        self.turns += 1
        self.final = shares

    def finish(self, s) -> None:
        pass


def play(task: tuple) -> dict:
    """한 판. task = (seed, 자리별 AI 명세 목록, 턴 수).
    명세: None = 기준 휴리스틱, dict = 고정 가중치, ("neuro", 유전자, hidden) = 신경 진화 (neuro.make_agent)."""
    seed, specs, turns = task
    slots = len(specs)

    def factory(nid: int):
        return make_agent(specs[nid] if nid < slots else None)   # 게임 중 새로 생긴 나라는 기준 휴리스틱

    tracker = ShareTracker(slots)
    s = run(seed, turns, agent_factory=factory, recorder=tracker, ai_setup="evo")
    return {"seed": seed, "mean": [t / max(1, tracker.turns) for t in tracker.total],
            "final": tracker.final, "alive": [s.nations[i].alive for i in range(slots)]}


class Runner:
    """판을 병렬로 돌린다. workers=0이면 같은 프로세스에서 차례로 (테스트용)."""

    def __init__(self, workers: int):
        self.pool = ProcessPoolExecutor(workers) if workers > 0 else None

    def map(self, tasks: list) -> list[dict]:
        if self.pool is None:
            return [play(t) for t in tasks]
        return list(self.pool.map(play, tasks))

    def close(self) -> None:
        if self.pool is not None:
            self.pool.shutdown()


# ------------------------------------------------------------------ 기준 휴리스틱 결과

# 기준 결과에 영향을 주는 코드 (규칙 + 휴리스틱 AI). 이 파일들이 바뀌면 기준 결과를 새로 계산한다
RULE_CODE = ["sim.py", "state.py", "mapgen.py", "war.py", "military.py", "stability.py", "diplomacy.py",
             "economy.py", "ruler.py", "hexmap.py", "ai/heuristic.py", "reference/economy.py",
             "reference/ruler.py", "reference/hexmap.py"]


def code_hash() -> str:
    src = Path(__file__).resolve().parent
    h = hashlib.sha1()
    for name in RULE_CODE:
        h.update(name.encode())
        h.update((src / name).read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:10]


def fingerprint(turns: int) -> str:
    """기준 결과가 유효한 조건: 규칙 수치, 규칙·휴리스틱 코드, 기본 가중치, 구현 선택, 턴 수가 같을 때."""
    blob = json.dumps({"cfg": load_config(), "code": code_hash(), "w": DEFAULT, "impl": impl_switch.CHOICES,
                       "turns": turns}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(blob.encode()).hexdigest()[:10]


def baseline(runner: Runner, seeds: list[int], turns: int, slots: int) -> dict[int, list[float]]:
    path = RUNS / f"baseline_{fingerprint(turns)}.json"
    cache = {int(k): v for k, v in json.loads(path.read_text(encoding="utf-8")).items()} if path.exists() else {}
    missing = [s for s in seeds if s not in cache]
    if missing:
        print(f"  기준 휴리스틱 결과 계산: 지도 {len(missing)}개 ...", flush=True)
        for r in runner.map([(s, [None] * slots, turns) for s in missing]):
            cache[r["seed"]] = r["mean"]
        RUNS.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache), encoding="utf-8")
    return {s: cache[s] for s in seeds}


# ------------------------------------------------------------------ 한 세대

def schedule(run_seed: int, gen: int, train: list[int], games: int, lam: int):
    """세대마다 다른 지도 묶음과 자리 배치. (run_seed, gen)으로 정해지므로 이어 돌려도 같다."""
    rng = np.random.default_rng([run_seed, gen])
    seeds = [int(s) for s in rng.choice(train, size=games, replace=games > len(train))]
    perms = [rng.permutation(lam) for _ in seeds]          # perms[j][slot] = 그 자리의 개체 번호
    return seeds, perms


def evaluate(runner: Runner, specs: list, seeds: list[int], perms, turns: int,
             base: dict[int, list[float]]) -> list[float]:
    """개체 수가 나라 수의 k배면, 지도마다 무작위 순열을 k묶음으로 나눠 k판을 돌린다 (개체마다 지도당 한 판)."""
    lam = len(specs)
    slots = len(next(iter(base.values())))
    assert lam % slots == 0, "개체 수는 나라 수의 배수여야 합니다"
    tasks, where = [], []
    for seed, perm in zip(seeds, perms):
        for g in range(lam // slots):
            group = perm[g * slots:(g + 1) * slots]          # group[slot] = 그 자리의 개체 번호
            tasks.append((seed, [specs[i] for i in group], turns))
            where.append((seed, group))
    gain = [[] for _ in range(lam)]
    for (seed, group), r in zip(where, runner.map(tasks)):
        for slot, i in enumerate(group):
            gain[i].append(r["mean"][slot] - base[seed][slot])
    return [float(np.mean(g)) for g in gain]


def check(runner: Runner, w, seeds: list[int], turns: int, slots: int,
          base: dict[int, list[float]], against=None) -> dict:
    """대표 해(AI 명세)를 학습에 안 쓴 지도에서 상대와 반반 섞어 붙인다 (짝수 자리/홀수 자리 바꿔 두 판).

    against=None : 상대는 기준 휴리스틱. 점수 = 같은 지도·같은 자리의 기준 결과(base) 대비
    against=명세 : 상대는 그 AI. 점수 = 같은 자리에서 내가 낸 비중 − 상대가 낸 비중 (두 판 짝 비교)
    against=[명세, ...] : 상대마다 짝 비교를 하고 점수는 상대별 점수의 평균 (판은 한꺼번에 돌린다)
    """
    opps = against if isinstance(against, list) else [against]
    tasks, owner = [], []
    for k, op in enumerate(opps):
        for seed in seeds:
            for parity in (0, 1):
                mine = [slot % 2 == parity for slot in range(slots)]
                tasks.append((seed, [w if m else op for m in mine], turns))
                owner.append((k, seed, mine))
    results = runner.map(tasks)
    parts = []
    for k, op in enumerate(opps):
        rows = [(o[1:], r) for o, r in zip(owner, results) if o[0] == k]
        parts.append(_score(rows, slots, base, op))
    if len(parts) == 1:
        return parts[0]
    n = len(parts)
    out = {key: float(np.mean([c[key] for c in parts])) for key in ("gain", "win_rate", "alive_evolved", "alive_baseline")}
    out["gain_se"] = float(np.sqrt(sum(c["gain_se"] ** 2 for c in parts)) / n)     # 상대별 점수는 서로 독립
    out["parts"] = [c["gain"] for c in parts]
    return out


def _score(rows, slots: int, base, against) -> dict:
    gains, wins, alive_mine, alive_opp = [], 0, 0, 0
    if against is None:
        for (seed, mine), r in rows:
            for slot in range(slots):
                if mine[slot]:
                    g = r["mean"][slot] - base[seed][slot]
                    gains.append(g)
                    wins += g > 0
                    alive_mine += r["alive"][slot]
                else:
                    alive_opp += r["alive"][slot]
    else:
        for k in range(0, len(rows), 2):                          # 같은 지도의 두 판: 자리마다 나와 상대가 한 번씩
            pair = rows[k:k + 2]
            for slot in range(slots):
                me = next(r for (_, mine), r in pair if mine[slot])
                op = next(r for (_, mine), r in pair if not mine[slot])
                g = me["mean"][slot] - op["mean"][slot]
                gains.append(g)
                wins += g > 0
                alive_mine += me["alive"][slot]
                alive_opp += op["alive"][slot]
    n = len(gains)
    n_opp = n if against is not None else len(rows) * slots - n
    return {"gain": float(np.mean(gains)), "gain_se": float(np.std(gains) / np.sqrt(n)),
            "win_rate": wins / n, "alive_evolved": alive_mine / n, "alive_baseline": alive_opp / n_opp}


# ------------------------------------------------------------------ 기록

def write_toml(path: Path, w: dict, note: str) -> None:
    lines = [f"# {note}", "# python src/evolve.py 가 만든 파일. 형식은 config/ai_default.toml 과 같다.", "", "[weights]"]
    lines += [f"{k} = {w[k]:.6g}" for k in NAMES]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def log_db(conn, run_id: str, gen: int, records: list[dict], fitness: list[float]) -> None:
    conn.executemany(db._check(sql.UPSERT_EVO_INDIVIDUAL), [
        {"run_id": run_id, "generation": gen, "individual_id": i,
         "weights_json": json.dumps(w), "fitness": f}
        for i, (w, f) in enumerate(zip(records, fitness))])
    conn.commit()


class Model:
    """학습 대상: 벡터 x ↔ AI 명세.
    fixed  : 가중치 13개 고정. encoding "legacy"(cma1·ga1: 범위 ±3, aggression 눈금 1) 또는 "v2"(neuro.decode_x)
    neuro  : 신경 진화 (기준 위치 + 신경망). L2 벌점은 신경망 연결에만."""

    def __init__(self, kind: str, encoding: str, hidden: int, l2: float):
        self.kind, self.encoding, self.hidden, self.l2 = kind, encoding, hidden, l2

    def spec(self, x):
        if self.kind == "neuro":
            return ("neuro", tuple(float(v) for v in x), self.hidden)
        return decode(x) if self.encoding == "legacy" else neuro.decode_x(x)

    def record(self, x) -> dict:
        """DB·기록용 JSON."""
        if self.kind == "neuro":
            return {"hidden": self.hidden, "genome": [float(v) for v in x]}
        return self.spec(x)

    def penalty(self, x) -> float:
        if self.kind != "neuro":
            return 0.0
        return self.l2 * float(np.sum(neuro.network_weights(x, self.hidden) ** 2))

    def summary(self, x) -> dict:
        if self.kind == "neuro":
            return {"base": neuro.decode_x(np.asarray(x)[:neuro.N_W]),
                    "net_norm": float(np.linalg.norm(neuro.network_weights(x, self.hidden)))}
        return self.spec(x)

    def save(self, path_stem: Path, x, note: str) -> Path:
        if self.kind == "neuro":
            path = path_stem.with_suffix(".json")
            path.write_text(json.dumps({"note": note, **self.record(x), "features": neuro.FEATURES,
                                        "names": neuro.NAMES}, ensure_ascii=False), encoding="utf-8")
        else:
            path = path_stem.with_suffix(".toml")
            write_toml(path, self.spec(x), note)
        return path


# ------------------------------------------------------------------ 실행

def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="휴리스틱 AI 진화 학습 (고정 가중치 또는 신경 진화)")
    p.add_argument("--run-id", required=True)
    p.add_argument("--model", choices=["fixed", "neuro"], default="fixed")
    p.add_argument("--algo", choices=list(optim.ALGORITHMS), default="cma")
    p.add_argument("--diagonal", action="store_true", help="대각 CMA-ES (신경 진화는 자동)")
    p.add_argument("--popsize", type=int, default=None, help="개체 수 (나라 수의 배수, 기본: 나라 수)")
    p.add_argument("--hidden", type=int, default=0, help="신경 진화의 은닉 뉴런 수 (0 = 선형 정책. 은닉층은 직통 연결 옆에 덧붙는다)")
    p.add_argument("--l2", type=float, default=1e-4, help="신경망 연결 강도의 L2 벌점 계수")
    p.add_argument("--start", default=None,
                   help="출발점 (기본: 고정은 기본 가중치, 신경 진화는 config/ai_evolved.toml). 신경 진화는 .json 신경망에서 이어 학습 가능")
    p.add_argument("--gens", type=int, default=40, help="이 세대 수까지 돌린다 (이어 돌릴 때도 총 세대 수)")
    p.add_argument("--games", type=int, default=None, help="세대마다 쓰는 학습 지도 수 = 개체마다 평가 판 수 (기본 10, 이어 돌릴 때 바꿀 수 있음)")
    p.add_argument("--turns", type=int, default=1200)
    p.add_argument("--train-seeds", type=int, default=30, help="학습 지도 묶음 크기")
    p.add_argument("--test-seeds", type=int, default=5, help="확인용 지도 수 (학습에 쓰지 않음)")
    p.add_argument("--check-every", type=int, default=5)
    p.add_argument("--check-against", nargs="+", default=None,
                   help="확인 상대 AI 파일 (.toml/.json), 여러 개면 상대별 짝 비교 점수의 평균. 기본: 기준 휴리스틱 대비")
    p.add_argument("--sigma", type=float, default=0.5, help="처음 보폭 (로그 척도: 0.5 ≈ ×1.65)")
    p.add_argument("--seed", type=int, default=1, help="학습 자체의 난수 시드")
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    p.add_argument("--db", default=str(ROOT / "runs" / "evo.db"))
    p.add_argument("--stop-at", default=None,
                   help="이 시각(예: 2026-12-04T09:30)이 지나면 새 세대를 시작하지 않고 마무리한다")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--no-install", action="store_true",
                   help="끝나도 config/ai_evolved.toml 을 덮어쓰지 않는다 (비교용 학습)")
    args = p.parse_args(argv)

    slots = load_config()["map"]["nations"]
    out = RUNS / args.run_id
    state_path = out / "state.json"
    best_gain = None
    if args.resume:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        opt = optim.from_dict(state["optimizer"])
        saved = state["args"]
        games = args.games                                            # 세대당 지도 수만은 이어 돌릴 때 바꿀 수 있다 (정체 시 잡음 줄이기)
        for k in ("algo", "games", "turns", "train_seeds", "test_seeds", "seed",       # 학습 조건은 처음 그대로
                  "model", "hidden", "l2", "encoding"):
            setattr(args, k, saved.get(k, {"model": "fixed", "hidden": 0, "l2": 0.0, "encoding": "legacy"}.get(k)))
        if games is not None and games != args.games:
            print(f"세대당 지도 수 변경: {args.games} → {games}")
            args.games = games
        best_gain = state.get("best_gain")
        if isinstance(saved.get("check_against"), str):                # 예전 기록: 상대 하나
            saved["check_against"] = [saved["check_against"]]
        if saved.get("check_against") != args.check_against and best_gain is not None:
            if args.check_against is None:
                args.check_against = saved.get("check_against")       # 확인 기준은 처음 그대로
            else:
                raise SystemExit("확인 상대를 바꾸면 지금까지의 최고 점수와 비교할 수 없습니다")
        print(f"이어서: {args.run_id} {opt.gen}세대부터")
    else:
        if state_path.exists():
            raise SystemExit(f"{out} 에 이미 학습 기록이 있습니다. 이어 돌리려면 --resume, 새로 하려면 다른 --run-id")
        out.mkdir(parents=True, exist_ok=True)
        args.encoding = "v2"
        args.games = args.games or 10
        popsize = args.popsize or slots
        if args.model == "neuro":
            if args.start and args.start.endswith(".json"):          # 학습된 신경망에서 이어 학습
                _, genome, hidden = neuro.load_spec(args.start)
                if hidden == args.hidden:
                    x0 = np.asarray(genome, dtype=float)
                elif hidden == 0:                                    # 선형 정책에 은닉층을 덧붙여 이어 학습
                    x0 = neuro.extend_genome(genome, args.hidden, np.random.default_rng(args.seed))
                else:
                    raise SystemExit(f"출발 신경망의 은닉 뉴런({hidden})과 --hidden({args.hidden})이 다릅니다")
            else:
                start = load_weights(args.start or EVOLVED)
                x0 = neuro.initial_genome(start, args.hidden, np.random.default_rng(args.seed))
            diagonal = True
        else:
            x0 = neuro.encode_w(load_weights(args.start)) if args.start else np.zeros(len(NAMES))
            diagonal = args.diagonal
        kwargs = {"diagonal": diagonal} if args.algo == "cma" else {}
        opt = optim.ALGORITHMS[args.algo](x0, args.sigma, popsize=popsize, seed=args.seed, **kwargs)
    if opt.lam % slots:
        raise SystemExit(f"개체 수({opt.lam})는 나라 수({slots})의 배수여야 합니다")
    model = Model(args.model, args.encoding, args.hidden, args.l2)

    train = list(range(TRAIN_SEED0, TRAIN_SEED0 + args.train_seeds))
    test = list(range(TEST_SEED0, TEST_SEED0 + args.test_seeds))
    against = [neuro.load_spec(a) for a in args.check_against] if args.check_against else None
    if args.check_against:                    # runs/evo/neuro1/best.json → "neuro1 대비"
        names = [Path(a).parent.name if Path(a).stem in ("best", "last") else Path(a).stem for a in args.check_against]
        vs = f"{'·'.join(names)} 대비"
    else:
        vs = "기준 대비"
    conn = db.connect(args.db)
    runner = Runner(args.workers)
    print(f"{args.model} / {args.algo.upper()}{' (대각)' if getattr(opt, 'diagonal', False) else ''}  "
          f"차원 {len(opt.representative())}  개체 {opt.lam}  세대당 지도 {args.games}장 × {opt.lam // slots}판 "
          f"× {args.turns}턴  병렬 {args.workers}  SQL={impl_switch.CHOICES['db_sql']}")
    try:
        base = baseline(runner, train + test, args.turns, slots)
        from datetime import datetime
        stop_at = datetime.fromisoformat(args.stop_at) if args.stop_at else None
        checked_last = True
        while opt.gen < args.gens:
            if stop_at and datetime.now() >= stop_at:
                print(f"정한 시각({args.stop_at})이 지나 {opt.gen}세대에서 멈춥니다.", flush=True)
                if not checked_last:                          # 마지막 대표 해를 한 번 더 확인
                    rep_x = opt.representative()
                    c = check(runner, model.spec(rep_x), test, args.turns, slots, base, against)
                    note = (f"{args.run_id} {opt.gen}세대 대표 해 (시각 마감). 확인 지도 {len(test)}개에서 {vs} "
                            f"평균 국력 비중 {c['gain']:+.4f}, 이긴 자리 {c['win_rate']:.0%}")
                    model.save(out / "last", rep_x, note)
                    if best_gain is None or c["gain"] > best_gain:
                        best_gain = c["gain"]
                        model.save(out / "best", rep_x, note + " (지금까지 최고)")
                    with open(out / "history.jsonl", "a", encoding="utf-8") as f:
                        f.write(json.dumps({"gen": opt.gen - 1, "final_check": c}, ensure_ascii=False) + "\n")
                    state_path.write_text(json.dumps({"args": vars(args), "optimizer": opt.to_dict(),
                                                      "best_gain": best_gain}), encoding="utf-8")
                    print(f"마지막 확인: {vs} {c['gain']:+.4f} ± {c['gain_se']:.4f}", flush=True)
                break
            t0 = time.time()
            gen = opt.gen
            xs = opt.ask()
            specs = [model.spec(x) for x in xs]
            seeds, perms = schedule(args.seed, gen, train, args.games, opt.lam)
            fitness = evaluate(runner, specs, seeds, perms, args.turns, base)
            penalty = [model.penalty(x) for x in xs]
            opt.tell(xs, [pen - f for f, pen in zip(fitness, penalty)])
            log_db(conn, args.run_id, gen, [model.record(x) for x in xs], fitness)

            rep_x = opt.representative()
            rep = model.spec(rep_x)
            entry = {"gen": gen, "seconds": round(time.time() - t0, 1),
                     "fit_mean": float(np.mean(fitness)), "fit_max": float(np.max(fitness)),
                     "fit_min": float(np.min(fitness)), "penalty_mean": float(np.mean(penalty)),
                     "sigma": getattr(opt, "sigma", None), "representative": model.summary(rep_x)}
            last = opt.gen == args.gens
            checked_last = False
            if args.check_every and (opt.gen % args.check_every == 0 or last):
                checked_last = True
                c = entry["check"] = check(runner, rep, test, args.turns, slots, base, against)
                note = (f"{args.run_id} {opt.gen}세대 대표 해. 확인 지도 {len(test)}개에서 {vs} "
                        f"평균 국력 비중 {c['gain']:+.4f}, 이긴 자리 {c['win_rate']:.0%}")
                model.save(out / "last", rep_x, note)
                if best_gain is None or c["gain"] > best_gain:      # 확인 점수가 가장 좋았던 때를 남긴다
                    best_gain = c["gain"]
                    model.save(out / "best", rep_x, note + " (지금까지 최고)")
                    entry["new_best"] = True
            with open(out / "history.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            state_path.write_text(json.dumps({"args": vars(args), "optimizer": opt.to_dict(),
                                              "best_gain": best_gain}), encoding="utf-8")

            msg = (f"세대 {gen:3d}  {entry['seconds']:5.1f}s  적합도 평균 {entry['fit_mean']:+.4f} "
                   f"최고 {entry['fit_max']:+.4f}")
            if entry["sigma"] is not None:
                msg += f"  보폭 {entry['sigma']:.3f}"
            if model.kind == "neuro":
                msg += f"  신경망 크기 {entry['representative']['net_norm']:.2f}"
            if "check" in entry:
                c = entry["check"]
                msg += f"  | 확인: {vs} {c['gain']:+.4f} ± {c['gain_se']:.4f}, 이긴 자리 {c['win_rate']:.0%}"
                if "parts" in c:
                    msg += " (상대별 " + " / ".join(f"{g:+.4f}" for g in c["parts"]) + ")"
                msg += "  ★" if entry.get("new_best") else ""
            print(msg, flush=True)
    finally:
        runner.close()
        conn.close()
    best = out / "best.toml"
    if model.kind == "neuro":
        print(f"최고 확인 점수의 신경망: {out / 'best.json'}")
    elif best.exists() and args.no_install:
        print(f"대표 가중치: {best}")
    elif best.exists():
        EVOLVED.write_text(best.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"대표 가중치: {best}  →  config/ai_evolved.toml")


if __name__ == "__main__":
    main()
