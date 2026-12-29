"""STEP 8 화면이 쓰는 명령: 체인 통째로 바꾸기, 캐비닛 응답, 프리즈."""
from __future__ import annotations

from ..model.effects_registry import EFFECT_REGISTRY, MAX_CHAIN_EFFECTS, clamp_range
from ..model.entities import Asset, EffectInstance, Freeze
from .base import Command, Tx
from .edits import _effects_owner, _put_effects, _track_problem, drop_lanes


class SetEffects(Command):
    """인서트 체인을 통째로 바꾼다(프리셋). 없어진 효과의 자동화도 함께 지운다. track_id가 None이면 마스터."""
    label_key = "cmd.effect_preset"

    def __init__(self, track_id: str | None, effects: tuple[EffectInstance, ...]):
        self.track_id, self.effects = track_id, tuple(effects)

    def validate(self, doc, policy):
        if P := _track_problem(doc, self.track_id):
            return P
        if len(self.effects) > MAX_CHAIN_EFFECTS:
            return [("error.cmd.effect_chain_full", {"max": MAX_CHAIN_EFFECTS})]
        ids = [f.instance_id for f in self.effects]
        if len(set(ids)) != len(ids):
            return [("error.cmd.id_exists", {"id": ids[0]})]
        for f in self.effects:
            if f.type_id not in EFFECT_REGISTRY:
                return [("error.cmd.effect_unknown_type", {"type_id": f.type_id})]
            for k, v in f.params.items():
                if not clamp_range(f.type_id, k, v)[0]:
                    return [("error.cmd.effect_param_range", {"name": k})]
        return []

    def run(self, doc, tx: Tx):
        old, owner = _effects_owner(doc, self.track_id)
        gone = {f.instance_id for f in old} - {f.instance_id for f in self.effects}
        drop_lanes(doc, tx, self.track_id, lambda p: any(p.startswith(f"fx:{i}:") for i in gone))
        _put_effects(tx, self.track_id, owner, self.effects)


class SetEffectAsset(Command):
    """캐비닛 응답 파일. asset이 None이면 내장 응답으로 돌아간다."""
    label_key = "cmd.effect_ir"

    def __init__(self, track_id: str | None, instance_id: str, asset: Asset | None):
        self.track_id, self.instance_id, self.asset = track_id, instance_id, asset

    def validate(self, doc, policy):
        if P := _track_problem(doc, self.track_id):
            return P
        fx = next((f for f in _effects_owner(doc, self.track_id)[0] if f.instance_id == self.instance_id), None)
        if fx is None:
            return [("error.cmd.effect_missing", {"id": self.instance_id})]
        return [] if fx.type_id == "builtin.cabinet" else [("error.cmd.effect_unknown_type", {"type_id": fx.type_id})]

    def run(self, doc, tx: Tx):
        if self.asset is not None and self.asset.id not in doc.assets:
            tx.put_in("assets", self.asset.id, self.asset)
        effects, owner = _effects_owner(doc, self.track_id)
        aid = self.asset.id if self.asset else None
        _put_effects(tx, self.track_id, owner, tuple(f.model_copy(update={"asset_id": aid}) if f.instance_id == self.instance_id else f for f in effects))


class SetFreeze(Command):
    """프리즈와 해제. 음표·악기·이펙터·자동화는 건드리지 않는다. 바꾸는 것은 '녹음해 둔 소리로 재생한다'는 표시뿐이다."""
    label_key = "cmd.freeze"

    def __init__(self, track_id: str, asset: Asset | None, key: str = ""):
        self.track_id, self.asset, self.key = track_id, asset, key
        if asset is None:
            self.label_key = "cmd.unfreeze"

    def validate(self, doc, policy):
        if P := _track_problem(doc, self.track_id):
            return P
        return [("error.cmd.freeze_kind", {})] if self.asset and doc.tracks[self.track_id].kind not in ("instrument", "audio") else []

    def run(self, doc, tx: Tx):
        if self.asset is not None and self.asset.id not in doc.assets:
            tx.put_in("assets", self.asset.id, self.asset)
        fr = Freeze(asset_id=self.asset.id, key=self.key) if self.asset else None
        tx.replace_track(doc.tracks[self.track_id].model_copy(update={"freeze": fr}))
