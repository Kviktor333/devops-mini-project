import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path


def cmd_run_tests(args: argparse.Namespace) -> int:
    cmd = [sys.executable, "-m", "pytest", *args.pytest_args]
    try:
        proc = subprocess.run(cmd, timeout=args.timeout, check=False)
        return proc.returncode
    except subprocess.TimeoutExpired:
        print(f"ERROR: pytest exceeded timeout of {args.timeout}s", file=sys.stderr)
        return 124


def cmd_analyze_logs(args: argparse.Namespace) -> int:
    log_file = Path(args.log_path)
    if not log_file.exists() or not log_file.is_file():
        print(f"ERROR: Log file not found: {log_file}", file=sys.stderr)
        return 1

    final_by_request: dict[str, dict] = {}
    with log_file.open("r", encoding="utf-8") as f:
        for line_num, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                print(f"WARNING: Invalid JSON at line {line_num}: {exc}", file=sys.stderr)
                continue

            req_id = entry.get("request_id")
            if req_id:
                final_by_request[req_id] = entry

    summary: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for entry in final_by_request.values():
        ver = str(entry.get("version", "unknown"))
        st = str(entry.get("status", "unknown"))
        summary[ver][st] += 1

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DevOps mini-project CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tests = sub.add_parser("run-tests", help="Run pytest with timeout")
    p_tests.add_argument("--timeout", type=int, default=60, help="Timeout in seconds")
    p_tests.add_argument("pytest_args", nargs="*", default=["tests/test_api.py"])
    p_tests.set_defaults(func=cmd_run_tests)

    p_logs = sub.add_parser("analyze-logs", help="Aggregate JSONL logs by version and status")
    p_logs.add_argument("log_path", type=str, help="Path to JSONL log file")
    p_logs.set_defaults(func=cmd_analyze_logs)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())