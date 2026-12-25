#!/usr/bin/env python3
"""任務交接帳本寫入器（Coordinator 派工 2026-12-25，Auditor FIX 三項修訂）。

用法:
  handoff.py next [task-<代號>|<代號>] ["<備註/新任務標題>"]  一般換手一次推進；
      任務檔不存在時代號自動建檔並開工（executor=HANDOFF_ACTOR 或 Executor，
      chain=executor→Auditor→Coordinator 去重），new 指令退場
  handoff.py fix <task_id> "<退回原因>"   球回 executor，fix_count+1
  owner-pass 只走 owner button（owner_accept 帶 HANDOFF_ACTOR=Owner/HANDOFF_VIA=owner-button），
      CLI 直接跑一律拒絕；legacy done/pass/accept
      可繞 audit，已退場，一律 STOP 請用 next。
規則: 不寫信、不戳 chat、不喊 chat，每次推進 append ledger[]，看板投影自動更新。
摩擦只留 WIP 超載開工（wip+1 次）與 chat owner-pass 連點兩次；一般換手/fix 一次。
Auditor三處不回歸: owner 不在 chain STOP 不改檔；checkpoint 過期不自動 +24h
（只套明確 next_checkpoint_at/deadline）；交接信與 poke 已刪除。狀態: 等待中/
進行中（每人至多兩件）/完成待 Owner 檢驗，owner-pass 後 cleared 封存。證據掃
output_dir 掛 path+hash。身份不防偽，執行帳號即身份（HANDOFF_ACTOR）。
"""
import contextlib
import glob
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))
TASKS_DIR = os.environ.get("HANDOFF_TASKS_DIR", "./tasks")
STATE_DIR = os.environ.get("HANDOFF_STATE_DIR",
                           os.path.expanduser("~/.handoff-state"))
ACTOR = os.environ.get("HANDOFF_ACTOR", "")
CONFIRM_WINDOW = 60
TMP_SUFFIXES = (".tmp", ".bak", ".swp", "~", ".pyc", ".part")


def load(task_id):
    with open(os.path.join(TASKS_DIR, task_id + ".json"), encoding="utf-8") as f:
        return json.load(f)


def read_json(path, default=None):
    with contextlib.suppress(OSError, json.JSONDecodeError):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def save(task):
    path = os.path.join(TASKS_DIR, task["id"] + ".json")
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(task, ensure_ascii=False, indent=2) + "\n")
    with contextlib.suppress(PermissionError):
        os.chmod(path, 0o660)
    return path


def all_tasks():
    paths = sorted(glob.glob(os.path.join(TASKS_DIR, "task-*.json")))
    return [t for p in paths if (t := read_json(p)) is not None]


def chain(task):
    if task.get("chain"):
        return list(task["chain"])
    seq = [task.get(k) for k in ("executor", "audit_owner", "acceptance_owner")]
    return [x for i, x in enumerate(seq) if x and x not in seq[:i]]


def chain_stop(task):
    """owner 不在 chain（或 chain 空）回 STOP 訊息，否則 None。不推進、不改檔。"""
    seq, owner = chain(task), task.get("owner")
    if not seq or owner not in seq:
        return (f"STOP {task.get('id')}: owner={owner!r} 不在 chain={seq}，"
                "不推進，請 Coordinator 對齊任務檔後再跑")
    return None


def plan(task):
    """回傳 (action, next_owner, new_status)；無下一步回 None。呼叫前先 chain_stop。"""
    if task.get("status") == "等待中":
        return ("start", task.get("owner") or task.get("executor"), "進行中")
    if task.get("status") == "進行中":
        seq, owner = chain(task), task.get("owner")
        if seq.index(owner) < len(seq) - 1:
            return ("advance", seq[seq.index(owner) + 1], "進行中")
        return ("accept", owner, "完成")
    return None


def scan_evidence(task):
    """掃任務宣告的 output_dir，path+hash 自動掛 evidence[]，排除暫存檔。"""
    out_dir = task.get("output_dir")
    if not out_dir or not os.path.isdir(out_dir):
        return
    known = {(e.get("path"), e.get("sha256")) for e in task.get("evidence", [])}
    for root, dirs, files in os.walk(out_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
        for name in sorted(files):
            if name.endswith(TMP_SUFFIXES) or name.startswith("."):
                continue
            path = os.path.join(root, name)
            with open(path, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
            if (path, digest) not in known:
                task.setdefault("evidence", []).append(
                    {"type": "output", "path": path, "sha256": digest})


def append_ledger(task, action, prev, next_owner, status, note, now):
    task.setdefault("ledger", []).append({
        "ts": now.isoformat(timespec="seconds"), "action": action,
        "actor": ACTOR or prev or next_owner, "from": prev, "to": next_owner,
        "status": status, "note": note or "",
        "evidence_count": len(task.get("evidence", []))})
    return len(task["ledger"])


def apply(task, action, next_owner, status, note, now):
    prev = task.get("owner", "")
    task["owner"], task["status"] = next_owner, status
    task["progress"] = note or task.get("progress", "")
    triggers = {"start": "做完 handoff.py next 交下一棒", "accept": "",
                "advance": f"{next_owner} 做完 next，或 fix 退回 executor"}
    task["waiting_for"] = "" if action in triggers else task.get("waiting_for", "")
    task["next_trigger"] = triggers.get(action, task.get("next_trigger", ""))
    if action == "start":
        task["started_at"] = now.isoformat(timespec="seconds")
    if action == "accept":
        task["cleared"], task["yu_verdict"] = False, "pending"
    if action in ("advance", "accept"):
        scan_evidence(task)
    # checkpoint 只套明確宣告的下一檢查點/截止，過期不自動 +24h（Auditor）
    candidate = task.pop("next_checkpoint_at", "") or task.get("deadline")
    if candidate:
        task["checkpoint_at"] = candidate
    task["updated_at"] = now.isoformat(timespec="seconds")
    task["updated_by"] = ACTOR or prev
    n = append_ledger(task, action, prev, next_owner, status, note, now)
    return f"{save(task)} ledger#{n}"


def confirm(task_id, action_key, required):
    """摩擦確認：60 秒窗內累計，達 required 次才真執行。回傳還差幾次。"""
    if required <= 1:
        return 0
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    path = os.path.join(STATE_DIR, task_id + ".json")
    now_ts = time.time()
    state = read_json(path, {})
    if state.get("key") != action_key or now_ts - state.get("ts", 0) > CONFIRM_WINDOW:
        state = {"key": action_key, "count": 0}
    state["count"] += 1
    state["ts"] = now_ts
    if state["count"] >= required:
        with contextlib.suppress(OSError):
            os.remove(path)
        return 0
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f)
    with contextlib.suppress(PermissionError):
        os.chmod(path, 0o600)
    return required - state["count"]


def auto_create(task_id, title, executor):
    """next 代號自動建檔並開工：預設 chain executor→Auditor→Coordinator 去重。"""
    now = datetime.now(CST)
    seq = [executor, "Auditor", "Coordinator"]
    task = {"id": task_id, "title": title or task_id, "owner": executor,
            "executor": executor, "audit_owner": "Auditor",
            "acceptance_owner": "Coordinator",
            "chain": [x for i, x in enumerate(seq) if x not in seq[:i]],
            "status": "進行中", "progress": title or "開工", "waiting_for": "",
            "next_trigger": f"{executor} 做完 next 交下一棒",
            "checkpoint_at": "", "deadline": "", "evidence": [],
            "started_at": now.isoformat(timespec="seconds"),
            "created_at": now.isoformat(timespec="seconds"),
            "updated_at": now.isoformat(timespec="seconds"),
            "updated_by": executor}
    n = append_ledger(task, "new", "", executor, "進行中", task["title"], now)
    os.makedirs(TASKS_DIR, exist_ok=True)
    print(f"已自動建檔並開工：{save(task)} ledger#{n}（進行中，owner={executor}）")
    return 0


def cmd_next(argv):
    task_id, note = None, ""
    for arg in argv[2:]:
        if arg.startswith("task-"):
            task_id = arg
        elif "-" in arg and all(c.islower() or c.isdigit() or c == "-" for c in arg):
            task_id = "task-" + arg  # 代號簡寫
        else:
            note = arg
    if not task_id:
        mine = [t for t in all_tasks() if t.get("status") == "進行中"
                and (not ACTOR or t.get("owner") == ACTOR)]
        if len(mine) == 1:
            task_id = mine[0]["id"]
        elif not mine:
            print("手上沒有進行中任務，請指定 task_id（等待中 start 也要指定）")
            return 2
        else:
            print("手上多件進行中，請選一件：")
            for t in mine:
                print(f"  {t['id']}  {t.get('title', '')}")
            return 2
    if "/" in task_id or ".." in task_id:
        print(f"STOP task_id 不可含路徑: {task_id!r}")
        return 2
    if not os.path.exists(os.path.join(TASKS_DIR, task_id + ".json")):
        executor = ACTOR if ACTOR in ("Executor", "Auditor", "Coordinator") else "Executor"
        wip = sum(1 for t in all_tasks() if t.get("status") == "進行中"
                  and t.get("owner") == executor)
        left = confirm(task_id, f"new:{executor}", wip + 1 if wip >= 2 else 1)
        if left:
            print(f"即將自動建檔（超載摩擦）：{task_id} owner={executor}"
                  f"；{CONFIRM_WINDOW} 秒內再跑 {left} 次確認")
            return 0
        return auto_create(task_id, note, executor)
    task = load(task_id)
    if stop := chain_stop(task):
        print(stop)
        return 2
    step = plan(task)
    if not step:
        print(f"{task_id} 已完成待 Owner 檢驗，無下一步（owner-pass 封存）")
        return 2
    action, next_owner, status = step
    required = 1  # 一般換手一次推進
    if action == "start":
        wip = sum(1 for t in all_tasks() if t.get("status") == "進行中"
                  and t.get("owner") == next_owner)
        if wip >= 2:
            required = wip + 1  # 摩擦只留超載開工
    left = confirm(task_id, f"{action}:{next_owner}", required)
    if left:
        print(f"即將推進（超載摩擦）：{task.get('title', task_id)} "
              f"{task.get('owner')} → {next_owner}（{status}）"
              f"；{CONFIRM_WINDOW} 秒內再跑 {left} 次確認")
        return 0
    prev = task.get("owner", "")
    ref = apply(task, action, next_owner, status, note, datetime.now(CST))
    print(f"已推進：{task_id} {prev} → {next_owner}（{status}），帳本 {ref}")
    return 0


def cmd_fix(argv):
    if len(argv) < 4 or not argv[3].strip():
        print('fix 必寫一句退回原因：handoff.py fix <task_id> "<原因>"')
        return 2
    task, reason = load(argv[2]), argv[3]
    if stop := chain_stop(task):
        print(stop)
        return 2
    if task.get("executor") not in chain(task):
        print(f"STOP {task['id']}: executor={task.get('executor')!r} "
              f"不在 chain={chain(task)}，不退回")
        return 2
    prev, now = task.get("owner", ""), datetime.now(CST)
    task["owner"] = task.get("executor", prev)
    task["status"] = "進行中"
    task["fix_count"] = int(task.get("fix_count", 0)) + 1
    task["progress"] = f"退回修正：{reason}"
    task["waiting_for"] = ""
    task["next_trigger"] = "executor 修正後 next 交下一棒"
    task["updated_at"] = now.isoformat(timespec="seconds")
    task["updated_by"] = ACTOR or prev
    n = append_ledger(task, "fix", prev, task["owner"], "進行中", reason, now)
    ref = f"{save(task)} ledger#{n}"
    print(f"已退回 {task['owner']}，fix_count={task['fix_count']}，帳本 {ref}")
    return 0


def cmd_yu_pass(argv):
    if os.environ.get("HANDOFF_VIA") != "owner-button" or ACTOR != "Owner":
        print("STOP CLI owner-pass 拒絕：Owner 驗收只走 owner button"
              "，不封存、不改檔")
        return 2
    if len(argv) < 3:
        print("用法: handoff.py owner-pass <task_id>（僅 owner button）")
        return 2
    task = load(argv[2])
    if stop := chain_stop(task):
        print(stop)
        return 2
    if task.get("status") != "完成" or task.get("cleared"):
        print(f"{argv[2]} 不在待 Owner 檢驗清單（status={task.get('status')}）")
        return 2
    left = confirm(argv[2], "owner-pass", 2)  # 摩擦：封存連跑兩次
    if left:
        print(f"即將 Owner 驗收封存：{task.get('title', argv[2])}"
              f"；{CONFIRM_WINDOW} 秒內再跑 {left} 次確認")
        return 0
    now = datetime.now(CST)
    prev = task.get("owner", "")
    task["cleared"], task["yu_verdict"] = True, "pass"
    task["cleared_at"] = now.isoformat(timespec="seconds")
    task["updated_at"] = task["cleared_at"]
    task["updated_by"] = "Owner"
    append_ledger(task, "owner-pass", prev, prev, "完成", "Owner 驗收通過", now)
    save(task)
    archive = os.path.join(TASKS_DIR, "archive")
    os.makedirs(archive, exist_ok=True)
    os.replace(os.path.join(TASKS_DIR, task["id"] + ".json"),
               os.path.join(archive, task["id"] + ".json"))
    print(f"Owner 驗收通過，{task['id']} 已清空封存，生產力 +1")
    return 0


def main(argv):
    commands = {"next": cmd_next, "fix": cmd_fix, "owner-pass": cmd_yu_pass}
    if len(argv) >= 2 and argv[1] in commands:
        return commands[argv[1]](argv)
    if len(argv) >= 2 and (argv[1] == "new" or
                           (len(argv) >= 4 and argv[2] in ("done", "pass", "accept", "fix"))):
        print("STOP legacy/new 已退場（legacy 可繞 audit）："
              "開新用 next <代號> 自動建檔，換手用 next，退回用 fix")
        return 2
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
