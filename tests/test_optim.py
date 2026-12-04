"""optim.py: 정답을 아는 함수로 최적화가 실제로 수렴하는지 확인한다."""
import json

import numpy as np
import pytest

import optim


def sphere(x):
    return float(np.sum((np.asarray(x) - 1.5) ** 2))          # 최솟값 0, 위치 (1.5, …)


def rosenbrock(x):
    x = np.asarray(x)
    return float(np.sum(100 * (x[1:] - x[:-1] ** 2) ** 2 + (1 - x[:-1]) ** 2))   # 최솟값 0, 위치 (1, …)


def run(opt, f, gens):
    for _ in range(gens):
        xs = opt.ask()
        opt.tell(xs, [f(x) for x in xs])
    return opt


def test_cma_sphere_13d():
    opt = run(optim.CMAES(np.zeros(13), 0.5, popsize=15, seed=1), sphere, 150)
    assert sphere(opt.representative()) < 1e-6


def test_cma_rosenbrock_5d():
    """골짜기가 휘어 있어 변수끼리 상관을 배워야 풀리는 함수."""
    opt = run(optim.CMAES(np.zeros(5), 0.5, popsize=12, seed=2), rosenbrock, 600)
    assert rosenbrock(opt.representative()) < 1e-4


def test_cma_noisy_sphere():
    """잡음이 있어도 평균은 정답 근처로 간다 (게임 점수처럼)."""
    rng = np.random.default_rng(0)
    opt = run(optim.CMAES(np.zeros(13), 0.5, popsize=15, seed=3),
              lambda x: sphere(x) + rng.normal(0, 0.1), 200)
    assert sphere(opt.representative()) < 0.05


def test_sep_cma_sphere_100d():
    """대각 CMA-ES는 고차원에서도 수렴한다 (신경 진화용)."""
    opt = run(optim.CMAES(np.zeros(100), 0.5, popsize=30, seed=6, diagonal=True), sphere, 300)
    assert sphere(opt.representative()) < 1e-4


def test_sep_cma_scaled_axes():
    """축마다 척도가 크게 다른 문제: 대각 공분산이 축별 보폭을 배워야 풀린다."""
    scales = np.logspace(0, 3, 20)
    f = lambda x: float(np.sum((scales * (np.asarray(x) - 1)) ** 2))   # noqa: E731
    opt = run(optim.CMAES(np.zeros(20), 0.5, popsize=15, seed=7, diagonal=True), f, 400)
    assert f(opt.representative()) < 1e-6


def test_ga_improves():
    opt = optim.GA(np.zeros(13), 0.5, popsize=15, seed=4)
    start = sphere(np.zeros(13))
    run(opt, sphere, 100)
    assert sphere(opt.representative()) < start * 0.05


@pytest.mark.parametrize("make", [lambda: optim.CMAES(np.zeros(6), 0.5, popsize=10, seed=5),
                                  lambda: optim.CMAES(np.zeros(6), 0.5, popsize=10, seed=5, diagonal=True),
                                  lambda: optim.GA(np.zeros(6), 0.5, popsize=10, seed=5)])
def test_checkpoint_resume_is_identical(make):
    """중간에 저장했다가 이어서 돌려도 끊김 없이 돌린 것과 똑같아야 한다."""
    a = run(make(), sphere, 10)
    b = optim.from_dict(json.loads(json.dumps(a.to_dict())))
    run(a, sphere, 5)
    run(b, sphere, 5)
    assert np.allclose(a.representative(), b.representative())
