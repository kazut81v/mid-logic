#!/usr/bin/env python3
"""Test suite for the japanese-output-hygiene scripts.

Run after ANY edit; all cases must PASS:

    python3 test_mech_check.py

Covers: clean Japanese (0 findings), hangul, simplified blacklist,
non-JIS CJK via codec test, shared-form invisibility (declared limit),
vendored table warning tier + priority order (shared > curated > codec >
table), CN function words (strong / weak + compound guard, context
exceptions, env pack 数据・机构・过程・本次・套件), quote downgrade, cn punctuation,
foreign scripts (greek exempt), latin-in-katakana adjacency + hangul-line
rule, acronym exemption, all-caps warning, URL/link blanking, whitelist
filtering (all categories), verdict unit tests, fence skipping incl.
prose-after-closed-fence regression, inline code, merge/column semantics,
and CLI/subprocess behaviour of all four scripts (run from a foreign cwd
to prove __file__-relative resolution).
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mech_check as mc  # noqa: E402
from apply_fixes import parse_table  # noqa: E402

PASS = FAIL = 0


def ok(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print(f"FAIL {name}: {detail}")


def check(name, text, expect_n=None, expect_cats=None, skip_fences=True):
    f = mc.scan(text, skip_fences=skip_fences)
    cats = [x["category"] for x in f]
    good = True
    if expect_n is not None and len(f) != expect_n:
        good = False
    if expect_cats is not None:
        for c in expect_cats:
            if c not in cats:
                good = False
    ok(name, good, f"got {[(x['category'], x['match']) for x in f]}")


def run(script, *args, cwd=None):
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                          capture_output=True, text=True, cwd=cwd)


# ---------------------------------------------------------------- build-time
ok("shared-form/blacklist disjoint", not (mc.SIMPLIFIED & mc.SHARED_FORMS),
   str(sorted(mc.SIMPLIFIED & mc.SHARED_FORMS)))
ok("blacklist non-trivial", len(mc.SIMPLIFIED) > 200, str(len(mc.SIMPLIFIED)))
ok("table file loads", len(mc.table_chars()) > 2000, str(len(mc.table_chars())))
ok("word lists disjoint",
   not ((set(mc.CN_WORDS_STRONG) | set(mc.CN_WORDS_EXTRA_STRONG)) &
        (set(mc.CN_WORDS_WEAK) | set(mc.CN_WORDS_EXTRA_WEAK))))
ok("env pack present", {"数据", "机构", "过程"} <= mc._STRONG_SET,
   str(sorted(mc._STRONG_SET)))

# ------------------------------------------------------------ clean (1-11)
check("clean hiragana", "すももももももものうち", expect_n=0)
check("clean katakana", "カタカナのテストです", expect_n=0)
check("clean dates/numbers", "2026年12月17日に記録した", expect_n=0)
check("clean punctuation", "、。「」『』（）！？・～", expect_n=0)
check("clean shared forms", "条件集会体万数・据号谷机", expect_n=0)
check("clean shared 滞 (2026-12-17 reclass)", "滞留も停滞も正常な日本語", expect_n=0)
check("clean living-glyph reclass (2026-12-17 audit)",
      "混乱も争いも接触も淘汰も長寿も凉しいも湿度も炉端も小麦も欧洲も涅槃も涌くも淹れるも楼閣も浩二も平気だ",
      expect_n=0)
check("clean JIS traditional", "龍國の文字", expect_n=0)
check("clean spaced english", "日本語 と English です", expect_n=0)
check("clean acronyms in kana", "AIとGPTとDockerで動かす", expect_n=0)
check("clean markdown prose", "# 見出し\n\n本文の**強調**と`インライン`は別問題。", expect_n=0)
check("empty input", "", expect_n=0)
check("whitespace only", "   \n\n\t ", expect_n=0)

# ------------------------------------------------------------------ hangul
check("hangul single", "테", expect_cats=["hangul"])
f = mc.scan("한글")
ok("hangul run merges into one finding", len(f) == 1 and f[0]["match"] == "한글",
   str(f))
check("hangul mid-sentence", "テスト 한글 テスト", expect_cats=["hangul"])
check("hangul with latin mix", "한국 realtime", expect_cats=["hangul"])

# -------------------------------------------------------------- simplified
for word in ["时间", "处理", "实现", "说明", "卫兵", "试", "无", "对"]:
    check(f"simplified {word}", word, expect_cats=["simplified"])

# ---------------------------------------------------- CN function words
check("strong word fires", "这个是テストです。", expect_cats=["cn-word"])
f = mc.scan("这个是テストです。")
ok("cn-word is error severity, exact match",
   len(f) == 1 and f[0]["match"] == "这个" and f[0]["severity"] == "error",
   str(f))
check("weak word alone fires", "可以", expect_cats=["cn-word-weak"])
check("weak compound guard skips",
      "許可以外と適正在庫と研究所以外", expect_n=0)
check("context exceptions masked",
      "刹那と具体的目的と呢喃と是非", expect_n=0)
f = mc.scan("数据点の件数")
ok("env-pack word strong + chars suppressed",
   len(f) == 1 and f[0]["match"] == "数据" and f[0]["severity"] == "error",
   str(f))
check("env-pack 机构 fires", "机构", expect_cats=["cn-word"])
check("env-pack 过程 fires", "过程", expect_cats=["cn-word"])
check("env-pack 本次 fires", "本次の件数", expect_cats=["cn-word"])
check("env-pack 套件 fires", "テスト套件と検査一式", expect_cats=["cn-word"])
f = mc.scan("这个过程")
ok("word span suppresses char double-count",
   len(f) == 1 and f[0]["category"] == "cn-word", str(f))

# --------------------------------------------------------------- non-JIS CJK
check("non-jis via codec", "赘", expect_cats=["non-jis-cjk"])
check("non-jis ext-B", "\U00020000", expect_cats=["non-jis-cjk"])
mc.scan("実時間の記録")  # mixed sentence must not crash

# ------------------------------------- vendored table & priority order
f = mc.scan("分离")
ok("table-only char = simplified/warning",
   len(f) == 1 and f[0]["category"] == "simplified" and
   f[0]["severity"] == "warning" and f[0]["match"] == "离", str(f))
f = mc.scan("时")
ok("curated beats table for shared members",
   len(f) == 1 and f[0]["severity"] == "error", str(f))
ok("--no-table isolates the layer", len(mc.scan("分离", use_table=False)) == 0)
f = mc.scan("过")
ok("non-JIS table char stays non-jis-cjk error",
   len(f) == 1 and f[0]["category"] == "non-jis-cjk" and
   f[0]["severity"] == "error", str(f))
check("shared overrides table (凉)", "凉しい", expect_n=0)

# --------------------------------------------- latin adjacency & exemptions
check("latin left of kana", "タrealtime", expect_cats=["latin-in-katakana"])
check("latin right of kana", "realtimeタ", expect_cats=["latin-in-katakana"])
check("latin after hiragana", "ひらがなword", expect_cats=["latin-in-katakana"])
check("latin mid-sentence", "リアルタイムrealtime処理",
      expect_cats=["latin-in-katakana"])
check("acronym after kana passes", "日本語とEnglishです", expect_n=0)
check("caps short passes", "CPU性能", expect_n=0)
check("all-caps 4+ flagged", "タURING・テスト", expect_cats=["latin-caps"])
check("all-caps GPTX flagged", "タGPTX・テスト", expect_cats=["latin-caps"])
f = mc.scan("タJSON")
ok("whitelist drops json", len(mc.apply_whitelist(f, ["json"])) == 0, str(f))
ok("whitelist keeps others",
   len(mc.apply_whitelist(mc.scan("タrealtime"), ["json"])) == 1)

# ----------------------------------- quotes / punct / foreign scripts
f = mc.scan("「时间」は引用である。")
ok("quoted finding downgraded to warning",
   bool(f) and all(x["severity"] == "warning" and x["quoted"] for x in f),
   str(f))
ok("verdict WARN on quoted-only", mc.verdict(f) == "WARN", str(f))
f = mc.scan("时间是日本語だ")
ok("unquoted control stays error",
   bool(f) and f[0]["severity"] == "error" and not f[0]["quoted"], str(f))
check("cn comma flagged", "本文，テスト。", expect_cats=["cn-punct"])
f = mc.scan("本文，，テスト。")
ok("adjacent cn-punct merges", len(f) == 1 and f[0]["match"] == "，，", str(f))
check("fullwidth semicolon passes (langguard exclusion)",
      "本文；テスト。", expect_n=0)
check("cyrillic fires", "Тестです", expect_cats=["foreign-script"])
f = mc.scan("привет")
ok("foreign run is one error finding",
   len(f) == 1 and f[0]["match"] == "привет" and f[0]["severity"] == "error",
   str(f))
check("thai fires", "สวัสดี", expect_cats=["foreign-script"])
check("greek exempt (declared limit)", "αとβの値", expect_n=0)
check("script inside inline code skipped", "コード `привет` ここ", expect_n=0)

# ------------------------------------------------------------------ fences
check("fence content skipped",
      "本文\n```\ncode 测试 here\n```\n後続の本文", expect_n=0)
f = mc.scan("```\n测试\n```\n後続测试")
ok("prose after closed fence IS scanned (regression)",
   any(x["line"] == 4 for x in f), str(f))
check("two blocks both skipped",
      "前文\n```a\n测试\n```\n中間\n~~~b\n测试\n~~~\n後続", expect_n=0)
check("unclosed fence skips rest",
      "前文\n```\n测试\n测试\n测试", expect_n=0)
check("no-skip-fences scans inside",
      "```\n测试\n```", expect_cats=["simplified"], skip_fences=False)

# -------------------------------------------------------------- inline code
check("inline code skipped", "コード `测试` ここ", expect_n=0)
check("inline code scanned when off", "コード `测试` ここ",
      expect_cats=["simplified"], skip_fences=False)

# ------------------------------------------------- merge / columns / fields
f = mc.scan("测试测试")
ok("adjacent same-category merges", len(f) == 1, str(f))
ok("merged end_column spans full match",
   f and f[0]["end_column"] - f[0]["column"] == len(f[0]["match"]), str(f))
f = mc.scan("タURING测试")
ok("different categories do not merge", len(f) == 2, str(f))
fields_ok = all({"line", "column", "end_column", "category", "severity",
                 "quoted", "match", "excerpt"} <= set(x) for x in f)
ok("all fields present", fields_ok)
f = mc.scan("一行目\n二行目测试\n三行目한글")
ok("multi-line line numbers correct",
   any(x["line"] == 2 for x in f) and any(x["line"] == 3 for x in f), str(f))
ok("severity levels set",
   all(x["severity"] in ("error", "warning") for x in f))

# --------------------------------------------------- verdict / URL blanking
ok("verdict PASS on empty", mc.verdict([]) == "PASS")
ok("verdict WARN on warnings only",
   mc.verdict([{"severity": "warning"}]) == "WARN")
ok("verdict FAIL with any error",
   mc.verdict([{"severity": "warning"}, {"severity": "error"}]) == "FAIL")
check("url beside particle clean", "サイトをhttps://example.com/xで開く",
      expect_n=0)
check("markdown link target blanked", "詳細[ここ](Memory/x.md)を参照",
      expect_n=0)
check("latin still flagged away from urls",
      "タrealtimeと https://x.com を見る", expect_cats=["latin-in-katakana"])

# ------------------------------------------------------------------- CLI
with tempfile.TemporaryDirectory() as td:
    foreign = os.path.join(td, "elsewhere")
    os.makedirs(foreign, exist_ok=True)

    clean_p = os.path.join(td, "clean.txt")
    dirty_p = os.path.join(td, "dirty.txt")
    open(clean_p, "w", encoding="utf-8").write("日本語はきれいである。\n")
    open(dirty_p, "w", encoding="utf-8").write(
        "実時間の記録と时间の処理、タURINGと테스트。\n")

    r = run("mech_check.py", clean_p, cwd=foreign)
    ok("cli clean exit 0", r.returncode == 0, r.stdout + r.stderr)
    ok("cli prints (clean)", "(clean)" in r.stdout, r.stdout)

    r = run("mech_check.py", dirty_p, cwd=foreign)
    ok("cli dirty exit 1", r.returncode == 1, r.stdout + r.stderr)
    ok("cli text format has line:col",
       bool(re.search(r"\d+:\d+-\d+ \[", r.stdout)), r.stdout)

    r = run("mech_check.py", os.path.join(td, "missing.txt"))
    ok("cli missing file exit 2", r.returncode == 2, r.stdout + r.stderr)

    r = run("mech_check.py", dirty_p, "--json", cwd=foreign)
    arr = json.loads(r.stdout)
    ok("--json top-level array", isinstance(arr, list) and len(arr) > 0)

    r = subprocess.run([sys.executable, os.path.join(HERE, "mech_check.py"),
                        "-", "--json"], input="时间\n", capture_output=True,
                       text=True, cwd=foreign)
    ok("stdin mode works", r.returncode == 1 and
       json.loads(r.stdout)[0]["category"] == "simplified",
       r.stdout + r.stderr)

    r = run("scan_runs.py", dirty_p, cwd=foreign)
    ok("scan_runs lists spans", "L1:" in r.stdout and "时间" in r.stdout,
       r.stdout + r.stderr)
    ok("scan_runs rc 0 on findings", r.returncode == 0, str(r.returncode))

    r = run("scan_runs.py", clean_p, cwd=foreign)
    ok("scan_runs clean output", "(no findings)" in r.stdout and
       r.returncode == 0, r.stdout)

    r = run("scan_runs.py")
    ok("scan_runs usage exit 2", r.returncode == 2)

    table_p = os.path.join(td, "fixes.tsv")
    open(table_p, "w", encoding="utf-8").write(
        "# comment line\n时间\t時間\n处理\t処理\nrealtime\tリアルタイム\n"
        "absent_key\tabsent_val\n")
    fixed_p = os.path.join(td, "fixed.txt")
    open(fixed_p, "w", encoding="utf-8").write("时间の処理とrealtime。\n")
    tbl = parse_table(table_p)
    ok("table parses comments+tabs", tbl is not None and len(tbl) == 4,
       str(tbl))
    r = run("apply_fixes.py", fixed_p, table_p, "--out", fixed_p, cwd=foreign)
    ok("apply_fixes cleans text", r.returncode == 0 and
       "--- post-check: clean ---" in r.stdout, r.stdout + r.stderr)
    body = open(fixed_p, encoding="utf-8").read()
    ok("apply_fixes wrote replacements",
       "時間の処理" in body and "リアルタイム" in body, body)
    ok("apply_fixes reports residue", "absent_key" in r.stdout, r.stdout)

    # longest-first ordering: with overlapping keys, the longer one applies
    # first regardless of file order (shorter key listed first on purpose).
    lt_p = os.path.join(td, "lt.txt")
    open(lt_p, "w", encoding="utf-8").write("白人与人口\n")
    open(os.path.join(td, "lt.tsv"), "w", encoding="utf-8").write(
        "人\t人\n白人\t白人\n")
    r = run("apply_fixes.py", lt_p, os.path.join(td, "lt.tsv"), cwd=foreign)
    ok("longest key applies first",
       "applied: 白人" in r.stdout and "applied: 人" in r.stdout and
       r.stdout.index("applied: 白人") < r.stdout.index("applied: 人"),
       r.stdout)

    # --- copilot-review fixes (2026-12-18) ---------------------------
    # empty-key guard: a "→val" line must be skipped, not splattered.
    ek_p = os.path.join(td, "emptykey.tsv")
    open(ek_p, "w", encoding="utf-8").write("→splatter\n时间\t時間\n")
    tbl_ek = parse_table(ek_p)
    ok("empty table key skipped", tbl_ek == [("时间", "時間")], str(tbl_ek))
    ek_t = os.path.join(td, "emptykey.txt")
    open(ek_t, "w", encoding="utf-8").write("时间\n")
    r = run("apply_fixes.py", ek_t, ek_p, "--out", ek_t, cwd=foreign)
    ok("empty key no splatter",
       r.returncode == 0 and open(ek_t, encoding="utf-8").read() == "時間\n",
       r.stdout + r.stderr)

    # decode error -> exit 2 with a message, not a traceback.
    bad_p = os.path.join(td, "bad.txt")
    open(bad_p, "wb").write(b"\xff\xfe not utf-8")
    r = run("apply_fixes.py", bad_p, table_p, cwd=foreign)
    ok("decode error exits 2",
       r.returncode == 2 and "decode" in r.stderr.lower(),
       r.stdout + r.stderr)

    # scan_runs: a non-CJK finding must span its own match, not the
    # adjacent CJK run (which would be a useless replacement key).
    sr_p = os.path.join(td, "sr.txt")
    open(sr_p, "w", encoding="utf-8").write("リアルタイムrealtime処理\n")
    r = run("scan_runs.py", sr_p, cwd=foreign)
    ok("scan_runs latin span = match", "\trealtime" in r.stdout, r.stdout)

    # 凭 is JIS-legal and on the shared-exclusion list: must pass silently.
    ok("shared JIS 凭 passes", mc.scan("凭") == [], str(mc.scan("凭")))

    lr_p = os.path.join(td, "latin.txt")
    open(lr_p, "w", encoding="utf-8").write(
        "リアルタイムrealtime処理\n```\nfenced Docker run\n```\n")
    r = run("latin_runs.py", lr_p, cwd=foreign)
    ok("latin_runs lists runs", "realtime" in r.stdout, r.stdout + r.stderr)
    ok("latin_runs excludes fences", "Docker" not in r.stdout, r.stdout)
    ok("latin_runs rc 0", r.returncode == 0)

    warn_p = os.path.join(td, "warn.txt")
    open(warn_p, "w", encoding="utf-8").write("本文，テスト。\n")
    r = run("mech_check.py", warn_p, cwd=foreign)
    ok("cli warn exit 0 by default", r.returncode == 0, r.stdout + r.stderr)
    ok("cli prints verdict WARN", "verdict: WARN" in r.stdout, r.stdout)
    r = run("mech_check.py", warn_p, "--strict", cwd=foreign)
    ok("--strict blocks on warnings", r.returncode == 1, r.stdout + r.stderr)

    r = run("mech_check.py", clean_p, cwd=foreign)
    ok("cli clean prints verdict PASS", "verdict: PASS" in r.stdout, r.stdout)
    r = run("mech_check.py", dirty_p, cwd=foreign)
    ok("cli dirty prints verdict FAIL", "verdict: FAIL" in r.stdout, r.stdout)

    q_p = os.path.join(td, "quoted.txt")
    open(q_p, "w", encoding="utf-8").write("「时间」は引用。\n")
    r = run("mech_check.py", q_p, "--json", cwd=foreign)
    arr = json.loads(r.stdout)
    ok("json findings carry quoted key",
       bool(arr) and all("quoted" in x for x in arr) and arr[0]["quoted"],
       str(arr))
    ok("quoted-only exits 0",
       run("mech_check.py", q_p, cwd=foreign).returncode == 0)

    words_p = os.path.join(td, "words.txt")
    open(words_p, "w", encoding="utf-8").write("这个是テストです。\n")
    r = run("scan_runs.py", words_p, cwd=foreign)
    ok("scan_runs lists cn-word spans", "这个" in r.stdout,
       r.stdout + r.stderr)

    wfix_p = os.path.join(td, "wfix.txt")
    open(wfix_p, "w", encoding="utf-8").write("这个是テストです。\n")
    open(os.path.join(td, "w.tsv"), "w", encoding="utf-8").write(
        "这个\tこの\n")
    r = run("apply_fixes.py", wfix_p, os.path.join(td, "w.tsv"), cwd=foreign)
    ok("apply_fixes post-check json-based clean",
       r.returncode == 0 and "--- post-check: clean ---" in r.stdout,
       r.stdout + r.stderr)

print(f"\n{PASS + FAIL} cases: {PASS} PASS, {FAIL} FAIL")
sys.exit(0 if FAIL == 0 else 1)
