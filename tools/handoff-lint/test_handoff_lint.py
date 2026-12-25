#!/usr/bin/env python3
import io, subprocess, sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from handoff_lint import FIELDS, lint, main

GOOD = """方法：regression 全跑＋合成假值實跑
未驗項：無
證明測試：test_handoff_lint 10/10
版本：sha256 abcdef0123456789
修好了，交下一棒。
"""
UNVERIFIED_FIXED = GOOD.replace("未驗項：無", "未驗項：真瀏覽器UI未驗")


def swap(text, field, value):  # 把某欄整行換成 field：value
    return "\n".join(f"{field}：{value}" if l.startswith(f"{field}：") else l
                     for l in text.splitlines())


class TestLint(unittest.TestCase):
    def test_good_passes(self):
        self.assertEqual(lint(GOOD), [])

    def test_each_missing_field_rejected(self):
        for field in FIELDS:
            text = "\n".join(l for l in GOOD.splitlines() if not l.startswith(field))
            self.assertTrue(any(field in p for p in lint(text)), field)

    def test_empty_field_rejected(self):
        self.assertTrue(lint(swap(GOOD, "方法", "")))

    def test_method_none_rejected(self):
        self.assertTrue(lint(swap(GOOD, "方法", "無")))

    def test_version_without_hex_rejected(self):
        self.assertTrue(lint(swap(GOOD, "版本", "最新版")))

    def test_unverified_plus_fixed_blocked(self):
        self.assertTrue(any("定案詞" in p for p in lint(UNVERIFIED_FIXED)))

    def test_unverified_without_done_words_passes(self):
        text = UNVERIFIED_FIXED.replace("修好了，交下一棒。", "初版／未驗證，交下一棒驗。")
        self.assertEqual(lint(text), [])

    def test_unverified_none_plus_fixed_passes(self):
        self.assertEqual(lint(GOOD), [])

    def test_warn_mode_exit0_enforce_exit2(self):
        for mode, code in (("warn", 0), ("enforce", 2)):
            with patch("sys.stdin", io.StringIO(UNVERIFIED_FIXED)):
                self.assertEqual(main(["--mode", mode]), code)

    def test_cli_file_enforce(self):
        p = Path(__file__).parent / "_fixture.txt"
        p.write_text(GOOD, encoding="utf-8")
        try:
            r = subprocess.run([sys.executable, str(Path(__file__).parent / "handoff_lint.py"),
                                "--mode", "enforce", str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("PASS", r.stdout)
        finally:
            p.unlink()


if __name__ == "__main__":
    unittest.main(verbosity=2)
