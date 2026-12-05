"""evolve.py: 가중치 표현, 평가 배치, 한 세대 실행(짧은 게임)을 확인한다."""
import json
import sqlite3

import numpy as np
import pytest

import evolve
from config import load_config

SLOTS = load_config()["map"]["nations"]      # 한 판의 나라 수 = 기본 개체 수


def test_decode_encode_roundtrip():
    x = np.linspace(-1, 1, len(evolve.NAMES))
    assert np.allclose(evolve.encode(evolve.decode(x)), x)


def test_zero_vector_is_default_weights():
    assert evolve.decode(np.zeros(len(evolve.NAMES))) == pytest.approx(evolve.DEFAULT)


def test_positive_weights_stay_positive():
    w = evolve.decode(np.full(len(evolve.NAMES), -10.0))      # 범위를 넘으면 잘린다
    for k, v in w.items():
        if k not in evolve.SIGNED:
            assert v > 0


def test_schedule_is_reproducible_and_each_game_is_a_permutation():
    a = evolve.schedule(1, 3, list(range(1, 31)), 10, SLOTS)
    b = evolve.schedule(1, 3, list(range(1, 31)), 10, SLOTS)
    assert a[0] == b[0] and all((p == q).all() for p, q in zip(a[1], b[1]))
    for perm in a[1]:
        assert sorted(perm) == list(range(SLOTS))


def test_baseline_gain_is_zero_for_default_weights():
    """기본 가중치 개체들로 평가하면 기준 결과와 같은 판이 되므로 적합도는 정확히 0."""
    runner = evolve.Runner(0)
    seeds, perms = [5, 6], [np.arange(SLOTS), np.arange(SLOTS)[::-1]]
    base = {s: evolve.play((s, [None] * SLOTS, 30))["mean"] for s in seeds}
    fit = evolve.evaluate(runner, [dict(evolve.DEFAULT)] * SLOTS, seeds, perms, 30, base)
    assert fit == pytest.approx([0.0] * SLOTS, abs=1e-12)


def test_one_generation_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(evolve, "RUNS", tmp_path)
    monkeypatch.setattr(evolve, "EVOLVED", tmp_path / "ai_evolved.toml")
    dbp = tmp_path / "evo.db"
    evolve.main(["--run-id", "t", "--gens", "1", "--games", "2", "--turns", "20", "--train-seeds", "2",
                 "--test-seeds", "1", "--check-every", "1", "--workers", "0", "--db", str(dbp)])
    rows = sqlite3.connect(dbp).execute("SELECT generation, individual_id, weights_json, fitness "
                                        "FROM evo_individuals WHERE run_id = 't'").fetchall()
    assert len(rows) == SLOTS and {r[0] for r in rows} == {0}
    assert set(json.loads(rows[0][2])) == set(evolve.NAMES)
    hist = [json.loads(l) for l in (tmp_path / "t" / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    assert hist[0]["gen"] == 0 and "check" in hist[0]
    # 이어 돌리기: 2세대까지
    evolve.main(["--run-id", "t", "--gens", "2", "--resume", "--workers", "0", "--db", str(dbp)])
    gens = {r[0] for r in sqlite3.connect(dbp).execute("SELECT generation FROM evo_individuals")}
    assert gens == {0, 1}
    assert json.loads((tmp_path / "t" / "state.json").read_text(encoding="utf-8"))["args"]["games"] == 2
    # 세대당 지도 수만은 이어 돌릴 때 바꿀 수 있다
    evolve.main(["--run-id", "t", "--gens", "3", "--resume", "--games", "1", "--workers", "0", "--db", str(dbp)])
    assert json.loads((tmp_path / "t" / "state.json").read_text(encoding="utf-8"))["args"]["games"] == 1


def test_neuro_resume_from_network_and_check_against(tmp_path, monkeypatch):
    """학습된 신경망(.json)에서 출발하고, 확인은 그 신경망과 같은 자리 짝 비교. 자기 자신이 상대면 점수 0."""
    import neuro
    monkeypatch.setattr(evolve, "RUNS", tmp_path)
    monkeypatch.setattr(evolve, "EVOLVED", tmp_path / "ai_evolved.toml")
    start = tmp_path / "start.json"
    genome = neuro.initial_genome(evolve.DEFAULT, 0)
    genome[neuro.N_W + 3] = 0.5                                  # 연결 하나만 0이 아닌 신경망
    start.write_text(json.dumps({"hidden": 0, "genome": genome.tolist()}), encoding="utf-8")
    assert neuro.load_spec(start)[0] == "neuro"
    r = evolve.Runner(0)
    c = evolve.check(r, neuro.load_spec(start), [100001], 20, SLOTS, {}, against=neuro.load_spec(start))
    assert c["gain"] == 0.0 and c["win_rate"] == 0.0
    evolve.main(["--run-id", "n", "--model", "neuro", "--start", str(start), "--check-against", str(start),
                 "--gens", "1", "--games", "1", "--turns", "20", "--train-seeds", "1", "--test-seeds", "1",
                 "--check-every", "1", "--popsize", str(SLOTS), "--workers", "0", "--db", str(tmp_path / "e.db")])
    state = json.loads((tmp_path / "n" / "state.json").read_text(encoding="utf-8"))
    assert state["optimizer"]["n"] == len(genome)
    assert state["args"]["check_against"] == [str(start)]
    # 상대 둘: 상대별 짝 비교 점수의 평균 (둘 다 자기 자신이면 0)
    c2 = evolve.check(r, neuro.load_spec(start), [100001], 20, SLOTS, {},
                      against=[neuro.load_spec(start), neuro.load_spec(start)])
    assert c2["gain"] == 0.0 and c2["parts"] == [0.0, 0.0]
    # 선형 정책에서 은닉층을 덧붙여 출발
    evolve.main(["--run-id", "h", "--model", "neuro", "--hidden", "2", "--start", str(start),
                 "--gens", "1", "--games", "1", "--turns", "20", "--train-seeds", "1", "--test-seeds", "1",
                 "--check-every", "0", "--popsize", str(SLOTS), "--workers", "0", "--db", str(tmp_path / "e.db")])
    st = json.loads((tmp_path / "h" / "state.json").read_text(encoding="utf-8"))
    assert st["optimizer"]["n"] == neuro.genome_size(2)
