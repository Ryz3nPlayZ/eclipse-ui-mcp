"""OCR and picture matching on generated images. Nothing touches the real screen."""
from PIL import Image, ImageDraw, ImageFont

from eclipse_ui import match, ocr

MENU = ["Open...", "Close", "Export", "Plan Approval", "Copy Plan", "Properties"]
PRESETS = ["ETHOS CFAM...", "Export to MIM...", r"C:\Export on local computer...", r"va_data$\XferPatientData..."]


def render(lines, size=13, w=520):
    img = Image.new("RGB", (w, 30 + 28 * len(lines)), (240, 240, 240))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("segoeui.ttf", size)
    for i, t in enumerate(lines):
        d.text((12, 12 + i * 28), t, fill="black", font=f)
    return img


def test_menu_item_wins_over_word_inside_a_longer_line():
    lines = ocr.read(render(["Authorization for export"] + MENU))
    best = ocr.find(lines, "Export")[0]
    assert best.text == "Export" and best.whole_line


def test_finds_preset_with_backslash_and_dots():
    lines = ocr.read(render(PRESETS))
    m = ocr.find(lines, r"C:\Export on local computer")
    assert m and "local computer" in m[0].text
    assert ocr.find(lines, "Export to MIM")[0].box[1] < m[0].box[1]


def test_box_points_at_the_right_row():
    img = render(MENU)
    m = ocr.find(ocr.read(img), "Properties")[0]
    row = MENU.index("Properties")
    assert 12 + row * 28 - 4 <= m.center[1] <= 12 + row * 28 + 24


def test_misread_tolerance_and_no_false_hit():
    lines = ocr.read(render(MENU))
    assert ocr.find(lines, "Propertics")            # one wrong letter still found
    assert not ocr.find(lines, "Delete Plan")       # not on screen -> nothing


def test_picture_anchor_is_found_where_it_is():
    screen = render(MENU + PRESETS, w=600)
    d = ImageDraw.Draw(screen)
    d.rectangle((300, 60, 480, 84), outline=(120, 120, 120), fill="white")   # an "empty search box"
    anchor = screen.crop((296, 56, 484, 88))
    moved = Image.new("RGB", screen.size, (240, 240, 240))
    moved.paste(screen.crop((0, 0, 600, 300)), (0, 40))                     # whole UI shifted down 40px
    score, box = match.find_image(moved, anchor)
    assert score > 0.95 and box[:2] == (296, 96)


def test_screen_id_changes_when_the_highlight_moves():
    def rows(selected):
        img = Image.new("RGB", (1200, 800), "white")
        ImageDraw.Draw(img).rectangle([40, 40 + 30 * selected, 600, 68 + 30 * selected], fill=(0, 90, 200))
        return img

    assert match.screen_id(rows(1)) == match.screen_id(rows(1))
    assert match.screen_id(rows(1)) != match.screen_id(rows(2))
