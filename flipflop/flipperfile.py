"""Reader for Flipper's `Key: value` text files."""
from pathlib import Path


def fields(path: Path, filetype: str) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith("#"):
            data.setdefault(key.strip(), value.strip())
    if not data.get("Filetype", "").startswith(filetype):
        raise ValueError(f"{filetype} 파일이 아닙니다")
    return data
