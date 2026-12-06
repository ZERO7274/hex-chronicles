from __future__ import annotations

import math
import random

from state import GameState, Nation, Ruler


def roll_reign_turns(rng: random.Random, cfg: dict) -> int:
    reign_years = math.exp(rng.gauss(cfg["ruler"]["reign_mu"], cfg["ruler"]["reign_sigma"]))
    reign_turns = round(reign_years * cfg["game"]["turns_per_year"])
    return max(reign_turns, 1)


def roll_tier(rng: random.Random, cfg: dict) -> int:
    choice = rng.choices([0, 1, 2, 3, 4], weights = cfg["ruler"]["tier_probs"])
    return choice[0]


def new_ruler(state: GameState, nation: Nation) -> Ruler:
    admin = roll_tier(state.rng, state.cfg)
    war = roll_tier(state.rng, state.cfg)

    ruler = Ruler(
        id = state.next_ruler_id,
        nation_id = nation.id,
        start_turn = state.turn,
        end_turn = state.turn + roll_reign_turns(state.rng, state.cfg),
        admin_tier = admin,
        war_tier = war,
        admin_mod = state.cfg["ruler"]["tier_mods"][admin],
        war_mod = state.cfg["ruler"]["tier_mods"][war]
    )

    state.next_ruler_id = state.next_ruler_id + 1
    nation.ruler = ruler
    state.rulers.append(ruler)
    return ruler


def apply_succession(state: GameState, nation: Nation) -> Ruler:
    for t in state.tiles_of(nation.id):
        drop = state.cfg["ruler"]["succession_stability_drop"]
        if not t.is_core:
            drop = drop + state.cfg["ruler"]["succession_noncore_extra"]
        t.stability = max(t.stability - drop, state.cfg["tile"]["stability_min"])

    nation.momentum = nation.momentum * state.cfg["ruler"]["succession_momentum_keep"]
    return new_ruler(state, nation)
