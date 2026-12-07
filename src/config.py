import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    """全部配置来自环境变量，密钥不写入代码与仓库。"""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")

    # MySQL 权威库
    MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DB = os.getenv("MYSQL_DB", "employee_ms")

    # MongoDB 派生库
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    MONGO_DB = os.getenv("MONGO_DB", "employee_ms")

    # 业务与 Worker 参数
    PAGE_SIZE = 20
    OUTBOX_BATCH_SIZE = 100
    OUTBOX_MAX_RETRY = 5
    OUTBOX_POLL_INTERVAL = 0.5  # 秒
