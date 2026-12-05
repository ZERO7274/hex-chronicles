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
    a, ctx = HeuristicAgent(), context(s)
    # 2번 전선에는 병력이 없음: 남는 것은 전쟁 피로도 비용뿐 (두 전쟁이 나눠 진다)
    assert a._continue_value(s, ctx, 0, w2) == pytest.approx(-a.exhaustion_cost(s, ctx, 0))


def test_frozen_war_is_not_free(line):
    """점령할 땅도 전선 병력도 없는 굳은 전쟁: 피로도 비용 때문에 계속 싸울 가치가 음수 → 지는 쪽이 백지 강화를 낸다.
    (예전에는 0이라 아무도 강화를 내지 않고 수십 년 이어졌다)"""
    from ai.heuristic import context
    from state import War
    s = line([0, None, 1])                       # 빈 땅을 사이에 둔 두 나라: 서로 점령할 땅이 없다
    s.nations[0].treasury = s.nations[1].treasury = 1000.0
    war = s.wars[0] = War(id=0, attacker=0, defender=1, start_turn=0)   # 선포 뒤 사이 땅을 잃은 상황
    a, ctx = HeuristicAgent(), context(s)
    assert a._continue_value(s, ctx, 1, war) < 0
    assert a._peace_offer(s, ctx, 1, war) == ("peace", war.id, None, [], 0.0)     # 점수 0인 쪽도 백지 강화를 낸다


def test_army_moves_from_overstaffed_front(line):
    """한 전선에 필요보다 훨씬 많은 군대가 있고 다른 전선이 비었으면 떼어 내어 보낸다
    (예전: 한 번 맡은 전선에 영원히 묶이고 모집도 막혀 새 전선이 무방비였다)."""
    from war import declare
    from state import Army
    s = line([1, 0, 0, 0, 2])
    s.nations[0].treasury = 0.0                  # 모집할 돈이 없다: 옮기는 수밖에 없다
    declare(s, 1, 0)
    declare(s, 2, 0)
    s.armies[0] = Army(id=0, owner=0, location=1, composition={2: 50.0}, front=1)
    s.next_army_id = 1
    s.armies[5] = Army(id=5, owner=2, location=4, composition={4: 5.0}, front=0)
    acts = HeuristicAgent().act(s, 0)
    split = [x for x in acts if x[0] == "split"]
    assert split and split[0][1] == 0 and 0 < split[0][2] < 1
    # 떼어 낸 군대는 다음 턴에 남는 군대로 잡혀 빈 전선(2번)으로 간다
    from military import split as do_split
    do_split(s, s.armies[0], split[0][2])
    acts = HeuristicAgent().act(s, 0)
    assert any(x[0] == "assign" and x[2] == 2 for x in acts)


def test_declare_at_war_counts_committed_forces_and_strain(line):
    """전쟁 중 선포 검토: 지금 전선을 지키는 데 필요한 병력은 새 전쟁 전력에서 빼고(승리 확률이 낮아짐),
    새 전쟁에 필요한 병력이 남는 병력보다 많으면 지금 전선이 약해질 위험(strain)을 뺀다."""
    from war import declare
    from ai.heuristic import context
    def probe(at_war):
        s = line([1, 0, 0, 2])
        for t in s.tiles:
            t.manpower = t.manpower_max = 10
        s.tiles[0].manpower = s.tiles[0].manpower_max = 30           # 1번 나라는 강하다
        s.nations[0].treasury = 10_000.0
        if at_war:
            declare(s, 1, 0)
            s.turn += 1
        a = HeuristicAgent(debug=True)
        a._tv = {}
        a._declare(s, context(s), 0)
        return next(x for x in a.log if x["target"] == 2)
    peace, war = probe(False), probe(True)
    assert war["p"] < peace["p"]
    assert peace["strain"] == 0.0 and war["strain"] > 0.0


def test_attacker_remembers_why_it_declared(line):
    """선포 이유 기억: 계획한 기간 안이고 승리 확률이 선포 때의 절반 이상이면, 작은 전투에 져서 점수가 음수여도
    백지 강화를 내지도 받지도 않는다. 기간이 지나면 예전처럼 판단한다."""
    from war import declare
    from ai.heuristic import context
    s = line([0, 0, 1, 1])
    s.nations[0].treasury = s.nations[1].treasury = 1000.0
    war = declare(s, 0, 1)
    war.casualties = {0: 10.0, 1: 5.0}                       # 첫 전투에서 조금 졌다: 점수 −10
    a = HeuristicAgent()
    a._goals[1] = {"start": war.start_turn, "p": 0.5, "turns": 8}
    ctx = context(s)
    assert a._continue_value(s, ctx, 0, war) < 0
    assert a._peace_offer(s, ctx, 0, war) is None                         # 이유가 살아 있다: 버틴다
    assert not a.respond(s, 0, ("peace", war.id, None, [], 0.0))
    s.turn += 8                                                           # 계획한 기간이 지났다
    ctx = context(s)
    assert a._peace_offer(s, ctx, 0, war) == ("peace", war.id, None, [], 0.0)
    assert a.respond(s, 0, ("peace", war.id, None, [], 0.0))


def test_busy_great_power_looks_weaker_and_tempting(line):
    """대국이 다른 나라와 싸우는 중이면: 그 상대가 대국에게 쓸 수 있는 병력만큼 대국의 전력이 묶인 것으로 본다
    (적의 적이 내 편 역할)."""
    from war import declare
    from ai.heuristic import context
    from state import Army
    def setup(busy):
        s = line([0, 1, 1, 1, 2])                               # 1번이 대국, 0번과 2번이 양옆
        for t in s.tiles:
            t.manpower = t.manpower_max = 10
        s.tiles[4].manpower = s.tiles[4].manpower_max = 25      # 2번도 만만치 않다
        s.nations[0].treasury = 10_000.0
        if busy:
            declare(s, 2, 1)
            s.armies[0] = Army(id=0, owner=2, location=4, composition={4: 20.0}, front=1)
            s.next_army_id = 1
            s.turn += 1
        return s
    a = HeuristicAgent(debug=True)
    calm, busy = setup(False), setup(True)
    assert a.seen_strength(busy, context(busy), 0, 1) < a.seen_strength(calm, context(calm), 0, 1)


def test_declare_counts_war_weariness(line):
    """선포 비용에 전쟁 피로도로 잃을 안정도의 값이 들어간다: 안정도 × gain × 기간² ÷ 2 × 땅 수 × 안정화 비용."""
    from ai.heuristic import context
    s = line([0, 0, 1])
    a = HeuristicAgent()
    c = s.cfg["stability"]
    expect = c["exhaustion_stability"] * c["exhaustion_gain"] * 10 * 10 / 2 * 2 * s.cfg["economy"]["stabilize_cost"]
    assert a._war_weariness(s, context(s), 0, 10) == pytest.approx(expect)
    s.nations[0].exhaustion = c["exhaustion_max"]                          # 이미 상한이면 더 잃을 것이 없다
    assert a._war_weariness(s, context(s), 0, 10) == 0.0
