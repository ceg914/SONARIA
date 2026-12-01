"""단축키 관리자. 동작마다 기본 단축키를 등록하고 사용자 지정을 겹쳐 쓴다. 같은 단축키를 두 동작에 쓰면 충돌로 거부한다.

단축키 문자열은 Qt `QKeySequence.PortableText` 형식("Ctrl+Shift+S")이다. 비교는 정규화한 형태로 한다.
"""
from __future__ import annotations

from dataclasses import dataclass

_MOD_ORDER = ["Ctrl", "Alt", "Shift", "Meta"]
_ALIASES = {"control": "Ctrl", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "meta": "Meta", "win": "Meta",
            "del": "Delete", "esc": "Esc", "return": "Return", "enter": "Return", "space": "Space"}


def normalize(seq: str) -> str:
    """"shift+ctrl+s" → "Ctrl+Shift+S". 빈 문자열은 단축키 없음."""
    seq = (seq or "").strip()
    if not seq:
        return ""
    if seq.endswith("++"):  # "Ctrl++"
        parts = seq[:-2].split("+") + ["+"]
    else:
        parts = seq.split("+")
    mods, key = [], None
    for raw in parts:
        p = raw.strip()
        if not p:
            continue
        a = _ALIASES.get(p.lower(), p)
        if a in _MOD_ORDER:
            if a not in mods:
                mods.append(a)
        else:
            if key is not None:
                raise ValueError(f"키가 두 개 이상입니다: {seq}")
            key = a.upper() if len(a) == 1 else a[:1].upper() + a[1:]
    if key is None:
        raise ValueError(f"수정 키만 있습니다: {seq}")
    mods.sort(key=_MOD_ORDER.index)
    return "+".join(mods + [key])


@dataclass(frozen=True)
class ShortcutAction:
    action_id: str
    label_key: str
    default: str
    context: str = "window"  # 같은 context 안에서만 충돌을 검사한다


class ShortcutManager:
    def __init__(self, actions: list[ShortcutAction], overrides: dict[str, str] | None = None):
        self.actions = {a.action_id: a for a in actions}
        if len(self.actions) != len(actions):
            raise ValueError("동작 ID 중복")
        self.overrides: dict[str, str] = {}
        bad = self.conflicts({a.action_id: normalize(a.default) for a in actions})
        if bad:
            raise ValueError(f"기본 단축키 충돌: {bad}")
        for aid, seq in (overrides or {}).items():
            if aid in self.actions:
                try:
                    self.set(aid, seq)
                except ValueError:
                    pass  # 잘못된 사용자 지정은 무시하고 기본값 유지(설정 화면에서 다시 지정)

    def get(self, action_id: str) -> str:
        if action_id in self.overrides:
            return self.overrides[action_id]
        return normalize(self.actions[action_id].default)

    def mapping(self) -> dict[str, str]:
        return {aid: self.get(aid) for aid in self.actions}

    def conflicts(self, mapping: dict[str, str]) -> list[tuple[str, str, str]]:
        seen: dict[tuple[str, str], str] = {}
        out = []
        for aid, seq in mapping.items():
            if not seq:
                continue
            k = (self.actions[aid].context if aid in self.actions else "window", seq)
            if k in seen:
                out.append((seq, seen[k], aid))
            else:
                seen[k] = aid
        return out

    def check(self, action_id: str, seq: str) -> list[str]:
        """action_id에 seq를 지정하면 충돌하는 다른 동작 ID 목록."""
        seq = normalize(seq)
        if not seq:
            return []
        ctx = self.actions[action_id].context
        return [aid for aid, cur in self.mapping().items()
                if aid != action_id and cur == seq and self.actions[aid].context == ctx]

    def set(self, action_id: str, seq: str) -> None:
        if action_id not in self.actions:
            raise KeyError(action_id)
        n = normalize(seq)
        clash = self.check(action_id, n)
        if clash:
            raise ValueError(f"단축키 충돌: {n} ↔ {clash}")
        if n == normalize(self.actions[action_id].default):
            self.overrides.pop(action_id, None)
        else:
            self.overrides[action_id] = n

    def reset(self, action_id: str | None = None) -> None:
        if action_id is None:
            self.overrides.clear()
        else:
            self.overrides.pop(action_id, None)
