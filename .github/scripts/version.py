#!/usr/bin/env python3
"""The release version, YYYY.MMDD.N: the UTC date and the number of the release on that day.

    version.py next          print version=…, release=true|false and previous=… for $GITHUB_OUTPUT
    version.py set VERSION   write it into every package

2026.1223.1 is the first release of 23 December 2026. The three plain numbers sort correctly on npm, pub.dev and Maven
Central; a date with leading zeros or a dash would be invalid there or count as a preview. Git holds 0.0.0.
"""
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG = re.compile(r"v(\d{4})\.(\d{3,4})\.(\d+)$")
# What a package contains. A change elsewhere updates only the site.
SHIPPED = ["LICENSE", "NOTICE", "strokes/strokes.hzp", "strokes/strokes.json", "kotlin", "js", "flutter",
           ":!kotlin/examples", ":!kotlin/integration-smoke", ":!flutter/example", ":!js/react-native/example",
           ":!*/test/*", ":!*Test/*"]


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True, text=True).stdout


def following(tags, today):
    """(next version, newest tag or '') for the tags there are."""
    found = sorted((tuple(map(int, m.groups())), t) for t in tags if (m := TAG.match(t)))
    day = (today.year, today.month * 100 + today.day)
    number = max((v[2] for v, _ in found if v[:2] == day), default=0) + 1
    return f"{day[0]}.{day[1]}.{number}", found[-1][1] if found else ""


def next_version():
    version, previous = following(git("tag", "-l", "v*").split(), datetime.datetime.now(datetime.UTC).date())
    release = not previous or bool(git("diff", "--name-only", previous, "HEAD", "--", *SHIPPED).strip())
    print(f"version={version if release else previous[1:]}\nrelease={str(release).lower()}\nprevious={previous}")


def set_version(version):
    if not TAG.match("v" + version):
        sys.exit(f"not a version: {version}")

    def replace(name, pattern, text):
        path = ROOT / name
        new, count = re.subn(pattern, text, path.read_text(), count=1, flags=re.M)
        if not count:
            sys.exit(f"no version in {name}")
        path.write_text(new)

    core = "@carr-engineering/shenzhen-strokes-core"
    folders = json.loads((ROOT / "js/package.json").read_text())["workspaces"]
    lock_file = ROOT / "js/package-lock.json"
    lock = json.loads(lock_file.read_text())
    for folder in folders:
        path = ROOT / "js" / folder / "package.json"
        package = json.loads(path.read_text())
        for entry in (package, lock["packages"][folder]):
            entry["version"] = version
            if core in entry.get("dependencies", {}):
                entry["dependencies"][core] = version
        path.write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n")
    lock_file.write_text(json.dumps(lock, indent=2, ensure_ascii=False) + "\n")
    replace("kotlin/gradle.properties", r"^libraryVersion=.*", f"libraryVersion={version}")
    replace("flutter/pubspec.yaml", r"^version: .*", f"version: {version}")
    replace("flutter/CHANGELOG.md", r"^## Unreleased$", f"## {version}")
    print(version)


if __name__ == "__main__":
    if sys.argv[1:] == ["next"]:
        next_version()
    elif len(sys.argv) == 3 and sys.argv[1] == "set":
        set_version(sys.argv[2])
    else:
        sys.exit(__doc__)
