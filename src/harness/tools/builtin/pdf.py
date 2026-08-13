"""pypdf-backed tools for reading PDFs and doing structural edits to them.

A PDF isn't a natively editable text document the way a .docx is -- "modify"
here means structural operations (merge, split, rotate), not rewriting
paragraphs in place. To change the actual wording, read the text out with
`read_pdf`, have the model produce a revised version, and write that out as
a fresh document with a different tool (e.g. write_docx) rather than trying
to patch the PDF's internal text objects.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..registry import registry
from .fs import _resolve, prepare_path


class ReadPdfArgs(BaseModel):
    path: str
    max_pages: int = Field(default=20, description="Truncate after this many pages")


@registry.register("read_pdf", "Extract text from a PDF, page by page.", ReadPdfArgs)
def read_pdf(args: ReadPdfArgs) -> str:
    import pypdf

    reader = pypdf.PdfReader(str(_resolve(args.path)))
    pages = reader.pages
    lines = [f"{len(pages)} page(s)"]
    for i, page in enumerate(pages[: args.max_pages]):
        text = page.extract_text() or "(no extractable text -- likely a scanned image)"
        lines.append(f"-- page {i + 1} --\n{text}")
    if len(pages) > args.max_pages:
        lines.append(f"... ({len(pages) - args.max_pages} more pages)")
    return "\n".join(lines)


class MergePdfArgs(BaseModel):
    paths: list[str] = Field(description="Workspace-relative PDF paths, in the order to merge them")
    output_path: str


@registry.register("merge_pdf", "Concatenate multiple PDFs into one new file.", MergePdfArgs, permission="write")
def merge_pdf(args: MergePdfArgs) -> str:
    import pypdf

    writer = pypdf.PdfWriter()
    for p in args.paths:
        writer.append(str(_resolve(p)))
    target = prepare_path(args.output_path)
    with target.open("wb") as f:
        writer.write(f)
    return f"merged {len(args.paths)} file(s) into {args.output_path}"


class SplitPdfArgs(BaseModel):
    path: str
    start_page: int = Field(description="1-indexed, inclusive")
    end_page: int = Field(description="1-indexed, inclusive")
    output_path: str


@registry.register("split_pdf", "Extract a page range from a PDF into a new file.", SplitPdfArgs, permission="write")
def split_pdf(args: SplitPdfArgs) -> str:
    import pypdf

    reader = pypdf.PdfReader(str(_resolve(args.path)))
    total = len(reader.pages)
    if not 1 <= args.start_page <= args.end_page <= total:
        return f"page range {args.start_page}-{args.end_page} out of bounds (document has {total} pages)"
    writer = pypdf.PdfWriter()
    for i in range(args.start_page - 1, args.end_page):
        writer.add_page(reader.pages[i])
    target = prepare_path(args.output_path)
    with target.open("wb") as f:
        writer.write(f)
    return f"wrote pages {args.start_page}-{args.end_page} to {args.output_path}"


class RotatePdfArgs(BaseModel):
    path: str
    degrees: int = Field(description="Clockwise rotation to apply: 90, 180, or 270")
    output_path: str | None = Field(default=None, description="Defaults to overwriting the input path")


@registry.register("rotate_pdf", "Rotate every page of a PDF by a multiple of 90 degrees.", RotatePdfArgs, permission="write")
def rotate_pdf(args: RotatePdfArgs) -> str:
    import pypdf

    if args.degrees % 90 != 0:
        return "degrees must be a multiple of 90"
    reader = pypdf.PdfReader(str(_resolve(args.path)))
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        page.rotate(args.degrees)
        writer.add_page(page)
    target = prepare_path(args.output_path or args.path)
    with target.open("wb") as f:
        writer.write(f)
    return f"rotated {len(reader.pages)} page(s) by {args.degrees} degrees -> {args.output_path or args.path}"


class ProtectPdfArgs(BaseModel):
    path: str
    password: str = Field(description="Password required to open the PDF")
    output_path: str | None = Field(default=None, description="Defaults to overwriting the input path")


@registry.register(
    "protect_pdf",
    "Password-protect a PDF so it can't be opened without the given password.",
    ProtectPdfArgs,
    permission="write",
)
def protect_pdf(args: ProtectPdfArgs) -> str:
    import pypdf

    writer = pypdf.PdfWriter(clone_from=str(_resolve(args.path)))
    writer.encrypt(args.password)
    target = prepare_path(args.output_path or args.path)
    with target.open("wb") as f:
        writer.write(f)
    return f"password-protected -> {args.output_path or args.path}"


class ReadPdfMetadataArgs(BaseModel):
    path: str


@registry.register(
    "read_pdf_metadata",
    "Read a PDF's document info metadata: title, author, subject, and creator.",
    ReadPdfMetadataArgs,
)
def read_pdf_metadata(args: ReadPdfMetadataArgs) -> str:
    import pypdf

    reader = pypdf.PdfReader(str(_resolve(args.path)))
    meta = reader.metadata
    if not meta:
        return "(no metadata)"
    fields = {
        "title": meta.title,
        "author": meta.author,
        "subject": meta.subject,
        "creator": meta.creator,
    }
    lines = [f"{k}: {v}" for k, v in fields.items() if v]
    return "\n".join(lines) if lines else "(no metadata)"


class WritePdfMetadataArgs(BaseModel):
    path: str
    title: str | None = None
    author: str | None = None
    subject: str | None = None


@registry.register(
    "write_pdf_metadata",
    "Set a PDF's title, author, and/or subject metadata, leaving unspecified "
    "fields and the document content untouched.",
    WritePdfMetadataArgs,
    permission="write",
)
def write_pdf_metadata(args: WritePdfMetadataArgs) -> str:
    import pypdf

    target = _resolve(args.path)
    writer = pypdf.PdfWriter(clone_from=str(target))
    updates = {
        k: v
        for k, v in {"/Title": args.title, "/Author": args.author, "/Subject": args.subject}.items()
        if v is not None
    }
    writer.add_metadata(updates)
    with target.open("wb") as f:
        writer.write(f)
    return f"updated metadata ({', '.join(updates)}) in {args.path}"
