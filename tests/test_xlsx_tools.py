import pytest

from harness.tools.builtin.xlsx import (
    ReadXlsxArgs,
    WriteXlsxCellArgs,
    WriteXlsxSheetArgs,
    read_xlsx,
    write_xlsx_cell,
    write_xlsx_sheet,
)


@pytest.fixture(autouse=True)
def _workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.tools.builtin.fs.WORKSPACE", tmp_path)
    return tmp_path


def test_write_xlsx_cell_creates_workbook_if_missing():
    result = write_xlsx_cell(WriteXlsxCellArgs(path="numbers.xlsx", cell="B3", value=42))

    assert "B3" in result
    text = read_xlsx(ReadXlsxArgs(path="numbers.xlsx"))
    assert "42" in text


def test_write_xlsx_cell_updates_existing_workbook():
    write_xlsx_cell(WriteXlsxCellArgs(path="numbers.xlsx", cell="A1", value="first"))
    write_xlsx_cell(WriteXlsxCellArgs(path="numbers.xlsx", cell="A2", value="second"))

    text = read_xlsx(ReadXlsxArgs(path="numbers.xlsx"))
    assert "first" in text
    assert "second" in text


def test_write_xlsx_sheet_writes_rows_and_lists_other_sheets():
    write_xlsx_sheet(
        WriteXlsxSheetArgs(path="report.xlsx", sheet="Q1", rows=[["name", "total"], ["alex", 100]])
    )
    write_xlsx_sheet(WriteXlsxSheetArgs(path="report.xlsx", sheet="Q2", rows=[["name", "total"]]))

    text = read_xlsx(ReadXlsxArgs(path="report.xlsx", sheet="Q1"))
    assert "alex" in text
    assert "100" in text
    assert "Q2" in text  # listed as another sheet


def test_write_xlsx_sheet_replaces_existing_sheet_of_the_same_name():
    write_xlsx_sheet(WriteXlsxSheetArgs(path="report.xlsx", sheet="Q1", rows=[["old"]]))
    write_xlsx_sheet(WriteXlsxSheetArgs(path="report.xlsx", sheet="Q1", rows=[["new"]]))

    text = read_xlsx(ReadXlsxArgs(path="report.xlsx", sheet="Q1"))
    assert "new" in text
    assert "old" not in text


def test_read_xlsx_truncates_after_max_rows():
    rows = [[str(i)] for i in range(10)]
    write_xlsx_sheet(WriteXlsxSheetArgs(path="big.xlsx", sheet="Sheet1", rows=rows))

    text = read_xlsx(ReadXlsxArgs(path="big.xlsx", sheet="Sheet1", max_rows=3))

    assert "more rows" in text


def test_read_xlsx_rejects_path_escaping_workspace():
    with pytest.raises(ValueError, match="escapes workspace"):
        read_xlsx(ReadXlsxArgs(path="../../etc/passwd.xlsx"))
