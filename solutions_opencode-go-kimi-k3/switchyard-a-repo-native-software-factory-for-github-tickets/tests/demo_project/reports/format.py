from __future__ import annotations

SAMPLE_ROWS = [
    ["name", "note"],
    ["Ada", "hello, world"],
    ["Bob", 'say "hi"'],
    ["Cy", "line1\nline2"],
]


def read_rows(path: str | None) -> list[list[str]]:
    if not path:
        return [list(r) for r in SAMPLE_ROWS]
    rows: list[list[str]] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh.read().splitlines():
            rows.append(line.split("\t"))
    return rows


def render_plain(rows: list[list[str]]) -> str:
    return "\n".join("\t".join(str(c) for c in row) for row in rows) + "\n"
