from pymongo import MongoClient

from src.config import Config

_client = None


def get_client():
    global _client
    if _client is None:
        # 超时短一些，派生库不可用时能尽快回源权威库
        _client = MongoClient(Config.MONGO_URI, serverSelectionTimeoutMS=3000)
    return _client


def get_db():
    return get_client()[Config.MONGO_DB]
