"""report/ 스크립트들이 같이 쓰는 준비 코드.  [AI 작성: 보고서 자료 생성용]

src/를 import 경로에 넣는다.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
OUT = Path(__file__).resolve().parent / "out"
DEFAULT_DB = ROOT / "runs" / "game.db"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

KOREAN_FONT = "Malgun Gothic"
MONO_FONT = "Consolas"


def sql_source() -> str:
    """지금 어느 SQL로 실행 중인지 (결과 파일 머리말에 적는다)."""
    return "src/db_sql.py (직접 작성한 SQL)"


def setup_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = KOREAN_FONT
    plt.rcParams["axes.unicode_minus"] = False
    return plt
