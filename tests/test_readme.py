"""Executable documentation must stay synchronized with the public API."""

import contextlib
import io
import re
import unittest
from pathlib import Path


class TestReadme(unittest.TestCase):
    def test_all_python_examples(self):
        readme = Path(__file__).resolve().parent.parent / "README.md"
        blocks = re.findall(r"```python\n(.*?)\n```", readme.read_text(encoding="utf-8"), re.S)
        self.assertTrue(blocks)
        for i, block in enumerate(blocks, 1):
            with self.subTest(example=i), contextlib.redirect_stdout(io.StringIO()):
                exec(compile(block, f"<README example {i}>", "exec"), {"__name__": "__main__"})
