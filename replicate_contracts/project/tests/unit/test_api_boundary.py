"""The API never imports the ingestion side: what runs before the API
(ingestion, extraction, graph loading) is not needed to answer a question."""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

# The ingestion side: one package, with extraction/ and graph/ inside it.
INGESTION = "contract_graphrag.ingestion"
ROOT = Path(__file__).parents[2]


def test_the_api_loads_without_the_ingestion_side():
    # A fresh interpreter: in this one, other tests may have imported them already.
    # Importing main loads everything the API uses, module by module.
    code = (
        "import sys, contract_graphrag.main;"
        # The package and its modules: "ingestion" or "ingestion.x", nothing else.
        f"p = {INGESTION!r};"
        "print(sorted(m for m in sys.modules if m == p or m.startswith(p + '.')))"
    )
    command = [sys.executable, "-c", code]
    out = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603 (our own interpreter, a fixed string)
    assert out.stdout.strip() == "[]"


def ingestion_packages() -> list[str]:
    """The import names of the "ingestion" dependency group in pyproject.toml:
    the packages the API image is built without."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    requirements = pyproject["dependency-groups"]["ingestion"]
    # "pyarrow>=26.0.1" -> "pyarrow": the name before the version.
    return [re.split(r"[<>=!~\[; ]", r, maxsplit=1)[0].replace("-", "_") for r in requirements]


def test_the_ingestion_group_holds_the_ingestion_packages():
    assert sorted(ingestion_packages()) == ["liteparse", "pyarrow"]


def test_the_api_loads_without_the_ingestion_packages():
    # A fresh interpreter where importing them fails, as in the API image.
    blocked = ingestion_packages()
    code = (
        "import sys;"
        f"blocked = {blocked!r};"
        # None in sys.modules makes "import x" raise ImportError (ModuleNotFoundError).
        "sys.modules.update(dict.fromkeys(blocked));"
        "import contract_graphrag.main"
    )
    command = [sys.executable, "-c", code]
    out = subprocess.run(command, capture_output=True, text=True)  # noqa: S603 (our own interpreter, a fixed string)
    assert out.returncode == 0, out.stderr
