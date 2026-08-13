import pytest
from PIL import Image

from harness.tools.builtin.docx import (
    AppendDocxParagraphArgs,
    CreateDocxArgs,
    DeleteDocxParagraphArgs,
    EditDocxParagraphArgs,
    FindReplaceDocxArgs,
    InsertDocxImageArgs,
    ReadDocxArgs,
    append_docx_paragraph,
    delete_docx_paragraph,
    edit_docx_paragraph,
    find_and_replace_docx,
    insert_docx_image,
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


def test_delete_docx_paragraph_removes_it():
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["keep me", "delete me"]))
    before = read_docx(ReadDocxArgs(path="notes.docx"))
    index = next(int(line.split("]")[0][1:]) for line in before.splitlines() if "delete me" in line)

    delete_docx_paragraph(DeleteDocxParagraphArgs(path="notes.docx", paragraph_index=index))

    after = read_docx(ReadDocxArgs(path="notes.docx"))
    assert "delete me" not in after
    assert "keep me" in after


def test_delete_docx_paragraph_out_of_range_reports_error_without_raising():
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["only one"]))

    result = delete_docx_paragraph(DeleteDocxParagraphArgs(path="notes.docx", paragraph_index=99))

    assert "out of range" in result


def test_find_and_replace_docx_replaces_all_occurrences():
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["hello world", "another hello"]))

    result = find_and_replace_docx(FindReplaceDocxArgs(path="notes.docx", find="hello", replace="goodbye"))

    assert "replaced 2 occurrence" in result
    text = read_docx(ReadDocxArgs(path="notes.docx"))
    assert "goodbye world" in text
    assert "another goodbye" in text
    assert "hello" not in text


def test_insert_docx_image_adds_a_paragraph(tmp_path):
    write_docx(CreateDocxArgs(path="notes.docx", paragraphs=["text"]))
    Image.new("RGB", (10, 10), (255, 0, 0)).save(tmp_path / "logo.png")

    result = insert_docx_image(InsertDocxImageArgs(path="notes.docx", image_path="logo.png"))

    assert "logo.png" in result
    import docx as docx_lib

    doc = docx_lib.Document(str(tmp_path / "notes.docx"))
    assert any(p.runs and p.runs[0]._element.findall(".//{*}drawing") for p in doc.paragraphs)
