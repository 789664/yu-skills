#!/usr/bin/env python3
"""handoff 交件 lint（獨立腳本，未接線、未啟用 warn/enforce）。

四欄必備缺一拒收：方法／未驗項（無則寫「無」，僅此欄可）／證明測試／
版本（須含 8-64 位 hex）。未驗項非「無」且內文有定案詞 → 拒收。
--mode warn 警告 exit 0；enforce 拒收 exit 2；預設 warn。啟用待 Coordinator／Owner 拍板。
"""
import argparse
import re
import sys

FIELDS = ("方法", "未驗項", "證明測試", "版本")
EMPTY = {"", "無", "none", "None", "0", "-", "—"}
# 已修好／修復完成含修好／完成子字串，不重列（擋下結果不變、訊息不重複）
DONE_WORDS = ("修好", "完成", "已通", "搞定", "沒問題了")
FIELD_RE = re.compile(rf"\s*({'|'.join(FIELDS)})\s*[:：]\s*(.*)$")
HEX_RE = re.compile(r"[0-9a-fA-F]{8,64}")


def parse_fields(text):
    fields = {}
    for m in map(FIELD_RE.match, text.splitlines()):
        if m:
            fields.setdefault(m.group(1), m.group(2).strip())
    return fields


def lint(text):
    """回傳問題清單；空清單＝通過。"""
    fields = parse_fields(text)
    problems = [f"缺欄或空欄：{name}" for name in FIELDS
                if not fields.get(name)
                or (name != "未驗項" and fields[name] in EMPTY)]
    version = fields.get("版本", "")
    if version and not HEX_RE.search(version):
        problems.append("版本欄無 hex 識別（sha256／manifest／commit）")
    unverified = fields.get("未驗項", "")
    if unverified and unverified not in EMPTY:
        hits = [w for w in DONE_WORDS if w in text]
        if hits:
            problems.append(f"未驗項非空（{unverified}）卻用定案詞：{'、'.join(hits)}")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description="handoff 交件四欄 lint")
    ap.add_argument("path", nargs="?", help="交件文字檔；省略讀 stdin")
    ap.add_argument("--mode", choices=("warn", "enforce"), default="warn")
    args = ap.parse_args(argv)
    text = open(args.path, encoding="utf-8").read() if args.path else sys.stdin.read()
    problems = lint(text)
    if not problems:
        print("handoff-lint PASS：四欄齊、無未驗定案詞")
        return 0
    for p in problems:
        print(f"handoff-lint {'REJECT' if args.mode == 'enforce' else 'WARN'}：{p}")
    return 2 if args.mode == "enforce" else 0


if __name__ == "__main__":
    sys.exit(main())
