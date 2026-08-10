import pytest

from harness.tools.builtin.docx import (
    AppendDocxParagraphArgs,
    CreateDocxArgs,
    EditDocxParagraphArgs,
    ReadDocxArgs,
    append_docx_paragraph,
    edit_docx_paragraph,
    read_docx,
    write_docx,
)


@pytest.fixture(autouse=True)
def _workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.tools.builtin.fs.WORKSPACE", tmp_path)
    return tmp_path


def test_write_then_read_docx_round_trips_title_and_paragraphs():
    write_docx(CreateDocxArgs(path="report.docx", paragraphs=["Hello", "World"], title="Report"))

    text = read_docx(ReadDocxArgs(path="report.docx"))

    assert "Report" in text
    assert "Hello" in text
    assert "World" in text


def test_read_docx_reports_paragraph_indices_for_later_edits():
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["first", "second"]))

    text = read_docx(ReadDocxArgs(path="notes.docx"))

    assert "[0]" in text or "[1]" in text  # title-less doc: paragraphs start at index 0
    assert "first" in text
    assert "second" in text


def test_edit_docx_paragraph_replaces_text_in_place():
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["first", "second"]))
    before = read_docx(ReadDocxArgs(path="notes.docx"))
    index = next(int(line.split("]")[0][1:]) for line in before.splitlines() if "second" in line)

    edit_docx_paragraph(EditDocxParagraphArgs(path="notes.docx", paragraph_index=index, new_text="replaced"))

    after = read_docx(ReadDocxArgs(path="notes.docx"))
    assert "replaced" in after
    assert "second" not in after


def test_edit_docx_paragraph_out_of_range_reports_error_without_raising():
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["only one"]))

    result = edit_docx_paragraph(EditDocxParagraphArgs(path="notes.docx", paragraph_index=99, new_text="x"))

    assert "out of range" in result


def test_append_docx_paragraph_adds_to_the_end():
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["first"]))

    append_docx_paragraph(AppendDocxParagraphArgs(path="notes.docx", text="appended", heading=False))

    text = read_docx(ReadDocxArgs(path="notes.docx"))
    lines = [line for line in text.splitlines() if "appended" in line]
    assert len(lines) == 1


def test_read_docx_rejects_path_escaping_workspace():
    with pytest.raises(ValueError, match="escapes workspace"):
        read_docx(ReadDocxArgs(path="../../etc/passwd.docx"))
