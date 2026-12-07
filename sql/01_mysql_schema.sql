-- =============================================================
-- 项目二：员工信息管理系统 —— MySQL 权威库初始化脚本
-- 适用版本：MySQL 8.0+（InnoDB / utf8mb4）
-- 执行方式：mysql -u root -p < sql/01_mysql_schema.sql
-- 注意：脚本会删除并重建下列表，仅在首次初始化或重置环境时执行
-- =============================================================

CREATE DATABASE IF NOT EXISTS employee_ms
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE employee_ms;

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS outbox_event;
DROP TABLE IF EXISTS salary_log;
DROP TABLE IF EXISTS employee;
DROP TABLE IF EXISTS department;
DROP TABLE IF EXISTS emp_no_seq;
SET FOREIGN_KEY_CHECKS = 1;

-- -------------------------------------------------------------
-- 1. 部门表
-- -------------------------------------------------------------
CREATE TABLE department (
  dept_id     INT UNSIGNED  NOT NULL AUTO_INCREMENT COMMENT '部门标识',
  dept_name   VARCHAR(64)   NOT NULL               COMMENT '部门名称',
  manager     VARCHAR(32)   NULL                   COMMENT '负责人',
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (dept_id),
  UNIQUE KEY uk_dept_name (dept_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='部门表（权威）';

-- -------------------------------------------------------------
-- 2. 员工表（权威主档）
--    工号由权威库生成；version 用于乐观锁；is_deleted 实现软删除
-- -------------------------------------------------------------
CREATE TABLE employee (
  emp_no      VARCHAR(16)   NOT NULL               COMMENT '工号（业务主键）',
  name        VARCHAR(32)   NOT NULL               COMMENT '姓名',
  dept_id     INT UNSIGNED  NOT NULL               COMMENT '所属部门',
  salary      DECIMAL(10,2) NOT NULL               COMMENT '当前薪资',
  hire_date   DATE          NOT NULL               COMMENT '入职时间',
  status      TINYINT       NOT NULL DEFAULT 1     COMMENT '在职状态：1=在职 0=离职',
  is_deleted  TINYINT       NOT NULL DEFAULT 0     COMMENT '软删除标记：1=已删除',
  version     INT UNSIGNED  NOT NULL DEFAULT 0     COMMENT '乐观锁版本号',
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (emp_no),
  KEY idx_dept_status (dept_id, status, is_deleted),
  KEY idx_hire_date (hire_date),
  CONSTRAINT fk_employee_dept FOREIGN KEY (dept_id)
    REFERENCES department (dept_id) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_employee_salary CHECK (salary >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='员工主档（权威）';

-- -------------------------------------------------------------
-- 3. 薪资流水表
--    每次薪资变更必须与员工表更新在同一事务内写入
-- -------------------------------------------------------------
CREATE TABLE salary_log (
  log_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '流水号',
  emp_no      VARCHAR(16)     NOT NULL               COMMENT '工号',
  old_salary  DECIMAL(10,2)   NOT NULL               COMMENT '变更前薪资',
  new_salary  DECIMAL(10,2)   NOT NULL               COMMENT '变更后薪资',
  changed_at  DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '变更时间',
  operator    VARCHAR(32)     NOT NULL               COMMENT '操作人',
  PRIMARY KEY (log_id),
  KEY idx_emp_time (emp_no, changed_at),
  CONSTRAINT fk_salary_emp FOREIGN KEY (emp_no)
    REFERENCES employee (emp_no) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='薪资流水（权威）';

-- -------------------------------------------------------------
-- 4. 事务性发件箱（Outbox）
--    event_type 取值：EMPLOYEE_CREATED / EMPLOYEE_UPDATED /
--    EMPLOYEE_DELETED / EMPLOYEE_RESTORED / SALARY_CHANGED
-- -------------------------------------------------------------
CREATE TABLE outbox_event (
  event_id     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '事件号',
  aggregate_id VARCHAR(16)     NOT NULL               COMMENT '聚合标识（工号）',
  event_type   VARCHAR(32)     NOT NULL               COMMENT '事件类型',
  payload      JSON            NOT NULL               COMMENT '事件负载',
  status       ENUM('NEW','PROCESSING','DONE','FAILED')
                NOT NULL DEFAULT 'NEW'                COMMENT '投递状态',
  retry_count  TINYINT UNSIGNED NOT NULL DEFAULT 0    COMMENT '已重试次数',
  last_error   VARCHAR(255)    NULL                   COMMENT '最近一次错误',
  created_at   DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at   DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
                ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (event_id),
  KEY idx_status_event (status, event_id),
  KEY idx_aggregate (aggregate_id, event_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Outbox 事件表（权威）';

-- -------------------------------------------------------------
-- 5. 工号号段表（仅权威库使用）
--    取号必须在事务内、由同一条 UPDATE 原子完成：
--      UPDATE emp_no_seq SET current_max = LAST_INSERT_ID(current_max + 1)
--       WHERE id = 1;
--      SELECT LAST_INSERT_ID();
--    行锁持续到事务提交，保证并发下不重号。
--    MongoDB 的 emp_counter 仅用于方案对比实验，不得作为生产发号来源。
-- -------------------------------------------------------------
CREATE TABLE emp_no_seq (
  id          TINYINT UNSIGNED NOT NULL DEFAULT 1,
  current_max BIGINT UNSIGNED  NOT NULL COMMENT '当前已分配的最大工号序号',
  PRIMARY KEY (id),
  CONSTRAINT chk_seq_single_row CHECK (id = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='工号号段表';

INSERT INTO emp_no_seq (id, current_max) VALUES (1, 10000000);

-- -------------------------------------------------------------
-- 6. 初始部门数据（可按需调整）
-- -------------------------------------------------------------
INSERT INTO department (dept_name, manager) VALUES
  ('研发部', '张伟'),
  ('人力资源部', '李娜'),
  ('财务部', '王强'),
  ('市场部', '赵敏');
