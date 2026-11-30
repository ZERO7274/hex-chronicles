from db import Recorder
from state import Ruler
from war import declare, make_peace


def crown(s, nid, rid, turn=0):
    r = Ruler(id=rid, nation_id=nid, start_turn=turn, end_turn=turn + 80,
              admin_tier=2, war_tier=3, admin_mod=0.0, war_mod=0.15)
    s.nations[nid].ruler = r
    s.rulers.append(r)
    return r


def count(rec, table, where=""):
    return rec.conn.execute(f"SELECT COUNT(*) FROM {table} {where}").fetchone()[0]


def test_full_recording(line):
    s = line([0, 0, 1, 1])
    crown(s, 0, 0)
    crown(s, 1, 1)
    rec = Recorder(":memory:", snapshot_every=4)
    gid = rec.start_game(s, ai_setup="test")

    assert count(rec, "games") == 1
    assert count(rec, "tiles") == 4 and count(rec, "nations") == 2 and count(rec, "rulers") == 2

    for turn in range(1, 6):
        s.turn = turn
        if turn == 2:
            declare(s, 0, 1)
        if turn == 3:
            s.rulers[0].end_turn = 3
            crown(s, 0, 2, turn=3)                 # 승계
        if turn == 5:
            make_peace(s, s.wars[0])
        rec.record_turn(s)
    rec.finish(s)

    assert count(rec, "nation_turns") == 2 * 6            # 0턴 + 5턴
    assert count(rec, "tile_snapshots") == 4 * 3          # 0턴, 4턴, 마지막 5턴
    assert rec.conn.execute("SELECT turns FROM games").fetchone()[0] == 5
    # 물러난 군주의 실제 종료 턴
    assert rec.conn.execute("SELECT end_turn FROM rulers WHERE ruler_id = 0").fetchone()[0] == 3
    assert rec.conn.execute("SELECT end_turn FROM rulers WHERE ruler_id = 2").fetchone()[0] is None
    # 전쟁 결과와 사건은 한 번씩만
    assert rec.conn.execute("SELECT result, end_turn FROM wars").fetchone() == ("white", 5)
    assert count(rec, "events", "WHERE type = 'war'") == 1
    assert count(rec, "events", "WHERE type = 'peace'") == 1
    # 외래 키 위반 없음, 국력 비중 합은 1
    assert rec.conn.execute("PRAGMA foreign_key_check").fetchall() == []
    total = rec.conn.execute("SELECT SUM(power_share) FROM nation_turns WHERE turn = 5").fetchone()[0]
    assert abs(total - 1.0) < 1e-9
    assert gid == 1


def test_light_mode_skips_detail(line):
    s = line([0, 1])
    crown(s, 0, 0)
    crown(s, 1, 1)
    rec = Recorder(":memory:", detail=False)
    rec.start_game(s)
    s.turn = 4
    s.log("test")
    rec.finish(s)
    assert count(rec, "nation_turns") == 0 and count(rec, "events") == 0
    assert count(rec, "tile_snapshots") == 0 and count(rec, "nations") == 2
