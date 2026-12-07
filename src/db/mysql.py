from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from src.config import Config


def get_connection():
    """创建一个新的 MySQL 连接，调用方负责 commit / rollback / close。"""
    return pymysql.connect(
        host=Config.MYSQL_HOST,
        port=Config.MYSQL_PORT,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        database=Config.MYSQL_DB,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
    )


@contextmanager
def mysql_cursor(commit=False):
    """游标上下文：异常自动回滚，commit=True 时正常退出自动提交。"""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            yield cursor
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
