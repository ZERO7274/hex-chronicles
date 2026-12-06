"""src/queries.py 의 SQL을 확인한다.

실제 게임 두 판을 기록한 DB를 만들고, 각 쿼리 결과를 파이썬으로 직접 계산한 정답과 비교한다.
쿼리가 아직 TODO이면 그 테스트는 실패한다.
"""
import pytest

import queries
from ai.random_ai import RandomAgent
from cli import main, run_query
from db import Recorder
from sim import run

pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("q") / "games.db"
    for seed in (11, 12):                                # 두 판: game_id로 제대로 거르는지 확인
        rec = Recorder(str(path))
        run(seed, turns=300, agent_factory=lambda n: RandomAgent(), recorder=rec)
        rec.close()
    import sqlite3
    conn = sqlite3.connect(str(path))
    yield conn, str(path)
    conn.close()


def q(conn, sql, **params):
    return run_query(conn, sql, {"game_id": 2, "step": None, "nation_id": None, **params})


def raw(conn, sql, *args):
    return conn.execute(sql, args).fetchall()


def test_games_example(db):
    conn, _ = db
    cols, rows = q(conn, queries.GAMES)
    assert cols == ["game_id", "seed", "ai_setup", "turns", "created_at"]
    assert [r[0] for r in rows] == [1, 2] and rows[1][3] == 300


def test_nation_lifespans(db):
    conn, _ = db
    cols, rows = q(conn, queries.NATION_LIFESPANS)
    assert cols == ["name", "origin", "founded_turn", "destroyed_turn", "lifespan"]
    expected = []
    for name, origin, f, d in raw(conn, "SELECT name, origin, founded_turn, destroyed_turn FROM nations "
                                        "WHERE game_id = 2 AND origin != 'rebel'"):
        expected.append((name, origin, f, d, (d if d is not None else 300) - f))
    expected.sort(key=lambda r: (-r[4], r[0]))
    assert rows == expected


def test_wars(db):
    conn, _ = db
    cols, rows = q(conn, queries.WARS)
    assert cols == ["war_id", "attacker", "defender", "start_turn", "end_turn", "duration", "result", "is_rebellion"]
    names = dict(raw(conn, "SELECT nation_id, name FROM nations WHERE game_id = 2"))
    expected = sorted(
        ((w, names[a], names[d], s, e, (e - s) if e is not None else None, r, reb)
         for w, a, d, s, e, r, reb in raw(conn, "SELECT war_id, attacker, defender, start_turn, end_turn, result, "
                                                "is_rebellion FROM wars WHERE game_id = 2")),
        key=lambda r: (r[3], r[0]))
    assert rows == expected and len(rows) > 0


def test_war_record(db):
    conn, _ = db
    cols, rows = q(conn, queries.WAR_RECORD)
    assert cols == ["name", "wars", "wins", "losses", "white"]
    names = dict(raw(conn, "SELECT nation_id, name FROM nations WHERE game_id = 2"))
    rec = {}
    for a, d, r in raw(conn, "SELECT attacker, defender, result FROM wars "
                             "WHERE game_id = 2 AND is_rebellion = 0 AND end_turn IS NOT NULL"):
        for side, win in ((a, "attacker"), (d, "defender")):
            w = rec.setdefault(side, [0, 0, 0, 0])
            w[0] += 1
            if r == win:
                w[1] += 1
            elif r == "white":
                w[3] += 1
            elif r in ("attacker", "defender"):
                w[2] += 1
    expected = sorted(((names[n], *v) for n, v in rec.items()), key=lambda r: (-r[2], r[0]))
    assert rows == expected


def test_ruler_tiers(db):
    conn, _ = db
    cols, rows = q(conn, queries.RULER_TIERS)
    assert cols == ["admin_tier", "rulers", "avg_reign", "avg_power_change"]
    share = {(t, n): p for t, n, p in raw(conn, "SELECT turn, nation_id, power_share FROM nation_turns WHERE game_id = 2")}
    groups = {}
    for nid, s, e, tier in raw(conn, "SELECT nation_id, start_turn, end_turn, admin_tier FROM rulers WHERE game_id = 2"):
        end = e if e is not None else 300
        if (s, nid) in share and (end, nid) in share:
            groups.setdefault(tier, []).append((end - s, share[(end, nid)] - share[(s, nid)]))
    expected = [(t, len(v), sum(x for x, _ in v) / len(v), sum(y for _, y in v) / len(v))
                for t, v in sorted(groups.items())]
    assert [r[:2] for r in rows] == [r[:2] for r in expected]
    for got, exp in zip(rows, expected):
        assert got[2] == pytest.approx(exp[2]) and got[3] == pytest.approx(exp[3])


def test_strongest_by_era(db):
    conn, _ = db
    cols, rows = q(conn, queries.STRONGEST_BY_ERA, step=100)
    assert cols == ["turn", "name", "power_share"]
    assert [r[0] for r in rows] == [100, 200, 300]
    for turn, name, p in rows:
        cands = raw(conn, "SELECT n.name, t.power_share FROM nation_turns t JOIN nations n "
                          "ON n.game_id = t.game_id AND n.nation_id = t.nation_id "
                          "WHERE t.game_id = 2 AND t.turn = ?", turn)
        best = max(c[1] for c in cands)
        assert p == pytest.approx(best)
        assert name == min(c[0] for c in cands if c[1] == best)       # 동점이면 이름순


def test_nation_history(db):
    conn, _ = db
    nid = raw(conn, "SELECT nation_a FROM events WHERE game_id = 2 AND type = 'war' "
                    "GROUP BY nation_a ORDER BY COUNT(*) DESC LIMIT 1")[0][0]
    cols, rows = q(conn, queries.NATION_HISTORY, nation_id=nid)
    assert cols == ["turn", "type", "other", "tile_id"]
    types = ('war', 'peace', 'cede', 'rebellion', 'independence', 'destroyed', 'succession', 'capital_move')
    names = dict(raw(conn, "SELECT nation_id, name FROM nations WHERE game_id = 2"))
    expected = []
    for _eid, turn, typ, a, b, tile in raw(conn, "SELECT event_id, turn, type, nation_a, nation_b, tile_id "
                                                 "FROM events WHERE game_id = 2 ORDER BY turn, event_id"):
        if typ in types and nid in (a, b):
            other = b if a == nid else a
            expected.append((turn, typ, names.get(other), tile))
    assert rows == expected and any(r[1] == "war" for r in rows)


def test_rebellions(db):
    conn, _ = db
    cols, rows = q(conn, queries.REBELLIONS)
    assert cols == ["name", "rebellions", "suppressed", "succeeded", "success_rate"]
    names = dict(raw(conn, "SELECT nation_id, name FROM nations WHERE game_id = 2"))
    stat = {}
    for d, r in raw(conn, "SELECT defender, result FROM wars WHERE game_id = 2 AND is_rebellion = 1 "
                          "AND end_turn IS NOT NULL"):
        s = stat.setdefault(d, [0, 0, 0])
        s[0] += 1
        s[1] += r == "defender"
        s[2] += r == "attacker"
    expected = sorted(((names[n], a, b, c, c / a) for n, (a, b, c) in stat.items()), key=lambda r: (-r[1], r[0]))
    assert [r[:4] for r in rows] == [r[:4] for r in expected]
    for got, exp in zip(rows, expected):
        assert got[4] == pytest.approx(exp[4])


def test_cli_prints_table(db, capsys):
    _, path = db
    assert main(["--db", path, "games"]) == 0
    out = capsys.readouterr().out
    assert "game_id" in out and "seed" in out
