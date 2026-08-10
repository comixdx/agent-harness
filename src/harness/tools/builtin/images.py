"""Pillow-backed tools for inspecting and editing raster images.

`read_image` reports metadata (dimensions, format, EXIF) rather than the
model actually seeing pixel content -- real vision needs the image attached
to the conversation as an image content block, which the wire protocol
doesn't carry yet (see ir.ImageBlock, currently unused by any adapter). This
is metadata-only until that's wired up.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..registry import registry
from .fs import _resolve


class ReadImageArgs(BaseModel):
    path: str


@registry.register(
    "read_image",
    "Read an image's metadata: dimensions, format, color mode, and EXIF tags "
    "if present. Does not describe visual content.",
    ReadImageArgs,
)
def read_image(args: ReadImageArgs) -> str:
    from PIL import Image
    from PIL.ExifTags import TAGS

    with Image.open(_resolve(args.path)) as img:
        lines = [f"{img.width}x{img.height} {img.format} ({img.mode})"]
        exif = img.getexif()
        for tag_id, value in exif.items():
            lines.append(f"{TAGS.get(tag_id, tag_id)}: {value}")
    return "\n".join(lines)


class ResizeImageArgs(BaseModel):
    path: str
    width: int
    height: int
    output_path: str | None = Field(default=None, description="Defaults to overwriting the input path")


@registry.register("resize_image", "Resize an image to an exact width/height, in pixels.", ResizeImageArgs, permission="write")
def resize_image(args: ResizeImageArgs) -> str:
    from PIL import Image

    with Image.open(_resolve(args.path)) as img:
        resized = img.resize((args.width, args.height))
        target = _resolve(args.output_path or args.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        resized.save(target)
    return f"resized to {args.width}x{args.height} -> {args.output_path or args.path}"


class CropImageArgs(BaseModel):
    path: str
    left: int
    top: int
    right: int
    bottom: int
    output_path: str | None = None


@registry.register("crop_image", "Crop an image to a pixel box (left, top, right, bottom).", CropImageArgs, permission="write")
def crop_image(args: CropImageArgs) -> str:
    from PIL import Image

    with Image.open(_resolve(args.path)) as img:
        cropped = img.crop((args.left, args.top, args.right, args.bottom))
        target = _resolve(args.output_path or args.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(target)
    return f"cropped to ({args.left}, {args.top}, {args.right}, {args.bottom}) -> {args.output_path or args.path}"


class RotateImageArgs(BaseModel):
    path: str
    degrees: float = Field(description="Counterclockwise rotation in degrees")
    output_path: str | None = None
    expand: bool = Field(default=True, description="Grow the canvas so corners aren't cropped off")


@registry.register("rotate_image", "Rotate an image by an arbitrary angle.", RotateImageArgs, permission="write")
def rotate_image(args: RotateImageArgs) -> str:
    from PIL import Image

    with Image.open(_resolve(args.path)) as img:
        rotated = img.rotate(args.degrees, expand=args.expand)
        target = _resolve(args.output_path or args.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rotated.save(target)
    return f"rotated {args.degrees} degrees -> {args.output_path or args.path}"


class ConvertImageArgs(BaseModel):
    path: str
    output_path: str = Field(description="Output path; format is inferred from its extension")


@registry.register(
    "convert_image_format",
    "Convert an image to a different format (e.g. .png -> .jpg) by saving it to a new path.",
    ConvertImageArgs,
    permission="write",
)
def convert_image_format(args: ConvertImageArgs) -> str:
    from PIL import Image

    with Image.open(_resolve(args.path)) as img:
        target = _resolve(args.output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        # JPEG has no alpha channel -- flatten onto RGB first, or a transparent
        # PNG/paletted GIF crashes the save with "cannot write mode X as JPEG".
        if target.suffix.lower() in (".jpg", ".jpeg") and img.mode in ("RGBA", "P", "LA"):
            img = img.convert("RGB")
        img.save(target)
    return f"converted {args.path} -> {args.output_path}"


class WatermarkImageArgs(BaseModel):
    path: str
    text: str
    output_path: str | None = None


@registry.register(
    "watermark_image",
    "Draw a text watermark in the bottom-right corner of an image.",
    WatermarkImageArgs,
    permission="write",
)
def watermark_image(args: WatermarkImageArgs) -> str:
    from PIL import Image, ImageDraw

    with Image.open(_resolve(args.path)) as img:
        rgba = img.convert("RGBA")
        overlay = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        margin = 10
        left, top, right, bottom = draw.textbbox((0, 0), args.text)
        w, h = right - left, bottom - top
        pos = (rgba.width - w - margin * 2, rgba.height - h - margin * 2)
        draw.rectangle([pos[0] - margin, pos[1] - margin, rgba.width, rgba.height], fill=(0, 0, 0, 128))
        draw.text(pos, args.text, fill=(255, 255, 255, 230))
        combined = Image.alpha_composite(rgba, overlay)
        target = _resolve(args.output_path or args.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix.lower() in (".jpg", ".jpeg"):
            combined = combined.convert("RGB")
        combined.save(target)
    return f"watermarked -> {args.output_path or args.path}"
