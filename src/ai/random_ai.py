"""무작위 AI: 가능한 행동 중에서 무작위로 고른다. 시뮬레이터가 끝까지 도는지 확인하는 기준선."""
from __future__ import annotations

from ai.base import Action, Agent
from diplomacy import can_trade, on_cooldown
from economy import dev_cost
from hexmap import neighbors
from military import armies_of, front_tiles, wars_of
from state import ATTACK, DEFEND, GameState
from war import can_declare, score_for, total_dev


class RandomAgent(Agent):
    name = "random"

    def __init__(self, p_declare=0.02, p_peace=0.1, p_trade=0.05, p_spy=0.01, reserve=20.0):
        self.p_declare, self.p_peace, self.p_trade, self.p_spy = p_declare, p_peace, p_trade, p_spy
        self.reserve = reserve

    def act(self, s: GameState, nid: int) -> list[Action]:
        rng, nation, acts = s.rng, s.nations[nid], []
        others = [i for i, n in s.nations.items() if n.alive and i != nid and n.origin != "rebel"]
        wars = wars_of(s, nid)

        # 전쟁
        if not wars and others and rng.random() < self.p_declare:
            cands = [o for o in others if can_declare(s, nid, o)]
            if cands:
                acts.append(("declare", rng.choice(cands)))
        for w in wars:
            if not w.is_rebellion and rng.random() < self.p_peace:
                acts.append(self._peace(s, nid, w))

        # 군사: 전쟁 중이면 수도에서 모집, 배치 안 된 군대는 무작위 전선으로
        if wars or acts and acts[0][0] == "declare":
            mine = armies_of(s, nid)
            if not mine and s.tiles[nation.capital].occupied_by is None:
                acts.append(("recruit", nation.capital))
            for a in mine:
                if a.recruiting and a.size > 0 and rng.random() < 0.3:
                    acts.append(("stop_recruit", a.id))
                if a.front is None or not front_tiles(s, nid, a.front):
                    enemies = [w.other(nid) for w in wars] or [acts[0][1]]
                    acts.append(("assign", a.id, rng.choice(enemies), ATTACK if rng.random() < 0.7 else DEFEND))

        # 외교
        if others and rng.random() < self.p_trade:
            o = rng.choice(others)
            if can_trade(s, nid, o) and not on_cooldown(s, "trade", nid, o):
                acts.append(("trade", o))
        if others and rng.random() < self.p_spy:
            acts.append(("spy", rng.choice(others)))

        # 내정: 비축선 위의 돈을 무작위 행동에 쓴다
        budget = nation.treasury - self.reserve
        own = [t for t in s.tiles_of(nid) if t.occupied_by is None]
        empty = {s.tile_at(r, c).id for t in own for r, c in neighbors(t.r, t.c, s.rows, s.cols)
                 if s.tile_at(r, c).owner is None}
        cfg = s.cfg["economy"]
        for _ in range(10):
            kind = rng.choice(["expand", "develop", "stabilize"])
            if kind == "expand" and empty and budget >= cfg["expand_cost"]:
                tid = rng.choice(sorted(empty))
                empty.discard(tid)
                acts.append(("expand", tid))
                budget -= cfg["expand_cost"]
            elif kind == "develop" and own:
                t = rng.choice(own)
                if t.dev < s.cfg["tile"]["dev_max"] and budget >= dev_cost(t, s.cfg):
                    acts.append(("develop", t.id))
                    budget -= dev_cost(t, s.cfg)
            elif kind == "stabilize" and own:
                t = rng.choice(own)
                if t.stability < s.cfg["tile"]["stability_max"] and budget >= cfg["stabilize_cost"]:
                    acts.append(("stabilize", t.id))
                    budget -= cfg["stabilize_cost"]
        return acts

    def _peace(self, s, nid, war) -> Action:
        score = score_for(s, war, nid)
        if score <= 10:
            return ("peace", war.id, None, [], 0.0)
        loser = war.other(nid)
        budget, tiles = score, []
        for t in sorted((t for t in s.tiles if t.owner == loser and t.occupied_by == nid),
                        key=lambda t: -t.dev):
            cost = 100 * t.dev / max(1, total_dev(s, loser))
            if cost <= budget:
                tiles.append(t.id)
                budget -= cost
        return ("peace", war.id, nid, tiles, 0.0)

    def respond(self, s: GameState, nid: int, proposal: Action) -> bool:
        if proposal[0] == "trade":
            return s.rng.random() < 0.5
        if proposal[0] == "peace":
            war = s.wars[proposal[1]]
            return score_for(s, war, nid) < -30 or s.rng.random() < 0.3
        return False
