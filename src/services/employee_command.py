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
ALLOWED_UPDATE_FIELDS = ALLOWED_FIELDS | {"version", "operator"}

_MAX_SALARY = Decimal("99999999.99")


class CommandError(Exception):
    """可以直接展示给用户的业务错误。"""


def create_employee(form):
    """校验表单并创建员工，返回系统生成的工号。"""
    data = _validate_employee_fields(form, ALLOWED_FIELDS)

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


def _validate_employee_fields(form, allowed):
    extra = set(form.keys()) - allowed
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


def update_employee(emp_no, form):
    """校验并更新员工，返回薪资是否发生变化。"""
    data = _validate_employee_fields(form, ALLOWED_UPDATE_FIELDS)
    version = _parse_version(form.get("version"))
    operator = (form.get("operator") or "").strip()
    if not operator:
        raise CommandError("操作人不能为空")
    if len(operator) > 32:
        raise CommandError("操作人不能超过 32 个字符")

    try:
        with mysql_cursor(commit=True) as cur:
            cur.execute(
                "SELECT dept_name FROM department WHERE dept_id = %s",
                (data["dept_id"],),
            )
            dept = cur.fetchone()
            if not dept:
                raise CommandError("所选部门不存在")

            cur.execute(
                "SELECT salary, version, status FROM employee "
                "WHERE emp_no = %s AND is_deleted = 0",
                (emp_no,),
            )
            current = cur.fetchone()
            if not current:
                raise CommandError("员工不存在或已删除")
            if int(current["version"]) != version:
                raise CommandError("数据已被其他人修改，请刷新后重试")

            old_salary = current["salary"]
            cur.execute(
                "UPDATE employee SET name = %s, dept_id = %s, salary = %s, "
                "hire_date = %s, version = version + 1 "
                "WHERE emp_no = %s AND version = %s AND is_deleted = 0",
                (
                    data["name"],
                    data["dept_id"],
                    data["salary"],
                    data["hire_date"],
                    emp_no,
                    version,
                ),
            )
            if cur.rowcount != 1:
                raise CommandError("数据已被其他人修改，请刷新后重试")

            salary_changed = old_salary != data["salary"]
            if salary_changed:
                cur.execute(
                    "INSERT INTO salary_log "
                    "(emp_no, old_salary, new_salary, operator) "
                    "VALUES (%s, %s, %s, %s)",
                    (emp_no, old_salary, data["salary"], operator),
                )

            payload = {
                "emp_no": emp_no,
                "name": data["name"],
                "dept_id": data["dept_id"],
                "dept_name": dept["dept_name"],
                "salary": str(data["salary"]),
                "hire_date": data["hire_date"].isoformat(),
                "status": int(current["status"]),
                "is_deleted": 0,
                "version": version + 1,
            }
            if salary_changed:
                payload["old_salary"] = str(old_salary)
                payload["new_salary"] = str(data["salary"])
                event_type = "SALARY_CHANGED"
            else:
                event_type = "EMPLOYEE_UPDATED"

            cur.execute(
                "INSERT INTO outbox_event (aggregate_id, event_type, payload) "
                "VALUES (%s, %s, %s)",
                (emp_no, event_type, json.dumps(payload, ensure_ascii=False)),
            )
    except pymysql.MySQLError as exc:
        raise CommandError(f"数据库写入失败：{exc}") from exc

    return salary_changed


def delete_employee(emp_no):
    """软删除：status=0、is_deleted=1，并写 EMPLOYEE_DELETED 事件。"""
    return _set_deleted(emp_no, deleted=True)


def restore_employee(emp_no):
    """恢复：status=1、is_deleted=0，并写 EMPLOYEE_RESTORED 事件。"""
    return _set_deleted(emp_no, deleted=False)


def _set_deleted(emp_no, deleted):
    target_is_deleted = 1 if deleted else 0
    target_status = 0 if deleted else 1
    event_type = "EMPLOYEE_DELETED" if deleted else "EMPLOYEE_RESTORED"

    try:
        with mysql_cursor(commit=True) as cur:
            cur.execute(
                "SELECT e.name, e.dept_id, d.dept_name, e.salary, e.hire_date, "
                "e.status, e.is_deleted, e.version "
                "FROM employee e JOIN department d ON d.dept_id = e.dept_id "
                "WHERE e.emp_no = %s",
                (emp_no,),
            )
            current = cur.fetchone()
            if not current:
                raise CommandError("员工不存在")
            if int(current["is_deleted"]) == target_is_deleted:
                if deleted:
                    raise CommandError("员工已处于离职/删除状态")
                raise CommandError("员工未处于删除状态，无需恢复")

            cur.execute(
                "UPDATE employee SET status = %s, is_deleted = %s, "
                "version = version + 1 "
                "WHERE emp_no = %s AND is_deleted = %s",
                (
                    target_status,
                    target_is_deleted,
                    emp_no,
                    int(current["is_deleted"]),
                ),
            )
            if cur.rowcount != 1:
                raise CommandError("员工状态已变化，请刷新后重试")

            payload = {
                "emp_no": emp_no,
                "name": current["name"],
                "dept_id": current["dept_id"],
                "dept_name": current["dept_name"],
                "salary": str(current["salary"]),
                "hire_date": current["hire_date"].isoformat(),
                "status": target_status,
                "is_deleted": target_is_deleted,
                "version": int(current["version"]) + 1,
            }
            cur.execute(
                "INSERT INTO outbox_event (aggregate_id, event_type, payload) "
                "VALUES (%s, %s, %s)",
                (emp_no, event_type, json.dumps(payload, ensure_ascii=False)),
            )
    except pymysql.MySQLError as exc:
        raise CommandError(f"数据库写入失败：{exc}") from exc


def _parse_version(raw):
    try:
        version = int(raw)
    except (TypeError, ValueError):
        raise CommandError("页面已过期，请刷新后重试") from None
    if version < 0:
        raise CommandError("页面已过期，请刷新后重试")
    return version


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
