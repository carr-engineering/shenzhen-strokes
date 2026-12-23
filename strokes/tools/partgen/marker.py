#!/usr/bin/env python3
"""Local page for reviewing every generated character beside a font: mark the bad ones, approve the rest.

    python3 strokes/tools/partgen/marker.py            then open http://127.0.0.1:8097

Drawings come straight from build/partgen/explorer, so a new run of compose.py shows on reload.
Every click is on disk before the page says so: --out holds
  marks.json       {character: {"note", "at", "drawing"}}, replaced in one step, sorted by time
  approved.json    {character: {"at", "drawing"}}; compose.py leaves an approved drawing as it is
  marks-log.jsonl  every change ever made, so no mark is lost for good
  progress.json    where the reviewer last was
"drawing" names the exact outlines that were judged. Once a character is redrawn its mark or approval
is out of date, and the page asks for a fresh look.
--prepare (needs fonttools) lists which font has which character; run it once.
"""
import argparse
import functools
import gzip
import hashlib
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DICT = ROOT.parents[1] / "shenzhen-dictionary"
LOCK = threading.Lock()
SHARD = 120


def write(path, text):
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class Store:
    def __init__(self, data, out, strokes):
        self.data, self.out = data, out
        out.mkdir(parents=True, exist_ok=True)
        ev = json.loads(gzip.decompress((strokes / "expansion/released.json.gz").read_bytes()))["evidence"]
        self.printed = {c for c, e in ev.items() if e["method"] == "trajectory"}
        self.stamp = None

    def index(self):
        p = self.data / "index.json"
        stamp = p.stat().st_mtime_ns
        if stamp != self.stamp:
            self.rows = json.loads(p.read_text())["chars"]
            self.pos = {r[0]: i for i, r in enumerate(self.rows)}
            self.stamp = stamp
        return self.rows

    @functools.lru_cache(maxsize=256)
    def shard(self, k, stamp):
        out = {}
        for r in json.loads((self.data / f"d/{k}.json").read_text()):
            out[r["c"]] = {"g": r["g"], "h": hashlib.sha1("|".join(r["g"]).encode()).hexdigest()[:12]}
        return out

    def drawing(self, ch):
        self.index()
        k = self.pos[ch] // SHARD
        return self.shard(k, (self.data / f"d/{k}.json").stat().st_mtime_ns)[ch]

    def read(self, name, empty):
        """The file as it is on disk; a damaged one raises, so it is never written over."""
        p = self.out / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else empty

    def state(self):
        """Marks and approvals; "old" when the character was redrawn since."""
        self.index()
        out = []
        for name in ("marks.json", "approved.json"):
            d = {c: v for c, v in self.read(name, {}).items() if c in self.pos}
            out.append({c: {**v, "old": v["drawing"] != self.drawing(c)["h"]} for c, v in d.items()})
        return {"marks": out[0], "approved": {c: v["old"] for c, v in out[1].items()}}

    def save(self, changes):
        """changes: [{"char", "state": "bad" | "ok" | "", "note", "drawing"}], drawing as the page showed it."""
        with LOCK:
            self.index()
            marks, ok = self.read("marks.json", {}), self.read("approved.json", {})
            now = time.strftime("%Y-%m-%dT%H:%M:%S")
            for c in changes:
                if c["char"] not in self.pos or c["state"] not in ("bad", "ok", "") or not re.fullmatch(r"[0-9a-f]{12}", c["drawing"]):
                    raise ValueError(f"cannot save {c!r}"[:200])
            with (self.out / "marks-log.jsonl").open("a", encoding="utf-8") as log:
                for c in changes:
                    ch, note = c["char"], str(c.get("note", ""))[:2000]
                    old = marks.pop(ch, None)
                    ok.pop(ch, None)
                    if c["state"] == "bad":
                        same = old and old["drawing"] == c["drawing"]
                        marks[ch] = {"note": note, "at": old["at"] if same else now, "drawing": c["drawing"]}
                    elif c["state"] == "ok":
                        ok[ch] = {"at": now, "drawing": c["drawing"]}
                    log.write(json.dumps({"at": now, "char": ch, "state": c["state"], "note": note, "drawing": c["drawing"]},
                                         ensure_ascii=False) + "\n")
            marks = dict(sorted(marks.items(), key=lambda kv: kv[1]["at"]))
            write(self.out / "marks.json", json.dumps(marks, ensure_ascii=False, indent=1) + "\n")
            write(self.out / "approved.json", json.dumps(ok, ensure_ascii=False, indent=0) + "\n")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, body, kind="application/json", code=200, cache="no-store"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Only this page may talk to the server, not another site open in the browser."""
        ok = re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?", self.headers.get("Host", ""))
        origin = self.headers.get("Origin")
        return ok and (not origin or re.fullmatch(r"http://(127\.0\.0\.1|localhost)(:\d+)?", origin))

    def do_GET(self):
        s, path = self.server.store, self.path.split("?")[0]
        try:
            if not self.local():
                self.reply({"error": "local use only"}, code=403)
            elif path == "/":
                self.reply((HERE / "marker.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/chars":
                fonts = s.read("fonts.json", {})
                added = s.data.parent / "added.json"         # written by extend.py merge
                added = set(json.loads(added.read_text())) if added.exists() else set()
                apart = s.data.parent / "untangled.json"     # drawings whose parts or strokes ran into each other
                apart = set(json.loads(apart.read_text())) if apart.exists() else set()
                with LOCK:
                    state = s.state()
                self.reply({"chars": [[r[0], "n" if r[0] in added else "p" if r[0] in s.printed else r[1], r[3], int(r[0] in apart)] for r in s.index()],
                            "fonts": fonts, **state, "progress": s.read("progress.json", {}),
                            "file": str(s.out / "marks.json")})
            elif path == "/state":
                with LOCK:
                    self.reply(s.state())
            elif path in self.server.fonts:
                self.reply(self.server.fonts[path].read_bytes(), "font/ttf", cache="max-age=86400")
            else:
                self.reply({"error": "not found"}, code=404)
        except (OSError, ValueError) as e:
            self.reply({"error": str(e)}, code=500)

    def do_POST(self):
        s = self.server.store
        try:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if not self.local() or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply({"error": "local use only"}, code=403)
            d = json.loads(body)
            if self.path == "/strokes":
                with LOCK:
                    self.reply({c: s.drawing(c) for c in d})
            elif self.path == "/save":
                s.save(d)
                self.reply({})
            elif self.path == "/progress":
                with LOCK:
                    write(s.out / "progress.json", json.dumps(d, ensure_ascii=False) + "\n")
                self.reply({})
            else:
                self.reply({"error": "not found"}, code=404)
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.reply({"error": f"{type(e).__name__}: {e}"}, code=500)


def prepare(out, refs, kaiti):
    from fontTools.ttLib import TTCollection, TTFont

    out.mkdir(parents=True, exist_ok=True)
    chars = {r[0] for r in json.loads((ROOT / "build/partgen/explorer/index.json").read_text())["chars"]}
    ukai = TTCollection(refs / "usr/share/fonts/truetype/arphic/ukai.ttc").fonts[0]
    ukai.save(out / "ukai.ttf")                             # a browser cannot load a .ttc
    have = {"ukai": ukai.getBestCmap(), "song": TTFont(refs / "BabelStoneHan.ttf").getBestCmap()}
    have["kaiti"] = {c for f in TTCollection(kaiti).fonts if "SC" in f["name"].getDebugName(1) for c in f.getBestCmap()} if kaiti else {}
    fonts = {c: next((k for k in ("kaiti", "ukai", "song") if ord(c) in have[k]), "") for c in chars}
    write(out / "fonts.json", json.dumps({c: k for c, k in fonts.items() if k != "kaiti"}, ensure_ascii=False))
    print({k: list(fonts.values()).count(k) for k in ("kaiti", "ukai", "song", "")})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8097)
    ap.add_argument("--data", type=Path, default=ROOT / "build/partgen/explorer")
    ap.add_argument("--out", type=Path, default=DICT / "work/stroke-marks")
    ap.add_argument("--references", type=Path, default=DICT / "work/coverage")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--kaiti", type=Path, help="the system's Kaiti.ttc, only read for which characters it has")
    args = ap.parse_args()
    if args.prepare:
        return prepare(args.out, args.references, args.kaiti)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.store = Store(args.data, args.out, DICT / "pipeline/strokes")
    server.fonts = {"/ukai.ttf": args.out / "ukai.ttf", "/song.ttf": args.references / "BabelStoneHan.ttf",
                    "/tw.ttf": args.references / "twkai/TW-Kai.ttf", "/twb.ttf": args.references / "twkai/TW-Kai-Ext-B.ttf",
                    "/twg.ttf": args.references / "twkai/TW-Kai-Ext-G.ttf"}
    print(f"http://127.0.0.1:{args.port}  marks: {args.out / 'marks.json'}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
