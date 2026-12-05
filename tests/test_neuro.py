"""neuro.py 와 evolve.py 의 신경 진화 경로."""
import json
import sqlite3

import numpy as np
import pytest

import evolve
import neuro
from ai.heuristic import HeuristicAgent, load_weights
from sim import run

from config import load_config

SLOTS = load_config()["map"]["nations"]


def test_encode_decode_roundtrip():
    w = dict(neuro.DEFAULT, horizon=300.0, aggression=12.0, temperature=2.0)
    assert neuro.decode_x(neuro.encode_w(w)) == pytest.approx(w)


def test_genome_sizes():
    assert neuro.genome_size(0) == 13 + 13 * len(neuro.FEATURES)
    assert neuro.genome_size(4) == 13 + 13 * len(neuro.FEATURES) + 4 * len(neuro.FEATURES) + 4 + 13 * 4
    for h in (0, 4):
        g = np.arange(neuro.genome_size(h), dtype=float)
        b, *_ = neuro.split(g, h)
        assert list(b) == list(range(13))


def test_zero_network_behaves_exactly_like_fixed_weights():
    """연결 강도가 모두 0이면 같은 고정 가중치 AI와 행동이 완전히 같아야 한다 (출발점 보장)."""
    w = dict(neuro.DEFAULT, horizon=400.0, aggression=5.0)
    g = neuro.initial_genome(w, 0)
    a = run(7, 80, agent_factory=lambda nid: neuro.make_agent(("neuro", tuple(g), 0)))
    b = run(7, 80, agent_factory=lambda nid: HeuristicAgent(w))
    assert [(e["turn"], e["type"], e["a"], e["b"]) for e in a.events] == \
           [(e["turn"], e["type"], e["a"], e["b"]) for e in b.events]


def test_hidden_layer_start_also_equals_fixed():
    """은닉층이 있어도 둘째 층이 0이면 출력 조정이 0이다."""
    g = neuro.initial_genome(neuro.DEFAULT, 3, np.random.default_rng(0))
    f = np.linspace(-1, 1, len(neuro.FEATURES))
    assert np.allclose(neuro.position(g, 3, f), g[:13])


def test_extend_linear_policy_keeps_behavior():
    """학습된 선형 정책에 은닉층을 붙여도 처음에는 행동이 완전히 같다 (직통 연결이 그대로 남는다)."""
    rng = np.random.default_rng(3)
    g0 = rng.normal(0, 0.4, neuro.genome_size(0))
    g8 = neuro.extend_genome(g0, 8, np.random.default_rng(1))
    assert len(g8) == neuro.genome_size(8) and np.array_equal(g8[:len(g0)], g0)
    b, w, w1, c1, w2 = neuro.split(g8, 8)
    assert np.abs(w1).sum() > 0 and not w2.any()                # 첫 층은 무작위, 둘째 층은 0
    for f in rng.uniform(-1, 1, (20, len(neuro.FEATURES))):
        assert np.array_equal(neuro.position(g8, 8, f), neuro.position(g0, 0, f))
    a = run(7, 60, agent_factory=lambda nid: neuro.make_agent(("neuro", tuple(g0), 0)))
    c = run(7, 60, agent_factory=lambda nid: neuro.make_agent(("neuro", tuple(g8), 8)))
    assert [(e["turn"], e["type"], e["a"], e["b"]) for e in a.events] ==            [(e["turn"], e["type"], e["a"], e["b"]) for e in c.events]


def test_hidden_layer_adds_to_direct_path():
    g = neuro.extend_genome(np.zeros(neuro.genome_size(0)), 2, np.random.default_rng(0))
    b, w, w1, c1, w2 = neuro.split(g, 2)
    w2[:] = 0.5                                                 # split은 g의 뷰를 돌려준다
    f = np.ones(len(neuro.FEATURES))
    expect = w @ f + w2 @ np.tanh(w1 @ f + c1)
    assert np.allclose(neuro.position(g, 2, f), b + neuro.ADJ * np.tanh(expect / neuro.ADJ))


def test_adjustment_is_bounded():
    g = np.zeros(neuro.genome_size(0))
    g[13:] = 1000.0                                   # 터무니없이 큰 연결
    x = neuro.position(g, 0, np.ones(len(neuro.FEATURES)))
    assert np.all(np.abs(x) <= neuro.ADJ + 1e-9)


def test_features_are_finite_and_traced():
    agent = neuro.NeuroAgent(np.random.default_rng(1).normal(0, 0.3, neuro.genome_size(0)), 0, trace=True)
    run(3, 120, agent_factory=lambda nid: agent if nid == 0 else HeuristicAgent())
    assert agent.trace, "AI가 한 번도 행동하지 않았다"
    for _, f, x in agent.trace:
        assert len(f) == len(neuro.FEATURES) and np.all(np.isfinite(f))
        assert np.all(np.abs(x) <= neuro.BOUND)


def test_evaluate_with_two_groups_per_map():
    """개체 30 = 나라 15 × 2: 지도마다 두 판, 개체마다 지도당 정확히 한 번."""
    seeds, perms = evolve.schedule(1, 0, [5, 6], 2, 30)
    calls = []

    class Spy:
        def map(self, tasks):
            calls.extend(tasks)
            return [{"mean": [0.0] * 15} for _ in tasks]

    specs = [{"id": i} for i in range(30)]
    fit = evolve.evaluate(Spy(), specs, seeds, perms, 10, {s: [0.0] * 15 for s in seeds})
    assert len(calls) == 4 and len(fit) == 30
    for seed in seeds:
        seen = [sp["id"] for task in calls if task[0] == seed for sp in task[1]]
        assert sorted(seen) == list(range(30))


def test_neuro_generation_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(evolve, "RUNS", tmp_path)
    dbp = tmp_path / "evo.db"
    evolve.main(["--run-id", "n", "--model", "neuro", "--popsize", str(2 * SLOTS), "--gens", "1", "--games", "1",
                 "--turns", "15", "--train-seeds", "1", "--test-seeds", "1", "--check-every", "1",
                 "--workers", "0", "--db", str(dbp)])
    rows = sqlite3.connect(dbp).execute("SELECT weights_json FROM evo_individuals WHERE run_id = 'n'").fetchall()
    assert len(rows) == 2 * SLOTS
    rec = json.loads(rows[0][0])
    assert rec["hidden"] == 0 and len(rec["genome"]) == neuro.genome_size(0)
    best = json.loads((tmp_path / "n" / "best.json").read_text(encoding="utf-8"))
    assert neuro.load_spec(tmp_path / "n" / "best.json")[0] == "neuro" and best["features"] == neuro.FEATURES
    state = json.loads((tmp_path / "n" / "state.json").read_text(encoding="utf-8"))
    assert state["optimizer"]["diagonal"] is True
    evolve.main(["--run-id", "n", "--gens", "2", "--resume", "--workers", "0", "--db", str(dbp)])
    assert {r[0] for r in sqlite3.connect(dbp).execute("SELECT generation FROM evo_individuals WHERE run_id='n'")} == {0, 1}


def test_load_spec_reads_toml_and_json(tmp_path):
    assert isinstance(neuro.load_spec(neuro.ROOT_CONFIG / "ai_default.toml"), dict)
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"genome": [0.0] * neuro.genome_size(0), "hidden": 0}), encoding="utf-8")
    kind, genome, hidden = neuro.load_spec(p)
    assert kind == "neuro" and hidden == 0 and len(genome) == neuro.genome_size(0)


def test_old_genome_upgrades_without_changing_behavior():
    """입력 9개(neuro1~3) 유전자에 새 입력 연결 0을 끼우면, 새 입력이 무엇이든 행동이 같다."""
    rng = np.random.default_rng(3)
    old = rng.normal(0, 0.5, neuro.genome_size(4, neuro.OLD_N_F))
    new = neuro.upgrade_genome(old, 4)
    assert len(new) == neuro.genome_size(4)
    b, w, w1, c1, w2 = neuro.N_W, None, None, None, None
    for f9 in rng.uniform(-1, 1, (10, neuro.OLD_N_F)):
        f10 = np.append(f9, rng.uniform(0, 1))
        bo, wo, w1o, c1o, w2o = (old[:neuro.N_W], old[neuro.N_W:neuro.N_W + 13 * 9].reshape(13, 9), None, None, None)
        i = neuro.N_W + 13 * 9
        w1o = old[i:i + 4 * 9].reshape(4, 9); i += 36
        c1o = old[i:i + 4]; i += 4
        w2o = old[i:].reshape(13, 4)
        raw = wo @ f9 + w2o @ np.tanh(w1o @ f9 + c1o)
        expect = bo + neuro.ADJ * np.tanh(raw / neuro.ADJ)
        assert np.allclose(neuro.position(new, 4, f10), expect)
