"""The Python examples of the Markdown docs still match the code: each
```python block is type-checked with ty, as the code itself is. The README's
search example kept an argument removed in phase 11 until phase 15."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
# The pages a reader follows; the plans are a record of their day and stay as written.
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "docs" / "evaluation").glob("*.md"))]
BLOCK = re.compile(r"^```python\n(.*?)^```", re.MULTILINE | re.DOTALL)
TY = Path(sys.executable).with_name("ty")  # installed with the dev tools, next to this Python


def examples() -> list[tuple[str, str]]:
    found = []
    for doc in DOCS:
        for i, code in enumerate(BLOCK.findall(doc.read_text())):
            found.append((f"{doc.relative_to(ROOT)}#{i + 1}", code))
    return found


def test_the_docs_have_python_examples():
    assert examples()  # an empty list would make the next test pass on nothing


@pytest.mark.parametrize(("where", "code"), examples(), ids=[where for where, _ in examples()])
def test_a_python_example_type_checks(where, code, tmp_path):
    example = tmp_path / "example.py"
    example.write_text(code)
    command = [str(TY), "check", "--project", str(ROOT), str(example)]
    out = subprocess.run(command, capture_output=True, text=True)  # noqa: S603 (our own tool, fixed arguments)
    assert out.returncode == 0, f"{where}:\n{out.stdout}{out.stderr}"
