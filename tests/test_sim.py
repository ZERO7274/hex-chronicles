"""턴 진행 통합 테스트: 무작위 AI로 여러 턴을 돌리고 상태가 깨지지 않는지 확인한다."""
import pytest

from db import Recorder
from sim import active_nations, run


def check_invariants(s):
    alive = {i for i, n in s.nations.items() if n.alive}
    for t in s.tiles:
        assert t.owner is None or t.owner in alive, f"죽은 나라 소유 타일 {t.id}"
        assert t.occupied_by is None or t.occupied_by in alive
        assert t.manpower >= -1e-9 and t.drafted >= -1e-9
        assert t.manpower <= t.manpower_max + 1e-9
        assert 1 <= t.dev <= 10
        assert 1 - 1e-9 <= t.stability <= 10 + 1e-9
    # 타일의 drafted = 그 타일 출신 병력의 합
    drafted = {}
    for a in s.armies.values():
        assert a.owner in alive
        for tid, n in a.composition.items():
            drafted[tid] = drafted.get(tid, 0.0) + n
    for t in s.tiles:
        assert t.drafted == pytest.approx(drafted.get(t.id, 0.0), abs=1e-6)
    for nid in active_nations(s):
        assert s.tiles[s.nations[nid].capital].owner == nid
        assert s.nations[nid].ruler is not None


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_random_game_keeps_invariants(seed):
    s = run(seed, turns=300)
    check_invariants(s)
    assert s.turn == 300
    assert len(s.wars) > 0                    # 무작위 AI라도 전쟁은 일어난다
    # 300턴이면 빈 땅이 거의 다 찬다 (무작위 AI는 파산해서 몇 칸 남기기도 함)
    assert sum(t.owner is None for t in s.tiles) <= len(s.tiles) * 0.05


def test_same_seed_same_history():
    a, b = run(5, turns=150), run(5, turns=150)
    assert [(t.owner, t.dev) for t in a.tiles] == [(t.owner, t.dev) for t in b.tiles]
    assert len(a.events) == len(b.events)


def test_run_with_recorder():
    rec = Recorder(":memory:")
    s = run(1, turns=40, recorder=rec)
    n = rec.conn.execute("SELECT COUNT(DISTINCT turn) FROM nation_turns").fetchone()[0]
    assert n == 41 and rec.conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert rec.conn.execute("SELECT turns FROM games").fetchone()[0] == s.turn


@pytest.mark.parametrize("spec, setup", [(None, "neuro:ai_neuro5"), ("config/ai_neuro3.json", "neuro:ai_neuro3")])
def test_cli_neuro_ai(tmp_path, spec, setup):
    """--ai neuro: 저장소의 학습된 AI 파일로 실행되고, 어떤 파일을 썼는지 기록된다. (옛 9입력 neuro3도 읽힌다)"""
    import sqlite3
    from sim import main
    db = tmp_path / "g.db"
    argv = ["--seed", "3", "--turns", "15", "--ai", "neuro", "--db", str(db)] + (["--spec", spec] if spec else [])
    main(argv)
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT ai_setup, turns FROM games").fetchone() == (setup, 15)
    conn.close()
