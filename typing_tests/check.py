"""Run positive and negative static contracts; development tools only."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
negative = ROOT / 'typing_tests' / 'negative.py'
expected = {i for i, line in enumerate(negative.read_text().splitlines(), 1)
            if '# EXPECT_ERROR' in line}
commands = [
    [sys.executable, '-m', 'mypy', '--follow-imports=silent', '--python-version', '3.11', '--show-error-codes'],
    [sys.executable, '-m', 'pyright', '--pythonversion', '3.11'],
]
for command in commands:
    positive = subprocess.run(command + ['typing_tests/positive.py'], cwd=ROOT, text=True)
    if positive.returncode:
        raise SystemExit(positive.returncode)
    failed = subprocess.run(command + ['typing_tests/negative.py'], cwd=ROOT, text=True, capture_output=True)
    output = failed.stdout + failed.stderr
    print(output)
    if failed.returncode == 0 or not all(f'negative.py:{i}:' in output for i in expected):
        raise SystemExit('Expected errors were not reported on both marked lines')
