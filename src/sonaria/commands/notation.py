"""악보에 적는 방법을 바꾸는 명령(STEP 11). 음과 소리는 그대로다."""
from __future__ import annotations

from ..model.entities import NotationState, TrackNotation
from .base import Command, Tx


class SetNotation(Command):
    label_key = "cmd.set_notation"

    def __init__(self, *, pickup: bool | None = None, track: TrackNotation | None = None):
        self.pickup, self.track = pickup, track

    def validate(self, doc, policy):
        if self.track is not None and self.track.track_id not in doc.tracks:
            return [("error.model.ref_missing", {"what": "track", "id": self.track.track_id})]
        return []

    def run(self, doc, tx: Tx) -> None:
        n = doc.extensions.notation
        tracks = n.tracks
        if self.track is not None:
            # 기본값이면 적어 두지 않는다. 지워진 트랙의 설정도 이때 정리한다
            tracks = tuple(t for t in tracks if t.track_id != self.track.track_id and t.track_id in doc.tracks)
            if self.track != TrackNotation(track_id=self.track.track_id):
                tracks += (self.track,)
        new = NotationState(pickup=n.pickup if self.pickup is None else self.pickup, tracks=tracks)
        tx.set_attr("extensions", doc.extensions.model_copy(update={"notation": new}))
