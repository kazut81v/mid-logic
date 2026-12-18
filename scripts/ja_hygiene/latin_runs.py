#!/usr/bin/env python3
"""latin_runs.py — compact Latin-run listing for the blind-spot pass.

Lists every Latin run with line/column context, excluding fence blocks
and inline code (same rules as mech_check's default). One run per line:

    L{line}:{start}-{end}\t{run}\t|…context…|

Prefer this over a wide grep when checking stray-Latin blind spots in
Japanese text. Imports mech_check for the shared line-map logic, so the
two can never drift apart.

Exit codes: 0 success / 2 usage|IO error.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mech_check as mc  # noqa: E402


def main():
    if len(sys.argv) != 2:
        print("usage: latin_runs.py TEXT_FILE", file=sys.stderr)
        return 2
    path = sys.argv[1]
    try:
        text = open(path, encoding="utf-8").read()
    except OSError as exc:
        print(f"io error: {exc}", file=sys.stderr)
        return 2

    count = 0
    for line_no, ln, spans in mc.visible_lines(text, skip_fences=True):
        for m in mc._LATIN_RE.finditer(ln):
            s, e = m.start(), m.end()
            if any(a <= s < b for a, b in spans):
                continue
            lo = max(0, s - 12)
            hi = min(len(ln), e + 12)
            ctx = ("…" if lo > 0 else "") + ln[lo:s] + \
                  f"**{ln[s:e]}**" + ln[e:hi] + ("…" if hi < len(ln) else "")
            print(f"L{line_no}:{s + 1}-{e}\t{m.group(0)}\t|{ctx}|")
            count += 1
    if not count:
        print("(no Latin runs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
