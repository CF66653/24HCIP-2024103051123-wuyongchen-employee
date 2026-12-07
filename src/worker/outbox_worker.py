"""Outbox Worker 骨架。

职责（实现时按步骤补全）：

1. 领取事件：从 outbox_event 取 status='NEW' 的记录，按 event_id 升序，
   用 SELECT ... FOR UPDATE SKIP LOCKED 或状态 CAS 抢占，避免多 Worker 重复处理。
2. 保证顺序：同一 aggregate_id（工号）的事件必须按 event_id 顺序应用；
   若并行消费，需要按工号哈希分片并在报告中说明依据。
3. 幂等投影：以工号为过滤条件 update_one(..., upsert=True) 覆盖写
   employee_view；同步刷新 dept_stats；写入 operation_log。
4. 结果标记：成功置 DONE；失败 retry_count+1，超过 OUTBOX_MAX_RETRY
   置 FAILED 并输出告警。
5. 延迟统计：记录 created_at 到投影完成的耗时，供报告输出 P50 / P95。
"""

import time

from src.config import Config


def fetch_pending(limit=Config.OUTBOX_BATCH_SIZE):
    """领取待投递事件（TODO：实现状态抢占，返回事件列表）。"""
    raise NotImplementedError("TODO: 从 outbox_event 领取 status='NEW' 的事件")


def project(event):
    """把单个事件幂等投影到 MongoDB（TODO：按 event_type 分支处理）。"""
    raise NotImplementedError("TODO: 实现 employee_view / dept_stats / operation_log 投影")


def mark_done(event_id):
    """事件投递成功，置为 DONE（TODO）。"""
    raise NotImplementedError("TODO: 更新事件状态为 DONE")


def mark_failed(event_id, error):
    """事件投递失败，重试次数加一或置为 FAILED（TODO）。"""
    raise NotImplementedError("TODO: 更新重试次数与错误信息")


def run_once():
    """处理一批事件，返回本批处理条数（TODO）。"""
    raise NotImplementedError("TODO: 实现单批处理流程")


def main():
    print("Outbox Worker 骨架已启动（业务逻辑待实现），Ctrl+C 退出。")
    try:
        while True:
            time.sleep(Config.OUTBOX_POLL_INTERVAL)
    except KeyboardInterrupt:
        print("Worker 已停止。")


if __name__ == "__main__":
    main()
