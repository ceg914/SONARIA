#!/usr/bin/env python3
"""내보내기를 여러 조건에서 반복해 정답과 비교한다. 조건·횟수·판정: docs/ike/IKE_P051_TEST_PLAN.md 2장.

조건 I·J는 P1에서 더했다(docs/ike/harp/HARP_P1_TEST_PLAN.md 4장).
정답은 같은 프로젝트를 샘플을 전부 메모리에 올린 패치(sfizz의 hint_ram_based=1, 임시 폴더의 사본)로 렌더한 것이다.
이 렌더는 샘플을 나눠 읽지 않으므로, 모두 똑같이 잘린 경우에도 어긋남이 드러난다. 음원 폴더에는 아무것도 쓰지 않는다.

  python docs/ike/tools/ike_export_matrix.py <패치.sfz> --build <엔진 폴더> --out 결과.json [--only A,B]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SR = 48000
KEYS = (60, 62, 64, 67, 69, 72, 74, 76)


def _busy(stop):
    while not stop.is_set():
        for _ in range(20000):
            pass


class Load:
    """CPU 수의 2배만큼 바쁜 프로세스."""

    def __enter__(self):
        ctx = mp.get_context("spawn")
        self.stop = ctx.Event()
        self.procs = [ctx.Process(target=_busy, args=(self.stop,), daemon=True) for _ in range(2 * (os.cpu_count() or 2))]
        for p in self.procs:
            p.start()
        time.sleep(1.0)
        return self

    def __exit__(self, *_):
        self.stop.set()
        for p in self.procs:
            p.join(5)


def ram_copy(sfz: Path, folder: Path) -> Path:
    for p in sfz.parent.iterdir():
        if p.is_dir():
            (folder / p.name).symlink_to(p.resolve(), target_is_directory=True)
    out = folder / sfz.name
    out.write_text("<control>\nhint_ram_based=1\n" + sfz.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    return out


def project(sfz: Path, notes_by_track: list[list[tuple[int, int, int]]]):
    """트랙마다 (건반, 시작 틱, 길이 틱) 목록. 120 BPM, 960틱 = 0.5초."""
    from sonaria.model.document import new_document
    from sonaria.model.entities import ChannelStrip, Clip, Instrument, Note, Track, new_id
    doc = new_document("내보내기 시험")
    for i, notes in enumerate(notes_by_track):
        iid = new_id()
        doc.instruments[iid] = Instrument(id=iid, name=f"t{i}", engine="sfizz", source_kind="file", source=str(sfz))
        t = Track(id=new_id(), name=f"t{i}", instrument_id=iid)
        doc.insert_track(t, i)
        doc.mix[t.id] = ChannelStrip(track_id=t.id, gain_db=-6.0, pan=[-0.4, 0.0, 0.4][i % 3])
        c = Clip(id=new_id(), track_id=t.id, start_tick=0, length_tick=max(s + n for _, s, n in notes))
        doc.put_clip(c)
        for key, start, length in notes:
            doc.put_note(Note(id=new_id(), clip_id=c.id, pitch=key, start_tick=start, length_tick=length, velocity=70 + (key * 7 + start // 96) % 50))
    return doc.snapshot()


def playing_keys(sfz: Path) -> list[int]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ike_patch_probe
    return [k for lo, hi in ike_patch_probe.static_checks(sfz)["tests"]["PF-02"]["union"] for k in range(lo, hi + 1)]


def melody(track=0, count=16):
    return [(KEYS[(i * (track + 3) + track) % len(KEYS)], i * 960 + 10 * track, 1500) for i in range(count)]


SONGS = {
    "melody": lambda: [melody()],
    "tracks8": lambda: [melody(t, 12) for t in range(8)],
    "sustain": lambda: [[(k, i * 1920, 1920 * 15) for i, k in enumerate((60, 67, 72, 76))]],  # 15초씩 누름
    # 같은 음을 8초 뒤에 다시 친다. 조각마다 실제로 1초씩 쉬어, 5초 넘게 안 쓴 샘플을 비우는 처리(sfizz)가 돌게 한다
    "reuse": lambda: [[(k, i * 480, 900) for i, k in enumerate(KEYS)] + [(k, 15360 + i * 480, 1900) for i, k in enumerate(KEYS)]],
}


def full_range(keys: list[int]):
    """패치의 모든 건반을 50 ms 간격으로 오르내리고, 저음 네 음을 길게 울리면서 4음 화음을 함께 친다."""
    lo, mid = keys[:8:2], keys[len(keys) // 2:]
    runs = [(k, i * 96, 1900) for i, k in enumerate(keys)] + [(k, len(keys) * 96 + 3840 + i * 96, 1900) for i, k in enumerate(keys[::-1])]
    return [runs, [(k, 0, 15000) for k in lo] + [(mid[j * 3], 1920 * i, 1500) for i in range(8) for j in range(4)]]


SONGS["full_range"] = full_range
# 이름: (곡, 부하, 횟수, 동시 실행 수, 조각마다 쉬는 시간, stem)
CASES = {
    "A 정상 부하": ("melody", False, 12, 1, 0.0, False),
    "B CPU 부하": ("melody", True, 24, 1, 0.0, False),
    "C 8트랙+stem, CPU 부하": ("tracks8", True, 12, 1, 0.0, True),
    "D 15초 지속음, CPU 부하": ("sustain", True, 12, 1, 0.0, False),
    "E 연속 50번, CPU 부하": ("melody", True, 50, 1, 0.0, False),
    "F 동시에 3개씩, CPU 부하": ("melody", True, 18, 3, 0.0, False),
    "G 샘플 재사용(느린 렌더), 부하 없음": ("reuse", False, 4, 4, 1.0, False),
    "H 샘플 재사용(느린 렌더), CPU 부하": ("reuse", True, 4, 4, 1.0, False),
    "I 전 음역 훑기+화음 2트랙+stem, CPU 부하": ("full_range", True, 24, 1, 0.0, True),
    "J 전 음역 훑기+화음 2트랙, 동시에 3개씩, CPU 부하": ("full_range", True, 18, 3, 0.0, False),
}


def run(sfz: Path, build: Path, only=None) -> dict:
    import numpy as np
    import soundfile as sf
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path[:0] = [str(build), str(REPO / "src")]
    import sonaria_native as native
    from sonaria.audio.render import RenderSettings, render_project
    db = lambda v: float(20 * np.log10(max(float(v), 1e-12)))  # noqa: E731

    def export(src, stems, pause):
        with tempfile.TemporaryDirectory() as d:
            r = render_project(native, src, None, RenderSettings(path=Path(d) / "o.wav", bit_depth=32, stems=stems),
                               fault=(lambda k: time.sleep(pause)) if pause else None)
            return r, [sf.read(p, dtype="float32")[0] for p in r.files]

    def worst_loss(truth, x):
        """0.1초 창마다 정답보다 얼마나 작아졌나(dB). 정답이 -70 dBFS보다 큰 창만."""
        n = min(len(truth), len(x)) // 4800
        a, b = (np.sqrt((v[:n * 4800].astype(np.float64) ** 2).reshape(n, 4800, -1).mean(axis=(1, 2))) for v in (truth, x))
        ok = a > 10 ** (-70 / 20)
        return max((db(p) - db(q) for p, q in zip(a[ok], b[ok])), default=0.0)

    out = {}
    with tempfile.TemporaryDirectory() as td:
        ram = ram_copy(sfz, Path(td))
        for name, (song, load, n, par, pause, stems) in CASES.items():
            if only and name.split()[0] not in only:
                continue
            notes = SONGS[song](playing_keys(sfz)) if song == "full_range" else SONGS[song]()
            _, truth = export(project(ram, notes), stems, 0.0)
            src = project(sfz, notes)
            res, lock, t0 = [], threading.Lock(), time.time()
            todo = list(range(n))

            def worker():
                while True:
                    with lock:
                        if not todo:
                            return
                        todo.pop()
                    r, files = export(src, stems, pause)
                    diff = len(files) != len(truth) or any(not np.array_equal(a, b) for a, b in zip(truth, files))
                    loss = max((worst_loss(a, b) for a, b in zip(truth, files)), default=None) if diff else 0.0
                    with lock:
                        res.append((r.status, diff, loss))

            def go():
                ts = [threading.Thread(target=worker) for _ in range(par)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join()
            if load:
                with Load():
                    t0 = time.time()
                    go()
            else:
                go()
            bad = [r for r in res if r[1]]
            out[name] = {"exports": len(res), "files_per_export": len(truth), "status": {s: sum(r[0] == s for r in res) for s in sorted({r[0] for r in res})},
                         "different_from_truth": len(bad), "worst_level_loss_db": round(max((r[2] or 0 for r in bad), default=0.0), 1),
                         "reported_done_but_wrong": sum(r[0] == "done" for r in bad), "seconds": round(time.time() - t0, 1),
                         "truth_sha256": hashlib.sha256(b"".join(t.tobytes() for t in truth)).hexdigest()[:16],
                         "truth_rms_dbfs": round(db(np.sqrt((truth[0] ** 2).mean())), 2)}
            print(name, {k: out[name][k] for k in ("exports", "different_from_truth", "worst_level_loss_db", "status", "seconds")}, flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--build", type=Path, default=REPO / "build" / "native")
    ap.add_argument("--label", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    r = run(a.patch, a.build, set(a.only.split(",")) if a.only else None)
    if a.out:  # 나눠 돌린 결과를 한 파일에 모은다
        d = json.loads(a.out.read_text(encoding="utf-8")) if a.out.is_file() else {"schema": "ike.export_matrix.v1", "script": "docs/ike/tools/ike_export_matrix.py", "engines": {}}
        e = d["engines"].setdefault(a.label or "engine", {"module_sha256": sha(next(a.build.glob("sonaria_native*"))), "patches": {}})
        e["patches"].setdefault(a.patch.name, {"patch_sha256": sha(a.patch), "cases": {}})["cases"].update(r)
        a.out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if any(v["different_from_truth"] for v in r.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
