"""The paths the tests read, in one place: a test file can move to a deeper
folder without recounting `Path(__file__).parents[n]`."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
VITAMIN_FIXTURE = FIXTURES / "vitamin_shoppe_expected.json"
CUAD_DIR = ROOT / "data" / "raw" / "CUAD_v1"
