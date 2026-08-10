import pytest
from PIL import Image

from harness.tools.builtin.images import (
    ConvertImageArgs,
    CropImageArgs,
    ReadImageArgs,
    ResizeImageArgs,
    RotateImageArgs,
    WatermarkImageArgs,
    convert_image_format,
    crop_image,
    read_image,
    resize_image,
    rotate_image,
    watermark_image,
)


@pytest.fixture(autouse=True)
def _workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.tools.builtin.fs.WORKSPACE", tmp_path)
    return tmp_path


def _make_image(workspace, name: str, size=(100, 60), mode="RGB", color=(255, 0, 0)):
    Image.new(mode, size, color).save(workspace / name)


def test_read_image_reports_dimensions_format_and_mode(tmp_path):
    _make_image(tmp_path, "photo.png", size=(120, 80))

    text = read_image(ReadImageArgs(path="photo.png"))

    assert "120x80" in text
    assert "PNG" in text
    assert "RGB" in text


def test_resize_image_changes_dimensions(tmp_path):
    _make_image(tmp_path, "photo.png", size=(100, 100))

    resize_image(ResizeImageArgs(path="photo.png", width=50, height=25))

    with Image.open(tmp_path / "photo.png") as img:
        assert img.size == (50, 25)


def test_crop_image_produces_expected_box(tmp_path):
    _make_image(tmp_path, "photo.png", size=(100, 100))

    crop_image(CropImageArgs(path="photo.png", left=10, top=10, right=60, bottom=40))

    with Image.open(tmp_path / "photo.png") as img:
        assert img.size == (50, 30)


def test_rotate_image_with_expand_grows_canvas_for_non_right_angle(tmp_path):
    _make_image(tmp_path, "photo.png", size=(100, 50))

    rotate_image(RotateImageArgs(path="photo.png", degrees=45, expand=True))

    with Image.open(tmp_path / "photo.png") as img:
        # A 45-degree rotation of a 100x50 rectangle needs a larger canvas.
        assert img.size[0] > 100
        assert img.size[1] > 50


def test_convert_image_format_writes_new_extension(tmp_path):
    _make_image(tmp_path, "photo.png", size=(40, 40))

    result = convert_image_format(ConvertImageArgs(path="photo.png", output_path="photo.jpg"))

    assert "photo.jpg" in result
    with Image.open(tmp_path / "photo.jpg") as img:
        assert img.format == "JPEG"


def test_convert_image_format_flattens_transparency_for_jpeg(tmp_path):
    _make_image(tmp_path, "photo.png", size=(40, 40), mode="RGBA", color=(255, 0, 0, 128))

    convert_image_format(ConvertImageArgs(path="photo.png", output_path="photo.jpg"))

    with Image.open(tmp_path / "photo.jpg") as img:
        assert img.mode == "RGB"


def test_watermark_image_does_not_crash_and_preserves_size(tmp_path):
    _make_image(tmp_path, "photo.png", size=(200, 100))

    watermark_image(WatermarkImageArgs(path="photo.png", text="DRAFT"))

    with Image.open(tmp_path / "photo.png") as img:
        assert img.size == (200, 100)


def test_read_image_rejects_path_escaping_workspace():
    with pytest.raises(ValueError, match="escapes workspace"):
        read_image(ReadImageArgs(path="../../etc/passwd.png"))
