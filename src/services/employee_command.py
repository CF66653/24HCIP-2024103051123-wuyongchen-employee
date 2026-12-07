"""员工写命令（F3 新增）。

所有写操作只经过 MySQL 权威库：
- 工号由 emp_no_seq 原子分配；
- 员工主档与 Outbox 事件在同一事务内写入；
- 不在本模块写 MongoDB。
"""

import json
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import pymysql

from src.db.mysql import mysql_cursor

# 新增表单允许的字段白名单：工号、状态、版本号等一律由服务端决定
ALLOWED_FIELDS = {"name", "dept_id", "salary", "hire_date"}

_MAX_SALARY = Decimal("99999999.99")


class CommandError(Exception):
    """可以直接展示给用户的业务错误。"""


def create_employee(form):
    """校验表单并创建员工，返回系统生成的工号。"""
    data = _validate(form)

    try:
        with mysql_cursor(commit=True) as cur:
            cur.execute(
                "SELECT dept_name FROM department WHERE dept_id = %s",
                (data["dept_id"],),
            )
            dept = cur.fetchone()
            if not dept:
                raise CommandError("所选部门不存在")

            emp_no = _next_emp_no(cur)
            cur.execute(
                "INSERT INTO employee "
                "(emp_no, name, dept_id, salary, hire_date, status, is_deleted, version) "
                "VALUES (%s, %s, %s, %s, %s, 1, 0, 0)",
                (
                    emp_no,
                    data["name"],
                    data["dept_id"],
                    data["salary"],
                    data["hire_date"],
                ),
            )

            payload = {
                "emp_no": emp_no,
                "name": data["name"],
                "dept_id": data["dept_id"],
                "dept_name": dept["dept_name"],
                "salary": str(data["salary"]),
                "hire_date": data["hire_date"].isoformat(),
                "status": 1,
                "is_deleted": 0,
                "version": 0,
                "profile": {"skills": [], "projects": [], "certificates": []},
            }
            cur.execute(
                "INSERT INTO outbox_event (aggregate_id, event_type, payload) "
                "VALUES (%s, %s, %s)",
                (emp_no, "EMPLOYEE_CREATED", json.dumps(payload, ensure_ascii=False)),
            )
    except pymysql.MySQLError as exc:
        raise CommandError(f"数据库写入失败：{exc}") from exc

    return emp_no


def _validate(form):
    extra = set(form.keys()) - ALLOWED_FIELDS
    if extra:
        raise CommandError("请求包含不允许的字段：" + "、".join(sorted(extra)))

    name = (form.get("name") or "").strip()
    if not name:
        raise CommandError("姓名不能为空")
    if len(name) > 32:
        raise CommandError("姓名不能超过 32 个字符")

    try:
        dept_id = int(form.get("dept_id") or 0)
    except (TypeError, ValueError):
        raise CommandError("请选择部门") from None
    if dept_id <= 0:
        raise CommandError("请选择部门")

    salary_raw = (form.get("salary") or "").strip()
    try:
        salary = Decimal(salary_raw)
    except InvalidOperation:
        raise CommandError("薪资必须是数字") from None
    if not salary.is_finite():
        raise CommandError("薪资必须是有效数字")
    if salary < 0:
        raise CommandError("薪资不能为负数")
    if salary > _MAX_SALARY:
        raise CommandError("薪资超出范围")
    salary = salary.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    hire_raw = (form.get("hire_date") or "").strip()
    try:
        hire_date = date.fromisoformat(hire_raw)
    except ValueError:
        raise CommandError("入职时间格式应为 YYYY-MM-DD") from None
    if hire_date.year < 1900 or hire_date.year > 2100:
        raise CommandError("入职时间超出合理范围")

    return {
        "name": name,
        "dept_id": dept_id,
        "salary": salary,
        "hire_date": hire_date,
    }


def _next_emp_no(cur):
    """在事务内原子取号；行锁持续到事务提交。"""
    cur.execute(
        "UPDATE emp_no_seq SET current_max = LAST_INSERT_ID(current_max + 1) "
        "WHERE id = 1"
    )
    if cur.rowcount != 1:
        raise CommandError("工号号段表未初始化")
    cur.execute("SELECT LAST_INSERT_ID() AS seq")
    seq = int(cur.fetchone()["seq"])
    return f"E{seq:08d}"
