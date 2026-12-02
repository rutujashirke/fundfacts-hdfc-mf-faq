"""CLI — every RAG stage can be run and inspected on its own.

python -m fundfacts check            # P0: allow-list + snapshots
python -m fundfacts load [--live]    # P1: loading
python -m fundfacts chunk            # P2: chunking
python -m fundfacts embed            # P3: embedding
python -m fundfacts build            # P1-P3 in order
python -m fundfacts ask "question" [--debug]
"""
from __future__ import annotations

import argparse
import json
import sys

from . import chunk, config, embed, load
from .sources import SourceNotAllowed, assert_allowed, load_sources


def check() -> int:
    srcs = load_sources()
    missing = [s.snapshot for s in srcs if not (config.RAW_DIR / s.snapshot).exists()]
    print(f"{len(srcs)} allow-listed sources; tiers: "
          + ", ".join(f"{t}={sum(s.tier == t for s in srcs)}" for t in ("T1", "T2", "T3")))
    for s in srcs:
        print(f"  [{s.tier}] {s.id:28} {s.url}")
    try:
        assert_allowed("https://example.com/not-in-list")
        print("ERROR: allow-list accepted an unknown URL")
        return 1
    except SourceNotAllowed:
        print("allow-list check: unknown URL rejected ✔")
    if missing:
        print("missing snapshots:", missing)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fundfacts")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    lp = sub.add_parser("load")
    lp.add_argument("--live", action="store_true")
    sub.add_parser("chunk")
    sub.add_parser("embed")
    sub.add_parser("build")
    ap = sub.add_parser("ask")
    ap.add_argument("question")
    ap.add_argument("--debug", action="store_true")
    a = p.parse_args(argv)

    if a.cmd == "check":
        return check()
    if a.cmd == "load":
        print(load.run(live=a.live))
    elif a.cmd == "chunk":
        print(chunk.run())
    elif a.cmd == "embed":
        print(embed.run())
    elif a.cmd == "build":
        print(load.run()); print(chunk.run()); print(embed.run())
    elif a.cmd == "ask":
        from .assistant import ask

        ans = ask(a.question)
        print(ans.as_markdown())
        if a.debug:
            print("\n--- debug ---")
            print(json.dumps({"kind": ans.kind, "route": ans.route, **ans.debug}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
