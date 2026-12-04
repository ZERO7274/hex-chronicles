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


def test_recruits_separately_for_each_front(line):
    """양쪽에서 동시에 전쟁: 전선마다 따로 모집한다 (예전에는 한 번에 한 곳)."""
    from war import declare
    s = line([1, 0, 0, 0, 0, 2])
    s.nations[0].treasury = 500.0
    declare(s, 1, 0)
    declare(s, 2, 0)
    acts = HeuristicAgent().act(s, 0)
    centers = sorted(a[1] for a in acts if a[0] == "recruit")
    assert centers == [1, 4]                     # 1번 나라 쪽 전선, 2번 나라 쪽 전선


def test_no_recruiting_when_it_would_bankrupt(line):
    """지금 군대만으로도 파산이 다가오면 새로 모집하지 않고, 모집 중인 군대도 멈춘다."""
    from war import declare
    import military as mil
    s = line([1, 0, 0, 0, 0, 2])
    declare(s, 1, 0)
    s.nations[0].treasury = -200.0
    army = mil.start_recruit(s, 0, 1)
    acts = HeuristicAgent().act(s, 0)
    assert not [a for a in acts if a[0] == "recruit"]
    assert ("stop_recruit", army.id) in acts


def test_takes_last_tile_from_broke_nation(line):
    """국고가 빈 1칸 나라를 이기면 받을 수 없는 배상금 대신 마지막 땅을 요구한다 (예전에는 장부상 배상금과 비교해 땅을 안 가져감)."""
    from war import declare, score_for
    from ai.heuristic import context
    s = line([0, 0, 1])
    war = declare(s, 0, 1)
    s.tiles[2].occupied_by = 0
    s.nations[1].treasury = 0.0
    assert score_for(s, war, 0) >= 100 - 1e-9
    _, _, winner, tiles, reps = HeuristicAgent()._demand(s, context(s), 0, war, 100.0)
    assert winner == 0 and tiles == [2] and reps == 0.0


def test_winner_rejects_white_peace_when_demand_is_worth_more(line):
    """이기고 있으면 계속 싸울 가치가 조금 음수여도 백지를 받지 않고 요구를 낸다 (예전에는 점령지를 버리고 백지 수락)."""
    from war import declare
    s = line([0, 0, 1, 1, 1])
    war = declare(s, 0, 1)
    s.tiles[2].occupied_by = 0
    a = HeuristicAgent()
    a._continue_value = lambda *args: -1.0           # 더 싸우면 턴당 조금 손해
    assert not a.respond(s, 0, ("peace", war.id, None, [], 0.0))
    a._continue_value = lambda *args: -1e6           # 손해가 아주 크면 백지라도 받는다
    assert a.respond(s, 0, ("peace", war.id, None, [], 0.0))


def test_continue_value_counts_only_this_fronts_army(line):
    """전쟁이 둘이면 각 전쟁의 유지비는 그 전선에 보낸 병력만큼 (예전에는 전체 군대 유지비를 전쟁마다 뺐다)."""
    from war import declare
    from state import Army
    from ai.heuristic import context
    s = line([1, 0, 0, 0, 2])
    s.nations[0].treasury = 1000.0
    declare(s, 1, 0)
    w2 = declare(s, 2, 0)
    s.armies[0] = Army(id=0, owner=0, location=1, composition={1: 10.0}, front=1)
    s.tiles[1].manpower, s.tiles[1].drafted = 0.0, 10.0
    assert HeuristicAgent()._continue_value(s, context(s), 0, w2) == 0.0   # 2번 전선에는 병력이 없음
