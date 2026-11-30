"""AI 인터페이스.  SPEC.md 13절.

모든 AI(무작위, 휴리스틱, 나중에 신경망)는 이 두 메서드만 구현하면 sim.py에 끼울 수 있다.

행동은 튜플로 표현한다:
  ("declare", 상대)                                전쟁 (턴당 1회)
  ("peace", war_id, winner, [tile_id...], 배상금)  강화 제안 (winner=None이면 백지)
  ("trade", 상대) / ("cancel_trade", 상대)          교역 신청·파기
  ("spy", 상대)                                    첩자 파견
  ("recruit", tile_id) / ("stop_recruit", army_id)
  ("assign", army_id, 상대, stance)                전선 배치 ("attack"/"defend")
  ("split", army_id, 비율) / ("merge", army_id, army_id)
  ("develop", tile_id) / ("stabilize", tile_id) / ("expand", tile_id)
"""
from __future__ import annotations

from state import GameState

Action = tuple


class Agent:
    name = "base"

    def act(self, state: GameState, nid: int) -> list[Action]:
        """이번 턴에 nid 국가가 할 행동 목록."""
        return []

    def respond(self, state: GameState, nid: int, proposal: Action) -> bool:
        """받은 제안(("trade", 제안국) 또는 ("peace", ...))을 수락하면 True."""
        return False
