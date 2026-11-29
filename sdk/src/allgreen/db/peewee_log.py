"""Хук Peewee: каждый execute_sql пишется в файловый JSON-логгер сервиса."""
import time

from peewee import SENTINEL


def install_peewee_sql_log(database, logger_service, logger_name: str = "peewee"):
    """Пишет каждый SQL Peewee в файл логов сервиса: {logger_name}-{app}.txt."""
    if getattr(database, "_mb_peewee_sql_log", False):
        return
    logger = logger_service.get_file_logger(logger_name)
    original = database.execute_sql

    def execute_sql(sql, params=None, commit=SENTINEL):
        started = time.perf_counter()
        entry = {
            "database": getattr(database, "database", None),
            "query": str(sql),
            "params": _jsonable(params),
        }
        try:
            cursor = original(sql, params, commit)
        except BaseException as ex:
            entry["elapsed"] = _elapsed_ms(started)
            entry["error"] = f"{type(ex).__name__}: {ex}"
            logger.error(entry)
            raise
        entry["elapsed"] = _elapsed_ms(started)
        logger.info(entry)
        return cursor

    database.execute_sql = execute_sql
    database._mb_peewee_sql_log = True


def _elapsed_ms(started: float) -> int:
    return int(round((time.perf_counter() - started) * 1000))


def _jsonable(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    return str(value)
