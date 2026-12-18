#!/usr/bin/env python3
"""Deterministic Japanese output checker — lint for Japanese text.

Detects non-Japanese contamination locally, without an LLM, so a
minimal-diff fix loop can converge deterministically. Python 3.8+, stdlib only.

Detection layers
----------------
- Hangul: codepoint ranges; exact, no false positives.                hangul/error
- CJK ideographs, priority order:
    SHARED_FORMS first — invisible by design, overrides everything;
    curated SIMPLIFIED blacklist;                                      simplified/error
    euc_jisx0213 codec test (= outside JIS X 0208/0212/0213);          non-jis-cjk/error
    vendored langguard table (data/simplified_only.txt) for JIS-passing
    CN-flavored glyphs the codec cannot see (离・众・两...).           simplified/warning
- CN function words, longest-first with no overlap:                    cn-word/error
    strong list + env pack (数据・机构・过程 — units whose every glyph is
    JIS-legal yet whose usage is CN); weak list with a compound guard
    (kanji on both sides -> skip: 許可以外, 研究所, 適正在庫);         cn-word-weak/warning
    context exceptions masked first (刹那・是非・目的・具体的・呢喃,
    場所以/所以上).
- Quoted spans 「」『』: findings inside drop error -> warning and carry
  "quoted": true — quotes are evidence, not contamination.
- CN punctuation ， (； is excluded: technical Japanese uses it):       cn-punct/warning
- Foreign scripts: Cyrillic/Thai/Hebrew/Arabic/Devanagari runs.        foreign-script/error
  Greek is NOT flagged: scientific notation (α0.25) is native usage —
  a declared limit, like SHARED_FORMS.
- Latin adjacent to kana: flagged unless an uppercase-initial acronym
  (AI/GPT/Docker pass) or whitelisted; all-caps runs of 4+ chars are
  flagged even when uppercase-initial (タURING → latin-caps warning).
  latin-in-katakana/error, latin-caps/warning

URLs (https://...) and markdown link targets (](...)) are blanked before
scanning, so a URL beside a particle is no longer a Latin finding.

Verdict (final line of human output): FAIL if any error remains, WARN if
only warnings remain, PASS otherwise. Exit codes: 0 = PASS or WARN /
1 = FAIL / 2 = usage|IO|decode. --strict makes warnings block too.
--json emits the top-level ARRAY as before; every finding gains the
additive "quoted" key. Columns are 1-based and end_column is exclusive,
so end_column - column == len(match). Fence blocks and inline code are
skipped by default; --no-skip-fences scans them; --no-table disables the
vendored table layer.

Helpers (scan_runs.py, apply_fixes.py, latin_runs.py) resolve this file
from their own __file__ directory and abort on rc 2, so a wrong path can
never masquerade as clean.

Attribution: CN word lists, quote/punct handling and the simplified table
are adapted from langguard v0.4.2 by tenhkspark (MIT); the table derives
from OpenCC STCharacters (Apache-2.0), jōyō and common Japanese non-jōyō
excluded. Env-pack words come from this profile's leak history — the
2026-12-18 report slipped 数据点/机构/过程 past every character-level
layer because all their glyphs are JIS-legal.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_TABLE_PATH = os.path.join(HERE, "data", "simplified_only.txt")

# Curated simplified-only glyphs whose Japanese counterparts differ.
# Shared forms and JIS-valid Japanese glyphs are deliberately excluded;
# test_mech_check.py asserts this at build time.
SIMPLIFIED = set(
    "办为丽举乐习书买亏亚亲亿仅仑儿边练达违丛东丝尔归录层岁"
    "岛岭凤凯击枪枫标树样档欢歼殡毡泪满滤滨洁渐渔溃滚灭灵"
    "烧焕热畅疗疯皱盘盖睁眨确碍秆竞简类紧纠纸级纯纳纵纷线组细"
    "织终绍经统续缩罗罚罢职联聪肃肠肤肿胁脉脑脸浆泼泽浊润涝涡"
    "净涮迟违进远适迁选遗邓邮邻酝释钉钟铁铃铅铜银链"
    "销锁键锻镀闯闰闲闵闹阀阁阅阑雾韩页顶项顺须顾顿颁颂预颅领频"
    "题颜额风飞饭饮饰饱饼馆驱驳驴驶骄验骏骑骚骗鳞鸟鸣鹅鹰发夺佣"
    "够岗贝见观规视览记讲许论设访证评识诉词译试诗话询该详语"
    "误谓诺谋谎贞负贡财责贤败货质贩贪贫贯贱贮贴贵贷贸费贺贼贾"
    "钱钳钴钵吗听启员呕园围团圆图圣坛坝坟块坠垒壳夸夹奋奖奶妇妈"
    "显晓颗马吃单卖处时间测实开关门问闻长车个们从师带帮帐库应"
    "庙广庆训议讯读变头军农冲冻准减桥梦权极构栏桨卫厅历说际无对"
)

# Characters shared between Japanese and Chinese usage — never flagged.
SHARED_FORMS = set("条来会体万数据号谷据台鹿黄残湾灯症礼秘滴浮淋液淡浴将属届横双余当旧写党豆淳警机滞乱争触淘寿凉湿炉麦欧涅涌淹浩楼")

# CN function words — langguard defaults. Strong: decisive outside quotes.
CN_WORDS_STRONG = ["我们", "你们", "他们", "这个", "那个", "这样", "那样",
                   "什么", "怎么", "应该", "已经", "没有", "不是", "因为",
                   "但是", "虽然", "如果", "时候", "问题", "很", "吗", "吧"]
# Weak: weight 1, suppressed when embedded in a kanji compound.
CN_WORDS_WEAK = ["可以", "所以", "正在", "就是", "还是", "一些", "这些",
                 "那些", "呢"]
# Environment pack: units whose every glyph is JIS-legal yet whose usage is
# pure CN (Japanese writes データ/機関/過程). From this profile's leak history.
CN_WORDS_EXTRA_STRONG = ["数据", "机构", "过程", "本次", "套件"]
CN_WORDS_EXTRA_WEAK = []

CONTEXT_EXCEPTIONS = ("刹那", "是非", "目的", "具体的", "呢喃")
_CONTEXT_PATTERNS = [re.compile(p) for p in (r"(?:場|箇)所以", r"所以上")]

_CN_PUNCT = "，"
# Printable-ASCII run after the scheme: stops at the first non-ASCII char, so
# a URL glued to Japanese particles (…com/xで開く) does not swallow them.
_URL_RE = re.compile(r"https?://[!-~]*")
_LINK_RE = re.compile(r"\]\([^)]*\)")
_QUOTE_RE = re.compile(r"「[^「」]{0,300}」|『[^『』]{0,300}』")

# Cyrillic / Thai / Hebrew / Arabic / Devanagari — flagged; Greek exempt.
_FOREIGN_RANGES = ((0x0400, 0x04FF), (0x0500, 0x052F),
                   (0x0E00, 0x0E7F),
                   (0x0590, 0x05FF),
                   (0x0600, 0x06FF), (0x0750, 0x077F),
                   (0x0900, 0x097F))

_HANGUL_RANGES = ((0x1100, 0x11FF), (0xAC00, 0xD7AF),
                  (0xA960, 0xA97F), (0xD7B0, 0xD7FF))
_CJK_RANGES = ((0x3400, 0x4DBF), (0x4E00, 0x9FFF),
               (0xF900, 0xFAFF), (0x20000, 0x323AF))
_LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")

_STRONG_SET = frozenset(CN_WORDS_STRONG + CN_WORDS_EXTRA_STRONG)
_WEAK_SET = frozenset(CN_WORDS_WEAK + CN_WORDS_EXTRA_WEAK)
_WORDS_BY_LEN = sorted(_STRONG_SET | _WEAK_SET, key=len, reverse=True)

_TABLE_CACHE = None


def table_chars():
    """Vendored simplified-only table (langguard data file); empty if absent."""
    global _TABLE_CACHE
    if _TABLE_CACHE is None:
        chars = set()
        try:
            with open(_TABLE_PATH, encoding="utf-8") as fh:
                for raw in fh:
                    ch = raw.strip()
                    if ch and not ch.startswith("#") and len(ch) == 1:
                        chars.add(ch)
        except OSError:
            pass                      # missing table -> curated+codec only
        _TABLE_CACHE = frozenset(chars)
    return _TABLE_CACHE


def _in_ranges(code, ranges):
    return any(a <= code <= b for a, b in ranges)


def is_hangul(ch):
    return _in_ranges(ord(ch), _HANGUL_RANGES)


def is_cjk(ch):
    return _in_ranges(ord(ch), _CJK_RANGES)


def is_kana(ch):
    o = ord(ch)
    return 0x3040 <= o <= 0x30FF or 0xFF66 <= o <= 0xFF9F


def is_foreign(ch):
    return _in_ranges(ord(ch), _FOREIGN_RANGES)


def _inline_spans(line):
    """Backtick inline-code spans as (start, end) offsets; end exclusive."""
    spans = []
    j = 0
    while j < len(line):
        if line[j] == "`":
            k = line.find("`", j + 1)
            if k != -1:
                spans.append((j, k + 1))
                j = k + 1
                continue
        j += 1
    return spans


def visible_lines(text, skip_fences=True):
    """Return [(line_number_1based, line_text, inline_spans)] for scannable lines.

    With skip_fences: fence marker lines toggle the fence state and their
    content is omitted; inline-code spans are returned so callers can
    filter them. Without: every line is yielded with empty spans.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out = []
    in_fence = False
    for i, ln in enumerate(text.split("\n")):
        stripped = ln.lstrip()
        marker = stripped.startswith("```") or stripped.startswith("~~~")
        if marker:
            if skip_fences:
                in_fence = not in_fence
                continue
        elif skip_fences and in_fence:
            continue
        out.append((i + 1, ln, _inline_spans(ln) if skip_fences else []))
    return out


def _blank(line):
    """Blank URLs and markdown link targets (offset-preserving)."""
    line = _URL_RE.sub(lambda m: " " * len(m.group(0)), line)
    return _LINK_RE.sub(lambda m: " " * len(m.group(0)), line)


def _mask_exceptions(line):
    """Mask context exceptions so they cannot feed a word hit."""
    for w in CONTEXT_EXCEPTIONS:
        line = line.replace(w, "\u3000" * len(w))
    for pat in _CONTEXT_PATTERNS:
        line = pat.sub(lambda m: "\u3000" * len(m.group(0)), line)
    return line


def _quote_flags(line):
    q = [False] * len(line)
    for m in _QUOTE_RE.finditer(line):
        for i in range(m.start(), m.end()):
            q[i] = True
    return q


def _finding(line_no, line, start, end, category, severity, quoted=False):
    lo = max(0, start - 20)
    hi = min(len(line), end + 20)
    return {
        "line": line_no,
        "column": start + 1,          # 1-based
        "end_column": end + 1,        # exclusive 1-based; span = end_column - column
        "category": category,
        "severity": severity,
        "quoted": quoted,
        "match": line[start:end],
        "excerpt": line[lo:hi],
    }


def _scan_words(line_no, line, taken, in_inline):
    """CN function-word hits on `line`; positions valid against the original.

    Longest-first so a longer hit claims its characters (taken[]) before any
    shorter word can overlap it. Emitted sorted by position so the merge pass
    downstream sees column-ordered findings.
    """
    n = len(line)
    body = _mask_exceptions(line)
    out = []
    for w in _WORDS_BY_LEN:
        strong = w in _STRONG_SET
        cat = "cn-word" if strong else "cn-word-weak"
        sev = "error" if strong else "warning"
        start = 0
        while True:
            k = body.find(w, start)
            if k < 0:
                break
            start = k + 1
            if in_inline(k) or any(taken[k:k + len(w)]):
                continue
            if (not strong and 0 < k and k + len(w) < n
                    and is_cjk(body[k - 1]) and is_cjk(body[k + len(w)])):
                continue              # compound-word guard
            for i in range(k, k + len(w)):
                taken[i] = True
            out.append((k, k + len(w), cat, sev))
    out.sort()
    return [_finding(line_no, line, s, e, cat, sev) for s, e, cat, sev in out]


def verdict(findings):
    """FAIL if any error remains, WARN if only warnings, PASS otherwise."""
    if any(f["severity"] == "error" for f in findings):
        return "FAIL"
    return "WARN" if findings else "PASS"


def scan(text, skip_fences=True, use_table=True):
    """Return findings for `text`; consecutive same-category hits merge."""
    tbl = table_chars() if use_table else frozenset()
    findings = []
    for line_no, ln, spans in visible_lines(text, skip_fences):
        work = _blank(ln)
        n = len(work)
        taken = [False] * n

        def in_inline(pos):
            return any(a <= pos < b for a, b in spans)

        line_findings = _scan_words(line_no, work, taken, in_inline)

        # Hangul runs.
        i = 0
        while i < n:
            if is_hangul(work[i]) and not in_inline(i):
                j = i
                while j < n and is_hangul(work[j]):
                    j += 1
                line_findings.append(_finding(line_no, ln, i, j, "hangul", "error"))
                i = j
            else:
                i += 1

        # CJK ideographs: shared -> curated -> codec -> vendored table.
        for i, ch in enumerate(work):
            if not is_cjk(ch) or in_inline(i) or taken[i]:
                continue
            if ch in SHARED_FORMS:
                continue
            if ch in SIMPLIFIED:
                line_findings.append(
                    _finding(line_no, ln, i, i + 1, "simplified", "error"))
                continue
            try:
                ch.encode("euc_jisx0213")
            except UnicodeEncodeError:
                line_findings.append(
                    _finding(line_no, ln, i, i + 1, "non-jis-cjk", "error"))
                continue
            if ch in tbl:
                line_findings.append(
                    _finding(line_no, ln, i, i + 1, "simplified", "warning"))

        # CN punctuation (， only; ； is legitimate technical Japanese).
        for i, ch in enumerate(work):
            if ch == _CN_PUNCT and not in_inline(i) and not taken[i]:
                line_findings.append(
                    _finding(line_no, ln, i, i + 1, "cn-punct", "warning"))

        # Foreign-script runs.
        i = 0
        while i < n:
            if is_foreign(work[i]) and not in_inline(i):
                j = i
                while j < n and is_foreign(work[j]):
                    j += 1
                line_findings.append(
                    _finding(line_no, ln, i, j, "foreign-script", "error"))
                i = j
            else:
                i += 1

        # Latin runs adjacent to kana — or anywhere on a line that already
        # carries hangul (both contaminations travel together; preserves the
        # v1.2.x behaviour where "한국 realtime" flags the Latin too).
        has_hangul = any(is_hangul(c) for c in work)
        for m in _LATIN_RE.finditer(work):
            s, e = m.start(), m.end()
            left_k = s > 0 and is_kana(work[s - 1])
            right_k = e < n and is_kana(work[e])
            if not (left_k or right_k or has_hangul) or in_inline(s):
                continue
            tok = m.group(0)
            if len(tok) >= 4 and tok.isupper():
                line_findings.append(
                    _finding(line_no, ln, s, e, "latin-caps", "warning"))
            elif tok[0].isupper():
                continue              # acronym / proper noun passes
            else:
                line_findings.append(
                    _finding(line_no, ln, s, e, "latin-in-katakana", "error"))

        # Quoted spans downgrade errors to warnings: evidence, not contamination.
        q = _quote_flags(work)
        for f in line_findings:
            if q[f["column"] - 1]:
                f["severity"] = "warning"
                f["quoted"] = True
        findings.extend(line_findings)

    # Merge consecutive findings of the same category on the same line.
    merged = []
    for f in findings:
        if (merged and merged[-1]["line"] == f["line"]
                and merged[-1]["category"] == f["category"]
                and merged[-1]["end_column"] == f["column"]):
            merged[-1]["end_column"] = f["end_column"]
            merged[-1]["match"] = merged[-1]["match"] + f["match"]
        else:
            merged.append(f)
    return merged


def apply_whitelist(findings, whitelist):
    """Drop whitelisted terms from any category (exact match, case-insensitive)."""
    wl = {w.lower() for w in whitelist}
    return [f for f in findings if f["match"].lower() not in wl]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deterministic Japanese lint.")
    ap.add_argument("file", help="text file, or '-' for stdin")
    ap.add_argument("--json", action="store_true",
                    help="emit a top-level JSON array")
    ap.add_argument("--whitelist", default="",
                    help="comma-separated registered terms (any category)")
    ap.add_argument("--no-skip-fences", action="store_true",
                    help="also scan ``` / ~~~ fences and inline code")
    ap.add_argument("--no-table", action="store_true",
                    help="disable the vendored simplified-table layer")
    ap.add_argument("--strict", action="store_true",
                    help="warnings block too (exit 1 on WARN)")
    args = ap.parse_args(argv)

    try:
        text = sys.stdin.read() if args.file == "-" \
            else open(args.file, encoding="utf-8").read()
    except OSError as exc:
        print(f"usage/io error: {exc}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as exc:
        print(f"decode error: {exc}", file=sys.stderr)
        return 2

    findings = scan(text, skip_fences=not args.no_skip_fences,
                    use_table=not args.no_table)
    if args.whitelist:
        findings = apply_whitelist(
            findings, [w.strip() for w in args.whitelist.split(",") if w.strip()])

    v = verdict(findings)
    if args.json:
        json.dump(findings, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        for f in findings:
            print(f"{f['line']}:{f['column']}-{f['end_column']} "
                  f"[{f['category']}/{f['severity']}] {f['match']!r} | {f['excerpt']}")
        if not findings:
            print("(clean)")
        n_err = sum(1 for f in findings if f["severity"] == "error")
        print(f"verdict: {v} (errors={n_err} warnings={len(findings) - n_err})")

    if v == "FAIL":
        return 1
    if v == "WARN" and args.strict:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
