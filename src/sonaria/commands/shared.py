"""공유 자료를 프로젝트에 놓고, 참조를 맞추고 끊는 명령과 곡 버전 명령(STEP 9). 모두 실행 취소된다."""
from __future__ import annotations

from ..model.entities import Branch, SharedItem, SharedLink
from ..model.shared import MASTER, digest, effects_from, live_links, local_item, pattern_from
from .base import Command, Tx, ValidationFailed
from .harmony import SavePattern
from .mixing import SetEffects

MAX_VERSIONS = 200


def _run(cmd: Command, doc, tx: Tx) -> None:
    from .base import EditPolicy

    if P := cmd.validate(doc, getattr(tx, "policy", EditPolicy())):
        raise ValidationFailed(P)
    cmd.run(doc, tx)


def _links(doc, tx: Tx, kind: str, local_id: str, new: SharedLink | None) -> None:
    keep = tuple(k for k in live_links(doc) if (k.kind, k.local_id) != (kind, local_id))
    tx.set_attr("extensions", doc.extensions.model_copy(update={"links": keep + ((new,) if new else ())}))


class _Chain:
    """체인을 놓는 명령. 이펙터 ID는 처음 실행할 때 한 번만 정한다. 다시 실행해도 같아야 뒤의 편집이 그 이펙터를 찾는다."""
    _fx = None

    def _chain(self, doc, item: SharedItem, local_id: str) -> SetEffects:
        m = doc.master if local_id == MASTER else doc.mix.get(local_id)
        if self._fx is None:
            self._fx = effects_from(item, m.insert_effects if m else ())
        return SetEffects(None if local_id == MASTER else local_id, self._fx)


class PlaceShared(_Chain, Command):
    """공유 자료를 이 곡에 놓는다. link가 거짓이면 독립 사본이고 연결을 남기지 않는다. 체인은 target(트랙 ID 또는 master)에 놓는다."""
    label_key = "cmd.shared_place"

    def __init__(self, item: SharedItem, *, link: bool, target: str | None = None):
        self.item, self.link, self.target = item, link, target
        self.pattern = pattern_from(item) if item.kind == "motif" else None

    def label_params(self) -> dict:
        return {"name": self.item.name}

    def validate(self, doc, policy):
        if self.item.kind == "chain" and self.target != MASTER and self.target not in doc.tracks:
            return [("error.shared.no_target", {})]
        return []

    def run(self, doc, tx: Tx) -> None:
        local = self.pattern.id if self.pattern else self.target
        _run(SavePattern(self.pattern) if self.pattern else self._chain(doc, self.item, self.target), doc, tx)
        _links(doc, tx, self.item.kind, local, SharedLink(kind=self.item.kind, local_id=local, shared_id=self.item.id, digest=digest(self.item)) if self.link else None)


class SyncShared(_Chain, Command):
    """공유본의 지금 내용을 이 곡의 참조 한 곳에 받아들인다. 음표에 이미 놓은 음형은 바꾸지 않는다."""
    label_key = "cmd.shared_sync"

    def __init__(self, link: SharedLink, item: SharedItem):
        self.link, self.item = link, item

    def label_params(self) -> dict:
        return {"name": self.item.name}

    def validate(self, doc, policy):
        ok = self.link.shared_id == self.item.id and any((k.kind, k.local_id) == (self.link.kind, self.link.local_id) for k in live_links(doc))
        return [] if ok else [("error.shared.no_link", {})]

    def run(self, doc, tx: Tx) -> None:
        if self.item.kind == "motif":
            new = pattern_from(self.item, self.link.local_id)
            c = doc.extensions.composition
            c = c.model_copy(update={"patterns": tuple(new if p.id == new.id else p for p in c.patterns)})
            tx.set_attr("extensions", doc.extensions.model_copy(update={"composition": c}))
        else:
            _run(self._chain(doc, self.item, self.link.local_id), doc, tx)
        _links(doc, tx, self.link.kind, self.link.local_id, self.link.model_copy(update={"digest": digest(self.item)}))


class LinkShared(Command):
    """이 곡의 음형이나 체인을 공유본과 잇는다(공유본을 막 만들었거나 이 곡의 내용으로 고쳤을 때). 내용은 바꾸지 않는다."""
    label_key = "cmd.shared_link"

    def __init__(self, item: SharedItem, local_id: str):
        self.new = SharedLink(kind=item.kind, local_id=local_id, shared_id=item.id, digest=digest(item))

    def validate(self, doc, policy):
        cur = local_item(doc, self.new)
        return [] if cur is not None and digest(cur) == self.new.digest else [("error.shared.no_link", {})]

    def run(self, doc, tx: Tx) -> None:
        _links(doc, tx, self.new.kind, self.new.local_id, self.new)


class UnlinkShared(Command):
    """참조를 끊는다. 내용은 그대로 남아 이 곡만의 것이 된다."""
    label_key = "cmd.shared_unlink"

    def __init__(self, kind: str, local_id: str):
        self.kind, self.local_id = kind, local_id

    def validate(self, doc, policy):
        return [] if any((k.kind, k.local_id) == (self.kind, self.local_id) for k in doc.extensions.links) else [("error.shared.no_link", {})]

    def run(self, doc, tx: Tx) -> None:
        _links(doc, tx, self.kind, self.local_id, None)


class SetVersions(Command):
    """곡 버전 목록을 바꾼다(이름 붙인 세대). 세대 파일을 쓰는 일은 ProjectSession.save_version이 한다."""
    label_key = "cmd.versions"

    def __init__(self, versions: tuple[Branch, ...]):
        self.versions = tuple(versions)

    def validate(self, doc, policy):
        return [("error.shared.too_many_versions", {"limit": MAX_VERSIONS})] if len(self.versions) > MAX_VERSIONS else []

    def run(self, doc, tx: Tx) -> None:
        tx.set_attr("extensions", doc.extensions.model_copy(update={"branches": self.versions}))
