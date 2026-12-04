"""[AI 참고 구현] 군주: 재위 기간, 능력치, 승계.

src/ruler.py(직접 작성할 파일)와 같은 함수를 같은 동작으로 구현한 버전이다.
어느 쪽을 쓸지는 config/default.toml의 [impl] use 로 정한다.
"""
from __future__ import annotations

import math
import random

from state import GameState, Nation, Ruler


def roll_reign_turns(rng: random.Random, cfg: dict) -> int:
    """재위 기간(턴) = round(exp(gauss(mu, sigma)) × turns_per_year), 최소 1."""
    years = math.exp(rng.gauss(cfg["ruler"]["reign_mu"], cfg["ruler"]["reign_sigma"]))
    return max(1, round(years * cfg["game"]["turns_per_year"]))


def roll_tier(rng: random.Random, cfg: dict) -> int:
    """능력치 등급 0~4 (0=암군 … 4=명군)를 tier_probs 확률로 뽑는다."""
    probs = cfg["ruler"]["tier_probs"]
    return rng.choices(range(len(probs)), weights=probs)[0]


def new_ruler(state: GameState, nation: Nation) -> Ruler:
    """state.turn에 즉위하는 새 군주를 만들어 nation.ruler와 state.rulers에 넣고 돌려준다."""
    cfg = state.cfg
    admin = roll_tier(state.rng, cfg)
    war = roll_tier(state.rng, cfg)
    ruler = Ruler(
        id=state.next_ruler_id,
        nation_id=nation.id,
        start_turn=state.turn,
        end_turn=state.turn + roll_reign_turns(state.rng, cfg),
        admin_tier=admin,
        war_tier=war,
        admin_mod=cfg["ruler"]["tier_mods"][admin],
        war_mod=cfg["ruler"]["tier_mods"][war],
    )
    state.next_ruler_id += 1
    nation.ruler = ruler
    state.rulers.append(ruler)
    return ruler


def apply_succession(state: GameState, nation: Nation) -> Ruler:
    """전국 안정도 하락(비코어는 추가 하락), 기세 감소 후 새 군주 즉위."""
    c = state.cfg["ruler"]
    lowest = state.cfg["tile"]["stability_min"]
    for tile in state.tiles_of(nation.id):
        drop = c["succession_stability_drop"] + (0.0 if tile.is_core else c["succession_noncore_extra"])
        tile.stability = max(lowest, tile.stability - drop)
    nation.momentum *= c["succession_momentum_keep"]
    return new_ruler(state, nation)
