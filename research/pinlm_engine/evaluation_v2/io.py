from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from evaluation_v2.protocol import PROTOCOL_NAME
from evaluation_v2.schemas import UserCase


PACKAGE_ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCE_ROOT = PACKAGE_ROOT / "data" / "source"
DEFAULT_ARTIFACT_ROOT = PACKAGE_ROOT / "data" / PROTOCOL_NAME


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def md5_file(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_cases(path: Path, cases: Iterable[UserCase]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(temporary, "wt", encoding="utf-8", newline="\n") as stream:
        for case in cases:
            stream.write(json.dumps(case.to_dict(), ensure_ascii=False, sort_keys=True))
            stream.write("\n")
    temporary.replace(path)


def load_cases(root: Path = DEFAULT_ARTIFACT_ROOT) -> tuple[UserCase, ...]:
    path = root / "cases.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return tuple(UserCase.from_dict(json.loads(line)) for line in stream if line.strip())


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
