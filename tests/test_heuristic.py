"""휴리스틱 AI 통합 테스트."""
import pytest

from ai.heuristic import HeuristicAgent, load_weights
from sim import run
from test_sim import check_invariants


def test_weights_file_has_core_weights():
    w = load_weights()
    assert set(w) == {"horizon", "reserve", "invest_risk", "rebel", "manpower",
                      "aggression", "war_risk", "win_slope", "mobilize", "persistence",
                      "trade_risk", "intel", "temperature"}


@pytest.mark.parametrize("seed", [1, 2])
def test_heuristic_game_keeps_invariants(seed):
    s = run(seed, turns=200, agent_factory=lambda nid: HeuristicAgent())
    check_invariants(s)
    assert sum(t.owner is None for t in s.tiles) <= len(s.tiles) * 0.05


def test_debug_log_records_declare_scores():
    agents = []

    def factory(nid):
        a = HeuristicAgent(debug=True)
        agents.append(a)
        return a
    run(3, turns=150, agent_factory=factory)
    logs = [e for a in agents for e in a.log]
    assert logs and {"gain", "loss", "cost", "risk", "score"} <= set(logs[0])


def test_weight_override():
    a = HeuristicAgent(weights={"war_risk": 2.5})
    assert a.w["war_risk"] == 2.5 and a.w["horizon"] == load_weights()["horizon"]
