import pytest
from PIL import Image

from harness.tools.builtin.pptx import (
    AppendPptxSlideArgs,
    CreatePptxArgs,
    DeletePptxSlideArgs,
    EditPptxSlideBulletArgs,
    FindReplacePptxArgs,
    InsertPptxImageArgs,
    ReadPptxArgs,
    SlideSpec,
    append_pptx_slide,
    delete_pptx_slide,
    edit_pptx_slide_bullet,
    find_and_replace_pptx,
    insert_pptx_image,
    read_pptx,
    write_pptx,
)


@pytest.fixture(autouse=True)
def _workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.tools.builtin.fs.WORKSPACE", tmp_path)
    return tmp_path


def test_write_then_read_pptx_round_trips_title_and_bullets():
    write_pptx(
        CreatePptxArgs(
            path="deck.pptx",
            slides=[SlideSpec(title="Intro", bullets=["first point", "second point"])],
        )
    )

    text = read_pptx(ReadPptxArgs(path="deck.pptx"))

    assert "Intro" in text
    assert "first point" in text
    assert "second point" in text


def test_read_pptx_reports_slide_and_bullet_indices_for_later_edits():
    write_pptx(CreatePptxArgs(path="deck.pptx", slides=[SlideSpec(title="A", bullets=["x", "y"])]))

    text = read_pptx(ReadPptxArgs(path="deck.pptx"))

    assert "-- slide 0 --" in text
    assert "[0]" in text
    assert "[1]" in text


def test_edit_pptx_slide_bullet_replaces_text_in_place():
    write_pptx(CreatePptxArgs(path="deck.pptx", slides=[SlideSpec(title="A", bullets=["first", "second"])]))

    edit_pptx_slide_bullet(EditPptxSlideBulletArgs(path="deck.pptx", slide_index=0, bullet_index=1, new_text="replaced"))

    after = read_pptx(ReadPptxArgs(path="deck.pptx"))
    assert "replaced" in after
    assert "second" not in after


def test_edit_pptx_slide_bullet_out_of_range_reports_error_without_raising():
    write_pptx(CreatePptxArgs(path="deck.pptx", slides=[SlideSpec(title="A", bullets=["only one"])]))

    result = edit_pptx_slide_bullet(EditPptxSlideBulletArgs(path="deck.pptx", slide_index=0, bullet_index=99, new_text="x"))

    assert "out of range" in result


def test_append_pptx_slide_adds_to_the_end():
    write_pptx(CreatePptxArgs(path="deck.pptx", slides=[SlideSpec(title="First")]))

    append_pptx_slide(AppendPptxSlideArgs(path="deck.pptx", title="Second", bullets=["appended"]))

    text = read_pptx(ReadPptxArgs(path="deck.pptx"))
    assert "-- slide 0 -- First" in text
    assert "-- slide 1 -- Second" in text
    assert "appended" in text


def test_read_pptx_rejects_path_escaping_workspace():
    with pytest.raises(ValueError, match="escapes workspace"):
        read_pptx(ReadPptxArgs(path="../../etc/passwd.pptx"))


def test_delete_pptx_slide_removes_it():
    write_pptx(
        CreatePptxArgs(
            path="deck.pptx",
            slides=[SlideSpec(title="First"), SlideSpec(title="Second")],
        )
    )

    result = delete_pptx_slide(DeletePptxSlideArgs(path="deck.pptx", slide_index=0))

    assert "deleted slide 0" in result
    text = read_pptx(ReadPptxArgs(path="deck.pptx"))
    assert "First" not in text
    assert "-- slide 0 -- Second" in text


def test_delete_pptx_slide_out_of_range_reports_error_without_raising():
    write_pptx(CreatePptxArgs(path="deck.pptx", slides=[SlideSpec(title="Only")]))

    result = delete_pptx_slide(DeletePptxSlideArgs(path="deck.pptx", slide_index=99))

    assert "out of range" in result


def test_find_and_replace_pptx_replaces_all_occurrences():
    write_pptx(
        CreatePptxArgs(
            path="deck.pptx",
            slides=[SlideSpec(title="hello world", bullets=["say hello"])],
        )
    )

    result = find_and_replace_pptx(FindReplacePptxArgs(path="deck.pptx", find="hello", replace="goodbye"))

    assert "replaced 2 occurrence" in result
    text = read_pptx(ReadPptxArgs(path="deck.pptx"))
    assert "goodbye world" in text
    assert "say goodbye" in text
    assert "hello" not in text


def test_insert_pptx_image_adds_a_picture(tmp_path):
    write_pptx(CreatePptxArgs(path="deck.pptx", slides=[SlideSpec(title="Slide")]))
    Image.new("RGB", (10, 10), (255, 0, 0)).save(tmp_path / "logo.png")

    result = insert_pptx_image(InsertPptxImageArgs(path="deck.pptx", slide_index=0, image_path="logo.png"))

    assert "logo.png" in result
    import pptx as pptx_lib

    prs = pptx_lib.Presentation(str(tmp_path / "deck.pptx"))
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    assert any(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in prs.slides[0].shapes)


def test_insert_pptx_image_out_of_range_reports_error_without_raising(tmp_path):
    write_pptx(CreatePptxArgs(path="deck.pptx", slides=[SlideSpec(title="Slide")]))
    Image.new("RGB", (10, 10), (255, 0, 0)).save(tmp_path / "logo.png")

    result = insert_pptx_image(InsertPptxImageArgs(path="deck.pptx", slide_index=99, image_path="logo.png"))

    assert "out of range" in result
