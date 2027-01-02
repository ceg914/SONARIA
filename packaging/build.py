#!/usr/bin/env python3
"""배포 폴더 만들기: 엔진과 DLL 모으기 → 라이선스 고지 → PyInstaller → 빠진 DLL 검사 → 목록과 체크섬.

  python packaging/build.py --native build/win --dlls <vcpkg>/installed/x64-windows --sfizz ext/sfizz-1.2.3
결과: build/package/SONARIA/, build/package/SONARIA-<판>-<운영체제>.zip, build/package/SHA256SUMS.txt, build/package/manifest.json
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as md
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
WIN = os.name == "nt"
OUT = ROOT / "build" / "package"
# 배포판에 들어가는 파이썬 꾸러미
DISTS = ["PySide6", "PySide6_Essentials", "shiboken6", "pydantic", "pydantic_core", "annotated-types", "typing_extensions", "typing-inspection", "numpy", "soundfile", "cffi",
         "pycparser", "keyring", "jaraco.classes", "jaraco.functools", "jaraco.context", "more-itertools", "pywin32-ctypes"]
# Windows 10 1703 이상이 갖고 있는 DLL(icuuc는 1703부터). VC++ 런타임(msvcp, vcruntime, concrt)은 없는 PC가 있으므로 여기에 넣지 않는다
SYSTEM = re.compile(r"^(api-ms-win-.*|ext-ms-.*|icuuc|icuin|mscms|kernel32|kernelbase|ntdll|user32|gdi32|gdi32full|advapi32|shell32|shlwapi|ole32|oleaut32|ws2_32|winmm|ucrtbase|msvcrt|crypt32|bcrypt|"
                    r"comdlg32|comctl32|dwmapi|uxtheme|imm32|version|setupapi|rpcrt4|secur32|userenv|netapi32|iphlpapi|dnsapi|winhttp|wtsapi32|d3d9|d3d11|d3d12|dxgi|dcomp|dwrite|d2d1|"
                    r"dsound|ksuser|avrt|mmdevapi|powrprof|psapi|dbghelp|mpr|authz|shcore|opengl32|winspool|propsys|cfgmgr32|hid|normaliz|usp10|msimg32|wldap32|ncrypt|d3dcompiler_47|uiautomationcore|"
                    r"windowscodecs|mf|mfplat|mfreadwrite|bcryptprimitives|dbgeng|pdh|wsock32|runtimeobject|combase|cabinet|msi|urlmon|wininet|credui|winusb|dxva2|evr|strmiids|python3\d*)(\.|$)", re.I)


def imports(path: Path) -> list[str]:
    import pefile

    pe = pefile.PE(str(path), fast_load=True)
    pe.parse_data_directories([pefile.DIRECTORY_ENTRY[x] for x in ("IMAGE_DIRECTORY_ENTRY_IMPORT", "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT")])
    out = [e.dll.decode() for a in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT") for e in getattr(pe, a, [])]
    pe.close()
    return out


def stage_native(native: Path, vcpkg: Path | None, dest: Path) -> list[Path]:
    """엔진 모듈과, 거기서 이어지는 vcpkg DLL과 VC++ 런타임."""
    mod = next(f for f in sorted(native.iterdir()) if f.name.startswith("sonaria_native.") and f.suffix in (".pyd", ".so"))
    dest.mkdir(parents=True)
    shutil.copy2(mod, dest)
    if not WIN:
        return []
    crt = sorted(Path(os.environ["VCToolsRedistDir"]).glob("x64/Microsoft.VC*.CRT/*.dll")) if os.environ.get("VCToolsRedistDir") else []
    have = {f.name.lower(): f for f in [*crt, *(vcpkg / "bin").glob("*.dll")]}
    todo, seen, used = [mod], set(), []
    while todo:
        for name in imports(todo.pop()):
            k = name.lower()
            if k in seen or k not in have:
                continue
            seen.add(k)
            shutil.copy2(have[k], dest)
            todo.append(have[k])
            if have[k].parent == vcpkg / "bin":
                used.append(have[k])
    return used


def licenses(dest: Path, vcpkg: Path | None, used: list[Path], sfizz: Path | None) -> list[dict]:
    dest.mkdir(parents=True)
    rows = []

    def put(name: str, version: str, lic: str, files: list[tuple[Path, str]]) -> None:
        d = dest / re.sub(r"[^\w.-]", "_", name)
        d.mkdir(exist_ok=True)
        for f, as_ in files:
            shutil.copyfile(f, d / as_)
        rows.append({"name": name, "version": version, "license": lic, "files": sorted(p.name for p in d.iterdir())})
    for n in DISTS:
        try:
            x = md.distribution(n)
        except md.PackageNotFoundError:
            continue
        fs = [Path(x.locate_file(f)) for f in x.files or () if re.search(r"licen[sc]e|copying|notice", Path(str(f)).name, re.I) and Path(x.locate_file(f)).is_file() and Path(str(f)).suffix not in (".py", ".pyc")]
        files = [(f, f"{i}_{f.name}" if i else f.name) for i, f in enumerate(fs)]
        if n.startswith(("PySide6", "shiboken6")):
            files += [(ROOT / "packaging" / "licenses" / f, f) for f in ("LGPL-3.0.txt", "GPL-3.0.txt")]
        if n == "soundfile":
            files.append((ROOT / "packaging" / "licenses" / "LGPL-2.1.txt", "libsndfile-LGPL-2.1.txt"))
        put(n, x.version, x.metadata.get("License-Expression") or (x.metadata.get("License") or "").splitlines()[0:1] and x.metadata["License"].splitlines()[0] or "라이선스 파일 참고", files)
    py = next((p for p in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / f"lib/python{sys.version_info[0]}.{sys.version_info[1]}" / "LICENSE.txt") if p.is_file()), None)
    put("Python", sys.version.split()[0], "PSF-2.0", [(py, "LICENSE.txt")] if py else [])
    x = md.distribution("pyinstaller")
    put("PyInstaller 부트로더", x.version, "GPL-2.0-or-later(배포 예외 포함)", [(Path(x.locate_file(f)), Path(str(f)).name) for f in x.files if "COPYING" in str(f)][:1])
    if sfizz is not None:
        fs = [f for f in [*sfizz.glob("LICENSE*"), *sfizz.glob("external/**/LICENSE*"), *sfizz.glob("external/**/COPYING*"), *sfizz.glob("src/external/**/LICENSE*")] if f.is_file()]
        put("sfizz", "1.2.3", "BSD-2-Clause(딸린 라이브러리는 각 파일 참고)", [(f, "-".join(f.relative_to(sfizz).parts)) for f in fs])
    for port in sorted(ports(vcpkg, used)) if vcpkg and used else []:
        f = vcpkg / "share" / port / "copyright"
        put(port, ports_version(vcpkg, port), "copyright 파일 참고", [(f, "copyright")] if f.is_file() else [])
    for f in sorted((ROOT / "resources" / "fonts").glob("*-LICENSE.txt")):
        put("글꼴 " + f.name.removesuffix("-LICENSE.txt"), "fonts.lock.json", "OFL-1.1", [(f, f.name)])
    text = ["SONARIA에 들어 있는 오픈 소스", "", "Qt와 PySide6, FluidSynth, libsndfile, mpg123, LAME 등 LGPL 라이브러리는 따로 있는 DLL로 들어 있다. 같은 이름의 호환되는 파일로 바꿔 쓸 수 있다.",
            "음원(SoundFont, SFZ)은 들어 있지 않다.", ""] + [f"- {r['name']} {r['version']}: {r['license']}" for r in rows]
    (dest / "NOTICE.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    return rows


def ports(vcpkg: Path, used: list[Path]) -> set[str]:
    """DLL을 설치한 vcpkg 꾸러미와 그것이 정적으로 품을 수 있는 의존 꾸러미."""
    info = vcpkg.parent / "vcpkg" / "info"
    names, out = {f.name.lower() for f in used}, set()
    for lst in info.glob("*_x64-windows.list"):
        if any(line.rsplit("/", 1)[-1].lower() in names for line in lst.read_text(encoding="utf-8").splitlines() if "/bin/" in line and "/debug/" not in line):
            out.add(lst.name.split("_")[0])
    deps = {}
    for block in (vcpkg.parent / "vcpkg" / "status").read_text(encoding="utf-8").split("\n\n"):
        f = dict(m.groups() for m in re.finditer(r"^([\w-]+): (.*)$", block, re.M))
        deps.setdefault(f.get("Package"), set()).update(re.sub(r"[\[(:].*", "", d).strip() for d in f.get("Depends", "").split(","))
    todo = list(out)
    while todo:
        for d in deps.get(todo.pop(), ()):
            if d and d not in out and not d.startswith("vcpkg-"):
                out.add(d)
                todo.append(d)
    return out


def owners(vcpkg: Path, used: list[Path]) -> dict[str, str]:
    """DLL 이름 → 그것을 설치한 vcpkg 꾸러미. 못 찾으면 빈 문자열."""
    out = {f.name: "" for f in used}
    for lst in (vcpkg.parent / "vcpkg" / "info").glob("*_x64-windows.list"):
        have = {line.rsplit("/", 1)[-1].lower() for line in lst.read_text(encoding="utf-8").splitlines() if "/bin/" in line and "/debug/" not in line}
        out.update({n: lst.name.split("_")[0] for n in out if n.lower() in have})
    return out


def ports_version(vcpkg: Path, port: str) -> str:
    f = next((vcpkg.parent / "vcpkg" / "info").glob(f"{port}_*_x64-windows.list"), None)
    return f.name.split("_")[1] if f else "?"


def missing_dlls(folder: Path) -> dict[str, list[str]]:
    """묶음 안에도 Windows에도 없는 DLL. PC에 우연히 깔린 것에 기대지 않는지 본다."""
    files = [f for f in folder.rglob("*") if f.suffix.lower() in (".dll", ".pyd", ".exe")]
    have = {f.name.lower() for f in files}
    out: dict[str, list[str]] = {}
    for f in files:
        for d in imports(f):
            if d.lower() not in have and not SYSTEM.match(d):
                out.setdefault(d, []).append(str(f.relative_to(folder)))
    return out


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--native", type=Path, required=True)
    ap.add_argument("--dlls", type=Path)
    ap.add_argument("--sfizz", type=Path)
    a = ap.parse_args()
    from sonaria import __version__

    if WIN and (a.dlls is None or a.sfizz is None):
        ap.error("Windows에서는 --dlls와 --sfizz가 필요합니다")
    shutil.rmtree(OUT, ignore_errors=True)
    stage = OUT / "stage"
    used = stage_native(a.native, a.dlls, stage / "native")
    shutil.copytree(ROOT / "resources", stage / "resources")
    if not (stage / "resources" / "fonts" / "Bravura.otf").is_file():
        print("글꼴이 없습니다. python tools/fetch_fonts.py를 먼저 실행하십시오", file=sys.stderr)
        return 2
    lic = licenses(stage / "licenses", a.dlls, used, a.sfizz)
    empty = [r["name"] for r in lic if not r["files"]]
    noted = {r["name"] for r in lic}
    dll_of = owners(a.dlls, used) if a.dlls and used else {}
    empty += [f"{dll}({port or '꾸러미를 못 찾음'})" for dll, port in dll_of.items() if port not in noted]
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", str(OUT), "--workpath", str(OUT / "work"), str(ROOT / "packaging" / "sonaria.spec")],
                   check=True, env={**os.environ, "SONARIA_STAGE": str(stage)})
    app = OUT / "SONARIA"
    lost = missing_dlls(app) if WIN else {}
    files = sorted(f for f in app.rglob("*") if f.is_file())
    name = f"SONARIA-{__version__}-{'windows-x64' if WIN else sys.platform}"
    zp = OUT / f"{name}.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, Path("SONARIA") / f.relative_to(app))
    man = {"version": __version__, "files": len(files), "bytes": sum(f.stat().st_size for f in files), "missing_dlls": lost, "without_license_file": empty, "dll_packages": dll_of, "licenses": lic,
           "zip": {"name": zp.name, "bytes": zp.stat().st_size, "sha256": sha(zp)},
           "native": sorted(f.name for f in (stage / "native").iterdir()), "tree": {str(f.relative_to(app)).replace("\\", "/"): sha(f) for f in files}}
    (OUT / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "SHA256SUMS.txt").write_text(f"{man['zip']['sha256']}  {zp.name}\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in man.items() if k not in ("tree", "licenses")}, ensure_ascii=False, indent=1))
    for x in lic:
        n = sum((stage / "licenses" / re.sub(r"[^\w.-]", "_", x["name"]) / f).stat().st_size for f in x["files"])
        print(f"고지 {x['name']} {x['version']}: 파일 {len(x['files'])}개, {n}바이트")
    return 1 if lost or empty else 0


if __name__ == "__main__":
    sys.exit(main())
