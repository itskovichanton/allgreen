import re
import subprocess
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
import os
import sys
from collections import defaultdict


def center_ellipize(s: str, side_len: int) -> str:
    # Если строка и так короче или равна нужной длине — возвращаем как есть
    if len(s) <= side_len * 2:
        return s

    left = s[:side_len]
    right = s[-side_len:]
    skipped = len(s) - side_len * 2

    return f"{left} \t......[{skipped} chars]......\t{right}"


class PythonLogAnalyzer:
    """Анализатор логов для выявления Python-проблем"""

    # Регулярные выражения для различных типов проблем
    PATTERNS = {
        # Python исключения
        'python_exceptions': [
            r'Traceback \(most recent call last\):',
            r'File ".*\.py", line \d+',
            r'[A-Za-z]*Error:',
            r'[A-Za-z]*Exception:',
            r'Exception: .*',
        ],

        # Ошибки производительности
        'performance_issues': [
            r'slow query',
            r'timeout',
            r'took \d+ms',
            r'took \d+\.\d+s',
            r'performance issue',
            r'high latency',
            r'MemoryError',
            r'memory leak',
            r'CPU usage high',
        ],

        # Перезапуски и падения
        'crashes_restarts': [
            r'segmentation fault',
            r'core dumped',
            r'killed',
            r'restarting',
            r'process died',
            r'exited with code',
            r'terminated',
            r'Aborted',
        ],

        # Проблемы с импортами и модулями
        'import_issues': [
            r'ImportError',
            r'ModuleNotFoundError',
            r'No module named',
            r'cannot import name',
        ],

        # Проблемы с зависимостями
        'dependency_issues': [
            r'version conflict',
            r'incompatible version',
            r'requirements\.txt',
            r'pip install',
            r'Failed to install',
        ],

        # Проблемы с памятью
        'memory_issues': [
            r'MemoryError',
            r'OutOfMemory',
            r'memory allocation failed',
            r'GC overhead',
            r'cannot allocate memory',
        ],

        # Деадлоки и многопоточность
        'threading_issues': [
            r'deadlock',
            r'race condition',
            r'thread.*hang',
            r'lock.*timeout',
        ],

        # Ошибки ввода-вывода
        'io_issues': [
            r'IOError',
            r'FileNotFoundError',
            r'PermissionError',
            r'disk full',
            r'read/write error',
        ],

        # Ошибки сетевых соединений
        'network_issues': [
            r'ConnectionError',
            r'TimeoutError',
            r'socket error',
            r'connection refused',
            r'connection reset',
        ],

        # Предупреждения Python
        'warnings': [
            r'UserWarning',
            r'DeprecationWarning',
            r'FutureWarning',
            r'RuntimeWarning',
        ],

        # Проблемы с асинхронным кодом
        'async_issues': [
            r'asyncio.*error',
            r'coroutine.*never awaited',
            r'task.*exception',
        ],
    }

    # Критические ошибки
    CRITICAL_ERRORS = [
        'segmentation fault',
        'core dumped',
        'MemoryError',
        'Aborted',
        'killed',
    ]

    def __init__(self, log_lines: List[str], source_name: str = "unknown"):
        """
        Инициализация анализатора
        
        Args:
            log_lines: Список строк логов
            source_name: Имя источника логов (для идентификации)
        """
        self.log_lines = log_lines
        self.source_name = source_name
        self.analysis_results = {
            'all_problems': defaultdict(dict),
            'source': source_name,
            'timestamp': datetime.now().isoformat(),
            'total_lines_analyzed': len(log_lines),
            'problems_found': defaultdict(list),

        }

    def analyze(self) -> Dict[str, Any]:
        """Основной метод анализа логов"""

        for i, line in enumerate(self.log_lines):
            line_number = i + 1

            # Ищем все типы проблем в строке
            for problem_type, patterns in self.PATTERNS.items():
                for pattern in patterns:
                    if re.search(pattern, line, re.IGNORECASE):
                        self._add_problem(problem_type, line, line_number)
                        break  # Переходим к следующему типу проблем

        # Специальная обработка для traceback
        self._analyze_tracebacks()
        problems = self.analysis_results.get('all_problems')
        if problems:
            for k, v in problems.items():
                problems[k] = [y for x, y in v.items()]

        return dict(self.analysis_results)

    def _add_problem(self, problem_type: str, line: str, line_number: int):
        """Добавление обнаруженной проблемы"""
        problem_entry = {
            # 'line_number': line_number,
            'message': line.strip(),
            'timestamp': self._extract_timestamp(line),

        }

        # Проверка на критические ошибки
        if any(critical in line.lower() for critical in self.CRITICAL_ERRORS):
            # self.analysis_results['statistics']['critical_problems'] += 1
            problem_entry['critical'] = True

        # Сохранение уникальных ошибок
        if problem_type not in ('python_exceptions',):
            self.analysis_results['all_problems'][problem_type][hash(problem_entry["message"])] = problem_entry

    def _analyze_tracebacks(self):
        """Специальный анализ traceback-ов"""
        in_traceback = False
        current_traceback = []
        traceback_start_line = 0
        head_len = 0

        for i, line in enumerate(self.log_lines):

            if 'Traceback (most recent call last):' in line:
                if len(current_traceback) > 1:
                    self._process_traceback(current_traceback, traceback_start_line)
                head_len = line.index("]:")
                in_traceback = True
                current_traceback = [line]
                traceback_start_line = i + 1
            elif in_traceback:
                if 0 <= head_len < len(line):
                    line = line[2 + head_len:]
                current_traceback.append(line)

    def _process_traceback(self, traceback_lines: List[str], start_line: int):
        """Обработка собранного traceback"""
        traceback_text = '\n'.join(traceback_lines)
        traceback_text = center_ellipize(traceback_text, side_len=1000)

        # Извлечение информации из traceback
        exception_type = "UnknownException"
        exception_message = ""

        for line in reversed(traceback_lines):
            if line.strip() and ':' in line:
                parts = line.strip().split(':', 1)
                if len(parts) == 2:
                    exception_type = parts[0].strip()
                    exception_message = parts[1].strip()
                    break

        traceback_entry = {
            'start_line': start_line,
            'end_line': start_line + len(traceback_lines) - 1,
            'exception_type': exception_type,
            'exception_message': exception_message,
            'traceback': traceback_text,

        }

        # Также добавляем в проблемы
        problem_entry = {
            # 'line_number': start_line,
            'message': f"{exception_type}: {exception_message}",
            'traceback': traceback_text,

        }

        self.analysis_results['problems_found']['python_exceptions'].append(problem_entry)

    def _extract_timestamp(self, line: str) -> Optional[str]:
        """Извлечение timestamp из строки лога"""
        # Общие форматы timestamp
        patterns = [
            r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})',
            r'(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})',
            r'(\w{3} \d{2} \d{2}:\d{2}:\d{2})',
            r'(\d{2}:\d{2}:\d{2})',
        ]

        for pattern in patterns:
            match = re.search(pattern, line)
            if match:
                return match.group(1)

        return None


def find_lines_since(path, since_dt):
    r = []
    # Логи не содержат год — подставляем текущий
    current_year = datetime.now().year

    with open(path, 'r', encoding='utf‑8') as f:
        for line in f:
            # пример: Feb  1 00:18:28
            try:
                dt_str = line[:15]  # первые 15 символов — дата и время
                log_dt = datetime.strptime(dt_str + f" {current_year}", "%b %d %H:%M:%S %Y")
            except Exception:
                continue  # строка не с датой

            if log_dt >= since_dt:
                r.append(line.rstrip())
    return r


def get_systemd_logs(
        last_hours: int = 24,
        unit_name: Optional[str] = None,
        process_pid: Optional[int] = None,
        filter_pattern: str = "python",
        log_files: Optional[List[str]] = None,
        use_log_files=True,
        chunk_filename=None,
) -> Tuple[List[str], str]:
    import subprocess
    from datetime import datetime, timedelta

    if chunk_filename:
        with open(chunk_filename, mode='r') as f:
            return f.readlines(), "test"

    all_logs = []

    source_name = ""

    # Определяем источник
    if unit_name:
        source_name = f"systemd-unit:{unit_name}"
    elif process_pid:
        source_name = f"pid:{process_pid}"
    else:
        source_name = "general"

    # Формируем время для journalctl
    since_time_t = datetime.now() - timedelta(hours=last_hours)
    since_time = since_time_t.strftime('%Y-%m-%d %H:%M:%S')

    try:
        # Пробуем получить логи через journalctl
        cmd = ['journalctl', '--since', since_time]

        if unit_name:
            cmd.extend(['-u', unit_name])
        elif process_pid:
            cmd.extend(['_PID', str(process_pid)])

        # Добавляем фильтр по python
        cmd.extend(['--grep', filter_pattern])

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode == 0 and result.stdout:
            all_logs.extend(result.stdout.splitlines())

    except (subprocess.SubprocessError, FileNotFoundError):
        # journalctl не доступен
        pass

    if use_log_files:
        # Проверяем стандартные лог-файлы
        if not log_files:
            log_files = [
                'messages',
                '/var/log/messages',
                '/var/log/syslog',
                '/var/log/daemon.log',
            ]

        for log_file in log_files:
            if os.path.exists(log_file) and os.access(log_file, os.R_OK):
                all_logs = find_lines_since(log_file, since_time_t)
                source_name = f"from file {log_file}"
                break

    return all_logs, source_name


def analyze_python_logs(
        last_hours: int = 24,
        unit_name: Optional[str] = None,
        process_pid: Optional[int] = None,
        custom_filter: str = "python",
        log_files: Optional[List[str]] = None,
        generate_report: bool = True,
        chunk_filename=None,
        use_log_files=True,
) -> Dict[str, Any]:
    # Получаем логи
    log_lines, source_name = get_systemd_logs(
        use_log_files=use_log_files,
        last_hours=last_hours,
        unit_name=unit_name,
        process_pid=process_pid,
        filter_pattern=custom_filter,
        log_files=log_files,
        chunk_filename=chunk_filename,
    )

    if not log_lines:
        # print("Не найдено логов, соответствующих критериям поиска.")
        return {
            'error': 'No logs found',
            'source': source_name,
            'total_lines': 0,
        }

    # print(f"Найдено {len(log_lines)} строк логов из {source_name}")
    # print("Анализ Python-проблем...")

    # Анализируем логи
    analyzer = PythonLogAnalyzer(log_lines, source_name)
    return analyzer.analyze()


# Примеры использования
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='Анализатор Python логов')
    parser.add_argument('--last-hours', type=int, default=24,
                        help='Количество часов для анализа (по умолчанию: 24)')
    parser.add_argument('--name', type=str,
                        help='Имя systemd-юнита для фильтрации')
    parser.add_argument('--pid', type=int,
                        help='PID процесса для фильтрации')
    parser.add_argument('--filter', type=str, default='python',
                        help='Паттерн для фильтрации логов (по умолчанию: python)')
    parser.add_argument('--log-files', type=str, nargs='+',
                        help='Список лог-файлов для анализа')
    parser.add_argument('--json-output', action='store_true',
                        help='Вывод результатов в формате JSON')
    parser.add_argument('--chunk-filename', type=str,
                        help='имя файла для куска лога')
    parser.add_argument('--use_log_files', type=int,
                        help='иcпользовать файлы логов')

    args = parser.parse_args()

    # Выполняем анализ
    results = analyze_python_logs(
        chunk_filename=args.chunk_filename,
        last_hours=args.last_hours,
        unit_name=args.name,
        process_pid=args.pid,
        custom_filter=args.filter,
        log_files=args.log_files,
        generate_report=not args.json_output,
        use_log_files=args.use_log_files,
    )

    # Вывод в JSON если нужно
    if args.json_output:
        results = {"result": results}
        print(json.dumps(results, indent=2, ensure_ascii=False))
