"""Generate a SHA-256 checksum manifest for release artifacts."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path


def digest(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def main() -> None:
    directory = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    output = directory / "SHA256SUMS"
    artifacts = sorted(path for path in directory.iterdir() if path.is_file() and path != output)
    output.write_text(
        "".join(f"{digest(path)}  {path.name}\n" for path in artifacts),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
