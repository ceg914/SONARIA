"""게임 음악 설정 명령(STEP 10)."""
from __future__ import annotations

from ..model.document import check_game
from ..model.entities import GameMetadata, GameSegment
from .base import Command, Tx


class SetGame(Command):
    """구간, 층, 전환 규칙과 이름을 한 번에 바꾼다."""
    label_key = "cmd.set_game"

    def __init__(self, game: GameMetadata):
        self.game = game

    def validate(self, doc, policy):
        return check_game(self.game)

    def run(self, doc, tx: Tx) -> None:
        tx.set_attr("extensions", doc.extensions.model_copy(update={"game": self.game}))


def segments_from_loop(loop, end_tick: int, names=("intro", "loop", "outro")) -> tuple[GameSegment, ...]:
    """반복 구간 앞은 인트로, 뒤는 아웃트로. 길이가 없는 쪽은 만들지 않는다."""
    out = []
    if loop.start_tick > 0:
        out.append(GameSegment(name=names[0], start_tick=0, end_tick=loop.start_tick))
    out.append(GameSegment(name=names[1], start_tick=loop.start_tick, end_tick=loop.end_tick, loop=True))
    if end_tick > loop.end_tick:
        out.append(GameSegment(name=names[2], start_tick=loop.end_tick, end_tick=end_tick))
    return tuple(out)
