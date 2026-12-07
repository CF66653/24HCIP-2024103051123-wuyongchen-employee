"""两库对账脚本：只报告差异，不自动修复。

检查项：

1. 缺档：MySQL 中存在、MongoDB employee_view 中无对应文档。
2. 多余：MongoDB 中存在、MySQL 已无此员工。
3. 薪资差异：两库 salary 不一致。
4. 状态差异：在职状态 / 软删除标记不一致。

输出：控制台清单 + 已应用事件的同步延迟 P50/P95。
差异条数为 0 时退出码为 0，否则为 1。
"""

import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from bson.decimal128 import Decimal128

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.db.mongo import get_db
from src.db.mysql import mysql_cursor


def _to_decimal(value):
    if value is None:
        return None
    if isinstance(value, Decimal128):
        value = value.to_decimal()
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _percentile(values, ratio):
    if not values:
        return None
    ordered = sorted(values)
    index = int(round((len(ordered) - 1) * ratio))
    return ordered[index]


def check():
    with mysql_cursor() as cur:
        cur.execute(
            "SELECT emp_no, name, salary, status, is_deleted, version "
            "FROM employee ORDER BY emp_no"
        )
        mysql_rows = cur.fetchall()

    mongo_rows = list(get_db().employee_view.find({}, {"_id": 0}))
    mysql_map = {row["emp_no"]: row for row in mysql_rows}
    mongo_map = {row["emp_no"]: row for row in mongo_rows}

    differences = []
    for emp_no, row in mysql_map.items():
        mongo = mongo_map.get(emp_no)
        if not mongo:
            state = "已删除" if int(row["is_deleted"]) == 1 else "在职"
            differences.append(("缺档", emp_no, f"MySQL 中存在（{state}），MongoDB 无文档"))
            continue

        mysql_salary = _to_decimal(row["salary"])
        mongo_salary = _to_decimal(mongo.get("salary"))
        if mysql_salary != mongo_salary:
            differences.append(
                ("薪资", emp_no, f"MySQL={mysql_salary}, MongoDB={mongo_salary}")
            )

        mysql_status = (int(row["status"]), int(row["is_deleted"]))
        mongo_status = (int(mongo.get("status", -1)), int(mongo.get("is_deleted", -1)))
        if mysql_status != mongo_status:
            differences.append(
                (
                    "状态",
                    emp_no,
                    f"MySQL status/is_deleted={mysql_status}, "
                    f"MongoDB={mongo_status}",
                )
            )

    for emp_no in mongo_map:
        if emp_no not in mysql_map:
            differences.append(("多余", emp_no, "MongoDB 中存在，MySQL 已无此员工"))

    latency_rows = list(
        get_db().operation_log.find(
            {"result": "applied", "latency_ms": {"$exists": True}},
            {"_id": 0, "latency_ms": 1},
        )
    )
    latencies = [float(row["latency_ms"]) for row in latency_rows]
    p50 = _percentile(latencies, 0.50)
    p95 = _percentile(latencies, 0.95)

    print(f"MySQL 员工数: {len(mysql_rows)}")
    print(f"MongoDB 文档数: {len(mongo_rows)}")
    if differences:
        print(f"差异总数: {len(differences)}")
        for category, emp_no, detail in differences:
            print(f"[{category}] {emp_no} {detail}")
    else:
        print("差异总数: 0")

    if latencies:
        print(
            f"已应用事件同步延迟 P50: {p50:.1f} ms, P95: {p95:.1f} ms "
            f"(样本 {len(latencies)})"
        )
    else:
        print("已应用事件同步延迟: 暂无样本")

    return 0 if not differences else 1


def main():
    return check()


if __name__ == "__main__":
    sys.exit(main())
