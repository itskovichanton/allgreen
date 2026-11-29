"""Форматтер JSON-лога, который перед записью сжимает запись через LogCompressor."""
from src.mybootstrap_core_itskovichanton.logger import LogCompressor, SimpleJsonFormatter


class CompressedLogFormatter(SimpleJsonFormatter):
    """JSON-форматтер: в preprocess_log_record вызывает compressor.compress_entry(имя логгера, запись)."""

    def __init__(self, *args, name, compressor: LogCompressor = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._compressor = compressor
        self._name = name

    def preprocess_log_record(self, log_record):
        """Ужимает поля записи (BLOB, длинные SQL/HTTP) перед сериализацией в JSON."""
        self._compressor.compress_entry(self._name, log_record)
