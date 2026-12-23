#!/usr/bin/env python3
"""음원 문제의 원인을 음원·패치·엔진으로 나눈다. 방법: docs/ike/IKE_PATCH_VALIDATION_SPEC.md 3장 '원인 칸'.

원본 WAV와 SFZ 규정만으로 나와야 할 소리(기대값)를 계산해 렌더와 견준다. 엔진의 고정 이득은 합성 사인파로 따로 잰다.
  python docs/ike/tools/ike_cause.py <패치.sfz> --out 결과.json
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
SR = 48000
# 순환 변주(seq_*)는 빠진 순번이 있는지 가르지 못해 넣지 않는다.
# 기대값 계산에 넣었거나 이 시험들의 소리에 영향이 없는 opcode. 이 밖의 것이 있으면 어긋나도 엔진 탓이라고 하지 않는다
MODELLED = {"sample", "key", "lokey", "hikey", "lovel", "hivel", "lorand", "hirand", "pitch_keycenter", "pitch_keytrack", "transpose", "tune", "volume",
            "amp_veltrack", "ampeg_attack", "ampeg_release", "ampeg_dynamic", "default_path", "group_label", "region_label", "hint_ram_based",
            "sw_lokey", "sw_hikey", "sw_last", "sw_default", "sw_label"}
LEVEL_DB, ONSET_MS, END_S, END_REL = 1.0, 3.0, 0.05, 0.01  # 시험 계획 4장. 결과를 보기 전에 정했다

db = lambda v: float(20 * np.log10(max(float(v), 1e-12)))  # noqa: E731
rms = lambda x: db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else -240.0  # noqa: E731


def t_at(x, frac=0.1, win=0.3):
    a = np.abs(x[: int(win * SR)]).max(axis=1)
    return float(np.argmax(a >= frac * a.max())) * 1000 / SR if len(a) and a.max() > 0 else None


def last_sound(x, floor_db=-60.0):
    e = np.abs(x).max(axis=1)
    i = np.nonzero(e > e.max() * 10 ** (floor_db / 20))[0]
    return float(i[-1]) / SR if len(i) else 0.0


@functools.lru_cache(maxsize=256)
def read_wav(path: str):
    import soundfile as sf
    x, sr = sf.read(path, always_2d=True, dtype="float32")
    return (np.repeat(x, 2, axis=1) if x.shape[1] == 1 else x[:, :2]), sr


def picked(regions, ks, key, vel):
    """이 음이 고를 수 있는 영역. 무작위 변주가 있으면 여러 개다."""
    return [r for r in regions if r["_ks"] == ks and r["_lo"] <= key <= r["_hi"] and r["_vel"][0] <= vel <= r["_vel"][1]]


def expected(region, key, vel, seconds, *, volume=True, gain_db=0.0):
    """원본 WAV를 음높이 비율로 다시 읽고 volume과 벨로시티 감도를 적용한 소리."""
    x, sr = read_wav(str(region["_wav"]))
    cents = 100 * (key - region["_center"]) * float(region.get("pitch_keytrack", 100)) / 100 + 100 * float(region.get("transpose", 0)) + float(region.get("tune", 0))
    step = sr / SR * 2 ** (cents / 1200)
    n = min(int(seconds * SR), int(len(x) / step))
    pos = np.arange(n) * step
    y = np.stack([np.interp(pos, np.arange(len(x)), x[:, c]) for c in (0, 1)], 1)
    track = float(region.get("amp_veltrack", 100)) / 100
    g = gain_db + 40 * np.log10(vel / 127) * track + (float(region.get("volume", 0)) if volume else 0.0)
    full = np.zeros((int(seconds * SR), 2), np.float32)  # 샘플이 끝난 뒤는 무음이다. 렌더와 같은 길이로 재야 짧은 음의 평균이 맞는다
    full[:n] = y * 10 ** (g / 20)
    return full


class Rig:
    def __init__(self, native, kind, sfz):
        self.e = native.Engine(float(SR), 4096, 960)
        self.t = self.e.add_track("p", kind, str(sfz), 0, 0, 256, True, "standard")

    def note(self, ks, key, vel, seconds):
        r = lambda s: self.e.render(int(s * SR) // 64 * 64, 512)  # noqa: E731
        self.e.panic()
        r(0.03)
        if ks is not None:
            self.e.live_note(self.t, ks, 100, True); self.e.render(64, 64)
            self.e.live_note(self.t, ks, 0, False); self.e.render(64, 64)
        self.e.live_note(self.t, key, vel, True)
        x = r(seconds)
        self.e.live_note(self.t, key, 0, False)
        return x


def fixed_gain(native) -> dict:
    """진폭을 아는 사인파로 엔진의 고정 이득을 잰다. 벨로시티 감도 0/100, 모노/스테레오를 따로."""
    out = {}
    with tempfile.TemporaryDirectory() as d:
        t = np.arange(2 * SR) / SR
        s = (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        import soundfile as sf
        sf.write(Path(d) / "mono.wav", s, SR, subtype="FLOAT")
        sf.write(Path(d) / "stereo.wav", np.stack([s, s], 1), SR, subtype="FLOAT")
        for kind in native.available_backends():
            if kind not in ("sfizz", "liquidsfz"):
                continue
            row = {}
            for ch in ("mono", "stereo"):
                for track in (0, 100):
                    p = Path(d) / f"{ch}{track}.sfz"
                    p.write_text(f"<region> sample={ch}.wav key=69 amp_veltrack={track} ampeg_release=0.1\n", encoding="utf-8")
                    rig = Rig(native, kind, p)
                    for vel in (127, 64):
                        x = rig.note(None, 69, vel, 1.0)
                        row[f"{ch}/veltrack{track}/vel{vel}"] = round(rms(x[SR // 10:]) - rms(np.stack([s, s], 1)) - 40 * np.log10(vel / 127) * track / 100, 2)
                    rig.e.shutdown()
            out[kind] = row
    return out


def one_of(cands, x, f, tol):
    """렌더 값이 고를 수 있는 변주 가운데 하나와 맞는가. (가장 작은 차, 맞음)"""
    v, want = f(x), [f(c) for c in cands]
    if v is None and None in want:  # 녹음이 비어 있어 소리가 없는 것은 기대한 대로다
        return 0.0, True
    ds = [v - w for w in want if w is not None and np.isfinite(v - w)] if v is not None else []
    if not ds:  # 나야 할 소리가 안 났거나, 없어야 할 소리가 났다
        return 999.0, False
    best = min(ds, key=abs)
    return best, abs(best) <= tol


def analyse(sfz: Path, st: dict, native, gains: dict | None = None) -> dict:
    """키스위치마다 렌더와 기대값의 차, 그리고 volume 규정을 뺀 녹음만의 값."""
    gains = gains or fixed_gain(native)
    g = {k: float(np.median(list(v.values()))) for k, v in gains.items()}
    regions, rig, res = st["_regions"], Rig(native, "sfizz", sfz), {}
    vels = list(range(8, 128, 7))
    for a in st["articulations"]:
        a_regions = [r for r in regions if r["_ks"] == a["keyswitch"]]
        ks, keys = a["keyswitch"], [k for lo, hi in a["key_spans"] for k in range(lo, hi + 1)]
        three = [keys[2], keys[len(keys) // 2], keys[-4]]
        lvl = lambda x: rms(x[SR // 10: SR])  # noqa: E731
        mean = lambda rs, key, vel, volume: float(np.mean([lvl(expected(r, key, vel, 1.0, volume=volume, gain_db=g["sfizz"])) for r in rs]))  # noqa: E731
        lev_d, on_d, exp_lev, rec_lev, exp_on, exp_on40 = {}, {}, {}, {}, {}, {}
        for key in keys:
            rs = picked(regions, ks, key, 100)
            cs = [expected(r, key, 100, 1.0, gain_db=g["sfizz"]) for r in rs]
            x = rig.note(ks, key, 100, 1.0)
            lev_d[key], on_d[key] = one_of(cs, x, lvl, LEVEL_DB)[0], one_of(cs, x, t_at, ONSET_MS)[0]
            exp_lev[key], rec_lev[key] = mean(rs, key, 100, True), mean(rs, key, 100, False)
            for m, ts in ((exp_on, [t_at(c) for c in cs]), (exp_on40, [t_at(expected(r, key, 40, 0.35)) for r in picked(regions, ks, key, 40)])):
                if ts := [t for t in ts if t is not None]:  # 빈 녹음에는 시작이 없다
                    m[key] = float(np.median(ts))
        curve_d, drops, drops_rec, end_d, rep = {}, {}, {}, {}, {}
        for key in three:
            e_, r_ = [], []
            for v in vels:
                rs = picked(regions, ks, key, v)
                curve_d[f"{key}@{v}"] = one_of([expected(r, key, v, 1.0, gain_db=g["sfizz"]) for r in rs], rig.note(ks, key, v, 1.0), lvl, LEVEL_DB)[0]
                e_.append(mean(rs, key, v, True)); r_.append(mean(rs, key, v, False))
            drops[key] = max(max(p - q for p, q in zip(e_, e_[1:])), 0.0)
            drops_rec[key] = max(max(p - q for p, q in zip(r_, r_[1:])), 0.0)
            rs = picked(regions, ks, key, 100)
            full = [expected(r, key, 100, 30.0, gain_db=g["sfizz"]) for r in rs]
            x = rig.note(ks, key, 100, 30.0)
            d, _ = one_of(full, x, last_sound, END_S)
            end_d[key] = {"render_s": round(last_sound(x), 3), "diff_s": round(d, 4), "ok": abs(d) <= max(END_S, END_REL * last_sound(x))}
            # 125 ms 반복에서 한 음이 실제로 소리 내는 0.0875초의 크기(기대값)
            rep[key] = round(max(rms(c[: int(0.0875 * SR)]) for c in full), 1)
        adj = lambda m: max((abs(m[i] - m[i + 1]) for i in m if i + 1 in m), default=0.0)  # noqa: E731
        n_var = max(len(picked(regions, ks, k, 100)) for k in keys)
        res[str(ks)] = {
            "label": a["label"],
            "render_minus_expected": {"level_db_worst": worst(lev_d), "onset_ms_worst": worst(on_d), "velocity_curve_db_worst": worst(curve_d), "end": {str(k): v for k, v in end_d.items()}},
            "matches": {"level": all(abs(v) <= LEVEL_DB for v in lev_d.values()), "onset": all(abs(v) <= ONSET_MS for v in on_d.values()),
                        "velocity": all(abs(v) <= LEVEL_DB for v in curve_d.values()), "end": all(v["ok"] for v in end_d.values())},
            "velocity_drop_db": {"with_volume": r2(drops), "recording_only": r2(drops_rec)},
            "adjacent_level_db": {"with_volume": round(adj(exp_lev), 2), "recording_only": round(adj(rec_lev), 2),
                                  "over_6db_with_volume": sum(abs(exp_lev[i] - exp_lev[i + 1]) > 6 for i in exp_lev if i + 1 in exp_lev),
                                  "over_6db_recording_only": sum(abs(rec_lev[i] - rec_lev[i + 1]) > 6 for i in rec_lev if i + 1 in rec_lev)},
            "expected_t10_ms": {f"{n}_median": round(float(np.median(list(m.values()))), 1) if m else None for n, m in (("vel100", exp_on), ("vel40", exp_on40))},
            "expected_level_first_87ms_dbfs": {str(k): v for k, v in rep.items()}, "variants_per_note": n_var}
        res[str(ks)]["unmodelled_opcodes"] = sorted({o for r in a_regions for o in r if o[0] != "_" and o not in MODELLED} | ({"ampeg_attack"} if any(float(r.get("ampeg_attack", 0)) > 0.002 for r in a_regions) else set()))
        res[str(ks)]["cause"] = causes(res[str(ks)])
    rig.e.shutdown()
    return {"fixed_gain_db": gains, "by_keyswitch": res}


def worst(d):
    k = max(d, key=lambda i: abs(d[i]))
    return {"at": str(k), "diff": round(float(d[k]), 3)}


def r2(d):
    return {str(k): round(float(v), 2) for k, v in d.items()}


def causes(r) -> dict:
    """시험 ID → 원인. 렌더가 기대값과 맞을 때만 음원이나 패치 탓이라고 한다."""
    m, v, a = r["matches"], r["velocity_drop_db"], r["adjacent_level_db"]
    off = "unknown" if r["unmodelled_opcodes"] else "engine"  # 어긋남: 계산에 없는 규정이 있으면 가르지 못한다

    def split(ok, with_volume, recording):
        return off if not ok else "recording" if recording >= with_volume else "patch"
    return {
        "PE-04": split(m["velocity"], max(v["with_volume"].values()), max(v["recording_only"].values())),
        "PE-05": "recording" if m["onset"] else off,
        "PE-07": "recording" if m["end"] else off,
        # 반복음은 불합격 이유마다 원인이 다르다: 소리가 안 남 / 크기가 들쭉날쭉함 / 매번 같은 파형
        "PE-08": {"not_sounding": "recording" if m["level"] and m["onset"] else off, "uneven": "recording" if m["level"] else off, "same_waveform": "patch" if r["variants_per_note"] == 1 else "unknown"},
        "PE-09": split(m["level"], a["with_volume"], a["recording_only"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--build", type=Path, default=Path(__file__).resolve().parents[3] / "build" / "native")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    sys.path.insert(0, str(a.build))
    import ike_patch_probe as probe
    import sonaria_native as native
    r = analyse(a.patch, probe.static_checks(a.patch), native)
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    out = {"schema": "ike.cause_results.v1", "patch": a.patch.name, "patch_sha256": sha(a.patch), "script": "docs/ike/tools/ike_cause.py", "script_sha256": sha(__file__),
           "tolerance": {"level_db": LEVEL_DB, "onset_ms": ONSET_MS, "end": "50 ms 또는 1%(큰 쪽)"}, **r}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(r["fixed_gain_db"], ensure_ascii=False))
    for ks, v in r["by_keyswitch"].items():
        print(ks, json.dumps({k: x for k, x in v.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
