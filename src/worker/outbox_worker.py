"""Outbox Worker：把 MySQL 权威库的事件幂等投影到 MongoDB 派生库。

单 Worker 串行消费，按 event_id 升序处理，保证同一工号的事件顺序；
投影以工号为唯一键 upsert，并用 version 防止旧事件覆盖新数据。
"""

import json
import sys
import time
from datetime import datetime
from pathlib import Path

from bson.decimal128 import Decimal128
from pymongo.errors import PyMongoError

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config
from src.db.mongo import get_db
from src.db.mysql import mysql_cursor

SUPPORTED_EVENTS = {
    "EMPLOYEE_CREATED",
    "EMPLOYEE_UPDATED",
    "EMPLOYEE_DELETED",
    "EMPLOYEE_RESTORED",
    "SALARY_CHANGED",
}


def recover_processing():
    """启动时把上次异常退出留下的 PROCESSING 事件恢复为 NEW。"""
    with mysql_cursor(commit=True) as cur:
        cur.execute("UPDATE outbox_event SET status='NEW' WHERE status='PROCESSING'")
        return cur.rowcount


def claim_events(limit=Config.OUTBOX_BATCH_SIZE):
    """在一个短事务内领取一批 NEW 事件并置为 PROCESSING。"""
    with mysql_cursor(commit=True) as cur:
        cur.execute(
            "SELECT event_id, aggregate_id, event_type, payload, created_at "
            "FROM outbox_event WHERE status='NEW' "
            "ORDER BY event_id LIMIT %s FOR UPDATE SKIP LOCKED",
            (limit,),
        )
        rows = cur.fetchall()
        if not rows:
            return []
        event_ids = [row["event_id"] for row in rows]
        placeholders = ",".join(["%s"] * len(event_ids))
        cur.execute(
            f"UPDATE outbox_event SET status='PROCESSING' "
            f"WHERE event_id IN ({placeholders})",
            event_ids,
        )
        return rows


def _payload(event):
    payload = event["payload"]
    if isinstance(payload, str):
        return json.loads(payload)
    return payload


def _to_decimal128(value):
    return Decimal128(str(value))


def project(event):
    """把单个事件幂等投影到 MongoDB，返回 (结果, 投影前文档, 负载)。"""
    payload = _payload(event)
    event_type = event["event_type"]
    if event_type not in SUPPORTED_EVENTS:
        raise ValueError(f"未知事件类型：{event_type}")

    emp_no = payload["emp_no"]
    collection = get_db().employee_view
    existing = collection.find_one({"emp_no": emp_no}, {"_id": 0})

    incoming_version = int(payload["version"])
    if existing is not None and int(existing.get("version", -1)) >= incoming_version:
        return "skipped", existing, payload

    doc = {
        "emp_no": emp_no,
        "name": payload["name"],
        "dept_id": int(payload["dept_id"]),
        "dept_name": payload["dept_name"],
        "salary": _to_decimal128(payload["salary"]),
        "hire_date": datetime.fromisoformat(payload["hire_date"]),
        "status": int(payload["status"]),
        "is_deleted": int(payload["is_deleted"]),
        "version": incoming_version,
        "updated_at": datetime.utcnow(),
    }
    collection.update_one(
        {"emp_no": emp_no},
        {
            "$set": doc,
            "$setOnInsert": {
                "profile": {"skills": [], "projects": [], "certificates": []}
            },
        },
        upsert=True,
    )
    return "applied", existing, payload


def mark_done(event_id):
    with mysql_cursor(commit=True) as cur:
        cur.execute(
            "UPDATE outbox_event SET status='DONE', last_error=NULL "
            "WHERE event_id=%s AND status='PROCESSING'",
            (event_id,),
        )


def mark_retry(event_id, error):
    message = (error or "")[:255]
    with mysql_cursor(commit=True) as cur:
        cur.execute(
            "SELECT retry_count FROM outbox_event WHERE event_id=%s",
            (event_id,),
        )
        row = cur.fetchone()
        if not row:
            return
        retry_count = int(row["retry_count"]) + 1
        if retry_count >= Config.OUTBOX_MAX_RETRY:
            cur.execute(
                "UPDATE outbox_event SET status='FAILED', retry_count=%s, "
                "last_error=%s WHERE event_id=%s",
                (retry_count, message, event_id),
            )
            print(f"[ALERT] 事件 {event_id} 达到最大重试次数，已置为 FAILED：{message}")
        else:
            cur.execute(
                "UPDATE outbox_event SET status='NEW', retry_count=%s, "
                "last_error=%s WHERE event_id=%s",
                (retry_count, message, event_id),
            )


def _reset_pending(event_ids):
    if not event_ids:
        return
    placeholders = ",".join(["%s"] * len(event_ids))
    with mysql_cursor(commit=True) as cur:
        cur.execute(
            f"UPDATE outbox_event SET status='NEW' "
            f"WHERE event_id IN ({placeholders}) AND status='PROCESSING'",
            event_ids,
        )


def _latency_ms(created_at):
    if created_at is None:
        return None
    return max(0.0, (datetime.now() - created_at).total_seconds() * 1000.0)


def log_operation(event, before, after, result, latency_ms):
    get_db().operation_log.insert_one(
        {
            "event_id": event["event_id"],
            "action": event["event_type"],
            "emp_no": event["aggregate_id"],
            "before": before,
            "after": after,
            "operator": "outbox-worker",
            "result": result,
            "latency_ms": latency_ms,
            "created_at": datetime.utcnow(),
        }
    )


def refresh_dept_stats():
    """按当前 employee_view 重建部门统计，供报表快速读取。"""
    db = get_db()
    pipeline = [
        {"$match": {"is_deleted": 0, "dept_name": {"$ne": None}}},
        {
            "$group": {
                "_id": "$dept_name",
                "headcount": {"$sum": 1},
                "avg_salary": {"$avg": "$salary"},
                "max_salary": {"$max": "$salary"},
                "min_salary": {"$min": "$salary"},
            }
        },
        {"$sort": {"headcount": -1, "_id": 1}},
        {
            "$project": {
                "_id": 0,
                "dept_name": "$_id",
                "headcount": 1,
                "avg_salary": 1,
                "max_salary": 1,
                "min_salary": 1,
            }
        },
    ]
    rows = list(db.employee_view.aggregate(pipeline))
    now = datetime.utcnow()
    db.dept_stats.delete_many({})
    if rows:
        db.dept_stats.insert_many([{**row, "refreshed_at": now} for row in rows])


def run_once():
    """处理一批事件，返回本批成功投影/跳过的条数。"""
    events = claim_events()
    if not events:
        return 0

    processed = 0
    for index, event in enumerate(events):
        try:
            result, before, payload = project(event)
            latency_ms = _latency_ms(event["created_at"])
            log_operation(event, before, payload, result, latency_ms)
            mark_done(event["event_id"])
            processed += 1
            print(
                f"event {event['event_id']} {event['event_type']} "
                f"{event['aggregate_id']} -> {result} ({latency_ms:.1f} ms)"
            )
        except Exception as exc:
            print(f"[ERROR] 事件 {event['event_id']} 投影失败：{exc}")
            mark_retry(event["event_id"], str(exc))
            _reset_pending([item["event_id"] for item in events[index + 1:]])
            break

    try:
        refresh_dept_stats()
    except Exception as exc:
        print(f"[WARN] 刷新 dept_stats 失败：{exc}")

    return processed


def main():
    recovered = recover_processing()
    if recovered:
        print(f"已恢复 {recovered} 条 PROCESSING 事件为 NEW")
    print("Outbox Worker 已启动，Ctrl+C 退出。")
    try:
        while True:
            processed = run_once()
            if processed == 0:
                time.sleep(Config.OUTBOX_POLL_INTERVAL)
    except KeyboardInterrupt:
        print("Worker 已停止。")


if __name__ == "__main__":
    main()
