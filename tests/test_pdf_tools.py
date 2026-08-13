import pypdf
import pytest

from harness.tools.builtin.pdf import (
    MergePdfArgs,
    ProtectPdfArgs,
    ReadPdfArgs,
    ReadPdfMetadataArgs,
    RotatePdfArgs,
    SplitPdfArgs,
    WritePdfMetadataArgs,
    merge_pdf,
    protect_pdf,
    read_pdf,
    read_pdf_metadata,
    rotate_pdf,
    split_pdf,
    write_pdf_metadata,
)


@pytest.fixture(autouse=True)
def _workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.tools.builtin.fs.WORKSPACE", tmp_path)
    return tmp_path


def _make_pdf(workspace, name: str, pages: int) -> None:
    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    with (workspace / name).open("wb") as f:
        writer.write(f)


def test_read_pdf_reports_page_count(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 3)

    text = read_pdf(ReadPdfArgs(path="doc.pdf"))

    assert "3 page(s)" in text
    assert "no extractable text" in text  # blank pages carry none


def test_read_pdf_truncates_after_max_pages(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 5)

    text = read_pdf(ReadPdfArgs(path="doc.pdf", max_pages=2))

    assert "more pages" in text


def test_merge_pdf_combines_page_counts(tmp_path):
    _make_pdf(tmp_path, "a.pdf", 2)
    _make_pdf(tmp_path, "b.pdf", 3)

    result = merge_pdf(MergePdfArgs(paths=["a.pdf", "b.pdf"], output_path="merged.pdf"))

    assert "merged 2 file(s)" in result
    assert "5 page(s)" in read_pdf(ReadPdfArgs(path="merged.pdf"))


def test_split_pdf_extracts_the_requested_page_range(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 5)

    split_pdf(SplitPdfArgs(path="doc.pdf", start_page=2, end_page=4, output_path="excerpt.pdf"))

    assert "3 page(s)" in read_pdf(ReadPdfArgs(path="excerpt.pdf"))


def test_split_pdf_out_of_range_reports_error_without_raising(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 2)

    result = split_pdf(SplitPdfArgs(path="doc.pdf", start_page=1, end_page=5, output_path="excerpt.pdf"))

    assert "out of bounds" in result


def test_rotate_pdf_overwrites_input_by_default(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 2)

    result = rotate_pdf(RotatePdfArgs(path="doc.pdf", degrees=90))

    assert "doc.pdf" in result
    reader = pypdf.PdfReader(str(tmp_path / "doc.pdf"))
    assert reader.pages[0].rotation == 90


def test_rotate_pdf_rejects_non_90_multiple(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 1)

    result = rotate_pdf(RotatePdfArgs(path="doc.pdf", degrees=45))

    assert "multiple of 90" in result


def test_read_pdf_rejects_path_escaping_workspace():
    with pytest.raises(ValueError, match="escapes workspace"):
        read_pdf(ReadPdfArgs(path="../../etc/passwd.pdf"))


def test_protect_pdf_requires_password_to_reopen(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 1)

    result = protect_pdf(ProtectPdfArgs(path="doc.pdf", password="secret"))

    assert "password-protected" in result
    reader = pypdf.PdfReader(str(tmp_path / "doc.pdf"))
    assert reader.is_encrypted
    reader.decrypt("secret")
    assert len(reader.pages) == 1


def test_read_pdf_metadata_reports_empty_when_none(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 1)

    text = read_pdf_metadata(ReadPdfMetadataArgs(path="doc.pdf"))

    assert text == "(no metadata)"


def test_write_pdf_metadata_sets_fields_then_read_reports_them(tmp_path):
    _make_pdf(tmp_path, "doc.pdf", 1)

    result = write_pdf_metadata(WritePdfMetadataArgs(path="doc.pdf", title="My Report", author="Alex"))

    assert "/Title" in result
    assert "/Author" in result
    text = read_pdf_metadata(ReadPdfMetadataArgs(path="doc.pdf"))
    assert "title: My Report" in text
    assert "author: Alex" in text
