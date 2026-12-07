// =============================================================
// 项目二：员工信息管理系统 —— MongoDB 派生库集合与索引脚本
// 执行方式：mongosh sql/02_mongo_indexes.js
// 说明：createIndex 会在集合不存在时自动创建集合
// =============================================================

const db = db.getSiblingDB("employee_ms");

// -------------------------------------------------------------
// 1. 员工宽表：列表、详情与聚合的统一读源
// -------------------------------------------------------------
db.employee_view.createIndex(
  { emp_no: 1 },
  { unique: true, name: "uk_emp_no" }
);
db.employee_view.createIndex(
  { dept_name: 1, is_deleted: 1 },
  { name: "idx_dept_deleted" }
);
db.employee_view.createIndex(
  { name: 1 },
  { name: "idx_name" }
);

// -------------------------------------------------------------
// 2. 部门统计：报表秒开
// -------------------------------------------------------------
db.dept_stats.createIndex(
  { dept_name: 1 },
  { unique: true, name: "uk_dept_name" }
);

// -------------------------------------------------------------
// 3. 操作日志：按时间 TTL 自动清理（默认保留 180 天，可调整）
// -------------------------------------------------------------
db.operation_log.createIndex(
  { created_at: 1 },
  { expireAfterSeconds: 180 * 24 * 60 * 60, name: "ttl_created_at" }
);

// -------------------------------------------------------------
// 4. 工号计数器：仅用于“工号生成方案对比实验”，
//    使用默认 _id 主键即可，不额外建索引，也不作生产发号来源。
// -------------------------------------------------------------

printjson(db.employee_view.getIndexes());
printjson(db.dept_stats.getIndexes());
printjson(db.operation_log.getIndexes());
print("MongoDB 索引创建完成");
