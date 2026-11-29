import re
import subprocess
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
import os
import sys
from collections import defaultdict


def center_ellipize(s: str, side_len: int) -> str:
    # If the string already fits, return as-is
    if len(s) <= side_len * 2:
        return s

    left = s[:side_len]
    right = s[-side_len:]
    skipped = len(s) - side_len * 2

    return f"{left} \t......[{skipped} chars]......\t{right}"


class PythonLogAnalyzer:
    """Log analyzer for Python-related issues"""

    # Regex patterns for problem categories
    PATTERNS = {
        # Python exceptions
        'python_exceptions': [
            r'Traceback \(most recent call last\):',
            r'File ".*\.py", line \d+',
            r'[A-Za-z]*Error:',
            r'[A-Za-z]*Exception:',
            r'Exception: .*',
        ],

        # Performance issues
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

        # Crashes and restarts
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

        # Import/module issues
        'import_issues': [
            r'ImportError',
            r'ModuleNotFoundError',
            r'No module named',
            r'cannot import name',
        ],

        # Dependency issues
        'dependency_issues': [
            r'version conflict',
            r'incompatible version',
            r'requirements\.txt',
            r'pip install',
            r'Failed to install',
        ],

        # Memory issues
        'memory_issues': [
            r'MemoryError',
            r'OutOfMemory',
            r'memory allocation failed',
            r'GC overhead',
            r'cannot allocate memory',
        ],

        # Deadlocks and threading
        'threading_issues': [
            r'deadlock',
            r'race condition',
            r'thread.*hang',
            r'lock.*timeout',
        ],

        # I/O errors
        'io_issues': [
            r'IOError',
            r'FileNotFoundError',
            r'PermissionError',
            r'disk full',
            r'read/write error',
        ],

        # Network errors
        'network_issues': [
            r'ConnectionError',
            r'TimeoutError',
            r'socket error',
            r'connection refused',
            r'connection reset',
        ],

        # Python warnings
        'warnings': [
            r'UserWarning',
            r'DeprecationWarning',
            r'FutureWarning',
            r'RuntimeWarning',
        ],

        # Async issues
        'async_issues': [
            r'asyncio.*error',
            r'coroutine.*never awaited',
            r'task.*exception',
        ],
    }

    # Critical errors
    CRITICAL_ERRORS = [
        'segmentation fault',
        'core dumped',
        'MemoryError',
        'Aborted',
        'killed',
    ]

    def __init__(self, log_lines: List[str], source_name: str = "unknown"):
        """
        Initialize analyzer
        
        Args:
            log_lines: Log lines
            source_name: Log source name (for identification)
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
        """Main log analysis"""

        for i, line in enumerate(self.log_lines):
            line_number = i + 1

            # Scan line for all problem types
            for problem_type, patterns in self.PATTERNS.items():
                for pattern in patterns:
                    if re.search(pattern, line, re.IGNORECASE):
                        self._add_problem(problem_type, line, line_number)
                        break  # Move to next problem type

        # Special traceback handling
        self._analyze_tracebacks()
        problems = self.analysis_results.get('all_problems')
        if problems:
            for k, v in problems.items():
                problems[k] = [y for x, y in v.items()]

        return dict(self.analysis_results)

    def _add_problem(self, problem_type: str, line: str, line_number: int):
        """Record a detected problem"""
        problem_entry = {
            # 'line_number': line_number,
            'message': line.strip(),
            'timestamp': self._extract_timestamp(line),

        }

        # Check for critical errors
        if any(critical in line.lower() for critical in self.CRITICAL_ERRORS):
            # self.analysis_results['statistics']['critical_problems'] += 1
            problem_entry['critical'] = True

        # Store unique errors
        if problem_type not in ('python_exceptions',):
            self.analysis_results['all_problems'][problem_type][hash(problem_entry["message"])] = problem_entry

    def _analyze_tracebacks(self):
        """Traceback-specific analysis"""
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
        """Process collected traceback"""
        traceback_text = '\n'.join(traceback_lines)
        traceback_text = center_ellipize(traceback_text, side_len=1000)

        # Extract info from traceback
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

        # Also add to problems
        problem_entry = {
            # 'line_number': start_line,
            'message': f"{exception_type}: {exception_message}",
            'traceback': traceback_text,

        }

        self.analysis_results['problems_found']['python_exceptions'].append(problem_entry)

    def _extract_timestamp(self, line: str) -> Optional[str]:
        """Extract timestamp from log line"""
        # Common timestamp formats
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
    # Logs omit year — use current year
    current_year = datetime.now().year

    with open(path, 'r', encoding='utf‑8') as f:
        for line in f:
            # example: Feb  1 00:18:28
            try:
                dt_str = line[:15]  # first 15 chars are date and time
                log_dt = datetime.strptime(dt_str + f" {current_year}", "%b %d %H:%M:%S %Y")
            except Exception:
                continue  # line without a date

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

    # Determine source
    if unit_name:
        source_name = f"systemd-unit:{unit_name}"
    elif process_pid:
        source_name = f"pid:{process_pid}"
    else:
        source_name = "general"

    # Build journalctl --since time
    since_time_t = datetime.now() - timedelta(hours=last_hours)
    since_time = since_time_t.strftime('%Y-%m-%d %H:%M:%S')

    try:
        # Try journalctl
        cmd = ['journalctl', '--since', since_time]

        if unit_name:
            cmd.extend(['-u', unit_name])
        elif process_pid:
            cmd.extend(['_PID', str(process_pid)])

        # Filter for python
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
        # journalctl unavailable
        pass

    if use_log_files:
        # Check standard log files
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
    # Fetch logs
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
        # print("No logs matching search criteria.")
        return {
            'error': 'No logs found',
            'source': source_name,
            'total_lines': 0,
        }

    # print(f"Found {len(log_lines)} log lines from {source_name}")
    # print("Analyzing Python issues...")

    # Analyze logs
    analyzer = PythonLogAnalyzer(log_lines, source_name)
    return analyzer.analyze()


# CLI entry point
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='Python log analyzer')
    parser.add_argument('--last-hours', type=int, default=24,
                        help='Hours to analyze (default: 24)')
    parser.add_argument('--name', type=str,
                        help='systemd unit name to filter')
    parser.add_argument('--pid', type=int,
                        help='Process PID to filter')
    parser.add_argument('--filter', type=str, default='python',
                        help='Log grep pattern (default: python)')
    parser.add_argument('--log-files', type=str, nargs='+',
                        help='Log files to analyze')
    parser.add_argument('--json-output', action='store_true',
                        help='Print JSON output')
    parser.add_argument('--chunk-filename', type=str,
                        help='log chunk file path')
    parser.add_argument('--use_log_files', type=int,
                        help='use log files')

    args = parser.parse_args()

    # Run analysis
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

    # JSON output if requested
    if args.json_output:
        results = {"result": results}
        print(json.dumps(results, indent=2, ensure_ascii=False))
