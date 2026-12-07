# 员工信息管理系统（MongoDB + MySQL）

> 课程：《酒店卡口基于 NoSQL 数据库检索技术项目实践》项目二
> 班级-学号-姓名：24HCIP卓越大数据1班 / 2024103051123 / 吴咏晨
> 仓库名：`24HCIP-2024103051123-wuyongchen-employee`

## 1. 项目简介

面向人力资源部门的员工信息管理系统，管理员工主档（工号、姓名、部门、薪资、入职时间、在职状态）、弹性档案（技能、项目经历、证书）、部门统计报表与操作审计。

硬性要求：

1. 并发写入下工号不重号；
2. 薪资每次变更可追溯；
3. 离职员工可恢复；
4. 部门统计报表秒开。

当前进度：建库建表脚本、MongoDB 索引脚本、Flask 入口、双库连接已就绪；**F1/F2 查询、F3 新增、F4 修改、F5 离职与恢复、F6 部门统计、F7 Worker 与两库对账已实现**（列表分页筛选、详情与弹性档案、事务内发号与 Outbox 事件、乐观锁与薪资流水、软删除与恢复、MongoDB 聚合报表、Outbox 幂等投影、失败重试、同步延迟、对账差异清单）；F1–F7 与 N1–N4 均已验证。

## 2. 采用的架构类型

多语言持久化（Polyglot Persistence）+ 权威库 / 派生库纵向分工 + Outbox 事件驱动最终一致。

| 角色 | 存储 | 职责 | 禁止事项 |
| --- | --- | --- | --- |
| 权威库 | MySQL 8.0 | 员工主档、部门、薪资流水、Outbox 事件；事务与约束 | 不承担列表与报表查询 |
| 派生库 | MongoDB 7.0（要求 4.0+） | 员工宽表、部门统计、操作日志、弹性档案 | 不作为权威数据源，页面不得直接改 |
| 同步 | Outbox Worker | 消费事件表，幂等单向投影到 MongoDB | 不反向写权威库 |
| 对账 | reconcile 脚本 | 输出两库差异清单 | 不自动修复，只报告 |

核心红线：事务只覆盖 MySQL；禁止同一请求直接双写两库；跨库同步只走事件表；工号只由权威库生成。

## 3. 数据架构说明

### 3.1 MySQL 表（权威）

| 表 | 作用 | 关键约束 |
| --- | --- | --- |
| `department` | 部门 | 部门名称唯一 |
| `employee` | 员工主档 | 主键工号、部门外键、`(部门, 状态, 删除标记)` 复合索引、乐观锁版本号 |
| `salary_log` | 薪资流水 | `(工号, 变更时间)` 复合索引 |
| `outbox_event` | 事务性发件箱 | `(状态, 事件号)` 复合索引 |
| `emp_no_seq` | 工号号段（辅助） | 单行表，原子取号 |

### 3.2 MongoDB 集合（派生）

| 集合 | 作用 | 关键索引 |
| --- | --- | --- |
| `employee_view` | 员工宽表（含弹性档案） | 工号唯一、`(部门名称, 删除标记)` 复合、姓名普通 |
| `dept_stats` | 部门统计（报表秒开） | 部门名称唯一 |
| `operation_log` | 操作审计 | `created_at` TTL 索引 |
| `emp_counter` | 工号计数器（仅方案对比实验） | 默认 `_id`，**不作生产发号来源** |

详细设计见 [docs/架构与数据架构说明.md](docs/架构与数据架构说明.md)。

## 4. 目录结构

```text
employee-system/
├── README.md
├── .gitignore
├── .env.example
├── requirements.txt
├── run.py
├── sql/
│   ├── 01_mysql_schema.sql      # MySQL 建库建表与初始数据
│   └── 02_mongo_indexes.js      # MongoDB 集合与索引
├── src/
│   ├── app.py                   # Flask 应用工厂
│   ├── config.py                # 环境配置
│   ├── db/
│   │   ├── mysql.py             # pymysql 连接封装
│   │   └── mongo.py             # pymongo 连接封装
│   ├── routes/
│   │   └── employee.py          # 路由：F1-F6 已实现
│   ├── services/
│   │   ├── employee_query.py    # F1/F2/F6 查询与聚合服务
│   │   └── employee_command.py  # F3-F5 写命令（发号/乐观锁/流水/软删除/Outbox）
│   ├── worker/
│   │   └── outbox_worker.py     # Outbox 幂等投影、重试、延迟统计、dept_stats 刷新
│   ├── templates/
│   │   ├── base.html
│   │   ├── index.html
│   │   ├── employees/
│   │   │   ├── list.html
│   │   │   ├── form.html
│   │   │   ├── edit_form.html
│   │   │   └── detail.html
│   │   └── reports/
│   │       └── departments.html
│   └── static/
├── scripts/
│   ├── reconcile.py             # 两库对账（缺档/多余/薪资/状态）
│   └── gen_data.py              # 测试数据生成脚本骨架
└── docs/
    ├── 架构与数据架构说明.md
    ├── 测试报告.md
    └── screenshots/
        ├── f1_employee_list.jpg
        ├── f2_employee_detail.jpg
        ├── f3_employee_create.jpg
        ├── f4_employee_edit.jpg
        ├── f5_employee_detail.jpg
        └── f6_department_stats.jpg
```

## 5. 运行步骤

### 5.1 初始化 MySQL

```bash
mysql -u root -p < sql/01_mysql_schema.sql
```

### 5.2 初始化 MongoDB

```bash
mongosh sql/02_mongo_indexes.js
```

本项目不使用 MongoDB 多文档事务，单机模式即可。

### 5.3 Python 环境

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

按本机实际情况修改 `.env`，**不要把 `.env` 提交到仓库**。

### 5.4 启动服务

```bash
python run.py
```

浏览器访问 `http://127.0.0.1:5000/`。

### 5.5 启动 Worker

```bash
python -m src.worker.outbox_worker
```

### 5.6 两库对账

```bash
python scripts/reconcile.py
```

## 6. Trae 使用说明

- 在 Trae 中打开项目根目录，使用内置终端建虚拟环境、安装依赖、启动服务。
- 所有源文件在 Trae 编辑器内编写；AI 生成的代码必须能自行解释。
- 使用源代码管理面板完成暂存、提交、推送；提交信息带 `feat: / fix: / docs: / refactor:` 前缀，全程不少于 6 次有效提交。
- 保留 AI 对话记录、报错分析截图、终端运行截图与提交列表截图作为过程证据。

## 7. 验收对照表

| 编号 | 需求 | 实现位置 | 验收方式 | 状态 |
| --- | --- | --- | --- | --- |
| F1 | 员工列表分页、部门/入职时间筛选、工号排序 | `src/routes/employee.py`、`src/services/employee_query.py` | 筛选组合、排序、分页参数、详情字段 | 已实现 |
| F2 | 员工详情含弹性档案 | `src/routes/employee.py`、`src/services/employee_query.py` | 字段完整、缺失字段隐藏 | 已实现 |
| F3 | 新增员工、系统发号 | `src/services/employee_command.py`、`src/routes/employee.py`、`src/templates/employees/form.html` | 10 并发插入得到 10 个不同工号 | 已实现 |
| F4 | 修改员工、薪资留痕、并发防覆盖 | `src/services/employee_command.py`、`src/routes/employee.py`、`src/templates/employees/edit_form.html` | 流水可查前后值、冲突有提示 | 已实现 |
| F5 | 软删除与恢复 | `src/services/employee_command.py`、`src/routes/employee.py`、`src/templates/employees/detail.html` | 列表消失、库中保留、恢复重现 | 已实现 |
| F6 | 部门统计 | `src/services/employee_query.py`、`src/routes/employee.py`、`src/templates/reports/departments.html` | 一次聚合、与手工核对一致 | 已实现 |
| F7 | 两库对账 | `scripts/reconcile.py` | 缺档/薪资/状态差异清单为空 | 已实现（差异 0） |
| N1 | 工号并发唯一 | `src/services/employee_command.py` | 10 线程并发无重号 | 已实现（10/10，工号 E10000007–E10000016 不重复） |
| N2 | 列表查询性能 | `employee_view` 索引 | 1 万文档 P95 ≤ 200ms，走索引 | 已实现（筛选 13.4ms / 默认 16.8ms，IXSCAN） |
| N3 | 同步延迟 | `outbox_worker.py` | 事件到投影 P95 ≤ 1s | 已实现（正常 P95 163.1ms，新鲜事件 31.4ms） |
| N4 | 故障可恢复 | Worker + 对账 | 停机 10 分钟重启后对账为 0 | 已验证（5s 模拟，机制同 10 分钟；重启追平，对账 0） |

## 8. 提交记录

| 序号 | 提交信息 | 说明 |
| --- | --- | --- |
| 1 | `chore: 初始化项目骨架与双库脚本` | 目录结构、建表建索引脚本、F1/F2 查询骨架 |
| 2 | `feat: 实现员工新增与工号生成（F3）` | 新增表单、白名单校验、事务发号、Outbox 事件 |
| 3 | `feat: 实现员工修改与薪资流水（F4）` | 编辑表单、乐观锁、薪资流水、更新事件 |
| 4 | `feat: 实现员工离职与恢复（F5）` | 软删除、恢复、`EMPLOYEE_DELETED` / `EMPLOYEE_RESTORED` 事件 |
| 5 | `feat: 实现部门统计聚合报表（F6）` | MongoDB 聚合管道、部门统计页面、MySQL 回源 |
| 6 | `feat: 实现 Outbox Worker 与两库对账（F7）` | 幂等投影、失败重试、延迟统计、对账脚本 |
| 7 | `docs: 补充 N2 万级文档性能测试结果` | 1 万文档索引对比与 P95 |
| 8 | `docs: 补全测试报告并整理验收截图` | 第 3–6 节、问题与改进、Trae 记录、6 张截图 |
| 9 | `docs: 校对 README 与测试报告数据` | 修正版本、N4 表述、F6 统计，补充 F1/F2 |
