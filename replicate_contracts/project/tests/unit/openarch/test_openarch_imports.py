"""The OpenArch client is used by the API, so it must not pull in ingestion
code (or pyarrow, which only the ingestion needs)."""

import subprocess
import sys


def test_the_client_loads_without_ingestion_or_pyarrow():
    # A fresh interpreter: in this one, other tests may have imported them already.
    code = (
        "import sys, contract_graphrag.openarch.client;"
        "loaded = [m for m in sys.modules if m == 'pyarrow' or m.startswith('contract_graphrag.ingestion')];"
        "print(loaded)"
    )
    command = [sys.executable, "-c", code]
    out = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603 (our own interpreter, a fixed string)
    assert out.stdout.strip() == "[]"
