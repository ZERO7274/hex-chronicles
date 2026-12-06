"""턴 진행.  SPEC.md 12절.

처리 순서
 1. 행동 결정 (각 AI의 act)
 2. 외교 (교역 제안·응답, 파기, 첩자)
 3. 선포
 4. 군사 명령 (모집·정지·분할·합병·배치) → 모집 진행 → 군대 이동
 5. 전선 전투, 점령
 6. 강화 제안·응답
 7. 경제 (수입, 교역 수입, 유지비, 개발·안정화·확장, 국고 파산, 인력 회복)
 8. 기세 감소, 코어 진행
 9. 반란 (종료 판정 → 새 반란)
10. 군주 승계
11. 기록

실행:  python src/sim.py --seed 1 --turns 1200 --db runs/game.db
      python src/sim.py --seed 1 --ai neuro --db runs/game.db                       (학습된 AI, 기본 neuro5)
      python src/sim.py --seed 1 --ai neuro --spec config/ai_neuro3.json            (다른 버전)
"""
from __future__ import annotations

import impl_switch  # noqa: F401  (hexmap·ruler·economy 구현 선택. 반드시 가장 먼저)

import argparse
import time
from pathlib import Path
from collections.abc import Callable

import diplomacy as dip
import economy as eco
import military as mil
import stability as stab
import war as war_mod
from ai.base import Agent
from ai.random_ai import RandomAgent
from config import load_config
from mapgen import generate
from ruler import apply_succession, new_ruler
from state import GameState


def new_game(seed: int, cfg: dict | None = None) -> GameState:
    cfg = cfg or load_config()
    s = generate(seed, cfg)
    for n in s.nations.values():
        new_ruler(s, n)
    return s


def active_nations(s: GameState) -> list[int]:
    """AI가 움직이는 나라: 살아 있고 임시 반란 세력이 아닌 나라."""
    return [i for i, n in sorted(s.nations.items()) if n.alive and n.origin != "rebel"]


def _army(s: GameState, nid: int, army_id: int):
    a = s.armies.get(army_id)
    return a if a is not None and a.owner == nid else None


def step(s: GameState, agents: dict[int, Agent]) -> None:
    s.turn += 1
    nids = active_nations(s)

    # 1. 행동 결정
    plans = {nid: agents[nid].act(s, nid) for nid in nids}

    def acts(kind):
        for nid in nids:
            for a in plans[nid]:
                if a[0] == kind:
                    yield nid, a

    # 2. 외교
    for nid, a in acts("cancel_trade"):
        if dip.cancel_trade(s, nid, a[1]):          # 파기한 쪽은 한동안 다시 신청하지 못한다
            dip.set_cooldown(s, "trade", nid, a[1])
    for nid, a in acts("trade"):
        o = a[1]
        if dip.can_trade(s, nid, o) and not dip.on_cooldown(s, "trade", nid, o) and o in agents:
            if agents[o].respond(s, o, ("trade", nid)):
                dip.start_trade(s, nid, o)
            else:
                dip.set_cooldown(s, "trade", nid, o)
    for nid, a in acts("spy"):
        dip.send_spy(s, nid, a[1])

    # 3. 선포
    for nid, a in acts("declare"):
        war_mod.declare(s, nid, a[1])

    # 4. 군사
    for nid, a in acts("recruit"):
        mil.start_recruit(s, nid, a[1])
    for nid, a in acts("stop_recruit"):
        if (army := _army(s, nid, a[1])):
            mil.stop_recruit(army)
    for nid, a in acts("split"):
        if (army := _army(s, nid, a[1])):
            mil.split(s, army, a[2])
    for nid, a in acts("merge"):
        x, y = _army(s, nid, a[1]), _army(s, nid, a[2])
        if x and y:
            mil.merge(s, x, y)
    for nid, a in acts("assign"):
        if (army := _army(s, nid, a[1])) and mil.war_between(s, nid, a[2]):
            mil.assign(s, army, a[2], a[3])
    mil.tick_recruitment(s)
    mil.tick_movement(s)

    # 5. 전투 (반란군은 AI가 없으므로 태세를 규칙으로 정한다)
    stab.update_rebel_stance(s)
    mil.resolve_all(s)

    # 6. 강화
    for nid, a in acts("peace"):
        _, war_id, winner, tile_ids, reps = a
        w = s.wars.get(war_id)
        if w is None or not w.active or w.is_rebellion or nid not in (w.attacker, w.defender):
            continue
        other = w.other(nid)
        if dip.on_cooldown(s, "peace", nid, other):
            continue
        tiles = [s.tiles[i] for i in tile_ids]
        forced = winner is not None and war_mod.score_for(s, w, winner) >= 100
        if forced or (other in agents and agents[other].respond(s, other, a)):
            if not war_mod.make_peace(s, w, winner, tiles, reps):
                dip.set_cooldown(s, "peace", nid, other)
        else:
            dip.set_cooldown(s, "peace", nid, other)
    for nid in nids:                                  # 땅을 모두 점령당한 나라는 항복 (여러 나라가 나눠 점령해도)
        war_mod.capitulate(s, nid)

    # 7. 경제
    income = {nid: eco.collect_income(s, s.nations[nid]) for nid in nids}
    for nid in nids:
        n = s.nations[nid]
        n.treasury -= stab.war_income_penalty(s, nid, income[nid])
        n.treasury += dip.trade_income(s, nid, income)
        n.treasury -= mil.army_upkeep(s, nid) + dip.spy_upkeep(s, nid)
    for nid in nids:
        n = s.nations[nid]
        for a in plans[nid]:
            if a[0] == "develop":
                eco.develop(s.tiles[a[1]], n, s.cfg)
            elif a[0] == "stabilize":
                eco.stabilize(s.tiles[a[1]], n, s.cfg)
            elif a[0] == "expand":
                eco.expand(s, s.tiles[a[1]], n)
        eco.apply_bankruptcy(s, n)
    for t in s.tiles:
        eco.recover_manpower(t, s.cfg)
    dip.tick_spies(s)
    dip.prune_trades(s)

    # 8. 기세, 코어, 전쟁 피로도, 정복지 유지 부담
    stab.tick_momentum(s)
    stab.tick_core(s)
    stab.tick_exhaustion(s)
    stab.tick_noncore(s)

    # 9. 반란
    stab.reinforce_rebels(s)
    stab.resolve_rebellions(s)
    stab.roll_rebellions(s)

    # 10. 승계 (반란으로 새로 생긴 나라 포함)
    for nid in active_nations(s):
        n = s.nations[nid]
        if n.ruler is not None and s.turn >= n.ruler.end_turn:
            apply_succession(s, n)
            s.log("succession", nid, ruler=n.ruler.id)
        if not s.tiles_of(nid):                       # 안전장치: 땅이 없으면 멸망
            war_mod.destroy(s, nid)


def run(seed: int, turns: int | None = None, cfg: dict | None = None,
        agent_factory: Callable[[int], Agent] | None = None,
        recorder=None, ai_setup: str = "random", progress: bool = False) -> GameState:
    s = new_game(seed, cfg)
    turns = turns or s.cfg["game"]["turns"]
    agent_factory = agent_factory or (lambda nid: RandomAgent())
    agents: dict[int, Agent] = {}
    if recorder:
        recorder.start_game(s, ai_setup)
    for _ in range(turns):
        for nid in active_nations(s):                 # 새로 생긴 나라에도 AI를 붙인다
            if nid not in agents:
                agents[nid] = agent_factory(nid)
        step(s, agents)
        if recorder:
            recorder.record_turn(s)
        if progress and s.turn % 100 == 0:
            alive = len(active_nations(s))
            print(f"  턴 {s.turn:5d}  살아 있는 나라 {alive:3d}  진행 중 전쟁 {len(mil.active_wars(s)):3d}")
    if recorder:
        recorder.finish(s)
    return s


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Hex Chronicles 시뮬레이션 실행")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--turns", type=int, default=None)
    p.add_argument("--db", type=str, default=None, help="기록할 SQLite 파일 (예: runs/game.db)")
    p.add_argument("--ai", choices=["heuristic", "neuro", "random", "mixed"], default="heuristic",
                   help="neuro: 처음 나라는 학습된 신경망 AI, 반란으로 생긴 나라는 휴리스틱 (학습 때와 같은 설정). "
                        "mixed: 짝수 번호 나라는 휴리스틱, 홀수는 무작위")
    p.add_argument("--spec", type=str, default="config/ai_neuro5.json",
                   help="--ai neuro 에서 쓸 AI 파일 (.json 신경망 또는 .toml 고정 가중치). "
                        "config/ai_neuro5.json(기본), ai_neuro3.json, ai_neuro.json(neuro1)")
    args = p.parse_args(argv)

    from ai.heuristic import HeuristicAgent
    cfg = load_config()
    slots = cfg["map"]["nations"]
    spec = None
    if args.ai == "neuro":
        import neuro
        spec_path = Path(args.spec)
        if not spec_path.is_absolute() and not spec_path.exists():
            spec_path = Path(__file__).resolve().parent.parent / spec_path   # 저장소 루트 기준으로도 찾는다
        spec = neuro.load_spec(spec_path)
    factories = {
        "heuristic": lambda nid: HeuristicAgent(),
        "neuro": lambda nid: neuro.make_agent(spec) if nid < slots else HeuristicAgent(),
        "random": lambda nid: RandomAgent(),
        "mixed": lambda nid: HeuristicAgent() if nid % 2 == 0 else RandomAgent(),
    }
    recorder = None
    if args.db:
        from db import Recorder
        recorder = Recorder(args.db)
    t0 = time.time()
    s = run(args.seed, args.turns, cfg=cfg, agent_factory=factories[args.ai], recorder=recorder,
            ai_setup=args.ai if args.ai != "neuro" else f"neuro:{Path(args.spec).stem}", progress=True)
    alive = active_nations(s)
    print(f"완료: {s.turn}턴, {time.time() - t0:.1f}초, 살아 있는 나라 {len(alive)}개, "
          f"전쟁 {len(s.wars)}회, 사건 {len(s.events)}개")
    if recorder:
        print(f"기록: {args.db} (game_id={recorder.game_id})")
        recorder.close()


if __name__ == "__main__":
    main()
