"""python-pptx-backed tools for reading and editing PowerPoint presentations."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..registry import registry
from .fs import _resolve, prepare_path


class ReadPptxArgs(BaseModel):
    path: str = Field(description="Path relative to the workspace root, e.g. 'deck.pptx'")


@registry.register(
    "read_pptx",
    "Read a PowerPoint (.pptx) presentation, slide by slide: its title and "
    "each body text box's paragraphs (with each paragraph's index for later "
    "edits).",
    ReadPptxArgs,
)
def read_pptx(args: ReadPptxArgs) -> str:
    import pptx

    prs = pptx.Presentation(str(_resolve(args.path)))
    lines: list[str] = []
    for i, slide in enumerate(prs.slides):
        title_shape = slide.shapes.title
        title_id = title_shape.shape_id if title_shape else None
        lines.append(f"-- slide {i} -- {title_shape.text if title_shape else ''}")
        for shape in slide.shapes:
            if shape.shape_id == title_id or not shape.has_text_frame:
                continue
            for j, para in enumerate(shape.text_frame.paragraphs):
                if para.text.strip():
                    lines.append(f"  [{j}] {para.text}")
    return "\n".join(lines) if lines else "(empty presentation)"


class SlideSpec(BaseModel):
    title: str | None = None
    bullets: list[str] = Field(default_factory=list, description="One entry per bullet point")


class CreatePptxArgs(BaseModel):
    path: str
    slides: list[SlideSpec] = Field(description="One entry per slide, in order")


@registry.register(
    "write_pptx",
    "Create a new PowerPoint (.pptx) presentation with the given slides "
    "(each with an optional title and bullet points), overwriting any "
    "existing file at that path.",
    CreatePptxArgs,
    permission="write",
)
def write_pptx(args: CreatePptxArgs) -> str:
    import pptx

    prs = pptx.Presentation()
    layout = prs.slide_layouts[1]  # "Title and Content"
    for spec in args.slides:
        slide = prs.slides.add_slide(layout)
        if spec.title:
            slide.shapes.title.text = spec.title
        if spec.bullets:
            body = slide.placeholders[1]
            tf = body.text_frame
            tf.text = spec.bullets[0]
            for bullet in spec.bullets[1:]:
                tf.add_paragraph().text = bullet
    target = prepare_path(args.path)
    prs.save(str(target))
    return f"wrote {len(args.slides)} slide(s) to {args.path}"


class AppendPptxSlideArgs(BaseModel):
    path: str
    title: str | None = None
    bullets: list[str] = Field(default_factory=list, description="One entry per bullet point")


@registry.register(
    "append_pptx_slide",
    "Append a new slide (with an optional title and bullet points) to the "
    "end of an existing .pptx presentation.",
    AppendPptxSlideArgs,
    permission="write",
)
def append_pptx_slide(args: AppendPptxSlideArgs) -> str:
    import pptx

    target = _resolve(args.path)
    prs = pptx.Presentation(str(target))
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    if args.title:
        slide.shapes.title.text = args.title
    if args.bullets:
        tf = slide.placeholders[1].text_frame
        tf.text = args.bullets[0]
        for bullet in args.bullets[1:]:
            tf.add_paragraph().text = bullet
    prs.save(str(target))
    return f"appended slide {len(prs.slides) - 1} to {args.path}"


class EditPptxSlideBulletArgs(BaseModel):
    path: str
    slide_index: int = Field(description="Index from read_pptx's '-- slide N --' header")
    bullet_index: int = Field(description="Paragraph index from read_pptx's [N] prefix")
    new_text: str


@registry.register(
    "edit_pptx_slide_bullet",
    "Replace the text of one bullet paragraph on a slide in an existing "
    ".pptx presentation (indices from read_pptx's headers).",
    EditPptxSlideBulletArgs,
    permission="write",
)
def edit_pptx_slide_bullet(args: EditPptxSlideBulletArgs) -> str:
    import pptx

    target = _resolve(args.path)
    prs = pptx.Presentation(str(target))
    if not 0 <= args.slide_index < len(prs.slides):
        return f"slide index {args.slide_index} out of range (0..{len(prs.slides) - 1})"
    slide = prs.slides[args.slide_index]
    if len(slide.placeholders) < 2:
        return f"slide {args.slide_index} has no body placeholder to edit"
    tf = slide.placeholders[1].text_frame
    if not 0 <= args.bullet_index < len(tf.paragraphs):
        return f"bullet index {args.bullet_index} out of range (0..{len(tf.paragraphs) - 1})"
    para = tf.paragraphs[args.bullet_index]
    for run in para.runs[1:]:
        run.text = ""
    if para.runs:
        para.runs[0].text = args.new_text
    else:
        para.add_run().text = args.new_text
    prs.save(str(target))
    return f"updated bullet {args.bullet_index} on slide {args.slide_index} in {args.path}"


class DeletePptxSlideArgs(BaseModel):
    path: str
    slide_index: int = Field(description="Index from read_pptx's '-- slide N --' header")


@registry.register(
    "delete_pptx_slide",
    "Delete one slide from an existing .pptx presentation (index from "
    "read_pptx's '-- slide N --' header).",
    DeletePptxSlideArgs,
    permission="write",
)
def delete_pptx_slide(args: DeletePptxSlideArgs) -> str:
    import pptx

    target = _resolve(args.path)
    prs = pptx.Presentation(str(target))
    if not 0 <= args.slide_index < len(prs.slides):
        return f"slide index {args.slide_index} out of range (0..{len(prs.slides) - 1})"
    xml_slides = prs.slides._sldIdLst
    slide_ids = list(xml_slides)
    xml_slides.remove(slide_ids[args.slide_index])
    prs.save(str(target))
    return f"deleted slide {args.slide_index} from {args.path}"


class FindReplacePptxArgs(BaseModel):
    path: str
    find: str
    replace: str


@registry.register(
    "find_and_replace_pptx",
    "Replace every occurrence of a text string with another, across all "
    "text on all slides of an existing .pptx presentation. Collapses any "
    "paragraph it touches to a single run, so per-word formatting in that "
    "paragraph is not preserved.",
    FindReplacePptxArgs,
    permission="write",
)
def find_and_replace_pptx(args: FindReplacePptxArgs) -> str:
    import pptx

    target = _resolve(args.path)
    prs = pptx.Presentation(str(target))
    count = 0
    for slide in prs.slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                occurrences = para.text.count(args.find)
                if occurrences == 0:
                    continue
                new_text = para.text.replace(args.find, args.replace)
                for run in para.runs[1:]:
                    run.text = ""
                if para.runs:
                    para.runs[0].text = new_text
                else:
                    para.add_run().text = new_text
                count += occurrences
    prs.save(str(target))
    return f"replaced {count} occurrence(s) of {args.find!r} in {args.path}"


class InsertPptxImageArgs(BaseModel):
    path: str
    slide_index: int = Field(description="Index from read_pptx's '-- slide N --' header")
    image_path: str = Field(description="Path (relative to the workspace root) of the image to insert")
    width_inches: float | None = Field(default=None, description="Optional display width, in inches")


@registry.register(
    "insert_pptx_image",
    "Add an image to an existing slide in a .pptx presentation.",
    InsertPptxImageArgs,
    permission="write",
)
def insert_pptx_image(args: InsertPptxImageArgs) -> str:
    import pptx
    from pptx.util import Inches

    target = _resolve(args.path)
    prs = pptx.Presentation(str(target))
    if not 0 <= args.slide_index < len(prs.slides):
        return f"slide index {args.slide_index} out of range (0..{len(prs.slides) - 1})"
    slide = prs.slides[args.slide_index]
    width = Inches(args.width_inches) if args.width_inches else None
    slide.shapes.add_picture(str(_resolve(args.image_path)), Inches(1), Inches(1.5), width=width)
    prs.save(str(target))
    return f"inserted {args.image_path} into slide {args.slide_index} of {args.path}"
