"""csv (stdlib)-backed tools for reading and writing CSV files."""

from __future__ import annotations

import csv

from pydantic import BaseModel, Field

from ..registry import registry
from .fs import _resolve, prepare_path

CellValue = str | float | int | bool | None


class ReadCsvArgs(BaseModel):
    path: str
    max_rows: int = Field(default=200, description="Truncate after this many rows")


@registry.register("read_csv", "Read a CSV file as tab-separated rows.", ReadCsvArgs)
def read_csv(args: ReadCsvArgs) -> str:
    with _resolve(args.path).open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    lines = []
    for i, row in enumerate(rows[: args.max_rows], 1):
        lines.append(f"Row {i}: " + " | ".join(row))
    if len(rows) > args.max_rows:
        lines.append(f"... ({len(rows) - args.max_rows} more rows)")
    return "\n".join(lines) if lines else "(empty file)"


class WriteCsvArgs(BaseModel):
    path: str
    rows: list[list[CellValue]] = Field(default_factory=list, description="Rows to write, in order")


@registry.register(
    "write_csv",
    "Create or overwrite a CSV file with the given rows.",
    WriteCsvArgs,
    permission="write",
)
def write_csv(args: WriteCsvArgs) -> str:
    target = prepare_path(args.path)
    with target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        for row in args.rows:
            writer.writerow(["" if c is None else c for c in row])
    return f"wrote {len(args.rows)} row(s) to {args.path}"


class AppendCsvRowArgs(BaseModel):
    path: str
    row: list[CellValue] = Field(description="Cell values for the new row, in column order")


@registry.register(
    "append_csv_row",
    "Append one row to the end of an existing CSV file, creating it if it doesn't exist yet.",
    AppendCsvRowArgs,
    permission="write",
)
def append_csv_row(args: AppendCsvRowArgs) -> str:
    target = prepare_path(args.path)
    with target.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["" if c is None else c for c in args.row])
    return f"appended 1 row to {args.path}"
