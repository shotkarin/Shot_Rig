"""Run isolated tests, using factory-startup Blender only for bpy tests."""
import argparse
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", required=True)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = root / "tests" / "validation_results"
    output.mkdir(exist_ok=True)
    files = [root / "tests" / name for name in args.files] if args.files else sorted((root / "tests").glob("test_*.py"))

    def run(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        native = any((isinstance(node, ast.Import) and any(alias.name == "bpy" for alias in node.names))
                     or (isinstance(node, ast.ImportFrom) and node.module == "bpy") for node in ast.walk(tree))
        command = [args.blender, "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(path)] if native else [sys.executable, str(path)]
        started = time.perf_counter()
        try:
            # Even factory-startup can rescan the user's extension cache when
            # a test reloads factory settings. Use a disposable profile per run.
            with tempfile.TemporaryDirectory(prefix="shotrig_test_") as profile:
                env = {k: v for k, v in os.environ.items() if not k.startswith("BLENDER_USER_")}
                env.update(BLENDER_USER_RESOURCES=profile, TMP=profile, TEMP=profile, TMPDIR=profile)
                process = subprocess.run(command, cwd=root, capture_output=True, timeout=args.timeout,
                                         env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            text = (process.stdout + process.stderr).decode("utf-8", errors="replace")
            code = process.returncode
        except subprocess.TimeoutExpired as error:
            text = ((error.stdout or b"") + (error.stderr or b"")).decode("utf-8", errors="replace") + "\nTIMEOUT"
            code = -1
        except OSError as error:
            text, code = str(error), -2
        (output / (path.stem + ".log")).write_text(text, encoding="utf-8")
        return {"test": path.name, "native": native, "exit_code": code,
                "seconds": round(time.perf_counter() - started, 2)}

    results = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in as_completed([pool.submit(run, path) for path in files]):
            result = future.result()
            results.append(result)
            print(json.dumps(result), flush=True)
    results.sort(key=lambda item: item["test"])
    summary = {"passed": sum(item["exit_code"] == 0 for item in results),
               "failed": sum(item["exit_code"] != 0 for item in results), "results": results}
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"PASSED={summary['passed']} FAILED={summary['failed']}", flush=True)
    return bool(summary["failed"])


if __name__ == "__main__":
    sys.exit(main())
