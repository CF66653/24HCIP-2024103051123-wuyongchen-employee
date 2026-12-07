"""员工查询服务（F1 / F2）。

查询路径只读 MongoDB 派生库；派生库无数据或不可用时回源 MySQL 权威库。
按架构约束 A3，查询路径不允许写入 MongoDB（不回填、不修改文档）。
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from bson.decimal128 import Decimal128
from pymongo.errors import PyMongoError

from src.config import Config
from src.db.mongo import get_db
from src.db.mysql import mysql_cursor

# Mongo 查询投影：排除 _id，只取页面需要的字段
_VIEW_FIELDS = {
    "_id": 0,
    "emp_no": 1,
    "name": 1,
    "dept_id": 1,
    "dept_name": 1,
    "salary": 1,
    "hire_date": 1,
    "status": 1,
    "is_deleted": 1,
    "profile": 1,
    "updated_at": 1,
}

_MYSQL_SELECT = (
    "SELECT e.emp_no, e.name, e.dept_id, d.dept_name, e.salary, "
    "e.hire_date, e.status, e.is_deleted, e.updated_at "
    "FROM employee e JOIN department d ON d.dept_id = e.dept_id"
)


def list_employees(page=1, dept=None, hire_from=None, hire_to=None, order="asc"):
    """分页查询员工列表。

    :param page: 页码，从 1 开始
    :param dept: 部门名称，精确匹配
    :param hire_from: 入职时间下界（YYYY-MM-DD，含）
    :param hire_to: 入职时间上界（YYYY-MM-DD，含）
    :param order: 工号排序，asc / desc
    """
    page = max(int(page or 1), 1)
    page_size = Config.PAGE_SIZE
    start = _parse_date(hire_from)
    end = _parse_date(hire_to)
    order_dir = -1 if order == "desc" else 1

    try:
        result = _list_from_mongo(page, page_size, dept, start, end, order_dir)
        if result["total"] > 0:
            return result
    except PyMongoError:
        # 派生库不可用时降级回源权威库
        pass

    return _list_from_mysql(page, page_size, dept, start, end, order_dir)


def get_employee(emp_no):
    """查询员工详情，返回统一结构；不存在返回 None。"""
    try:
        doc = get_db().employee_view.find_one({"emp_no": emp_no}, _VIEW_FIELDS)
    except PyMongoError:
        doc = None

    if doc:
        item = _normalize(doc)
        item["source"] = "mongodb"
        return item

    with mysql_cursor() as cur:
        cur.execute(f"{_MYSQL_SELECT} WHERE e.emp_no = %s", (emp_no,))
        row = cur.fetchone()

    if not row:
        return None

    item = _normalize(row)
    item["source"] = "mysql"
    return item


def list_departments():
    """部门筛选下拉项：优先取派生库，空则回源权威库。"""
    try:
        names = get_db().employee_view.distinct("dept_name", {"is_deleted": 0})
        names = sorted(name for name in names if name)
        if names:
            return names
    except PyMongoError:
        pass

    with mysql_cursor() as cur:
        cur.execute("SELECT dept_name FROM department ORDER BY dept_name")
        return [row["dept_name"] for row in cur.fetchall()]


def get_employee_for_edit(emp_no):
    """编辑表单读取权威库当前值，包含乐观锁版本号。"""
    with mysql_cursor() as cur:
        cur.execute(
            "SELECT e.emp_no, e.name, e.dept_id, d.dept_name, e.salary, "
            "e.hire_date, e.status, e.version "
            "FROM employee e JOIN department d ON d.dept_id = e.dept_id "
            "WHERE e.emp_no = %s AND e.is_deleted = 0",
            (emp_no,),
        )
        return cur.fetchone()


def list_department_options():
    """新增员工表单的部门下拉项，取权威库，保证 dept_id 有效。"""
    with mysql_cursor() as cur:
        cur.execute("SELECT dept_id, dept_name FROM department ORDER BY dept_id")
        return cur.fetchall()


def get_department_stats():
    """部门统计：优先使用 MongoDB 聚合管道，失败时回源 MySQL。"""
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
    try:
        rows = list(get_db().employee_view.aggregate(pipeline))
        if rows:
            return _stats_result([_normalize_stats(row) for row in rows], "mongodb")
    except PyMongoError:
        pass

    rows = _department_stats_mysql()
    return _stats_result([_normalize_stats(row) for row in rows], "mysql")


def _department_stats_mysql():
    with mysql_cursor() as cur:
        cur.execute(
            "SELECT d.dept_name, COUNT(*) AS headcount, "
            "AVG(e.salary) AS avg_salary, MAX(e.salary) AS max_salary, "
            "MIN(e.salary) AS min_salary "
            "FROM employee e JOIN department d ON d.dept_id = e.dept_id "
            "WHERE e.is_deleted = 0 "
            "GROUP BY d.dept_name "
            "ORDER BY headcount DESC, d.dept_name ASC"
        )
        return cur.fetchall()


def _normalize_stats(row):
    return {
        "dept_name": row.get("dept_name"),
        "headcount": int(row.get("headcount") or 0),
        "avg_salary": _to_float(row.get("avg_salary")),
        "max_salary": _to_float(row.get("max_salary")),
        "min_salary": _to_float(row.get("min_salary")),
    }


def _stats_result(items, source):
    return {
        "items": items,
        "source": source,
        "dept_count": len(items),
        "total_headcount": sum(item["headcount"] for item in items),
    }


def _list_from_mongo(page, page_size, dept, start, end, order_dir):
    query = {"is_deleted": 0}
    if dept:
        query["dept_name"] = dept
    if start or end:
        date_range = {}
        if start:
            date_range["$gte"] = datetime.combine(start, time.min)
        if end:
            date_range["$lt"] = datetime.combine(end + timedelta(days=1), time.min)
        query["hire_date"] = date_range

    coll = get_db().employee_view
    total = int(coll.count_documents(query))
    cursor = (
        coll.find(query, _VIEW_FIELDS)
        .sort("emp_no", order_dir)
        .skip((page - 1) * page_size)
        .limit(page_size)
    )
    return _build_result(cursor, total, page, page_size, "mongodb")


def _list_from_mysql(page, page_size, dept, start, end, order_dir):
    clauses = ["e.is_deleted = 0"]
    params = []
    if dept:
        clauses.append("d.dept_name = %s")
        params.append(dept)
    if start:
        clauses.append("e.hire_date >= %s")
        params.append(start)
    if end:
        clauses.append("e.hire_date <= %s")
        params.append(end)
    where_sql = " AND ".join(clauses)
    order_sql = "DESC" if order_dir == -1 else "ASC"
    offset = (page - 1) * page_size

    with mysql_cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS total FROM employee e "
            f"JOIN department d ON d.dept_id = e.dept_id WHERE {where_sql}",
            params,
        )
        total = int(cur.fetchone()["total"])
        cur.execute(
            f"{_MYSQL_SELECT} WHERE {where_sql} "
            f"ORDER BY e.emp_no {order_sql} LIMIT %s OFFSET %s",
            params + [page_size, offset],
        )
        rows = cur.fetchall()

    return _build_result(rows, total, page, page_size, "mysql")


def _build_result(rows, total, page, page_size, source):
    return {
        "items": [_normalize(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "source": source,
    }


def _normalize(row):
    return {
        "emp_no": row.get("emp_no"),
        "name": row.get("name"),
        "dept_id": row.get("dept_id"),
        "dept_name": row.get("dept_name"),
        "salary": _to_float(row.get("salary")),
        "hire_date": _format_date(row.get("hire_date")),
        "status": int(row.get("status") or 0),
        "is_deleted": int(row.get("is_deleted") or 0),
        "profile": _normalize_profile(row.get("profile")),
        "updated_at": _format_datetime(row.get("updated_at")),
    }


def _normalize_profile(profile):
    profile = profile or {}

    def items(key, fields):
        result = []
        for raw in profile.get(key) or []:
            if isinstance(raw, str):
                result.append({fields[0]: raw})
            elif isinstance(raw, dict):
                result.append({field: raw.get(field) for field in fields})
        return result

    return {
        "skills": items("skills", ("name", "level")),
        "projects": items("projects", ("name", "role", "period")),
        "certificates": items("certificates", ("name", "issuer", "date")),
    }


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _to_float(value):
    if value is None:
        return None
    if isinstance(value, Decimal128):
        value = value.to_decimal()
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _format_date(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _format_datetime(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)
