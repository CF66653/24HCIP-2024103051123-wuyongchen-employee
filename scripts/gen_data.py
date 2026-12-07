"""测试数据生成脚本骨架：为 N2 列表性能测试准备 1 万条员工数据。

约束：

- 数据必须写入 MySQL 权威库，并在同一事务写入 outbox_event；
- 不要直接写 MongoDB，否则会制造无法解释的对账差异；
- 生成完成后可等待 Worker 追平，再用 scripts/reconcile.py 校验差异为 0。
"""


def main():
    raise NotImplementedError("TODO: 生成部门与 1 万条员工数据")


if __name__ == "__main__":
    main()
