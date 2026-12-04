import pytest

from diplomacy import (accuracy, can_trade, cancel_trade, noise_factor, on_cooldown, perceive,
                       prune_trades, send_spy, set_cooldown, spy_upkeep, start_trade, tick_spies,
                       trade_income, trade_network)
from war import declare


def test_trade_lifecycle(line):
    s = line([0, 1, 2])
    assert start_trade(s, 0, 1)
    assert not can_trade(s, 0, 1)                 # 이미 교역 중
    assert cancel_trade(s, 1, 0)
    assert not cancel_trade(s, 0, 1)


def test_no_trade_during_war(line):
    s = line([0, 1])
    declare(s, 0, 1)
    assert not start_trade(s, 0, 1)


def test_trade_network_and_income(line):
    s = line([0, 1, 2, 3])
    start_trade(s, 0, 1)
    start_trade(s, 1, 2)
    assert trade_network(s, 0) == {0, 1, 2}
    assert trade_network(s, 3) == {3}
    incomes = {0: 10.0, 1: 20.0, 2: 40.0, 3: 99.0}
    # 1은 0, 2와 교역: 0.05 × (√(20×10) + √(20×40))
    assert trade_income(s, 1, incomes) == pytest.approx(0.05 * ((20 * 10) ** 0.5 + (20 * 40) ** 0.5))
    assert trade_income(s, 0, incomes) == pytest.approx(0.05 * (10 * 20) ** 0.5)   # 양쪽이 같은 금액
    assert trade_income(s, 3, incomes) == 0


def test_trade_needs_border(line):
    s = line([0, None, 1])
    assert not can_trade(s, 0, 1)
    assert not start_trade(s, 0, 1)


def test_trade_ends_when_border_lost(line):
    s = line([0, 1, 2])
    start_trade(s, 0, 1)
    s.tiles[1].owner = 2                                # 1의 땅이 2에게 넘어감 → 0과 1은 더 이상 이웃이 아님
    prune_trades(s)
    assert frozenset((0, 1)) not in s.trades
    assert s.events[-1]["type"] == "trade_end"


def test_accuracy_components(line):
    s = line([0, 1, 2])                                 # 0과 2는 국경이 없음
    assert accuracy(s, 0, 0) == 1.0
    assert accuracy(s, 0, 1) == pytest.approx(0.4)      # 국경
    assert accuracy(s, 0, 2) == pytest.approx(0.1)      # 먼 나라
    start_trade(s, 0, 1)
    start_trade(s, 1, 2)
    assert accuracy(s, 0, 2) == pytest.approx(0.4)      # 교역망: 감쇠 없이 +0.3
    s.spies[(0, 2)] = 0.3
    assert accuracy(s, 0, 2) == pytest.approx(0.7)
    s.spies[(0, 1)] = 0.3
    assert accuracy(s, 0, 1) == pytest.approx(1.0)      # 상한


def test_spies(line):
    s = line([0, 1])
    assert send_spy(s, 0, 1)
    assert not send_spy(s, 0, 1)
    assert spy_upkeep(s, 0) == pytest.approx(0.5)
    s.cfg["diplomacy"]["spy_catch"] = 0.0
    for _ in range(10):
        tick_spies(s)
    assert s.spies[(0, 1)] == pytest.approx(0.3)        # 상한까지 쌓임
    s.cfg["diplomacy"]["spy_catch"] = 1.0
    tick_spies(s)
    assert (0, 1) not in s.spies
    assert s.events[-1]["type"] == "spy_caught"


def test_perception_noise(line):
    s = line([0, 1])
    f = noise_factor(s, 0, 1, "treasury")
    assert f == noise_factor(s, 0, 1, "treasury")       # 같은 턴에는 같은 값
    assert abs(f - 1) <= 0.5 * (1 - 0.4) + 1e-9         # 오차 범위
    assert perceive(s, 0, 1, "treasury", 100.0) == pytest.approx(100 * f)
    assert perceive(s, 1, 1, "treasury", 100.0) == 100.0
    s.spies[(0, 1)] = 0.6                               # 정확도 1 → 오차 없음
    assert noise_factor(s, 0, 1, "dev") == pytest.approx(1.0)
    del s.spies[(0, 1)]
    s.turn = 3
    assert noise_factor(s, 0, 1, "treasury") == f       # 같은 해(4턴) 안에서는 같은 오차
    s.turn = 4
    assert noise_factor(s, 0, 1, "treasury") != f       # 해가 바뀌면 다시 뽑음


def test_cooldown(line):
    s = line([0, 1])
    set_cooldown(s, "trade", 0, 1)
    assert on_cooldown(s, "trade", 0, 1) and not on_cooldown(s, "trade", 1, 0)
    s.turn = 8
    assert not on_cooldown(s, "trade", 0, 1)


def test_perception_error_drifts_slowly(line):
    """오차는 최근 5년 난수의 평균: 해마다 조금씩만 움직이고, 범위는 그대로 ±k(1−정확도)."""
    s = line([0, 1])
    def series(smooth):
        s.cfg["diplomacy"]["info_smooth"] = smooth
        out = []
        for year in range(300):
            s.turn = year * 4
            out.append(noise_factor(s, 0, 1, "army"))
        return out
    fresh, smooth = series(1), series(5)
    spread = 0.5 * (1 - 0.4)
    assert all(abs(f - 1) <= spread + 1e-9 for f in smooth)
    step = lambda xs: sum(abs(b - a) for a, b in zip(xs, xs[1:])) / (len(xs) - 1)
    assert step(smooth) < 0.6 * step(fresh)                 # 해마다 따로 뽑을 때보다 훨씬 덜 출렁임
    size = lambda xs: sum(abs(f - 1) for f in xs) / len(xs)
    assert 0.7 < size(smooth) / size(fresh) < 1.3            # 평소 오차 크기는 비슷
