from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

from gcscope import __version__


def test_version_is_current_release() -> None:
    assert __version__ == "1.0.1"


def test_checksum_manifest(tmp_path: Path) -> None:
    artifact = tmp_path / "gcscope-test.tar.gz"
    artifact.write_bytes(b"gcscope")
    script = Path(__file__).parents[1] / "scripts" / "generate_checksums.py"

    subprocess.run([sys.executable, str(script), str(tmp_path)], check=True)

    expected = hashlib.sha256(b"gcscope").hexdigest()
    assert (tmp_path / "SHA256SUMS").read_text() == f"{expected}  gcscope-test.tar.gz\n"
