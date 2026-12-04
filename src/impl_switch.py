"""hexmap · ruler · economy · db_sql을 어느 구현으로 쓸지 고른다.

- "mine"      : src/hexmap.py 등 직접 작성하는 파일
- "reference" : src/reference/ 의 AI 참고 구현

모듈마다 config/default.toml 의 [impl] 에서 고른다. 설정 파일을 고치지 않고 잠깐 바꿔 보려면 환경 변수:
  HEX_IMPL=mine            → 네 모듈 모두
  HEX_IMPL_DB_SQL=mine     → 그 모듈만 (HEX_IMPL_HEXMAP, HEX_IMPL_RULER, HEX_IMPL_ECONOMY도 같음)
예) 내 SQL만 시험:  $env:HEX_IMPL_DB_SQL="mine"; python -m pytest tests/test_db_sql.py

이 모듈은 hexmap/ruler/economy보다 먼저 import되어야 한다 (sim.py, cli.py, tests/conftest.py 맨 위).
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tomllib
from pathlib import Path

SRC = Path(__file__).resolve().parent
MODULES = ("hexmap", "ruler", "economy", "db_sql")   # economy가 hexmap을 쓰므로 이 순서로 불러온다


def _choices() -> dict[str, str]:
    """우선순위: HEX_IMPL_<모듈>(예: HEX_IMPL_DB_SQL) > HEX_IMPL > config/default.toml [impl]."""
    with open(SRC.parent / "config" / "default.toml", "rb") as f:
        impl = tomllib.load(f).get("impl", {})
    every = os.environ.get("HEX_IMPL")
    return {m: os.environ.get(f"HEX_IMPL_{m.upper()}") or every or impl.get(m, "mine") for m in MODULES}


CHOICES = _choices()

for _name in MODULES:
    if CHOICES[_name] != "reference":
        continue
    if _name in sys.modules:
        raise RuntimeError(f"{_name}이(가) impl_switch보다 먼저 import되었습니다. import 순서를 확인하세요.")
    _spec = importlib.util.spec_from_file_location(_name, SRC / "reference" / f"{_name}.py")
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[_name] = _mod
    _spec.loader.exec_module(_mod)
