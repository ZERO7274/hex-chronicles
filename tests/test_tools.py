"""분석·시각화 도구가 실제 기록으로 동작하는지 (짧은 게임으로)."""
import sqlite3

import matplotlib

matplotlib.use("Agg")

import compare
import render
from db import Recorder
from sim import run


def test_compare_play_reports_all_metrics():
    r = compare.play(("mixed", 3, [None] * 15, 40, [i % 2 == 0 for i in range(15)]))
    for key, _ in compare.METRICS:
        assert key in r
    assert 0.0 <= r["late_change"] <= 1.0
    assert r["evolved"][0] is True and r["evolved"][1] is False


def test_render_reads_recorded_game(tmp_path, monkeypatch):
    path = tmp_path / "g.db"
    rec = Recorder(path, snapshot_every=4)
    run(4, 30, recorder=rec, ai_setup="random")
    rec.close()
    g = render.Game(sqlite3.connect(path), 1)
    assert g.snap_turns[0] == 0 and g.snap_turns[-1] == 30
    t, snap = g.snapshot(13)
    assert t == 12 and len(snap) == len(g.tiles)
    fig, ax = render.plt.subplots()
    render.draw(ax, g, 30)                       # 예외 없이 그려져야 한다
    assert len(ax.patches) >= len(g.tiles)
    render.plt.close(fig)
