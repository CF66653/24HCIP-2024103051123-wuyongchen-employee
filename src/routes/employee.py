from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from src.services.employee_command import CommandError
from src.services.employee_command import create_employee as create_employee_cmd
from src.services.employee_command import delete_employee as delete_employee_cmd
from src.services.employee_command import restore_employee as restore_employee_cmd
from src.services.employee_command import update_employee as update_employee_cmd
from src.services.employee_query import (
    get_employee,
    get_employee_for_edit,
    list_department_options,
    list_departments,
)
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


# ---------------- F3 新增员工（表单） ----------------
@bp.get("/employees/new")
def new_employee():
    return render_template(
        "employees/form.html",
        departments=list_department_options(),
        form={},
        errors=[],
    )


# ---------------- F2 员工详情 ----------------
@bp.get("/employees/<emp_no>")
def employee_detail(emp_no):
    item = get_employee(emp_no)
    if not item:
        abort(404)
    return render_template("employees/detail.html", item=item)


# ---------------- F3 新增员工（提交） ----------------
@bp.post("/employees")
def create_employee():
    try:
        emp_no = create_employee_cmd(request.form)
    except CommandError as exc:
        return (
            render_template(
                "employees/form.html",
                departments=list_department_options(),
                form=request.form,
                errors=[str(exc)],
            ),
            400,
        )

    flash(f"员工 {emp_no} 创建成功，已写入权威库并生成同步事件。", "success")
    return redirect(url_for("employee.employee_detail", emp_no=emp_no))


# ---------------- F4 修改员工 ----------------
@bp.get("/employees/<emp_no>/edit")
def edit_employee(emp_no):
    employee = get_employee_for_edit(emp_no)
    if not employee:
        abort(404)
    return render_template(
        "employees/edit_form.html",
        emp_no=emp_no,
        departments=list_department_options(),
        form=employee,
        errors=[],
    )


@bp.post("/employees/<emp_no>/edit")
def update_employee(emp_no):
    try:
        salary_changed = update_employee_cmd(emp_no, request.form)
    except CommandError as exc:
        return (
            render_template(
                "employees/edit_form.html",
                emp_no=emp_no,
                departments=list_department_options(),
                form=request.form,
                errors=[str(exc)],
            ),
            400,
        )

    message = f"员工 {emp_no} 已更新"
    if salary_changed:
        message += "，薪资变更已写入流水。"
    flash(message, "success")
    return redirect(url_for("employee.employee_detail", emp_no=emp_no))


# ---------------- F5 删除与恢复 ----------------
@bp.post("/employees/<emp_no>/delete")
def delete_employee(emp_no):
    try:
        delete_employee_cmd(emp_no)
    except CommandError as exc:
        flash(str(exc), "error")
        return redirect(url_for("employee.employee_detail", emp_no=emp_no))

    flash(f"员工 {emp_no} 已标记为离职，列表中默认隐藏。", "success")
    return redirect(url_for("employee.list_employees"))


@bp.post("/employees/<emp_no>/restore")
def restore_employee(emp_no):
    try:
        restore_employee_cmd(emp_no)
    except CommandError as exc:
        flash(str(exc), "error")
        return redirect(url_for("employee.employee_detail", emp_no=emp_no))

    flash(f"员工 {emp_no} 已恢复。", "success")
    return redirect(url_for("employee.employee_detail", emp_no=emp_no))


# ---------------- F6 部门统计 ----------------
@bp.get("/reports/departments")
def dept_report():
    return _todo("F6 部门统计：聚合管道，按人数降序")


def _todo(feature):
    return jsonify({"error": "not implemented", "feature": feature}), 501
