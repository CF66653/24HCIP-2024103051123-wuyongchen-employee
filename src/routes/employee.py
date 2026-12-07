from flask import Blueprint, abort, jsonify, render_template, request, url_for

from src.services.employee_query import get_employee, list_departments
from src.services.employee_query import list_employees as query_employees

bp = Blueprint("employee", __name__)


@bp.get("/")
def index():
    return render_template("index.html")


# ---------------- F1 员工列表 ----------------
@bp.get("/employees")
def list_employees():
    page = request.args.get("page", type=int, default=1) or 1
    dept = (request.args.get("dept") or "").strip()
    hire_from = (request.args.get("hire_from") or "").strip()
    hire_to = (request.args.get("hire_to") or "").strip()
    order = "desc" if request.args.get("order") == "desc" else "asc"

    result = query_employees(
        page=page,
        dept=dept or None,
        hire_from=hire_from or None,
        hire_to=hire_to or None,
        order=order,
    )

    def page_url(target):
        return url_for(
            "employee.list_employees",
            page=target,
            dept=dept or None,
            hire_from=hire_from or None,
            hire_to=hire_to or None,
            order=order,
        )

    current = result["page"]
    return render_template(
        "employees/list.html",
        items=result["items"],
        total=result["total"],
        page=current,
        pages=result["pages"],
        page_size=result["page_size"],
        source=result["source"],
        departments=list_departments(),
        filters={
            "dept": dept,
            "hire_from": hire_from,
            "hire_to": hire_to,
            "order": order,
        },
        prev_url=page_url(current - 1) if current > 1 else None,
        next_url=page_url(current + 1) if current < result["pages"] else None,
    )


# ---------------- F2 员工详情 ----------------
@bp.get("/employees/<emp_no>")
def employee_detail(emp_no):
    item = get_employee(emp_no)
    if not item:
        abort(404)
    return render_template("employees/detail.html", item=item)


# ---------------- F3 新增员工 ----------------
@bp.post("/employees")
def create_employee():
    return _todo("F3 新增员工：白名单校验 + 权威库发号 + 同事务写事件")


# ---------------- F4 修改员工 ----------------
@bp.put("/employees/<emp_no>")
def update_employee(emp_no):
    return _todo(f"F4 修改员工：乐观锁 + 薪资流水 + 事件：{emp_no}")


# ---------------- F5 删除与恢复 ----------------
@bp.delete("/employees/<emp_no>")
def delete_employee(emp_no):
    return _todo(f"F5 软删除：{emp_no}")


@bp.post("/employees/<emp_no>/restore")
def restore_employee(emp_no):
    return _todo(f"F5 离职恢复：{emp_no}")


# ---------------- F6 部门统计 ----------------
@bp.get("/reports/departments")
def dept_report():
    return _todo("F6 部门统计：聚合管道，按人数降序")


def _todo(feature):
    return jsonify({"error": "not implemented", "feature": feature}), 501
