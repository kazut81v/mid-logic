#!/usr/bin/env python3
"""scan_runs.py — flags → maximal CJK runs containing findings.

Feeds the fix loop: replacement keys are built from THIS output, never
from recalled words. Runs mech_check.py --json on the target file,
expands each finding to the maximal contiguous span of CJK ideographs
around it, merges overlaps, and prints one candidate per line:

    L{line}:{start}-{end}\t{span}

mech_check.py is resolved relative to this file's __file__ directory and
rc 2 aborts here too, so a wrong path can never look clean. The CJK range
test is imported from mech_check (not copied), so the two cannot drift.

Exit codes: 0 success (findings listed or "(no findings)") / 2 usage|IO.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MECH = os.path.join(HERE, "mech_check.py")
sys.path.insert(0, HERE)
import mech_check as mc  # noqa: E402


def main():
    if len(sys.argv) != 2:
        print("usage: scan_runs.py TEXT_FILE", file=sys.stderr)
        return 2
    path = sys.argv[1]
    proc = subprocess.run([sys.executable, MECH, path, "--json"],
                          capture_output=True, text=True)
    if proc.returncode == 2:
        print(proc.stderr.strip() or "mech_check usage/io error",
              file=sys.stderr)
        return 2
    findings = json.loads(proc.stdout) if proc.stdout.strip() else []
    if not findings:
        print("(no findings)")
        return 0

    try:
        text = open(path, encoding="utf-8").read().replace("\r\n", "\n")
    except OSError as exc:
        print(f"io error: {exc}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as exc:
        print(f"decode error: {exc}", file=sys.stderr)
        return 2
    lines = text.split("\n")

    spans = []
    for f in findings:
        ln_i = f["line"] - 1
        if not (0 <= ln_i < len(lines)):
            continue
        line = lines[ln_i]
        pos = max(0, min(len(line), f["column"] - 1))
        lead = line[pos] if pos < len(line) else ""
        if lead and not mc.is_cjk(lead):
            # Non-CJK finding (latin/punctuation/hangul): span the finding's
            # own match — end_column is exclusive 1-based. Expanding an
            # adjacent CJK run would produce a useless replacement key.
            s = pos
            e = max(s + 1, min(len(line), f["end_column"] - 1))
        else:
            s = e = pos
            while s > 0 and mc.is_cjk(line[s - 1]):
                s -= 1
            while e < len(line) and mc.is_cjk(line[e]):
                e += 1
        spans.append((f["line"], s, e))

    spans.sort()
    merged = []
    for ln, s, e in spans:
        if merged and merged[-1][0] == ln and s <= merged[-1][2]:
            merged[-1] = (ln, merged[-1][1], max(merged[-1][2], e))
        else:
            merged.append((ln, s, e))

    for ln, s, e in merged:
        print(f"L{ln}:{s + 1}-{e}\t{lines[ln - 1][s:e]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
