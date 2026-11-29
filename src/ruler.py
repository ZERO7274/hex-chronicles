"""군주: 재위 기간, 능력치, 승계.  ✍️ 직접 작성 모듈

SPEC.md 9절. 설정값은 cfg["ruler"]에 있다 (config/default.toml의 [ruler]).
난수는 반드시 인자로 받은 rng(random.Random)만 쓴다. 그래야 같은 시드 = 같은 결과가 된다.
테스트: tests/test_ruler.py  →  python -m pytest tests/test_ruler.py
"""
from __future__ import annotations

import math
import random

from state import GameState, Nation, Ruler


def roll_reign_turns(rng: random.Random, cfg: dict) -> int:
    """재위 기간을 턴 단위로 뽑는다.

    재위(년) = exp(gauss(mu, sigma)),  턴 = 년 × cfg["game"]["turns_per_year"]
    결과는 반올림한 정수이고, 최소 1턴이다.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def roll_tier(rng: random.Random, cfg: dict) -> int:
    """능력치 등급 0~4를 cfg["ruler"]["tier_probs"] 확률에 따라 뽑는다.

    0=암군, 1=부족, 2=평범, 3=유능, 4=명군
    힌트: rng.random() 하나를 뽑아 누적 확률과 비교하거나, rng.choices를 쓴다.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def new_ruler(state: GameState, nation: Nation) -> Ruler:
    """state.turn에 즉위하는 새 군주를 만들어 돌려준다.

    - id는 state.next_ruler_id를 쓰고 1 증가시킨다.
    - 내정·전쟁 등급은 roll_tier로 독립적으로 뽑고, 보정값은 cfg["ruler"]["tier_mods"][등급].
    - end_turn = state.turn + roll_reign_turns(...)
    - 난수는 state.rng를 쓴다.
    - nation.ruler에 넣고, state.rulers 목록에도 추가한다.
    """
    # TODO(직접 작성)
    raise NotImplementedError


def apply_succession(state: GameState, nation: Nation) -> Ruler:
    """승계 효과를 적용하고 새 군주를 즉위시킨다.

    1. 그 나라 소유 타일 전부의 안정도를 cfg["ruler"]["succession_stability_drop"]만큼 낮춘다.
       코어가 아닌 타일(tile.is_core가 False)은 succession_noncore_extra만큼 더 낮춘다.
       안정도는 cfg["tile"]["stability_min"] 아래로 내려가지 않는다.
    2. 기세에 succession_momentum_keep을 곱한다.
    3. new_ruler로 새 군주를 즉위시키고 돌려준다.
    """
    # TODO(직접 작성)
    raise NotImplementedError
