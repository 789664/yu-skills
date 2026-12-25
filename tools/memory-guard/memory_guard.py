#!/usr/bin/env python3
"""MEMORY 寫入檢查。

預設只警告；--strict 硬擋超 10KB 未淨減、跨 10KB、新條目 >500 bytes（exit 1）。

用法:
    memory_guard.py <MEMORY路徑> [--baseline <舊版MEMORY路徑>]

無 --baseline 時檢查整份檔案（無日期／重複以彙總一行呈現，避免洗版）；
有 --baseline 時，無日期與重複只看新增／改過的條目（寫入前檢查的正規用法）。

檢查:
    - 總量 > 10KB (10240 bytes) 警告
    - 單條 > 500 bytes 警告（條目 = bullet 及其縮排續行）
    - 條目無 YYYY-MM-DD 日期警告
    - 條目彼此相似度高，提示原地改、不要疊加
    - 狀態詞 checkpoint／版本號／進行中／等待中，提示去任務檔

無警告輸出 ok。
"""
import argparse
import collections
import difflib
import re
import sys
from pathlib import Path

SIZE_LIMIT = 10 * 1024
ENTRY_LIMIT = 500
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
VERSION_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?\b")
STATUS_WORDS = ("checkpoint", "進行中", "等待中")
BULLET_RE = re.compile(r"^(\s*)[-*]\s+")
SIMILARITY = 0.65
MAX_LISTED = 20


def parse_entries(text):
    """回傳 [{line, text}]，條目 = bullet 行 + 後續縮排續行。"""
    entries = []
    current = None
    section = ""
    for i, line in enumerate(text.splitlines(), 1):
        if line.startswith("#"):
            section = line
        if BULLET_RE.match(line) and not line.startswith((" ", "\t")):
            current = {"line": i, "lines": [line], "section": section}
            entries.append(current)
        elif current is not None and line.startswith((" ", "\t")) and line.strip():
            current["lines"].append(line)
        elif not line.strip() or line.startswith("#"):
            current = None
    for e in entries:
        e["text"] = "\n".join(e.pop("lines"))
    return entries


def normalize(text):
    return re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE).lower()


def check(path, baseline_path=None, strict=False):
    data = Path(path).read_bytes()
    text = data.decode("utf-8", errors="replace")
    entries = parse_entries(text)
    warnings = []
    blockers = []

    if len(data) > SIZE_LIMIT:
        warnings.append(
            f"總量 {len(data)} bytes 超過 10KB（{SIZE_LIMIT}），先瘦再寫"
        )
    if strict and baseline_path:
        old_size = len(Path(baseline_path).read_bytes())
        if old_size > SIZE_LIMIT and len(data) >= old_size:
            blockers.append(f"超 10KB 時須淨減（{old_size}→{len(data)}）")
        if old_size <= SIZE_LIMIT < len(data):
            blockers.append(f"跨過 10KB 上限（{SIZE_LIMIT}）")

    for e in entries:
        size = len(e["text"].encode("utf-8"))
        if size > ENTRY_LIMIT:
            warnings.append(
                f"第{e['line']}行條目 {size} bytes 超過 {ENTRY_LIMIT}，拆細節去 topic 檔、MEMORY 留一行"
            )

    # 新條目判定：multiset 計數——複製一條舊條目時，超出的那份算新條目，
    # 才抓得到重複（set 比對會把複製份當舊條目放過，2026-12-22 NOTE）。
    if baseline_path:
        old = collections.Counter(
            normalize(e["text"])
            for e in parse_entries(
                Path(baseline_path).read_text(encoding="utf-8", errors="replace")
            )
        )
        focus = []
        for e in entries:
            key = normalize(e["text"])
            if old[key] > 0:
                old[key] -= 1
            else:
                focus.append(e)
        focus_label = "新條目"
    else:
        focus = entries
        focus_label = "條目"

    if strict and baseline_path:
        for e in focus:
            size = len(e["text"].encode("utf-8"))
            if size > ENTRY_LIMIT and not any(k in e.get("section", "") for k in ("安全底線要點", "安全準則")):
                blockers.append(f"第{e['line']}行新條目 {size} bytes 超過 {ENTRY_LIMIT}")
    undated = [e for e in focus if not DATE_RE.search(e["text"])]
    if undated:
        lines = ",".join(str(e["line"]) for e in undated[:MAX_LISTED])
        more = f" 等{len(undated)}條" if len(undated) > MAX_LISTED else ""
        warnings.append(
            f"{len(undated)} 條{focus_label}無 YYYY-MM-DD 日期（行 {lines}{more}），新事實補日期"
        )

    # 重複：focus 對全部條目（baseline 模式即新對舊；整份模式即彼此）
    pairs = []
    norm = [(e, normalize(e["text"])) for e in entries]
    focus_ids = {id(e) for e in focus}
    for i, (a, na) in enumerate(norm):
        if len(na) < 20:
            continue
        for b, nb in norm[i + 1:]:
            if len(nb) < 20:
                continue
            if baseline_path and id(a) not in focus_ids and id(b) not in focus_ids:
                continue
            # 長度差太大不可能相似，先剪枝省算力
            if min(len(na), len(nb)) / max(len(na), len(nb)) < SIMILARITY:
                continue
            ratio = difflib.SequenceMatcher(None, na, nb).ratio()
            if ratio >= SIMILARITY:
                pairs.append((ratio, a["line"], b["line"]))
    pairs.sort(reverse=True)
    for ratio, la, lb in pairs[:MAX_LISTED]:
        warnings.append(
            f"第{la}行與第{lb}行相似度 {ratio:.0%}，疑似重複，原地改舊條目、不要疊加"
        )
    if len(pairs) > MAX_LISTED:
        warnings.append(f"另有 {len(pairs) - MAX_LISTED} 組疑似重複未列出")

    # 狀態詞：整份掃，彙總呈現
    hits = []
    for word in STATUS_WORDS:
        lines = [str(i) for i, l in enumerate(text.splitlines(), 1) if word in l]
        if lines:
            hits.append(f"{word}×{len(lines)}（行 {','.join(lines[:10])}）")
    version_lines = [
        str(i) for i, l in enumerate(text.splitlines(), 1) if VERSION_RE.search(l)
    ]
    if version_lines:
        hits.append(f"版本號×{len(version_lines)}（行 {','.join(version_lines[:10])}）")
    if hits:
        warnings.append("狀態詞 " + "、".join(hits) + "，狀態去任務檔、MEMORY 不留進度")

    return warnings, blockers


def main(argv=None):
    parser = argparse.ArgumentParser(description="MEMORY 寫入檢查")
    parser.add_argument("path", help="MEMORY 路徑")
    parser.add_argument("--baseline", help="舊版 MEMORY 路徑，只查新增／改過的條目")
    parser.add_argument("--strict", action="store_true", help="硬擋超 10KB 未淨減／跨 10KB／新條目超 500 bytes")
    args = parser.parse_args(argv)
    try:
        warnings, blockers = check(args.path, args.baseline, args.strict)
    except OSError as exc:
        print(f"讀不到檔案: {exc}", file=sys.stderr)
        return 2
    for b in blockers:
        print(f"硬擋: {b}")
    if warnings:
        for w in warnings:
            print(f"警告: {w}")
    if not warnings and not blockers:
        print("ok")
    return 1 if blockers else 0


if __name__ == "__main__":
    sys.exit(main())
