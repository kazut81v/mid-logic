#!/usr/bin/env python3
"""apply_fixes.py — longest-first table replacement + recheck + residue report.

usage: apply_fixes.py TEXT_FILE TABLE_FILE [--out OUT_FILE]

TABLE_FILE: one mapping per line — "key<TTAB>replacement",
"key→replacement", or "key replacement". Blank lines and #-comments are
ignored. Keys apply longest-first so a short key can never break a
longer word. Prints each applied mapping with its count, then re-runs
mech_check.py on the result and prints post-fix findings plus any table
keys that matched nothing (residue to review by hand).

Semantic fixes (typos, proper nouns, register) are NOT table work —
edit the text directly and re-run the checker.

Exit codes: 0 result clean / 1 findings remain / 2 usage|IO error.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MECH = os.path.join(HERE, "mech_check.py")


def parse_table(path):
    pairs = []
    try:
        raw_lines = open(path, encoding="utf-8").read().splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"table read error: {exc}", file=sys.stderr)
        return None
    for raw in raw_lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "\t" in line:
            key, repl = line.split("\t", 1)
        elif "→" in line:
            key, repl = line.split("→", 1)
        else:
            parts = line.split(None, 1)
            if len(parts) != 2:
                print(f"bad table line: {raw!r}", file=sys.stderr)
                return None
            key, repl = parts
        k, v = key.strip(), repl.strip()
        if not k:
            # A line with an empty key (e.g. "→val") would run
            # text.replace("", v) and splatter the value through the whole
            # text; skip it loudly instead.
            print(f"empty table key, skipped: {raw!r}", file=sys.stderr)
            continue
        pairs.append((k, v))
    return pairs


def main(argv=None):
    args = [a for a in (argv or sys.argv[1:]) ]
    out_path = None
    if "--out" in args:
        i = args.index("--out")
        if i + 1 >= len(args):
            print("--out needs a value", file=sys.stderr)
            return 2
        out_path = args[i + 1]
        del args[i:i + 2]
    if len(args) != 2:
        print("usage: apply_fixes.py TEXT_FILE TABLE_FILE [--out OUT_FILE]",
              file=sys.stderr)
        return 2
    text_file, table_file = args

    try:
        text = open(text_file, encoding="utf-8").read()
    except OSError as exc:
        print(f"io error: {exc}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as exc:
        print(f"decode error: {exc}", file=sys.stderr)
        return 2
    pairs = parse_table(table_file)
    if pairs is None:
        return 2

    applied, unused = [], []
    for key, repl in sorted(pairs, key=lambda p: -len(p[0])):
        n = text.count(key)
        if n:
            text = text.replace(key, repl)
            applied.append((key, repl, n))
        else:
            unused.append(key)

    dest = out_path or text_file
    try:
        with open(dest, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    except OSError as exc:
        print(f"io error: {exc}", file=sys.stderr)
        return 2

    for key, repl, n in applied:
        print(f"applied: {key} → {repl} ×{n}")
    if not applied:
        print("(nothing applied)")
    for key in unused:
        print(f"residue (no match): {key}")

    # Post-check via --json: mech_check's human output now always ends with a
    # verdict line, so the old `stdout != "(clean)"` comparison would misfire.
    proc = subprocess.run([sys.executable, MECH, dest, "--json"],
                          capture_output=True, text=True)
    if proc.returncode == 2:
        print(proc.stderr.strip() or "mech_check usage/io error",
              file=sys.stderr)
        return 2
    post = json.loads(proc.stdout) if proc.stdout.strip() else []
    if post:
        print("--- post-fix findings ---")
        for f in post:
            print(f"{f['line']}:{f['column']}-{f['end_column']} "
                  f"[{f['category']}/{f['severity']}] {f['match']!r}")
        return 1
    print("--- post-check: clean ---")
    return 0


if __name__ == "__main__":
    sys.exit(main())
