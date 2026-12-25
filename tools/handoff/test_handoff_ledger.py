#!/usr/bin/env python3
"""帳本寫入器測試：next代號自動建/legacy退場/CLI owner-pass拒絕/Auditor三處不回歸。"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
H = os.path.join(HERE, "handoff.py")


def run(d, *args, actor="Executor", via=""):
    env = dict(os.environ, HANDOFF_TASKS_DIR=d,
               HANDOFF_STATE_DIR=os.path.join(d, "state"),
               HANDOFF_ACTOR=actor, HANDOFF_VIA=via)
    return subprocess.run([sys.executable, H] + list(args), env=env,
                          capture_output=True, text=True)


def read(d, tid):
    with open(os.path.join(d, tid + ".json"), encoding="utf-8") as f:
        return json.load(f)


def write(d, task):
    with open(os.path.join(d, task["id"] + ".json"), "w", encoding="utf-8") as f:
        json.dump(task, f, ensure_ascii=False)


def base(tid, status="進行中", owner="Executor", **kw):
    t = {"id": tid, "title": "測試" + tid, "owner": owner, "executor": "Executor",
         "audit_owner": "Auditor", "acceptance_owner": "Coordinator",
         "chain": ["Executor", "Auditor", "Coordinator"], "status": status,
         "progress": "", "waiting_for": "", "next_trigger": "",
         "checkpoint_at": "2020-01-01T00:00:00+08:00", "evidence": []}
    t.update(kw)
    return t


def main():
    with tempfile.TemporaryDirectory() as d:
        # 1. next 代號自動建檔並開工（簡寫代號→task- 前綴）；new 退場
        r = run(d, "next", "auto-x", "新任務")
        assert "自動建檔" in r.stdout, r.stdout
        t = read(d, "task-auto-x")
        assert t["status"] == "進行中" and t["owner"] == "Executor" and t["started_at"], t
        assert t["chain"] == ["Executor", "Auditor", "Coordinator"], t
        assert t["title"] == "新任務" and t["waiting_for"] == "" and t["next_trigger"], t
        assert len(t["ledger"]) == 1 and t["ledger"][0]["action"] == "new", t
        r = run(d, "new", "task-y", "舊開新", "Executor", "Auditor", "Coordinator")
        assert r.returncode == 2 and "退場" in r.stdout, r.stdout
        assert not os.path.exists(os.path.join(d, "task-y.json"))
        print("PASS next 代號自動建檔開工＋new 退場")

        # 2. 一般換手一次推進，ledger append，不產生交接信；legacy 不繞 audit
        r = run(d, "task-auto-x", "accept", "想繞 audit 直接完成")
        assert r.returncode == 2 and "退場" in r.stdout, r.stdout
        assert read(d, "task-auto-x")["owner"] == "Executor"
        r = run(d, "next", "task-auto-x", "做完交 audit")
        t = read(d, "task-auto-x")
        assert t["owner"] == "Auditor" and t["status"] == "進行中", t
        assert [e["action"] for e in t["ledger"]] == ["new", "advance"], t
        assert t["ledger"][-1]["from"] == "Executor" and t["ledger"][-1]["to"] == "Auditor"
        letters = [x for x in os.listdir(d) if x.startswith("message-to-")]
        assert letters == [], letters
        assert "chat" not in r.stdout and "chat" not in r.stdout, r.stdout
        print("PASS 一般換手一次＋ledger append＋legacy 退場不繞 audit＋不寫信不戳")

        # 3. owner 不在 chain STOP（next/fix/legacy），檔案不變
        write(d, base("task-bad", owner="Stranger"))
        before = open(os.path.join(d, "task-bad.json"), encoding="utf-8").read()
        for args in (("next", "task-bad"), ("fix", "task-bad", "原因"),
                     ("task-bad", "done", "備註")):
            r = run(d, *args)
            assert r.returncode == 2 and "STOP" in r.stdout, (args, r.stdout)
        assert open(os.path.join(d, "task-bad.json"), encoding="utf-8").read() == before
        print("PASS owner 不在 chain STOP 三路徑不改檔")

        # 4. checkpoint 過期不自動 +24h（無 deadline/next_checkpoint 時原值不動）
        write(d, base("task-cp"))
        r = run(d, "next", "task-cp", "推進")
        t = read(d, "task-cp")
        assert t["checkpoint_at"] == "2020-01-01T00:00:00+08:00", t
        print("PASS checkpoint 過期不自動 +24h")

        # 5. 超載開工摩擦：已有兩件進行中，第三件連跑三次才 start
        write(d, base("task-w1"))
        write(d, base("task-w2"))
        write(d, base("task-w3", status="等待中"))
        for _ in range(2):  # 超載自動建檔也要摩擦，不可繞 WIP
            run(d, "next", "auto-w", "超載新任務")
            assert not os.path.exists(os.path.join(d, "task-auto-w.json"))
        run(d, "next", "auto-w", "超載新任務")
        assert read(d, "task-auto-w")["status"] == "進行中"
        for _ in range(3):
            run(d, "next", "task-w3")
            assert read(d, "task-w3")["status"] == "等待中"
        run(d, "next", "task-w3")
        assert read(d, "task-w3")["status"] == "進行中"
        print("PASS 超載自動建檔/開工摩擦")

        # 6. CLI owner-pass 拒絕不改檔；owner button（actor=Owner/via=owner-button）連點兩次封存
        write(d, base("task-done", status="完成", owner="Coordinator",
                      cleared=False, yu_verdict="pending"))
        before = open(os.path.join(d, "task-done.json"), encoding="utf-8").read()
        for kw in ({}, {"actor": "Owner"}):  # 無 via 即使自稱 Owner 也拒絕
            r = run(d, "owner-pass", "task-done", **kw)
            assert r.returncode == 2 and "拒絕" in r.stdout, r.stdout
        assert open(os.path.join(d, "task-done.json"), encoding="utf-8").read() == before
        r = run(d, "owner-pass", "task-done", actor="Owner", via="owner-button")
        assert "即將" in r.stdout and os.path.exists(os.path.join(d, "task-done.json"))
        r = run(d, "owner-pass", "task-done", actor="Owner", via="owner-button")
        assert "封存" in r.stdout, r.stdout
        with open(os.path.join(d, "archive", "task-done.json"), encoding="utf-8") as f:
            t = json.load(f)
        assert t["cleared"] is True and t["ledger"][-1]["action"] == "owner-pass", t
        assert t["ledger"][-1]["actor"] == "Owner" and t["updated_by"] == "Owner", t
        print("PASS CLI owner-pass 拒絕＋owner button兩次封存＋actor 一致 Owner")
    print("6/6 PASS")


if __name__ == "__main__":
    main()
