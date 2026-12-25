#!/usr/bin/env python3
"""memory_guard 測試：python3 -m pytest test_memory_guard.py 或直接執行。"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from memory_guard import check


def run(text, baseline=None):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "MEMORY.md"
        p.write_text(text, encoding="utf-8")
        b = None
        if baseline is not None:
            b = Path(d) / "OLD.md"
            b.write_text(baseline, encoding="utf-8")
        warnings, _blockers = check(str(p), str(b) if b else None)
        return warnings


def test_ok():
    assert run("# M\n\n- 規則一（2026-12-22）：簡短。\n") == []


def test_oversize_and_long_entry():
    long_entry = "- 長條目（2026-12-22）：" + "字" * 300 + "\n"
    warnings = run("# M\n\n" + long_entry * 40)
    assert any("總量" in w for w in warnings)
    assert any("超過 500" in w for w in warnings)


def test_undated_and_status_words():
    warnings = run("# M\n\n- 沒日期的條目，進行中，版本 1.2.3，checkpoint 明天。\n")
    assert any("無 YYYY-MM-DD" in w for w in warnings)
    assert any("狀態詞" in w and "進行中" in w and "版本號" in w for w in warnings)


def test_duplicate():
    entry = "- 團隊信件帳本是共享目錄，email 完全退場不補帳本（2026-12-21 確認）。\n"
    warnings = run("# M\n\n" + entry + entry.replace("完全", "徹底"))
    assert any("相似度" in w for w in warnings)


def test_baseline_only_new():
    old = "# M\n\n- 舊條目沒日期。\n"
    new = old + "- 新條目也沒日期。\n"
    warnings = run(new, baseline=old)
    undated = [w for w in warnings if "無 YYYY-MM-DD" in w]
    assert undated and "1 條新條目" in undated[0]


def test_cli_ok_and_warn_exit_zero():
    script = Path(__file__).parent / "memory_guard.py"
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "MEMORY.md"
        p.write_text("- 規則（2026-12-22）：簡短。\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(script), str(p)],
                           capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip() == "ok"
        p.write_text("- 沒日期。\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(script), str(p)],
                           capture_output=True, text=True)
        assert r.returncode == 0 and "警告" in r.stdout  # 只警告不硬擋


def test_baseline_copied_old_entry_caught():
    # NOTE 修復：--baseline 下複製舊條目，複製份算新條目、重複被抓。
    entry = "- 團隊信件帳本是共享目錄，email 完全退場不補帳本（2026-12-21 確認）。\n"
    old = "# M\n\n" + entry
    warnings = run(old + entry, baseline=old)
    assert any("相似度" in w for w in warnings), warnings
    # 未改動（baseline=自己）不誤報重複/無日期。
    assert run(old, baseline=old) == []
    # 複製無日期舊條目：複製份算新條目，無日期警告只算 1 條。
    undated = "# M\n\n- 舊條目沒日期但夠長夠長夠長。\n"
    w2 = run(undated + "- 舊條目沒日期但夠長夠長夠長。\n", baseline=undated)
    assert any("1 條新條目無" in w for w in w2), w2


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
