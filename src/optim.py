"""블랙박스 최적화: CMA-ES와 단순 유전 알고리즘(GA).  SPEC.md 14절.

둘 다 같은 방식으로 쓴다 (점수는 작을수록 좋은 "비용"으로 받는다):
    opt = CMAES(x0, sigma0, popsize=15, seed=1)
    for 세대:
        xs = opt.ask()                 # 후보 popsize개
        opt.tell(xs, [비용(x) for x in xs])
    opt.representative()               # 지금까지의 대표 해 (CMA-ES는 분포의 평균)

상태는 to_dict()/from_dict()로 JSON에 저장해 중단 후 이어서 돌릴 수 있다.

CMA-ES 구현은 다음 문서의 기본 알고리즘과 기본 매개변수를 그대로 따랐다:
  N. Hansen, "The CMA Evolution Strategy: A Tutorial", arXiv:1604.00772 (2016).
diagonal=True 는 공분산을 대각 행렬로만 배우는 sep-CMA-ES 이다 (차원이 클 때 학습률을 (n+2)/3 배로 키움):
  R. Ros, N. Hansen, "A Simple Modification in CMA-ES Achieving Linear Time and Space Complexity",
  PPSN X (2008).
"""
from __future__ import annotations

import math

import numpy as np


def _rng_from_state(state: dict | None, seed: int | None) -> np.random.Generator:
    rng = np.random.default_rng(seed)
    if state is not None:
        rng.bit_generator.state = state
    return rng


class CMAES:
    """(μ/μ_w, λ)-CMA-ES. rank-one·rank-μ 공분산 갱신과 누적 보폭 조절(CSA)."""

    name = "cma"

    def __init__(self, x0, sigma0: float, popsize: int | None = None, seed: int | None = None,
                 diagonal: bool = False):
        n = len(x0)
        self.n = n
        self.diagonal = diagonal
        self.lam = popsize or 4 + int(3 * math.log(n))
        self.mu = self.lam // 2
        w = np.array([math.log(self.mu + 0.5) - math.log(i + 1) for i in range(self.mu)])
        self.weights = w / w.sum()
        self.mueff = 1.0 / float(np.sum(self.weights ** 2))
        self.cc = (4 + self.mueff / n) / (n + 4 + 2 * self.mueff / n)
        self.cs = (self.mueff + 2) / (n + self.mueff + 5)
        self.c1 = 2 / ((n + 1.3) ** 2 + self.mueff)
        self.cmu = min(1 - self.c1, 2 * (self.mueff - 2 + 1 / self.mueff) / ((n + 2) ** 2 + self.mueff))
        if diagonal:                                         # sep-CMA-ES: 대각만 배우므로 더 빨리 배워도 된다
            boost = (n + 2) / 3
            self.c1 = min(1.0, self.c1 * boost)
            self.cmu = min(1 - self.c1, self.cmu * boost)
        self.damps = 1 + 2 * max(0.0, math.sqrt((self.mueff - 1) / (n + 1)) - 1) + self.cs
        self.chi_n = math.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))

        self.mean = np.array(x0, dtype=float)
        self.sigma = float(sigma0)
        self.C = np.eye(n)
        self.pc = np.zeros(n)
        self.ps = np.zeros(n)
        self.gen = 0
        self.rng = np.random.default_rng(seed)
        self._decompose()

    def _decompose(self) -> None:
        if self.diagonal:
            d = np.maximum(np.diag(self.C).copy(), 1e-20)
            self.C = np.diag(d)
            self.B = np.eye(self.n)
            self.D = np.sqrt(d)
            self.inv_sqrt_C = np.diag(1 / self.D)
            return
        self.C = (self.C + self.C.T) / 2                      # 수치 오차로 비대칭이 되는 것 방지
        eigval, self.B = np.linalg.eigh(self.C)
        self.D = np.sqrt(np.maximum(eigval, 1e-20))
        self.inv_sqrt_C = self.B @ np.diag(1 / self.D) @ self.B.T

    def ask(self) -> list[np.ndarray]:
        z = self.rng.standard_normal((self.lam, self.n))
        y = z @ np.diag(self.D) @ self.B.T                    # y ~ N(0, C)
        return [self.mean + self.sigma * yi for yi in y]

    def tell(self, xs, costs) -> None:
        n = self.n
        order = np.argsort(costs, kind="stable")
        xs = np.array(xs, dtype=float)
        best = xs[order[: self.mu]]
        old = self.mean
        self.mean = self.weights @ best
        y_w = (self.mean - old) / self.sigma

        self.ps = (1 - self.cs) * self.ps + math.sqrt(self.cs * (2 - self.cs) * self.mueff) * (self.inv_sqrt_C @ y_w)
        ps_norm = float(np.linalg.norm(self.ps))
        hsig = ps_norm / math.sqrt(1 - (1 - self.cs) ** (2 * (self.gen + 1))) / self.chi_n < 1.4 + 2 / (n + 1)
        self.pc = (1 - self.cc) * self.pc + (hsig * math.sqrt(self.cc * (2 - self.cc) * self.mueff)) * y_w

        art = (best - old) / self.sigma
        rank_mu = (art.T * self.weights) @ art
        if self.diagonal:
            rank_mu = np.diag(np.diag(rank_mu))
        self.C = ((1 - self.c1 - self.cmu) * self.C
                  + self.c1 * (np.outer(self.pc, self.pc) + (not hsig) * self.cc * (2 - self.cc) * self.C)
                  + self.cmu * rank_mu)
        self.sigma *= math.exp((self.cs / self.damps) * (ps_norm / self.chi_n - 1))
        self.gen += 1
        self._decompose()

    def representative(self) -> np.ndarray:
        return self.mean.copy()

    def to_dict(self) -> dict:
        return {"name": self.name, "n": self.n, "lam": self.lam, "diagonal": self.diagonal,
                "mean": self.mean.tolist(), "sigma": self.sigma,
                "C": self.C.tolist(), "pc": self.pc.tolist(), "ps": self.ps.tolist(), "gen": self.gen,
                "rng": self.rng.bit_generator.state}

    @classmethod
    def from_dict(cls, d: dict) -> "CMAES":
        o = cls(d["mean"], d["sigma"], d["lam"], diagonal=d.get("diagonal", False))
        o.C, o.pc, o.ps = np.array(d["C"]), np.array(d["pc"]), np.array(d["ps"])
        o.gen = d["gen"]
        o.rng = _rng_from_state(d["rng"], None)
        o._decompose()
        return o


class GA:
    """단순 유전 알고리즘 (SPEC 14절의 원래 계획, 비교용).

    상위 elite_frac(기본 25%)를 남기고, 나머지는 그중 두 부모를 골라 균등 교차 후 가우스 변이로 채운다.
    남긴 개체도 다음 세대에 다시 평가된다 (잡음 때문에 운 좋은 점수가 굳어지는 것을 막는다).
    """

    name = "ga"

    def __init__(self, x0, sigma0: float, popsize: int = 15, seed: int | None = None,
                 elite_frac: float = 0.25, mutation: float | None = None):
        self.n = len(x0)
        self.lam = popsize
        self.n_elite = max(1, round(popsize * elite_frac))
        self.mutation = mutation if mutation is not None else sigma0 * 0.6
        self.rng = np.random.default_rng(seed)
        x0 = np.array(x0, dtype=float)
        self.pop = [x0.copy()] + [x0 + sigma0 * self.rng.standard_normal(self.n) for _ in range(popsize - 1)]
        self.elite = [x0.copy()]
        self.gen = 0

    def ask(self) -> list[np.ndarray]:
        return [x.copy() for x in self.pop]

    def tell(self, xs, costs) -> None:
        order = np.argsort(costs, kind="stable")
        self.elite = [np.array(xs[i], dtype=float) for i in order[: self.n_elite]]
        children = []
        while len(self.elite) + len(children) < self.lam:
            a, b = self.rng.choice(len(self.elite), 2, replace=len(self.elite) < 2)
            mask = self.rng.random(self.n) < 0.5
            child = np.where(mask, self.elite[a], self.elite[b]) + self.mutation * self.rng.standard_normal(self.n)
            children.append(child)
        self.pop = self.elite + children
        self.gen += 1

    def representative(self) -> np.ndarray:
        return self.elite[0].copy()

    def to_dict(self) -> dict:
        return {"name": self.name, "n": self.n, "lam": self.lam, "n_elite": self.n_elite, "mutation": self.mutation,
                "pop": [x.tolist() for x in self.pop], "elite": [x.tolist() for x in self.elite],
                "gen": self.gen, "rng": self.rng.bit_generator.state}

    @classmethod
    def from_dict(cls, d: dict) -> "GA":
        o = cls(np.zeros(d["n"]), 1.0, d["lam"], mutation=d["mutation"])
        o.n_elite = d["n_elite"]
        o.pop = [np.array(x) for x in d["pop"]]
        o.elite = [np.array(x) for x in d["elite"]]
        o.gen = d["gen"]
        o.rng = _rng_from_state(d["rng"], None)
        return o


ALGORITHMS = {"cma": CMAES, "ga": GA}


def from_dict(d: dict):
    return ALGORITHMS[d["name"]].from_dict(d)
