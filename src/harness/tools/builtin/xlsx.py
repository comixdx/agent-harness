"""openpyxl-backed tools for reading and editing Excel workbooks."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..registry import registry
from .fs import _resolve

CellValue = str | float | int | bool | None


class ReadXlsxArgs(BaseModel):
    path: str
    sheet: str | None = Field(default=None, description="Sheet name; defaults to the active sheet")
    max_rows: int = Field(default=200, description="Truncate after this many rows")


@registry.register(
    "read_xlsx",
    "Read an Excel (.xlsx) sheet as tab-separated rows. Reports other sheet "
    "names too, so a follow-up call can pick one.",
    ReadXlsxArgs,
)
def read_xlsx(args: ReadXlsxArgs) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(str(_resolve(args.path)), data_only=True)
    ws = wb[args.sheet] if args.sheet else wb.active
    lines = [f"sheet {ws.title!r} ({ws.dimensions}); other sheets: {', '.join(wb.sheetnames)}"]
    for i, row in enumerate(ws.iter_rows(values_only=True), 1):
        if i > args.max_rows:
            lines.append(f"... ({ws.max_row - args.max_rows} more rows)")
            break
        lines.append("\t".join("" if c is None else str(c) for c in row))
    return "\n".join(lines)


class WriteXlsxCellArgs(BaseModel):
    path: str
    sheet: str | None = None
    cell: str = Field(description="A1-style cell reference, e.g. 'B3'")
    value: CellValue


@registry.register(
    "write_xlsx_cell",
    "Set the value of one cell in an Excel workbook, creating the workbook if "
    "it doesn't exist yet.",
    WriteXlsxCellArgs,
    permission="write",
)
def write_xlsx_cell(args: WriteXlsxCellArgs) -> str:
    import openpyxl

    target = _resolve(args.path)
    wb = openpyxl.load_workbook(str(target)) if target.exists() else openpyxl.Workbook()
    ws = wb[args.sheet] if args.sheet and args.sheet in wb.sheetnames else wb.active
    ws[args.cell] = args.value
    target.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(target))
    return f"set {args.cell} = {args.value!r} in {args.path} (sheet {ws.title!r})"


class WriteXlsxSheetArgs(BaseModel):
    path: str
    sheet: str
    rows: list[list[CellValue]] = Field(default_factory=list, description="Rows to write starting at A1")


@registry.register(
    "write_xlsx_sheet",
    "Create (or replace) a sheet in an Excel workbook and fill it with rows "
    "starting at A1. Creates the workbook if it doesn't exist yet.",
    WriteXlsxSheetArgs,
    permission="write",
)
def write_xlsx_sheet(args: WriteXlsxSheetArgs) -> str:
    import openpyxl

    target = _resolve(args.path)
    if target.exists():
        wb = openpyxl.load_workbook(str(target))
    else:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)  # the default blank sheet -- replaced by the named one below
    if args.sheet in wb.sheetnames:
        del wb[args.sheet]
    ws = wb.create_sheet(args.sheet)
    for row in args.rows:
        ws.append(row)
    target.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(target))
    return f"wrote {len(args.rows)} row(s) to sheet {args.sheet!r} in {args.path}"
