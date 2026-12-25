"""Local Codex dialogue index. No model calls, session edits or transcript cache."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from compression import zstd

HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
ROOTS = (HOME / "sessions", HOME / "archived_sessions")
PAGE = 28
STATES = ("observe", "pending", "discuss", "declined", "applied", "retired")
UTC = timezone.utc


def encode(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def stamp(t):
    return datetime.fromisoformat(t).astimezone(UTC).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, UTC).astimezone().isoformat(timespec="seconds")


def files(pattern="rollout-*"):
    for root in ROOTS:
        if root.is_dir():
            for p in sorted(root.rglob(pattern)):
                if p.name.endswith((".jsonl", ".jsonl.zst")) and p.resolve().is_relative_to(root.resolve()) and not p.is_symlink():
                    yield p


def source(p):
    return (zstd.open if p.suffix == ".zst" else open)(p, "rt", encoding="utf-8-sig")


def metadata(f):
    header = json.loads(next(f, "{}"))
    require(header.get("type") == "session_meta", "未知会话头")
    meta = header["payload"]
    if isinstance(meta.get("source"), dict) or meta.get("source") in ("exec", "mcp"):
        return None, None
    scope = [meta.get("creator_account_id"), meta.get("creator_user_id")]
    require(all(scope), "会话缺少账号标识")
    return str(UUID(meta["id"])), digest(scope)


def current_owner():
    tid = str(UUID(os.environ.get("CODEX_THREAD_ID", "")))
    owners = set()
    for p in files("rollout-*" + tid + "*"):
        with source(p) as f:
            who, owner = metadata(f)
            if who == tid:
                owners.add(owner)
    require(len(owners) == 1, "无法从当前 Codex 会话确认唯一账号，未读取其他会话。")
    return owners.pop(), tid


def mask(s):
    s = re.sub(r"(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)", "[密钥]", s)
    s = re.sub(r"(?im)(?:password|passwd|secret|authorization|cookie|api[_-]?key|token|口令|密码|密钥|令牌)\b[\"']?\s*(?:[=:：]|是|为)\s*[^\n]+", "[敏感内容]", s)
    s = re.sub(r"(?i)\b(?:sk-|gh[pousr]_|bearer\s+)\S+|[a-zA-Z0-9_+/=-]{32,}", "[凭据或长串]", s)
    s = re.sub(r"(?i)https?://[^\s)）]+|[\w.+-]+@[\w.-]+|\b(?:\d{1,3}\.){3}\d{1,3}\b|[A-Z]:[/\\][^\r\n，。<>\" ]+", "[地址]", s)
    return " ".join(s.split())


def human(s):
    s = s.strip()
    if s.startswith(("# AGENTS.md instructions", "<environment_context>", "<turn_aborted>", "<subagent_notification", "<skill>", "<permissions instructions>", "<heartbeat>", "<automation", "<app-context>")):
        return ""
    if s.startswith("# Files mentioned by the user:"):
        s = s.partition("# My request:")[2]
    s = re.sub(r"(?is)<send_user_message_question_reply>.*?(?:</send_user_message_question_reply>|\Z)|<image name=.*?</image>", "", s)
    return mask(s)


def read_turns(f, tid):
    """Do not associate an interrupted/previous turn with a later answer."""
    turn = None
    for line in f:
        if not line.strip():
            continue
        if not line.endswith("\n"):
            try:
                json.loads(line)
            except ValueError:
                break  # writer has not finished the last record
        msg = json.loads(line)
        d, kind = msg["payload"], msg["type"]
        typ = d.get("type")
        if kind == "event_msg" and typ == "task_started":
            turn = d.get("turn_id")
            users, answer, when = [], "", None
        elif turn and kind == "response_item" and typ == "message":
            if d.get("role") == "user":
                text = human(" ".join(c.get("text", "") for c in d["content"]))
                if text:
                    users.append(text)
                    when = when or stamp(msg["timestamp"])
            elif d.get("role") == "assistant" and d.get("phase") == "final_answer":
                answer = mask(" ".join(c.get("text", "") for c in d["content"]))
        elif turn and kind == "event_msg" and typ in ("task_complete", "turn_aborted"):
            if users and d.get("turn_id") == turn:
                yield dict(turn=turn, thread=tid, time=when, users=users,
                           answer=answer, stopped=typ == "turn_aborted")
            turn = None


def clip(s, size):
    return s if len(s) <= size else s[:size*3//4] + "…" + s[-size//4:]


def excerpt(item):
    return {"date": iso(item["time"]), "session": digest(item["thread"])[:8],
            "user": clip(" / ".join(item["users"]), 220),
            "answer": clip(item["answer"], 110), "interrupted": item["stopped"]}


def estimate(row):
    # Rough estimate of mixed Chinese/Latin material plus its JSON wrapper.
    s = encode(row)
    return math.ceil(sum(0.3 if c.isascii() else 0.85 for c in s) + 6)


def identity(row):
    return digest([row["turn"], row["users"]])


def database(owner, create):
    directory = HOME / "collaboration-review"
    file = directory / (owner + ".sqlite3")
    if not create and not file.exists():
        return None
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    db = sqlite3.connect(file if create else file.as_uri() + "?mode=ro", uri=not create, timeout=5)
    db.row_factory = sqlite3.Row
    if create:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS items (
          id INTEGER PRIMARY KEY, k TEXT UNIQUE, tid TEXT, ts REAL, fingerprint TEXT,
          cost INTEGER, done INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS pending ON items(done,ts);
        CREATE TABLE IF NOT EXISTS topics (
          key TEXT PRIMARY KEY, state TEXT, note TEXT, refs TEXT, applied TEXT, updated TEXT);
        """)
        db.execute("BEGIN IMMEDIATE")
    return db


def scan(db, owner, current, confirmed=None):
    now = datetime.now(UTC)
    start = (now - timedelta(days=30)).timestamp()
    done = set()
    if db:
        v = db.execute("SELECT value FROM settings WHERE name='since'").fetchone()
        if v:
            start = float(v[0])
        done = {r[0] for r in db.execute("SELECT k FROM items WHERE done=1")}
    candidates, skipped, unrelated = {}, [], 0
    for p in files():
        try:
            if p.stat().st_mtime < start:
                continue
            with source(p) as f:
                tid, acct = metadata(f)
                if acct != owner or tid == current:
                    unrelated += 1
                    continue
                for row in read_turns(f, tid):
                    if not start <= row["time"] <= now.timestamp() or any(
                            "$collaboration-review" in u or "<skill>" in u for u in row["users"]):
                        continue
                    k = identity(row)
                    if k in done or k in candidates:
                        continue
                    candidates[k] = (tid, row["time"], digest(row), estimate(excerpt(row)))
        except (OSError, ValueError, KeyError, TypeError, EOFError, zstd.ZstdError):
            skipped.append(digest(p.name)[:8])
    # The conversation establishes consent. Bind it to exactly the previewed
    # data, without persisting history, a queue or a consent flag on estimate.
    preview = digest([owner, current, candidates, sorted(skipped)])[:24]
    if confirmed is not None:
        require(confirmed == preview, "预览与当前材料不一致，请重新预估并等待用户确认。")
        require(candidates, "没有待分析内容，无需启动。")
        db.execute("INSERT OR IGNORE INTO settings VALUES('since',?)", (str(start),))
        db.execute("DELETE FROM items WHERE done=0")
        db.executemany("INSERT INTO items(k,tid,ts,fingerprint,cost) VALUES(?,?,?,?,?)",
                       [(k,*v) for k,v in candidates.items()])
    return dict(preview=preview, since=iso(start), to=iso(now.timestamp()), turns=len(candidates),
                sessions=len({v[0] for v in candidates.values()}),
                approximate_material_tokens=sum(v[3] for v in candidates.values()),
                unreadable_files=skipped, excluded_files=unrelated)


def recover(owner, refs):
    wanted = {x["k"]: x for x in refs}
    found = {}
    for p in files():
        if not any(x["tid"] in p.name for x in wanted.values()):
            continue
        with source(p) as f:
            tid, acct = metadata(f)
            if acct != owner or not any(tid == x["tid"] for x in wanted.values()):
                continue
            for row in read_turns(f, tid):
                k = identity(row)
                if k in wanted and wanted[k]["tid"] == tid and digest(row) == wanted[k]["fingerprint"]:
                    found[wanted.pop(k)["id"]] = row
        if not wanted:
            break
    require(not wanted, "来源不可用或已变化。不要引用或还原已删除的内容。待处理批次可重新 start。")
    return found


def require_run(db, current, run_id):
    active = db.execute("SELECT value FROM settings WHERE name='active_run'").fetchone()
    require(run_id and active and active[0] == digest([current, run_id]),
            "缺少本次已确认复盘的有效标识，请先预估并等待确认。")


def reference(db, owner, current, run_id, idx, quote):
    ref = db.execute("SELECT * FROM items WHERE id=?", (idx,)).fetchone()
    require(ref, "找不到该编号")
    if not ref["done"]:
        require_run(db, current, run_id)
    row = recover(owner, [ref])[idx]
    result = {"id":idx, "date":iso(row["time"]), "url":"codex://threads/" + row["thread"]}
    if quote:
        require(2 <= len(quote) <= 160 and any(quote in u for u in row["users"]), "原话与该编号用户消息不符，禁止引用")
        result["verified"] = quote
    else:
        result.update(user=clip(" / ".join(row["users"]), 1200), answer=clip(row["answer"], 1300))
    return result


def page(db, owner):
    refs = list(db.execute("SELECT * FROM items WHERE done=0 ORDER BY ts,id LIMIT ?", (PAGE,)))
    if not refs:
        return [], {"remaining":0}
    rows = recover(owner, refs)
    token = digest([(x["id"],x["fingerprint"]) for x in refs])[:24]
    return refs, {"rows":[dict(id=x["id"], **excerpt(rows[x["id"]])) for x in refs],
                  "remaining":db.execute("SELECT count(*) FROM items WHERE done=0").fetchone()[0],
                  "receipt":token}


def topics(db):
    if not db:
        return []
    return [dict(dict(r), refs=json.loads(r["refs"])) for r in db.execute(
        "SELECT * FROM topics ORDER BY updated DESC")]


def update(db, changes, allowed, feedback=False):
    require(isinstance(changes, list), "应提供 JSON 数组")
    for change in changes:
        require(isinstance(change,dict) and set(change) <= {"key","state","note","refs"}, "未知字段")
        key, state, note = (change[x] for x in ("key","state","note"))
        require(re.fullmatch("[a-z][a-z0-9_-]{1,49}", key), "不合法的主题名")
        require(state in STATES and (feedback or state in ("observe","pending")), "分析阶段不能替用户做决定")
        require(0 < len(note) <= 240 and mask(note) == note, "请用简短、脱敏的单行摘要")
        old = db.execute("SELECT * FROM topics WHERE key=?", (key,)).fetchone()
        ids = change.get("refs", [])
        require(isinstance(ids, list) and all(type(i) is int and i in allowed for i in ids), "只能增加本批次证据")
        require((feedback and old and not ids) or (not feedback and ids), "反馈需指定已有主题，分析需附本页证据")
        if old and not feedback:
            require(old["state"] not in ("declined","retired"), "已拒绝或停用的主题不能自动恢复")
            if old["state"] in ("pending","discuss") and state == "observe":
                state = old["state"]
            if old["state"] == "applied":
                require(all(allowed[i] > stamp(old["applied"]) for i in ids), "效果证据必须来自实施以后")
                if state == "observe":
                    state = "applied"
        previous = json.loads(old["refs"]) if old else []
        applied = old["applied"] if old else None
        when = datetime.now(UTC).astimezone().isoformat()
        if feedback and state == "applied":
            applied = when
        db.execute("INSERT OR REPLACE INTO topics VALUES (?,?,?,?,?,?)",
                   (key,state,note,encode(list(dict.fromkeys(previous+ids))),applied,when))


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="op",required=True)
    for name in ("estimate","status","feedback"):
        cmds.add_parser(name)
    cmds.add_parser("start").add_argument("--confirmed", required=True, metavar="PREVIEW")
    cmds.add_parser("page").add_argument("--run", required=True)
    save = cmds.add_parser("save")
    save.add_argument("receipt")
    save.add_argument("--run", required=True)
    proof = cmds.add_parser("proof")
    proof.add_argument("--run")
    proof.add_argument("id",type=int)
    proof.add_argument("quote",nargs="?")
    args = parser.parse_args()
    require(os.environ.get("CODEX_THREAD_ID"), "需要在 Codex 会话中运行，未找到当前会话 ID。")
    owner, current = current_owner()
    op = args.op
    data = json.load(sys.stdin) if op in ("save","feedback") else None
    db = database(owner, op in ("start","save","feedback"))
    try:
        if op in ("estimate","start"):
            result = scan(db,owner,current,getattr(args, "confirmed", None))
            if op=="start":
                result["run"] = uuid4().hex[:20]
                db.execute("INSERT OR REPLACE INTO settings VALUES('active_run',?)",
                           (digest([current, result["run"]]),))
                result["topics"] = topics(db)
        elif op=="status":
            result = dict(topics=topics(db), remaining=db.execute(
                "SELECT count(*) FROM items WHERE done=0").fetchone()[0] if db else 0)
        else:
            require(db, "没有复盘记录")
            if op=="proof":
                result = reference(db,owner,current,args.run,args.id,args.quote)
            elif op=="feedback":
                update(db,data,{},True)
                result = {"updated":len(data)}
            else:
                require_run(db, current, args.run)
                refs,result = page(db,owner)
                if op=="save":
                    require(refs and args.receipt == result.get("receipt"), "批次已变更或已提交，请重新查看 page")
                    update(db,data,{r["id"]:r["ts"] for r in refs})
                    db.executemany("UPDATE items SET done=1 WHERE id=?", [(r["id"],) for r in refs])
                    result = {"saved":len(refs),"remaining":result["remaining"]-len(refs)}
                    if not result["remaining"]:
                        db.execute("DELETE FROM settings WHERE name='active_run'")
        if db:
            db.commit()
        return result
    finally:
        if db:
            db.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8-sig")
    try:
        print(encode(run()))
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, EOFError, zstd.ZstdError) as e:
        print(encode({"error":str(e) if isinstance(e,ValueError) else type(e).__name__,
                      "action":"未确认的批次不计为完成。核实来源、账号和权限后重试。"}))
        sys.exit(1)

