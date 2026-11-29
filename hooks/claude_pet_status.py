"""Claude Code 钩子: 给桌宠写状态和任务进度。

用法(在 settings.json 的 hooks 里调用):  py claude_pet_status.py <状态>
  running  正在工作      done  做完了      failed  出错了      idle  会话结束
  notify   通知: 根据钩子输入判断是“等你批准”(waiting) 还是“等你回复”(input)

写两个文件:
  ~/.claude/pet_status.json  当前状态(多个钩子并行时, 晚到的旧状态不会覆盖新状态)
  ~/.claude/pet_tasks.json   每个会话的任务清单和进度(来自 update_plan / TodoWrite / wrap_up)
"""
import json
import os
import sys
import time

HOME = os.path.join(os.path.expanduser("~"), ".claude")
STATUS_FILE = os.path.join(HOME, "pet_status.json")
TASK_FILE = os.path.join(HOME, "pet_tasks.json")
KEEP_SESSIONS = 8


def write_json(path, obj):
    tmp = path + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_status(state, started, data):
    if state == "notify":
        kind = str(data.get("notification_type", "")).lower()
        msg = str(data.get("message", "")).lower()
        state = "input" if ("idle" in kind or "waiting for your input" in msg) else "waiting"
    old = read_json(STATUS_FILE, {})
    try:
        if float(old.get("time", 0)) > started:
            return
    except (TypeError, ValueError):
        pass
    write_json(STATUS_FILE, {"state": state, "time": started, "session": str(data.get("session_id", ""))})


def _items(raw, text_keys):
    out = []
    for it in raw or []:
        if isinstance(it, dict):
            text = next((str(it[k]) for k in text_keys if it.get(k)), "")
            out.append({"content": text, "status": str(it.get("status", "pending"))})
    return out


def update_tasks(data):
    tool = str(data.get("tool_name", ""))
    ti = data.get("tool_input") or {}
    if not isinstance(ti, dict):
        return
    is_plan = tool.endswith("update_plan")
    is_todo = tool == "TodoWrite"
    is_wrap = tool.endswith("__wrap_up")
    if not (is_plan or is_todo or is_wrap):
        return
    sid = str(data.get("session_id") or "unknown")
    db = read_json(TASK_FILE, {})
    sessions = db.get("sessions") if isinstance(db.get("sessions"), dict) else {}
    s = sessions.get(sid, {})
    items = s.get("items", [])
    if is_todo:
        items = _items(ti.get("todos"), ("content", "activeForm"))
    elif is_plan:
        if isinstance(ti.get("items"), list):
            items = _items(ti["items"], ("content",))
        if ti.get("advance"):
            cur = next((i for i, it in enumerate(items) if it["status"] == "in_progress"), None)
            if cur is not None:
                items[cur]["status"] = "completed"
            nxt = next((i for i, it in enumerate(items) if it["status"] == "pending"), None)
            if nxt is not None:
                items[nxt]["status"] = "in_progress"
        for d in ti.get("done") or []:
            try:
                if 1 <= int(d) <= len(items):
                    items[int(d) - 1]["status"] = "completed"
            except (TypeError, ValueError):
                pass
        try:
            st = int(ti.get("start") or 0)
        except (TypeError, ValueError):
            st = 0
        if 1 <= st <= len(items):
            items[st - 1]["status"] = "in_progress"
    elif is_wrap:
        for it in items:
            it["status"] = "completed"
    s.update({"items": items, "cwd": str(data.get("cwd", s.get("cwd", ""))), "updated": time.time()})
    sessions[sid] = s
    recent = sorted(sessions.items(), key=lambda kv: kv[1].get("updated", 0), reverse=True)[:KEEP_SESSIONS]
    write_json(TASK_FILE, {"sessions": dict(recent)})


def main():
    started = time.time()
    state = sys.argv[1] if len(sys.argv) > 1 else "idle"
    data = {}
    try:
        raw = sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
        if raw.strip():
            data = json.loads(raw)
    except Exception:
        pass
    if not isinstance(data, dict):
        data = {}
    try:
        update_tasks(data)
    except Exception:
        pass
    write_status(state, started, data)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
