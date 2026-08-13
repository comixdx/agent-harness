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
        # Improved visibility for LLMs by using clear labels and separators
        cells = ["''" if c is None else str(c) for c in row]
        lines.append(f"Row {i}: " + " | ".join(cells))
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


class DeleteXlsxSheetArgs(BaseModel):
    path: str
    sheet: str


@registry.register(
    "delete_xlsx_sheet",
    "Delete a sheet from an existing Excel workbook.",
    DeleteXlsxSheetArgs,
    permission="write",
)
def delete_xlsx_sheet(args: DeleteXlsxSheetArgs) -> str:
    import openpyxl

    target = _resolve(args.path)
    wb = openpyxl.load_workbook(str(target))
    if args.sheet not in wb.sheetnames:
        return f"sheet {args.sheet!r} not found; sheets are: {', '.join(wb.sheetnames)}"
    if len(wb.sheetnames) == 1:
        return f"can't delete {args.sheet!r}: it's the only sheet in the workbook"
    del wb[args.sheet]
    wb.save(str(target))
    return f"deleted sheet {args.sheet!r} from {args.path}"


class FindReplaceXlsxArgs(BaseModel):
    path: str
    find: str
    replace: str
    sheet: str | None = Field(default=None, description="Sheet name; defaults to the active sheet")


@registry.register(
    "find_and_replace_xlsx",
    "Replace every occurrence of a text string with another, across all "
    "text cells of one sheet in an existing Excel workbook. Only touches "
    "string-valued cells -- numbers and formulas are left alone.",
    FindReplaceXlsxArgs,
    permission="write",
)
def find_and_replace_xlsx(args: FindReplaceXlsxArgs) -> str:
    import openpyxl

    target = _resolve(args.path)
    wb = openpyxl.load_workbook(str(target))
    ws = wb[args.sheet] if args.sheet else wb.active
    count = 0
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and args.find in cell.value:
                count += cell.value.count(args.find)
                cell.value = cell.value.replace(args.find, args.replace)
    wb.save(str(target))
    return f"replaced {count} occurrence(s) of {args.find!r} in sheet {ws.title!r} of {args.path}"
