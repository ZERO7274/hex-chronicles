"""테스트 공용 도구: 한 줄짜리 지도를 쉽게 만든다.

rows=1이면 육각 격자에서 이웃이 왼쪽·오른쪽뿐이라 거리 = 열 차이가 되어 계산이 쉽다.
"""
import impl_switch  # noqa: F401  (hexmap·ruler·economy 구현 선택. 반드시 가장 먼저)

import random

import pytest

from config import load_config
from state import GameState, Nation, Tile

# 기본 설정이 바뀌어도 테스트가 깨지지 않도록 군사·전쟁 수치를 고정한다
FIXED = {
    "military": {"march_speed": 2, "upkeep_per_troop": 0.05, "base_loss": 0.10,
                 "defend_bonus": 1.25, "occupy_ratio": 1.2, "uncontested_occupy": 1,
                 "occupy_stability_drop": 2.0, "plunder_coef": 2.0},
    "war": {"truce_turns": 20, "battle_score_weight": 30, "reparation_per_point": 2.0,
            "momentum_gain": 0.2, "momentum_exponent": 3.0, "momentum_loss": 0.1, "momentum_max": 1.0},
    "tile": {"dev_min": 1, "dev_max": 10, "stability_min": 1, "stability_max": 10},
    "diplomacy": {"trade_income_frac": 0.05, "proposal_cooldown": 8, "spy_upkeep": 0.5,
                  "spy_gain": 0.05, "spy_max": 0.3, "spy_catch": 0.03, "acc_border": 0.4,
                  "acc_far": 0.1, "acc_trade": 0.3, "info_noise": 0.5, "info_period": 4, "info_smooth": 5},
    "stability": {"momentum_decay": 0.005, "core_rate": 0.0125, "core_momentum_mult": 1.0,
                  "rebel_threshold": 4.0, "rebel_base": 0.02, "rebel_momentum_reduce": 0.5,
                  "rebel_hold_turns": 20, "rebel_defect": 1.0, "new_nation_stability": 10.0,
                  "new_nation_treasury": 50.0, "exhaustion_gain": 0.01, "exhaustion_occupied": 0.02,
                  "exhaustion_decay": 0.02, "exhaustion_stability": 0.05, "exhaustion_max": 1.0,
                  "exhaustion_income": 0.0, "exhaustion_stability_floor": 1.0,
                  "noncore_decay": 0.0, "noncore_ruler_effect": 2.0},
}


@pytest.fixture
def line():
    """line([0, 0, 1, 1]) → 1행 4열 지도. 숫자는 소유 국가, None은 빈 땅. 모든 타일 dev 2, 인력 10."""
    def make(owners, dev=2):
        cfg = load_config(overrides=FIXED)
        tiles = [Tile(id=c, r=0, c=c, owner=o, core=o, dev=dev, manpower_max=10,
                      manpower=10.0, stability=7.0) for c, o in enumerate(owners)]
        nations = {}
        for c, o in enumerate(owners):
            if o is not None and o not in nations:
                nations[o] = Nation(id=o, name=f"N{o}", capital=c)
        return GameState(rows=1, cols=len(owners), tiles=tiles, nations=nations,
                         cfg=cfg, seed=0, rng=random.Random(0))
    return make
