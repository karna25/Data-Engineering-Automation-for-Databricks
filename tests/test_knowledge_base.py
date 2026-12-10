import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_knowledge_base_checks_pass():
    r = subprocess.run([sys.executable, "-I", str(ROOT / "tools/kb/verify_kb.py"), str(ROOT)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:]
