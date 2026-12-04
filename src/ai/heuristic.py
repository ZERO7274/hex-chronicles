"""휴리스틱 AI.  SPEC.md 13절.

모든 이득·비용·위험을 돈 단위로 환산해 비교하고, "아무것도 안 함"보다 나을 때만 행동한다.
다른 나라의 수치는 정보 정확도에 따른 오차가 섞인 값(인식된 값)만 쓴다.

가중치는 config/ai_default.toml의 8개뿐이다. 규칙에서 계산할 수 있는 값은 가중치로 두지 않는다:
  - 비코어 비용  = 안정화 비용 × 승계 추가 하락 × (코어 전환 턴 ÷ 평균 재위 턴)
  - 공세 기준    = 점령 배율 × 수비 보너스 (상대가 수비해도 점령할 수 있을 때만 공세)
  - 전쟁 기간    = 빼앗을 땅 수 (턴당 1칸) + 이동 2턴
  - 강화·수락    = 계속 싸울 때의 가치와 요구 조건의 가치를 비교
"""
from __future__ import annotations

import math
import tomllib
from pathlib import Path

import diplomacy as dip
import military as mil
import war as war_mod
from ai.base import Action, Agent
from economy import dev_cost, tile_income
from hexmap import neighbors
from stability import rebellion_chance
from state import ATTACK, DEFEND, RIVER, GameState, Tile

# 성향을 돈 단위로 바꿀 때의 기준 지평 (horizon 가중치의 기본값과 같다). money_scale 참고.
REF_HORIZON = 60.0
AFFORD_TURNS = 20      # 모집 재정 한도: 이 턴 수 안에 국고가 0 아래로 내려가지 않을 병력까지만 (5년)
DEFAULT_WEIGHTS = Path(__file__).resolve().parents[2] / "config" / "ai_default.toml"


def load_weights(path: str | Path | None = None) -> dict[str, float]:
    with open(path or DEFAULT_WEIGHTS, "rb") as f:
        return dict(tomllib.load(f)["weights"])


# ---------------------------------------------------------------- 턴마다 한 번 계산하는 공통 정보


class Context:
    """모든 AI가 같은 턴에 공유하는 계산 결과 (행동 결정 단계에서는 상태가 바뀌지 않으므로)."""

    def __init__(self, s: GameState):
        self.turn = s.turn
        cfg = s.cfg
        self.adj = [[s.tile_at(r, c) for r, c in neighbors(t.r, t.c, s.rows, s.cols)] for t in s.tiles]
        self.tiles = {i: [] for i in s.nations}
        for t in s.tiles:
            if t.owner is not None:
                self.tiles[t.owner].append(t)
        self.nbrs = {i: set() for i in s.nations}
        for t in s.tiles:
            if t.owner is None:
                continue
            for n in self.adj[t.id]:
                if n.owner is not None and n.owner != t.owner:
                    self.nbrs[t.owner].add(n.owner)
        self.network = {i: dip.trade_network(s, i) for i in s.nations if s.nations[i].alive}
        self.army = {i: 0.0 for i in s.nations}
        self.front_army: dict[tuple[int, int], float] = {}
        for a in s.armies.values():
            self.army[a.owner] += a.size
            if a.front is not None:
                k = (a.owner, a.front)
                self.front_army[k] = self.front_army.get(k, 0.0) + a.size
        e = cfg["economy"]
        self.manpower, self.income, self.mp_income = {}, {}, {}
        for i, n in s.nations.items():
            own = [t for t in self.tiles[i] if t.occupied_by is None]
            self.manpower[i] = sum(t.manpower for t in own)
            self.income[i] = sum(tile_income(t, n, cfg) for t in own)
            # 인력 1을 모집하면 잃는 턴당 수입 (타일별 값을 인력 상한으로 가중 평균)
            adm = n.ruler.admin_mod if n.ruler else 0.0
            per_unit = sum(e["income_b"] * t.dev / 10 * t.stability / 10 * (1 + adm)
                           * (e["river_income_mult"] if t.terrain == RIVER else 1.0) * t.manpower_max
                           for t in own)
            self.mp_income[i] = per_unit / max(1.0, sum(t.manpower_max for t in own))
        self._acc: dict[tuple[int, int], float] = {}
        self._threat: dict[tuple[int, int], float] = {}
        self._noise: dict[tuple[int, int, str], float] = {}

    def accuracy(self, s: GameState, i: int, j: int) -> float:
        if i == j:
            return 1.0
        k = (i, j)
        if k not in self._acc:
            d = s.cfg["diplomacy"]
            if s.nations[j].origin == "rebel" and s.nations[j].parent == i:
                self._acc[k] = 1.0              # 내 땅 안의 반란군은 정확히 보인다
                return 1.0
            acc = d["acc_border"] if j in self.nbrs[i] else d["acc_far"]
            if j in self.network.get(i, ()):
                acc += d["acc_trade"]
            self._acc[k] = min(1.0, acc + s.spies.get(k, 0.0))
        return self._acc[k]

    def seen(self, s: GameState, i: int, j: int, stat: str, value: float) -> float:
        # 오차 배율은 (관찰국, 대상국, 항목)과 정보 주기로 정해지므로 턴 안에서는 같다: 저장해 두고 쓴다 (속도)
        k = (i, j, stat)
        f = self._noise.get(k)
        if f is None:
            f = dip.noise_factor(s, i, j, stat, self.accuracy(s, i, j))
            self._noise[k] = f
        return value * f


def context(s: GameState) -> Context:
    ctx = getattr(s, "_ai_ctx", None)
    if ctx is None or ctx.turn != s.turn:
        ctx = Context(s)
        s._ai_ctx = ctx
    return ctx


# ---------------------------------------------------------------- AI


class HeuristicAgent(Agent):
    name = "heuristic"

    def __init__(self, weights: dict[str, float] | None = None, debug: bool = False):
        self.w = {**load_weights(), **(weights or {})}
        self.debug = debug
        self.log: list[dict] = []
        self._tv: dict | None = None        # act() 한 번 동안만 쓰는 타일 가치 저장소 (그동안 상태가 바뀌지 않음)
        self._recruit_for: dict[int, int] = {}   # 모집 시작 타일 → 그 모집이 맡을 상대 (전선별 모집)

    # ------------------------------------------------------------ 평가 도구

    def _mod(self, s: GameState, nid: int) -> float:
        n = s.nations[nid]
        return (1 + (n.ruler.war_mod if n.ruler else 0.0)) * (1 + n.momentum)

    def strength(self, s, ctx, nid) -> float:
        return (ctx.manpower[nid] + ctx.army[nid]) * self._mod(s, nid)

    def seen_strength(self, s, ctx, i, j) -> float:
        """i가 보는 j의 전력. j가 다른 전선에 묶어 둔 병력은 뺀다 (기회주의가 저절로 반영됨)."""
        busy = sum(v for (o, f), v in ctx.front_army.items() if o == j and f != i)
        army = max(0.0, ctx.army[j] - busy)
        mp = ctx.seen(s, i, j, "manpower", ctx.manpower[j])
        army = ctx.seen(s, i, j, "army", army)
        return (mp + army) * ctx.seen(s, i, j, "war", self._mod(s, j))

    def threat(self, s, ctx, i, j) -> float:
        k = (i, j)
        if k not in ctx._threat:
            ctx._threat[k] = self.seen_strength(s, ctx, i, j) / max(1.0, self.strength(s, ctx, i))
        return ctx._threat[k]

    def war_cost(self, s, ctx, nid, troops) -> float:
        """병력 troops를 1턴 유지하는 비용 = 유지비 + 모집으로 잃는 수입."""
        return troops * (s.cfg["military"]["upkeep_per_troop"] + ctx.mp_income[nid])

    def noncore_cost(self, s) -> float:
        c = s.cfg
        reign = math.exp(c["ruler"]["reign_mu"] + c["ruler"]["reign_sigma"] ** 2 / 2) * c["game"]["turns_per_year"]
        return (c["economy"]["stabilize_cost"] * c["ruler"]["succession_noncore_extra"]
                / c["stability"]["core_rate"] / reign)

    def border_risk(self, s, ctx, i, t: Tile) -> float:
        foreign = [n.owner for n in ctx.adj[t.id] if n.owner is not None and n.owner != i]
        return sum(self.threat(s, ctx, i, j) for j in foreign) / 6

    def tile_value(self, s, ctx, i, t: Tile) -> float:
        """i가 이 타일을 영구히 가질 때의 가치 (돈). 남의 땅이면 dev를 인식된 값으로 본다."""
        if self._tv is not None:
            k = (i, t.id)
            v = self._tv.get(k)
            if v is None:
                v = self._tv[k] = self._tile_value(s, ctx, i, t)
            return v
        return self._tile_value(s, ctx, i, t)

    def _tile_value(self, s, ctx, i, t: Tile) -> float:
        e, w = s.cfg["economy"], self.w
        n = s.nations[i]
        adm = n.ruler.admin_mod if n.ruler else 0.0
        dev = t.dev
        if t.owner is not None and t.owner != i:
            dev = ctx.seen(s, i, t.owner, "dev", t.dev)
        mult = e["river_income_mult"] if t.terrain == RIVER else 1.0
        per_turn = ((e["income_a"] + e["income_b"] * dev * t.manpower_max / 10 * t.stability / 10)
                    * (1 + adm) * mult + w["manpower"] * t.manpower_max / 10)
        value = per_turn * w["horizon"]
        if t.core != i:
            value -= self.noncore_cost(s)
        return value * (1 - min(0.9, w["invest_risk"] * self.border_risk(s, ctx, i, t)))

    def money_scale(self, ctx, nid) -> float:
        """성향(호전성, 선택의 무작위성)을 돈 단위로 바꾸는 이 나라의 기준 크기 = 수입 × 60 × 0.05.
        60은 horizon의 기본값. 예전에는 여기에 horizon 가중치를 썼는데, 그러면 horizon을 바꿀 때
        투자 지평뿐 아니라 호전성과 무작위성까지 같이 바뀌어 학습이 셋을 구분할 수 없었다.
        기본 가중치(horizon = 60)에서는 예전과 계산 결과가 같다."""
        return max(1.0, ctx.income[nid] * REF_HORIZON * 0.05)   # 예전 식과 연산 순서까지 같게 (결과 재현)

    def reserve(self, s, ctx, nid) -> float:
        return self.w["reserve"] * self.war_cost(s, ctx, nid, ctx.manpower[nid] * 0.5)

    # ------------------------------------------------------------ 행동 결정

    def act(self, s: GameState, nid: int) -> list[Action]:
        self._tv = {}
        try:
            return self._act(s, nid)
        finally:
            self._tv = None

    def _act(self, s: GameState, nid: int) -> list[Action]:
        ctx = context(s)
        acts: list[Action] = []
        wars = mil.wars_of(s, nid)
        declared = None
        if not wars:
            declared = self._declare(s, ctx, nid)
            if declared is not None:
                acts.append(("declare", declared))
        enemies = [w.other(nid) for w in wars] + ([declared] if declared is not None else [])
        if enemies:
            acts += self._military(s, ctx, nid, wars, enemies)
        for w in wars:
            if not w.is_rebellion:
                p = self._peace_offer(s, ctx, nid, w)
                if p:
                    acts.append(p)
        acts += self._diplomacy(s, ctx, nid)
        acts += self._domestic(s, ctx, nid, at_war=bool(enemies))
        return acts

    # 내정 ---------------------------------------------------------

    def _domestic(self, s, ctx, nid, at_war) -> list[Action]:
        n, cfg, w = s.nations[nid], s.cfg, self.w
        e = cfg["economy"]
        budget = n.treasury - self.reserve(s, ctx, nid)
        if budget <= 0:
            return []
        adm = n.ruler.admin_mod if n.ruler else 0.0
        H = w["horizon"]
        cands = []
        own = [t for t in ctx.tiles[nid] if t.occupied_by is None]
        for t in own:
            mult = (e["river_income_mult"] if t.terrain == RIVER else 1.0) * (1 + adm)
            risk = 1 - min(0.9, w["invest_risk"] * self.border_risk(s, ctx, nid, t))
            if t.dev < cfg["tile"]["dev_max"]:
                gain = e["income_b"] * t.manpower_max / 10 * t.stability / 10 * mult
                cands.append((gain * H * risk, dev_cost(t, cfg), "develop", t.id))
            if t.stability < cfg["tile"]["stability_max"]:
                gain = e["income_b"] * t.dev * t.manpower_max / 10 / 10 * mult
                p_now = rebellion_chance(s, t)
                t.stability += 1
                p_next = rebellion_chance(s, t)
                t.stability -= 1
                rebel = w["rebel"] * min(1.0, (p_now - p_next) * H) * self.tile_value(s, ctx, nid, t)
                cands.append((gain * H * risk + rebel, e["stabilize_cost"], "stabilize", t.id))
        seen_empty = set()
        for t in own:
            for x in ctx.adj[t.id]:
                if x.owner is None and x.id not in seen_empty:
                    seen_empty.add(x.id)
                    cands.append((self.tile_value(s, ctx, nid, x) + self.noncore_cost(s),
                                  e["expand_cost"], "expand", x.id))   # 확장한 땅은 바로 코어
        cands = [c for c in cands if c[0] > c[1]]
        cands.sort(key=lambda c: -c[0] / c[1])
        acts, used = [], set()
        for value, cost, kind, tid in cands:
            if cost <= budget and (kind, tid) not in used:
                acts.append((kind, tid))
                used.add((kind, tid))
                budget -= cost
        return acts

    # 선전포고 -----------------------------------------------------

    def _declare(self, s, ctx, nid) -> int | None:
        n, w = s.nations[nid], self.w
        if n.treasury < self.reserve(s, ctx, nid):
            return None
        my_border = {}
        options = []
        for j in sorted(ctx.nbrs[nid]):
            if s.nations[j].origin == "rebel" or not war_mod.can_declare(s, nid, j):
                continue
            ratio = self.strength(s, ctx, nid) / max(1.0, self.seen_strength(s, ctx, nid, j))
            try:
                rk = ratio ** w["win_slope"]
                p = rk / (rk + 1)
            except OverflowError:                   # win_slope가 극단적으로 크면 r^k가 넘친다: 계단 함수로 수렴
                p = 1.0
            enemy_army = (ctx.seen(s, nid, j, "manpower", ctx.manpower[j]) * 0.5
                          + ctx.seen(s, nid, j, "army", ctx.army[j]))
            troops = min(ctx.manpower[nid], w["mobilize"] * enemy_army)
            cost_turn = self.war_cost(s, ctx, nid, troops)
            afford = max(1.0, min(30.0, n.treasury / max(1e-6, cost_turn)))
            targets = sorted((t for t in ctx.tiles[j] if any(x.owner == nid for x in ctx.adj[t.id])
                              or any(any(y.owner == nid for y in ctx.adj[x.id]) for x in ctx.adj[t.id])),
                             key=lambda t: -self.tile_value(s, ctx, nid, t))
            n_take = int(min(len(targets), afford) * p)
            gain = sum(self.tile_value(s, ctx, nid, t) + s.cfg["military"]["plunder_coef"] * t.dev
                       for t in targets[:n_take])
            mine = sorted((self.tile_value(s, ctx, nid, t) for t in ctx.tiles[nid]
                           if any(x.owner == j for x in ctx.adj[t.id])), reverse=True)
            loss = (1 - p) * sum(mine[:max(1, n_take)])
            cost = cost_turn * (n_take + 2)
            avg_mine = sum(mine) / len(mine) if mine else 0.0
            risk = w["war_risk"] * sum(self.threat(s, ctx, nid, k) for k in ctx.nbrs[nid] if k != j) * avg_mine
            bias = w["aggression"] * self.money_scale(ctx, nid)   # 호전성 (돈 단위)
            score = p * gain - loss - cost - risk + bias
            options.append((score, j))
            if self.debug:
                self.log.append({"turn": s.turn, "nid": nid, "kind": "declare", "target": j, "p": p,
                                 "gain": gain, "loss": loss, "cost": cost, "risk": risk, "score": score})
        if not options:
            return None
        scale = self.money_scale(ctx, nid) * max(1e-3, w["temperature"])
        best = max(sc for sc, _ in options + [(0.0, None)])
        weights = [(math.exp((sc - best) / scale), j) for sc, j in options + [(0.0, None)]]
        r = s.rng.random() * sum(x for x, _ in weights)
        for x, j in weights:
            r -= x
            if r <= 0:
                return j
        return None

    # 군사 ---------------------------------------------------------

    def _enemy_force(self, s, ctx, nid, e) -> float:
        """e가 나를 상대로 쓸 수 있을 병력 (전선에 있는 것 + 앞으로 모집할 수 있는 일부)."""
        on_front = ctx.front_army.get((e, nid), 0.0)
        free = max(0.0, ctx.army[e] - sum(v for (o, f), v in ctx.front_army.items() if o == e))
        return ctx.seen(s, nid, e, "army", on_front + free) + ctx.seen(s, nid, e, "manpower", ctx.manpower[e]) * 0.3

    def _military(self, s, ctx, nid, wars, enemies) -> list[Action]:
        cfg_m, w = s.cfg["military"], self.w
        acts: list[Action] = []
        mine = mil.armies_of(s, nid)
        need = {e: self._enemy_force(s, ctx, nid, e) * w["mobilize"] for e in enemies}
        for war in wars:                       # 반란은 기한이 다가올수록 급하다
            if war.is_rebellion:
                left = s.cfg["stability"]["rebel_hold_turns"] - (s.turn - war.start_turn)
                need[war.attacker] *= 1 + 1 / max(1, left)
        target = min(sum(need.values()), ctx.manpower[nid] + ctx.army[nid])

        committed = {e: 0.0 for e in enemies}
        for a in mine:
            if a.front in committed:
                committed[a.front] += a.size
        free = sum(a.size for a in mine if a.front not in committed)
        short = {e: need[e] - committed[e] for e in enemies}

        # 재정 한도: 지금 군대에 더해도 AFFORD_TURNS 턴 안에 국고가 0 아래로 내려가지 않는 병력까지만 모은다.
        # (병력 1 = 유지비 + 모집으로 잃는 수입. 비축 가중치와 따로: 비축은 선포·내정의 문턱이다)
        n = s.nations[nid]
        flow = ctx.income[nid] - ctx.army[nid] * cfg_m["upkeep_per_troop"]
        room = (n.treasury / AFFORD_TURNS + flow) / max(1e-9, cfg_m["upkeep_per_troop"] + ctx.mp_income[nid])
        room = min(room, target - ctx.army[nid])

        # 모집: 전선마다, 배치 안 된 병력으로도 메울 수 없는 부족분이 있으면 그 전선 가까이에서 따로 모집
        recruiting = [a for a in mine if a.recruiting]
        for_front = {self._recruit_for.get(a.recruit_center): a for a in recruiting}
        spare, centers = free, set()
        for e in sorted(enemies, key=lambda e: (-short[e], e)):
            gap = short[e] - spare
            spare = max(0.0, spare - short[e])
            if gap <= 0 or room <= 0:
                continue
            if e not in for_front:                         # 이 전선을 위한 모집이 아직 없으면
                center = self._recruit_center(s, ctx, nid, [e])
                if center is not None and center not in centers:
                    acts.append(("recruit", center))
                    self._recruit_for[center] = e
                    centers.add(center)
            room -= gap
        # 모집 정지: 지금 군대만으로도 AFFORD_TURNS 안에 파산하거나, 맡은 전선의 부족분이 다 찼을 때
        broke = n.treasury + AFFORD_TURNS * flow < 0
        for a in recruiting:
            e = a.front if a.front in short else self._recruit_for.get(a.recruit_center)
            left = short.get(e, 0.0) - (0.0 if a.front == e else a.size)
            if broke or left <= 0:
                acts.append(("stop_recruit", a.id))
        # 배치 안 된 군대는 갈 수 있는 전선 중 부족분이 가장 큰 곳으로. 그 전선을 위해 모집한 군대는 그곳으로
        # (분할하지 않음: 새로 모집한 군대가 다른 전선을 맡는다. 남의 땅은 지나갈 수 없다)
        for a in mine:
            if a.front in committed:
                continue
            reachable = [e for e in enemies if mil.route_to_front(s, a, e) is not None]
            if not reachable:
                continue
            meant = self._recruit_for.get(a.recruit_center)
            e1 = meant if meant in reachable else max(reachable, key=lambda e: need[e] - committed[e])
            acts.append(("assign", a.id, e1, ATTACK))
            committed[e1] += a.size
        # 같은 전선에 도착해 있는 군대는 하나로 합친다
        by_front: dict[int, list] = {}
        for a in mine:
            if a.front in committed and a.transit == 0 and not a.recruiting:
                by_front.setdefault(a.front, []).append(a)
        for group in by_front.values():
            group.sort(key=lambda a: -a.size)
            acts += [("merge", group[0].id, other.id) for other in group[1:]]

        for a in mine:                          # 태세: 지금 상대 태세로도 점령할 수 있으면 공세
            if a.front not in committed or a.transit > 0:
                continue
            enemy_armies = mil.front_forces(s, a.front, nid)      # 전장의 상대 군대와 태세는 보인다
            defending = any(x.stance == DEFEND for x in enemy_armies)
            thr = cfg_m["occupy_ratio"] * (cfg_m["defend_bonus"] if defending else 1.0)
            my_fp = committed[a.front] * self._mod(s, nid)
            en_fp = ctx.seen(s, nid, a.front, "army", ctx.front_army.get((a.front, nid), 0.0)) * self._mod(s, a.front)
            stance = ATTACK if my_fp >= thr * en_fp else DEFEND
            if stance != a.stance:
                acts.append(("assign", a.id, a.front, stance))
        return acts

    def _recruit_center(self, s, ctx, nid, enemies) -> int | None:
        """전선에 붙은 내 땅 중 주변 인력이 가장 많은 곳. 없으면 수도."""
        best, best_mp = None, -1.0
        for t in ctx.tiles[nid]:
            if t.occupied_by is not None:
                continue
            if not any(mil.controller(x) in enemies for x in ctx.adj[t.id]):
                continue
            mp = t.manpower + sum(x.manpower for x in ctx.adj[t.id] if x.owner == nid and x.occupied_by is None)
            if mp > best_mp:
                best, best_mp = t.id, mp
        if best is None:
            cap = s.tiles[s.nations[nid].capital]
            best = cap.id if cap.owner == nid and cap.occupied_by is None else None
        return best

    # 강화 ---------------------------------------------------------

    def _outlook(self, s, ctx, nid, e) -> tuple[float, float, float, float, int]:
        """e 전선의 (지금 내 전력, 지금 상대 전력, 도착 후 내 전력, 도착 후 상대 전력, 도착까지 턴).

        도착 후 = 지금 전선 병력 + 그 전선으로 이동 중인 병력 + 모집 중이라 아직 배치 안 된 병력.
        상대 쪽 병력은 인식된 값(오차 포함)으로 본다.
        """
        speed = s.cfg["military"]["march_speed"]
        now_m = fut_m = 0.0
        eta = 0
        for a in mil.armies_of(s, nid):
            if a.front == e:
                if a.transit == 0:
                    now_m += a.size
                else:
                    eta = max(eta, a.transit)
                fut_m += a.size
            elif a.front is None and a.recruiting:
                fut_m += a.size
                eta = max(eta, math.ceil(2 / speed))
        now_e = fut_e = 0.0
        for a in mil.armies_of(s, e):
            if a.front == nid:
                fut_e += a.size
                if a.transit == 0:
                    now_e += a.size
            elif a.front is None and a.recruiting:
                fut_e += a.size
        mm, me = self._mod(s, nid), self._mod(s, e)
        return (now_m * mm, ctx.seen(s, nid, e, "army", now_e) * me,
                fut_m * mm, ctx.seen(s, nid, e, "army", fut_e) * me, eta)

    def _net_per_turn(self, s, ctx, nid, e, my_fp, en_fp) -> float:
        """주어진 전력으로 한 턴 싸울 때 기대 점령 가치 − 기대 손실 가치."""
        ratio = s.cfg["military"]["occupy_ratio"]
        net = 0.0
        if my_fp > 0 and my_fp >= ratio * en_fp:
            net += max((self.tile_value(s, ctx, nid, t) for t in mil.target_tiles(s, nid, e)), default=0.0)
        if en_fp > 0 and en_fp >= ratio * my_fp:
            net -= max((self.tile_value(s, ctx, nid, t) for t in mil.target_tiles(s, e, nid)), default=0.0)
        return net

    def _continue_value(self, s, ctx, nid, war) -> float:
        """계속 싸울 때의 턴당 가치 (돈).

        도착까지 eta턴은 지금 전력으로, 그 뒤 5턴은 도착 후 전력으로 싸운다고 보고 평균을 낸다.
        여기서 유지 비용과 파산 위험을 뺀다. 이동 중인 병력이 있으면 1턴 만에 포기하지 않는다.
        """
        e = war.other(nid)
        now_m, now_e, fut_m, fut_e, eta = self._outlook(s, ctx, nid, e)
        after = 5
        net = (eta * self._net_per_turn(s, ctx, nid, e, now_m, now_e)
               + after * self._net_per_turn(s, ctx, nid, e, fut_m, fut_e)) / (eta + after)
        if net > 0:
            net *= self.w["persistence"]           # 끈질김: 기대 이득을 얼마나 크게 보나
        else:
            net /= max(1e-3, self.w["persistence"])   # 기대 손실은 반대로 작게 봄
        cost = self.war_cost(s, ctx, nid, ctx.front_army.get((nid, e), 0.0))   # 이 전선에 보낸 병력만 (전쟁이 여럿이면 나눠서)
        bankrupt = 0.0
        if s.nations[nid].treasury < self.war_cost(s, ctx, nid, ctx.army[nid]) * 2:   # 파산은 나라 전체 기준
            per = sum(s.cfg["economy"]["income_b"] * t.dev * t.manpower_max / 100 for t in ctx.tiles[nid])
            bankrupt = s.cfg["economy"]["bankrupt_stability_drop"] * per * self.w["horizon"] * self.w["rebel"]
        return net - cost - bankrupt

    def _peace_offer(self, s, ctx, nid, war) -> Action | None:
        if dip.on_cooldown(s, "peace", nid, war.other(nid)):
            return None
        score = war_mod.score_for(s, war, nid)
        broke = s.nations[nid].treasury < 0          # 파산하면 전쟁을 이어갈 수 없다
        cont = self._continue_value(s, ctx, nid, war)
        if score >= 5 and (cont <= 0 or score >= 80 or broke):
            return self._demand(s, ctx, nid, war, score)
        if (score < 0 and cont < 0) or (broke and score < 5):
            return ("peace", war.id, None, [], 0.0)
        return None

    def _demand(self, s, ctx, nid, war, score) -> Action:
        loser = war.other(nid)
        total = max(1, war_mod.total_dev(s, loser))
        rpp = s.cfg["war"]["reparation_per_point"]
        items = []
        for t in s.tiles:
            if t.owner == loser and t.occupied_by == nid:
                pts = 100 * t.dev / total
                items.append((self.tile_value(s, ctx, nid, t) / pts, pts, t.id))
        items.sort(reverse=True)
        their_money = max(0.0, ctx.seen(s, nid, loser, "treasury", s.nations[loser].treasury))
        money = lambda pts_left: min(max(0.0, pts_left) * rpp, their_money)   # 남은 점수로 실제로 받을 수 있는 배상금
        tiles, left = [], score
        for per_pt, pts, tid in items:
            # 땅이 그 점수로 받을 수 있었던 배상금보다 가치 있을 때만 (상대 국고가 바닥이면 배상금은 0)
            # 여유 1e-9는 valid_demand와 같다 (예전 −1e-6은 100점짜리 마지막 땅을 늘 막았음)
            if pts <= left + 1e-9 and per_pt * pts > money(left) - money(left - pts):
                tiles.append(tid)
                left -= pts
        reps = money(left)
        return ("peace", war.id, nid, tiles, reps)

    # 외교 ---------------------------------------------------------

    def _trade_value(self, s, ctx, i, j) -> tuple[float, float]:
        """교역의 턴당 가치 (돈)와 교역 이득을 돌려준다. 가치 = 이득 − 경쟁국 성장 위험 − 정보 노출 비용.

        - 이득: 비율 × √(내 수입 × 상대 수입). 상대도 같은 금액을 받는다.
        - 경쟁국 성장 위험 = risk × 이득 × max(0, 위협도 − 1) × (내 수입 ÷ 상대 수입)
          상대가 나보다 강할 때만, 그리고 상대 경제 대비 몫이 클수록 위험하다 (대국은 거의 못 키움).
        - 정보 노출 비용 = intel × 교역 정확도 보너스 × 위협도 × 내 수입
          교역하면 상대가 나를 더 잘 보게 된다. 교역 규모와 무관한 고정 비용이라, 이득이 크면 상쇄할 수 있다.
        """
        frac = s.cfg["diplomacy"]["trade_income_frac"]
        mine = max(0.0, ctx.income[i])
        theirs = max(1.0, ctx.seen(s, i, j, "income", ctx.income[j]))
        gain = frac * math.sqrt(mine * theirs)
        threat = self.threat(s, ctx, i, j)
        growth = self.w["trade_risk"] * gain * max(0.0, threat - 1) * mine / theirs
        intel = self.w["intel"] * s.cfg["diplomacy"]["acc_trade"] * threat * mine
        return gain - growth - intel, gain

    def _diplomacy(self, s, ctx, nid) -> list[Action]:
        acts: list[Action] = []
        for p in dip.trade_partners(s, nid):           # 위협이 확실히 커진 상대와는 교역을 끊는다
            v, gain = self._trade_value(s, ctx, nid, p)
            if v < -0.5 * gain:                        # 신청(0)과 파기(−이득의 절반) 기준을 떨어뜨려 반복 방지
                acts.append(("cancel_trade", p))
        best = None
        for j in sorted(ctx.nbrs[nid]):                # 교역은 국경을 맞댄 나라끼리만
            other = s.nations[j]
            if (not other.alive or other.origin == "rebel" or not dip.can_trade(s, nid, j)
                    or dip.on_cooldown(s, "trade", nid, j)):
                continue
            v, _ = self._trade_value(s, ctx, nid, j)
            if v > 0 and (best is None or v > best[0]):
                best = (v, j)
        if best:
            acts.append(("trade", best[1]))
        n = s.nations[nid]
        if n.treasury - self.reserve(s, ctx, nid) > s.cfg["diplomacy"]["spy_upkeep"] * 20:
            spy = [(self.threat(s, ctx, nid, j), j) for j in ctx.nbrs[nid]
                   if (nid, j) not in s.spies and ctx.accuracy(s, nid, j) < 0.7 and s.nations[j].origin != "rebel"]
            spy = [x for x in spy if x[0] >= 0.7]
            if spy:
                acts.append(("spy", max(spy)[1]))
        return acts

    # 응답 ---------------------------------------------------------

    def respond(self, s: GameState, nid: int, proposal: Action) -> bool:
        ctx = context(s)
        if proposal[0] == "trade":
            return self._trade_value(s, ctx, nid, proposal[1])[0] > 0
        if proposal[0] != "peace":
            return False
        _, war_id, winner, tile_ids, reps = proposal
        war = s.wars[war_id]
        cont = self._continue_value(s, ctx, nid, war)
        if winner is None:
            score = war_mod.score_for(s, war, nid)
            if score <= 0 or s.nations[nid].treasury < 0:
                return True
            if cont >= 0:
                return False
            if score >= 5:
                # 이기고 있으면 백지 대신 요구를 낸다: 다음 제안까지 기다리는 동안의 손해보다 요구 가치가 크면 거절
                _, _, _, tiles, reps = self._demand(s, ctx, nid, war, score)
                value = sum(self.tile_value(s, ctx, nid, s.tiles[t]) for t in tiles) + reps
                if value > -cont * s.cfg["diplomacy"]["proposal_cooldown"]:
                    return False
            return True
        if winner == nid:
            return True
        loss = sum(self.tile_value(s, ctx, nid, s.tiles[t]) for t in tile_ids) + reps
        # 이동·모집 중인 병력까지 반영한 계속 싸울 가치가 양수면 버틴다 (곧 뒤집을 수 있음)
        if cont >= 0:
            return False
        return loss <= -cont * 10
