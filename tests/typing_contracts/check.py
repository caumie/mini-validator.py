"""Run positive and negative static contracts; development tools only."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
negative = ROOT / "tests" / "typing_contracts" / "negative.py"
expected = {
    i for i, line in enumerate(negative.read_text().splitlines(), 1) if "# EXPECT_ERROR" in line
}
commands = [
    [
        sys.executable,
        "-m",
        "mypy",
        "--follow-imports=silent",
        "--python-version",
        "3.11",
        "--show-error-codes",
    ],
    [sys.executable, "-m", "pyright", "--pythonversion", "3.11"],
]
for command in commands:
    positive = subprocess.run(command + ["tests/typing_contracts/positive.py"], cwd=ROOT, text=True)
    if positive.returncode:
        raise SystemExit(positive.returncode)
    # Pyright diagnostics use UTF-8 even on Windows with a legacy code page.
    failed = subprocess.run(
        command + ["tests/typing_contracts/negative.py"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    output = failed.stdout + failed.stderr
    if failed.returncode == 0 or not all(f"negative.py:{i}:" in output for i in expected):
        print(output, file=sys.stderr)
        raise SystemExit("Expected errors were not reported on all marked lines")
    print(f"{command[2]} rejected all {len(expected)} invalid examples.")
