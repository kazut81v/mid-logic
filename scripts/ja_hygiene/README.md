# ja_hygiene — Japanese output hygiene checker

Deterministic lint for Japanese text produced by LLMs. Catches simplified-Chinese
glyph contamination, Chinese function words, fullwidth Chinese punctuation,
stray Latin/Cyrillic/Thai runs, and Hangul inside Japanese prose.

Imported from the Hermes agent skill `japanese-output-hygiene` (v1.3.0).
Python 3.8+, stdlib only. The vendored character table comes from
[tenhkspark/langguard](https://github.com/tenhkspark/langguard) (MIT; derived
from OpenCC STCharacters, Apache-2.0) — see the header of
`data/simplified_only.txt`.

## Files

| File | Role |
|---|---|
| `mech_check.py` | Main checker: findings + final `verdict: PASS\|WARN\|FAIL` line. Flags: `--json`, `--strict`, `--no-skip-fences`, `--no-table`, `--whitelist TERMS` |
| `scan_runs.py` | Expands findings into maximal CJK spans (`L{line}:{start}-{end}<TAB>{span}`). Replacement keys come from this output, never from memorized words |
| `apply_fixes.py` | Longest-first table replacement + post-check re-run + residue report |
| `latin_runs.py` | Advisory listing of Latin runs with surrounding context |
| `test_mech_check.py` | Regression suite — 115 cases; rerun after any edit |
| `data/simplified_only.txt` | Vendored simplified-only character table (~2,420 chars) |

## Usage

```console
python3 mech_check.py notes.md                   # human-readable, verdict last
python3 mech_check.py notes.md --json            # machine-readable findings
python3 scan_runs.py notes.md                    # span list for a fix table
python3 apply_fixes.py in.md table.txt --out out.md   # apply fixes + post-check
python3 test_mech_check.py                      # expect: 120 PASS, 0 FAIL
```

Table format (`apply_fixes.py`): one mapping per line — `key<TAB>replacement`,
`key→replacement`, or `key replacement`. `#` comments and blank lines ignored.
Keys apply longest-first so a short key can never break a longer word.

## Semantics

Severity tiers: `error` = certain contamination; `warning` = plausible but
legitimate (quoted text in 「」『』, vendored-table chars that are JIS-legal,
caps acronyms). Detection priority: SHARED_FORMS (intentional) > curated
simplified list (error) > non-JIS codec failures (error) > vendored table
(warning), plus CN function words (strong/weak lists + env pack), the
punctuation `，`, foreign-script runs, quote-aware downgrades, and
URL/link-target blanking. Fenced code blocks and inline code are skipped by
default.

Exit codes: 0 clean/warn · 1 findings (warnings also fail under `--strict`) ·
2 usage/IO error.
