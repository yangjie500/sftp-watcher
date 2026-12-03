import subprocess
import sys
from pathlib import Path


def test_bundle_smoke_publishes_to_local_git() -> None:
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, str(root / "tools/windows_bundle_smoke.py")],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Application Git publishing smoke test passed" in completed.stdout
