"""python-docx-backed tools for reading and editing Word documents."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..registry import registry
from .fs import _resolve, prepare_path


class ReadDocxArgs(BaseModel):
    path: str = Field(description="Path relative to the workspace root, e.g. 'report.docx'")


@registry.register(
    "read_docx",
    "Read the text of a Word (.docx) document, paragraph by paragraph (with each "
    "paragraph's index for later edits), including any tables.",
    ReadDocxArgs,
)
def read_docx(args: ReadDocxArgs) -> str:
    import docx

    doc = docx.Document(str(_resolve(args.path)))
    lines: list[str] = []
    for i, para in enumerate(doc.paragraphs):
        if para.text.strip():
            style = para.style.name if para.style else ""
            lines.append(f"[{i}] ({style}) {para.text}")
    for t, table in enumerate(doc.tables):
        lines.append(f"-- table {t} --")
        for row in table.rows:
            lines.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(lines) if lines else "(empty document)"


class CreateDocxArgs(BaseModel):
    path: str
    paragraphs: list[str] = Field(description="One entry per paragraph, in order")
    title: str | None = Field(default=None, description="Optional heading added at the top")


@registry.register(
    "write_docx",
    "Create a new Word (.docx) document with the given paragraphs, overwriting "
    "any existing file at that path.",
    CreateDocxArgs,
    permission="write",
)
def write_docx(args: CreateDocxArgs) -> str:
    import docx

    doc = docx.Document()
    if args.title:
        doc.add_heading(args.title, level=1)
    for para in args.paragraphs:
        doc.add_paragraph(para)
    target = prepare_path(args.path)
    doc.save(str(target))
    return f"wrote {len(args.paragraphs)} paragraph(s) to {args.path}"


class EditDocxParagraphArgs(BaseModel):
    path: str
    paragraph_index: int = Field(description="Index from read_docx's [N] prefix")
    new_text: str


@registry.register(
    "edit_docx_paragraph",
    "Replace the text of one paragraph in an existing .docx document (index "
    "from read_docx's [N] prefix). Collapses the paragraph to a single run, "
    "so per-word bold/italic within it is not preserved.",
    EditDocxParagraphArgs,
    permission="write",
)
def edit_docx_paragraph(args: EditDocxParagraphArgs) -> str:
    import docx

    target = _resolve(args.path)
    doc = docx.Document(str(target))
    if not 0 <= args.paragraph_index < len(doc.paragraphs):
        return f"paragraph index {args.paragraph_index} out of range (0..{len(doc.paragraphs) - 1})"
    para = doc.paragraphs[args.paragraph_index]
    for run in para.runs[1:]:
        run.text = ""
    if para.runs:
        para.runs[0].text = args.new_text
    else:
        para.add_run(args.new_text)
    doc.save(str(target))
    return f"updated paragraph {args.paragraph_index} in {args.path}"


class AppendDocxParagraphArgs(BaseModel):
    path: str
    text: str
    heading: bool = Field(default=False, description="Add as a heading instead of a body paragraph")


@registry.register(
    "append_docx_paragraph",
    "Append a new paragraph (or heading) to the end of an existing .docx document.",
    AppendDocxParagraphArgs,
    permission="write",
)
def append_docx_paragraph(args: AppendDocxParagraphArgs) -> str:
    import docx

    target = _resolve(args.path)
    doc = docx.Document(str(target))
    if args.heading:
        doc.add_heading(args.text, level=2)
    else:
        doc.add_paragraph(args.text)
    doc.save(str(target))
    return f"appended {'heading' if args.heading else 'paragraph'} to {args.path}"


class DeleteDocxParagraphArgs(BaseModel):
    path: str
    paragraph_index: int = Field(description="Index from read_docx's [N] prefix")


@registry.register(
    "delete_docx_paragraph",
    "Delete one paragraph from an existing .docx document (index from "
    "read_docx's [N] prefix).",
    DeleteDocxParagraphArgs,
    permission="write",
)
def delete_docx_paragraph(args: DeleteDocxParagraphArgs) -> str:
    import docx

    target = _resolve(args.path)
    doc = docx.Document(str(target))
    if not 0 <= args.paragraph_index < len(doc.paragraphs):
        return f"paragraph index {args.paragraph_index} out of range (0..{len(doc.paragraphs) - 1})"
    para = doc.paragraphs[args.paragraph_index]
    para._element.getparent().remove(para._element)
    doc.save(str(target))
    return f"deleted paragraph {args.paragraph_index} from {args.path}"


class FindReplaceDocxArgs(BaseModel):
    path: str
    find: str
    replace: str


@registry.register(
    "find_and_replace_docx",
    "Replace every occurrence of a text string with another, across all "
    "paragraphs of an existing .docx document. Collapses any paragraph it "
    "touches to a single run, so per-word formatting in that paragraph is "
    "not preserved.",
    FindReplaceDocxArgs,
    permission="write",
)
def find_and_replace_docx(args: FindReplaceDocxArgs) -> str:
    import docx

    target = _resolve(args.path)
    doc = docx.Document(str(target))
    count = 0
    for para in doc.paragraphs:
        occurrences = para.text.count(args.find)
        if occurrences == 0:
            continue
        new_text = para.text.replace(args.find, args.replace)
        for run in para.runs[1:]:
            run.text = ""
        if para.runs:
            para.runs[0].text = new_text
        else:
            para.add_run(new_text)
        count += occurrences
    doc.save(str(target))
    return f"replaced {count} occurrence(s) of {args.find!r} in {args.path}"


class InsertDocxImageArgs(BaseModel):
    path: str
    image_path: str = Field(description="Path (relative to the workspace root) of the image to insert")
    width_inches: float | None = Field(default=None, description="Optional display width, in inches")


@registry.register(
    "insert_docx_image",
    "Append an image as a new paragraph at the end of an existing .docx document.",
    InsertDocxImageArgs,
    permission="write",
)
def insert_docx_image(args: InsertDocxImageArgs) -> str:
    import docx
    from docx.shared import Inches

    target = _resolve(args.path)
    doc = docx.Document(str(target))
    width = Inches(args.width_inches) if args.width_inches else None
    doc.add_picture(str(_resolve(args.image_path)), width=width)
    doc.save(str(target))
    return f"inserted {args.image_path} into {args.path}"
