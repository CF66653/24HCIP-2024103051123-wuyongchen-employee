"""两库对账脚本骨架：只报告差异，不自动修复。

检查项：

1. 缺档：MySQL 中未删除的员工在 MongoDB employee_view 中无对应文档；
   或 MongoDB 中存在 MySQL 已不存在的文档。
2. 薪资差异：两库 salary 不一致。
3. 状态差异：在职状态 / 软删除标记不一致。

输出：控制台清单 + 可选 CSV；差异条数必须为 0 才算通过。
"""


def main():
    raise NotImplementedError("TODO: 实现缺档、薪资、状态三类差异检查")


if __name__ == "__main__":
    main()
