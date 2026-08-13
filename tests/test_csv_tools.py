import pytest

from harness.tools.builtin.csv_tools import (
    AppendCsvRowArgs,
    ReadCsvArgs,
    WriteCsvArgs,
    append_csv_row,
    read_csv,
    write_csv,
)


@pytest.fixture(autouse=True)
def _workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.tools.builtin.fs.WORKSPACE", tmp_path)
    return tmp_path


def test_write_then_read_csv_round_trips_rows():
    write_csv(WriteCsvArgs(path="numbers.csv", rows=[["name", "total"], ["alex", 100]]))

    text = read_csv(ReadCsvArgs(path="numbers.csv"))

    assert "name" in text
    assert "alex" in text
    assert "100" in text


def test_write_csv_creates_parent_directories():
    write_csv(WriteCsvArgs(path="nested/dir/numbers.csv", rows=[["a"]]))

    text = read_csv(ReadCsvArgs(path="nested/dir/numbers.csv"))
    assert "a" in text


def test_write_csv_treats_none_as_empty_cell():
    write_csv(WriteCsvArgs(path="numbers.csv", rows=[["a", None, "c"]]))

    text = read_csv(ReadCsvArgs(path="numbers.csv"))
    assert "a |  | c" in text


def test_read_csv_truncates_after_max_rows():
    rows = [[str(i)] for i in range(10)]
    write_csv(WriteCsvArgs(path="big.csv", rows=rows))

    text = read_csv(ReadCsvArgs(path="big.csv", max_rows=3))

    assert "more rows" in text


def test_read_csv_rejects_path_escaping_workspace():
    with pytest.raises(ValueError, match="escapes workspace"):
        read_csv(ReadCsvArgs(path="../../etc/passwd.csv"))


def test_append_csv_row_adds_to_the_end():
    write_csv(WriteCsvArgs(path="numbers.csv", rows=[["name", "total"]]))

    append_csv_row(AppendCsvRowArgs(path="numbers.csv", row=["alex", 100]))

    text = read_csv(ReadCsvArgs(path="numbers.csv"))
    assert "Row 1: name | total" in text
    assert "Row 2: alex | 100" in text


def test_append_csv_row_creates_file_if_missing():
    result = append_csv_row(AppendCsvRowArgs(path="new.csv", row=["a", "b"]))

    assert "appended 1 row" in result
    text = read_csv(ReadCsvArgs(path="new.csv"))
    assert "Row 1: a | b" in text
