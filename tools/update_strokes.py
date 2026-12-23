#!/usr/bin/env python3
"""Put a stroke file into every package: Kotlin, web, React Native and Flutter.

    python3 tools/update_strokes.py NEW.hzp    # after a review round: take the new file and refresh every copy
    python3 tools/update_strokes.py            # after cloning: only write the copies that are not in git
    python3 tools/update_strokes.py --check    # fail if any copy is out of date (CI and release)

tools/fixtures/strokes.hzp is the only original; tools/fixtures/strokes.json describes it. The data has a version of its
own: new drawings raise the last number, added characters the middle one, removed characters the first.
Taking a new file needs numpy: uv run --with numpy python tools/update_strokes.py NEW.hzp
"""
import argparse
import base64
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tools/fixtures"
PACK, INFO, PARITY = FIXTURES / "strokes.hzp", FIXTURES / "strokes.json", FIXTURES / "strokepack-parity.json.gz"
NPM, FLUTTER = ROOT / "js/strokes", ROOT / "flutter"
LICENSES = ROOT / "bundled-data/src/commonMain/resources/licenses"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def copies():
    """Every generated file and what it must hold."""
    pack, info = PACK.read_bytes(), INFO.read_bytes()
    version = json.loads(info)["version"]
    package = NPM / "package.json"
    out = {
        NPM / "strokes.hzp": pack,
        NPM / "info.json": info,
        NPM / "base64.js": b"export default '" + base64.b64encode(pack) + b"';\n",
        package: re.sub(r'("version": ")[^"]*', rf"\g<1>{version}", package.read_text(), count=1).encode(),
        FLUTTER / "assets/strokes.hzp": pack,
        FLUTTER / "assets/strokes.json": info,
        ROOT / "js/react-native/LICENSE": (ROOT / "LICENSE").read_bytes(),
        ROOT / "js/core/LICENSE": (ROOT / "LICENSE").read_bytes(),
        ROOT / "js/canvas/LICENSE": (ROOT / "LICENSE").read_bytes(),
        # pub.dev wants one LICENSE file: the code's licence, then the data's, separated as Flutter reads them.
        FLUTTER / "LICENSE": ("hanzi_animator\n\n" + (ROOT / "LICENSE").read_text().rstrip() + "\n\n" + "-" * 80 + "\nstroke data\n\n"
                              + (LICENSES / "Arphic-Public-License.txt").read_text()).encode(),
        NPM / "NOTICE": (ROOT / "NOTICE").read_bytes(),
        FLUTTER / "NOTICE": (ROOT / "NOTICE").read_bytes(),
    }
    for file in sorted(LICENSES.glob("*.txt")):
        out[NPM / "licenses" / file.name] = out[FLUTTER / "licenses" / file.name] = file.read_bytes()
    for target in ("androidMain", "jvmMain", "iosMain", "webMain"):      # each publishes its own copy
        folder = ROOT / "bundled-data/src" / target / "resources/strokes"
        out[folder / "strokes.hzp"], out[folder / "manifest.json"] = pack, info
    return out


def check_current():
    pack, info = PACK.read_bytes(), json.loads(INFO.read_text())
    if info["sha256"] != sha256(pack) or info["bytes"] != len(pack):
        sys.exit("tools/fixtures/strokes.json does not describe strokes.hzp: run tools/update_strokes.py with the new file")
    stale = [str(path.relative_to(ROOT)) for path, want in copies().items() if not path.exists() or path.read_bytes() != want]
    if stale:
        sys.exit("Out of date, run python3 tools/update_strokes.py:\n  " + "\n  ".join(stale))
    print(f"strokes {info['version']}: {info['characters']} characters, every copy is current")


def take(new):
    sys.path.insert(0, str(ROOT / "tools/strokepack"))
    import read

    data = new.read_bytes()
    chars = read.Pack(data).characters()      # also checks the checksum and the layout
    old = json.loads(INFO.read_text()) if INFO.exists() else None
    if old and old["sha256"] == sha256(data):
        print("the same file as now")
        return
    version = "1.0.0"
    if old:
        before = set(read.Pack(PACK.read_bytes()).characters())
        a, b, c = map(int, old["version"].split("."))
        gone, added = before - set(chars), set(chars) - before
        version = f"{a + 1}.0.0" if gone else f"{a}.{b + 1}.0" if added else f"{a}.{b}.{c + 1}"
        print(f"{len(added)} characters added, {len(gone)} removed" + (": " + "".join(sorted(gone))[:60] if gone else ""))
    with tempfile.TemporaryDirectory() as folder:
        parity = Path(folder) / "parity.json.gz"
        subprocess.run([sys.executable, ROOT / "tools/strokepack/parity.py", new, parity], check=True)
        shutil.copyfile(parity, PARITY)
    if new.resolve() != PACK.resolve():
        shutil.copyfile(new, PACK)
    info = {"format": "HZP1", "version": version, "characters": len(chars), "bytes": len(data), "sha256": sha256(data)}
    INFO.write_text(json.dumps(info, indent=2) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pack", nargs="?", type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        return check_current()
    if a.pack:
        take(a.pack)
    for path, data in copies().items():
        if not path.exists() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    check_current()


if __name__ == "__main__":
    main()
