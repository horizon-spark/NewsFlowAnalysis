"""Сборка презентации NewsFlow Analyzer (16:9, PPTX).

Запуск из корня репозитория:
    uv run --with python-pptx python docs/presentation/build_presentation.py
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

BASE = Path(__file__).resolve().parent
SHOTS = BASE / "screenshots"
OUT = BASE / "NewsFlowAnalyzer_presentation.pptx"

# --- палитра Guardian ------------------------------------------------------

CREAM = RGBColor(0xFF, 0xFF, 0xFF)
PAPER = RGBColor(0xF6, 0xF6, 0xF6)
INK = RGBColor(0x12, 0x12, 0x12)
SOFT = RGBColor(0x33, 0x33, 0x33)
MUTED = RGBColor(0x70, 0x70, 0x70)
BLUE = RGBColor(0x05, 0x29, 0x62)
BLUE_MID = RGBColor(0x50, 0x69, 0x91)
BLUE_SOFT = RGBColor(0xE5, 0xEB, 0xF3)
BLUE_TINT = RGBColor(0xDC, 0xE6, 0xF2)
BLUE_LIGHT = RGBColor(0xED, 0xF2, 0xF8)
BLUE_LINE = RGBColor(0xC9, 0xD4, 0xE8)
LINE = RGBColor(0xDC, 0xDC, 0xDC)
DARK = BLUE
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

SERIF = "Cambria"
SANS = "Segoe UI"
MONO = "Consolas"

TOTAL_SLIDES = 9


# --- низкоуровневые помощники ---------------------------------------------


def rgb(r: int, g: int, b: int) -> RGBColor:
    return RGBColor(r, g, b)


def no_line(shape) -> None:
    shape.line.fill.background()


def add_rect(slide, x, y, w, h, fill, *, line=None, radius=False, line_width=1.0):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        no_line(shape)
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(line_width)
    shape.shadow.inherit = False
    # Убираем ссылку на тему, иначе LibreOffice/PowerPoint могут добавить
    # тяжёлую тень поверх нашей плоской редакционной графики.
    style = shape._element.find(qn("p:style"))
    if style is not None:
        shape._element.remove(style)
    return shape


def add_text(
    slide,
    x,
    y,
    w,
    h,
    text,
    *,
    size=16,
    color=INK,
    bold=False,
    font=SANS,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    line_spacing=1.05,
    margins=(0.02, 0.02, 0.02, 0.02),
):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = Inches(margins[0])
    tf.margin_right = Inches(margins[1])
    tf.margin_top = Inches(margins[2])
    tf.margin_bottom = Inches(margins[3])
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    run = p.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def add_paragraphs(
    slide,
    x,
    y,
    w,
    h,
    items,
    *,
    size=16,
    color=INK,
    bullet_color=BLUE,
    space_after=9,
    line_spacing=1.08,
):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)

    for index, item in enumerate(items):
        text, level = item if isinstance(item, tuple) else (item, 0)
        p = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        p.level = level
        prefix = "•  " if level == 0 else "–  "
        bullet = p.add_run()
        bullet.text = prefix
        bullet.font.name = SANS
        bullet.font.size = Pt(size)
        bullet.font.bold = True
        bullet.font.color.rgb = bullet_color if level == 0 else MUTED
        run = p.add_run()
        run.text = text
        run.font.name = SANS
        run.font.size = Pt(size - (1 if level else 0))
        run.font.color.rgb = color if level == 0 else SOFT
    return box


def add_header(slide, right="ПРОТОТИП V0"):
    add_rect(slide, 0, 0, 13.333, 0.42, BLUE)
    add_text(
        slide,
        0.6,
        0.105,
        6.0,
        0.22,
        "NewsFlow Analyzer",
        size=9.5,
        color=WHITE,
        bold=True,
        font=SANS,
    )
    add_text(
        slide,
        6.8,
        0.105,
        5.93,
        0.22,
        right.upper(),
        size=8.5,
        color=BLUE_LINE,
        bold=True,
        align=PP_ALIGN.RIGHT,
    )
    add_rect(slide, 0, 0.42, 13.333, 0.035, BLUE_LINE)


def add_kicker(slide, text):
    add_text(slide, 0.62, 0.57, 11.5, 0.24, text.upper(), size=9.5, color=BLUE, bold=True)


def add_title(slide, text, *, size=31, y=0.84, w=12.1):
    add_text(slide, 0.6, y, w, 0.8, text, size=size, color=INK, bold=True, font=SERIF)


def add_footer(slide, number):
    add_rect(slide, 0.6, 7.04, 12.13, 0.012, LINE)
    add_text(slide, 0.6, 7.12, 7.0, 0.24, "NewsFlow Analyzer · прототип v0", size=9, color=MUTED)
    add_text(
        slide,
        11.2,
        7.12,
        1.52,
        0.24,
        f"{number:02d} / {TOTAL_SLIDES:02d}",
        size=9,
        color=MUTED,
        align=PP_ALIGN.RIGHT,
    )


def new_slide(prs, number, kicker, title, *, title_size=31):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background
    background.fill.solid()
    background.fill.fore_color.rgb = CREAM
    add_header(slide)
    add_kicker(slide, kicker)
    add_title(slide, title, size=title_size)
    add_footer(slide, number)
    return slide


def add_picture(slide, name, x, y, w, h, *, caption=None):
    path = SHOTS / name
    picture = slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    picture.line.color.rgb = LINE
    picture.line.width = Pt(1)
    if caption:
        add_text(slide, x, y + h + 0.08, w, 0.3, caption, size=9.5, color=MUTED)
    return picture


def add_card(slide, x, y, w, h, *, fill=PAPER, line=LINE):
    add_rect(slide, x, y, w, h, fill, line=line, radius=True)
    return slide


# --- слайды ----------------------------------------------------------------


def slide_title(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background
    background.fill.solid()
    background.fill.fore_color.rgb = CREAM
    add_header(slide, "2026 / 2027")

    add_text(
        slide,
        1.05,
        0.95,
        10.5,
        0.3,
        "ДИПЛОМНЫЙ ПРОЕКТ · ПРОТОТИП V0",
        size=10.5,
        color=BLUE,
        bold=True,
    )
    add_text(
        slide,
        1.0,
        1.35,
        11.2,
        1.0,
        "NewsFlow Analyzer",
        size=54,
        color=INK,
        bold=True,
        font=SERIF,
    )
    add_text(
        slide,
        1.05,
        2.62,
        10.8,
        1.1,
        "Семантический анализ русскоязычных\nновостных потоков об опасных явлениях",
        size=24,
        color=SOFT,
        font=SERIF,
        line_spacing=1.18,
    )
    add_rect(slide, 1.05, 4.12, 3.2, 0.08, BLUE)
    add_text(
        slide,
        1.05,
        4.35,
        10.5,
        0.45,
        "RSS → фильтр → эмбеддинги → события → интерфейс",
        size=15,
        color=BLUE,
        bold=True,
    )

    # Мини-схема потока
    labels = ["RSS", "Фильтр", "Эмбеддинги", "Кластеры", "UI"]
    x = 1.05
    for index, label in enumerate(labels):
        add_rect(slide, x, 5.28, 1.72, 0.62, PAPER, line=LINE, radius=True)
        add_text(
            slide,
            x,
            5.28,
            1.72,
            0.62,
            label,
            size=12,
            color=INK,
            bold=True,
            align=PP_ALIGN.CENTER,
            anchor=MSO_ANCHOR.MIDDLE,
        )
        if index < len(labels) - 1:
            add_text(slide, x + 1.72, 5.25, 0.45, 0.42, "→", size=20, color=BLUE)
        x += 2.18

    add_text(
        slide,
        1.05,
        6.32,
        9.8,
        0.35,
        "[ФИО] · [группа] · научный руководитель: [ФИО]",
        size=12,
        color=MUTED,
    )
    add_text(slide, 1.05, 6.72, 9.5, 0.35, "2026 / 2027", size=11, color=MUTED)


def slide_problem(prs):
    slide = new_slide(
        prs,
        2,
        "Проблема",
        "Новостей больше, чем может прочитать аналитик",
        title_size=31,
    )
    add_paragraphs(
        slide,
        0.72,
        1.85,
        6.1,
        3.8,
        [
            "Десятки RSS-источников дают сотни сообщений в сутки.",
            "Ключевые слова дают шум: криминал, политика, спорт и PR.",
            "Одно событие размазано по публикациям и источникам.",
            "Заметность события легко спутать с его достоверностью.",
        ],
        size=18,
        space_after=16,
    )

    add_card(slide, 7.25, 1.72, 5.25, 4.65, fill=PAPER)
    add_text(slide, 7.55, 1.98, 4.65, 0.4, "ЧТО НУЖНО СИСТЕМЕ", size=10, color=BLUE, bold=True)
    steps = [
        ("01", "Отсеять нерелевантное", "не создавать событие из новости вне области"),
        ("02", "Понять роль публикации", "инцидент, развитие, предупреждение, памятка"),
        ("03", "Собрать событие", "объединить публикации об одном явлении"),
        ("04", "Разделить оси", "резонанс — заметность, доверие — независимость"),
    ]
    y = 2.42
    for number, title, note in steps:
        add_text(slide, 7.55, y, 0.45, 0.35, number, size=12, color=BLUE, bold=True)
        add_text(slide, 8.0, y - 0.02, 4.2, 0.3, title, size=14, color=INK, bold=True)
        add_text(slide, 8.0, y + 0.27, 4.2, 0.34, note, size=10.5, color=MUTED)
        y += 0.98


def slide_idea(prs):
    slide = new_slide(
        prs,
        3,
        "Ключевая идея",
        "Роль принадлежит связи «статья — событие», а не статье",
        title_size=28,
    )

    # Схема Article -> Mention -> Event
    add_rect(slide, 0.7, 1.75, 2.0, 1.0, BLUE_SOFT, line=BLUE_LINE, radius=True)
    add_text(
        slide,
        0.7,
        1.75,
        2.0,
        1.0,
        "Статья",
        size=17,
        color=BLUE,
        bold=True,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
    )
    add_text(slide, 2.7, 1.95, 0.55, 0.4, "→", size=22, color=MUTED)

    add_rect(slide, 3.2, 1.62, 3.45, 1.28, BLUE_LIGHT, line=BLUE_LINE, radius=True)
    add_text(
        slide,
        3.42,
        1.78,
        3.0,
        0.3,
        "ArticleMention",
        size=15,
        color=BLUE_MID,
        bold=True,
    )
    add_text(
        slide,
        3.42,
        2.12,
        3.0,
        0.45,
        "role: incident / update /\nwarning / advice / mention",
        size=11,
        color=SOFT,
        line_spacing=1.08,
    )
    add_text(slide, 6.65, 1.95, 0.55, 0.4, "→", size=22, color=MUTED)

    add_rect(slide, 7.15, 1.75, 2.2, 1.0, BLUE_TINT, line=BLUE_LINE, radius=True)
    add_text(
        slide,
        7.15,
        1.75,
        2.2,
        1.0,
        "Событие",
        size=17,
        color=BLUE,
        bold=True,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
    )

    add_card(slide, 0.7, 3.35, 8.65, 1.2, fill=PAPER)
    add_text(slide, 0.95, 3.52, 2.2, 0.3, "РЕЗОНАНС", size=10, color=BLUE, bold=True)
    add_text(
        slide,
        0.95,
        3.82,
        3.5,
        0.5,
        "заметность события",
        size=13,
        color=SOFT,
    )
    add_text(slide, 4.65, 3.52, 2.2, 0.3, "ДОВЕРИЕ", size=10, color=BLUE_MID, bold=True)
    add_text(
        slide,
        4.65,
        3.82,
        4.3,
        0.5,
        "независимость и официальность подтверждений",
        size=13,
        color=SOFT,
    )
    add_text(
        slide,
        0.72,
        4.85,
        8.4,
        0.7,
        "Эти оси нельзя заменять друг другом: заметная новость не обязательно достоверна.",
        size=13,
        color=MUTED,
        line_spacing=1.15,
    )

    add_picture(
        slide,
        "event.png",
        9.42,
        1.62,
        3.5,
        2.19,
        caption="Карточка события: 8 публикаций, резонанс 2.41, доверие 67%",
    )


def slide_pipeline(prs):
    slide = new_slide(prs, 4, "Как это работает", "Пайплайн v0: от RSS до события", title_size=31)

    stages = [
        ("01", "RSS", "9 фидов,\nТАСС / РИА /\nИнтерфакс / МЧС"),
        ("02", "Дедуп", "content_hash\n+ SimHash"),
        ("03", "Анализ", "релевантность,\nроль, класс,\nгео, severity"),
        ("04", "Эмбеддинги", "MiniLM 384d,\ntitle + lead"),
        ("05", "Кластеры", "класс + гео\n+ окно дат\n+ косинус"),
        ("06", "Событие", "резонанс,\nдоверие,\nreview"),
    ]
    x = 0.55
    card_w = 1.92
    gap = 0.22
    for index, (number, title, note) in enumerate(stages):
        fill = BLUE_TINT if title == "Событие" else PAPER
        add_rect(slide, x, 1.8, card_w, 2.55, fill, line=LINE, radius=True)
        add_text(slide, x + 0.16, 1.96, 0.5, 0.3, number, size=10, color=BLUE, bold=True)
        add_text(
            slide,
            x + 0.16,
            2.3,
            card_w - 0.32,
            0.38,
            title,
            size=15,
            color=INK,
            bold=True,
            font=SERIF,
        )
        add_text(
            slide,
            x + 0.16,
            2.8,
            card_w - 0.32,
            1.2,
            note,
            size=10.5,
            color=MUTED,
            line_spacing=1.15,
        )
        if index < len(stages) - 1:
            add_text(slide, x + card_w, 2.85, gap, 0.4, "→", size=16, color=BLUE)
        x += card_w + gap

    add_card(slide, 0.6, 4.75, 6.0, 1.65, fill=PAPER)
    add_text(slide, 0.85, 4.92, 5.4, 0.3, "GUARD-КЛАСТЕРИЗАЦИЯ", size=10, color=BLUE, bold=True)
    add_text(
        slide,
        0.85,
        5.22,
        5.4,
        0.95,
        "Кандидат должен совпасть по классу и гео, попасть в окно дат и пройти порог косинуса.",
        size=13,
        color=SOFT,
        line_spacing=1.15,
    )

    add_card(slide, 6.82, 4.75, 5.9, 1.65, fill=PAPER)
    add_text(slide, 7.07, 4.92, 5.2, 0.3, "ПОРОГИ V0", size=10, color=BLUE, bold=True)
    add_text(
        slide,
        7.07,
        5.22,
        5.25,
        0.95,
        "0.78 — инцидент с известным гео; 0.85 — гео неизвестно; "
        "0.90 — warning без гео. Окна: 3 / 7 дней.",
        size=13,
        color=SOFT,
        line_spacing=1.15,
    )


def slide_ui(prs):
    slide = new_slide(prs, 5, "Интерфейс", "Что видит пользователь", title_size=32)

    add_picture(
        slide,
        "flow.png",
        0.6,
        1.68,
        6.0,
        3.75,
        caption="Поток данных: воронка обработки и активность по дням",
    )
    add_picture(
        slide,
        "events.png",
        6.78,
        1.68,
        6.0,
        3.75,
        caption="События: фильтры, сортировка, бейджи и переход в ревью",
    )

    add_text(
        slide,
        0.65,
        5.72,
        5.9,
        0.3,
        "Диагностика вместо «чёрного ящика»",
        size=13,
        color=INK,
        bold=True,
    )
    add_text(
        slide,
        0.65,
        6.0,
        5.9,
        0.65,
        "Видно, сколько статей собрано, сколько прошло фильтр и сколько стало событиями.",
        size=11.5,
        color=SOFT,
        line_spacing=1.15,
    )
    add_text(
        slide,
        6.83,
        5.72,
        5.9,
        0.3,
        "Рабочий сценарий аналитика",
        size=13,
        color=INK,
        bold=True,
    )
    add_text(
        slide,
        6.83,
        6.0,
        5.9,
        0.65,
        "Отдельные страницы для источников и всех статей; 45 событий с флагом «на проверке».",
        size=11.5,
        color=SOFT,
        line_spacing=1.15,
    )


def slide_architecture(prs):
    slide = new_slide(prs, 6, "Архитектура", "Один стек, одна команда запуска", title_size=32)

    cards = [
        ("UI", "FastAPI + Jinja2", "серверные страницы,\nфильтры и пагинация", BLUE),
        (
            "Данные",
            "PostgreSQL 16 + pgvector",
            "схема, enum'ы, CHECK,\nHNSW-индекс",
            BLUE_MID,
        ),
        ("ML", "MiniLM 384d", "эмбеддинги на CPU,\nбез GPU", BLUE_MID),
        ("Запуск", "Docker Compose", "БД + приложение,\nмиграции при старте", BLUE),
    ]
    y = 1.72
    for title, name, note, color in cards:
        add_rect(slide, 0.65, y, 6.0, 1.1, PAPER, line=LINE, radius=True)
        add_rect(slide, 0.65, y, 0.09, 1.1, color)
        add_text(slide, 0.95, y + 0.13, 1.35, 0.3, title.upper(), size=9, color=color, bold=True)
        add_text(slide, 2.1, y + 0.12, 4.2, 0.35, name, size=15, color=INK, bold=True)
        add_text(slide, 2.1, y + 0.49, 4.3, 0.45, note, size=10.5, color=MUTED, line_spacing=1.1)
        y += 1.23

    add_rect(slide, 7.0, 1.72, 5.7, 3.7, DARK, line=DARK, radius=True)
    add_text(
        slide,
        7.3,
        1.95,
        5.1,
        0.3,
        "ТЕРМИНАЛ",
        size=10,
        color=RGBColor(0xC9, 0xD4, 0xE8),
        bold=True,
    )
    terminal = [
        ("$ cp .env.example .env", WHITE),
        ("$ docker compose up -d --build --wait", WHITE),
        ("", WHITE),
        ("# приложение: http://127.0.0.1:8000", BLUE_LINE),
        ("# миграции: 0004 (head)", BLUE_LINE),
        ("# проверка: /health → ok", BLUE_LINE),
    ]
    ty = 2.38
    for line, color in terminal:
        add_text(slide, 7.3, ty, 5.1, 0.36, line, size=12.5, color=color, font=MONO)
        ty += 0.47

    add_text(
        slide,
        7.0,
        5.72,
        5.7,
        0.35,
        "72 теста · миграции Alembic · healthcheck",
        size=14,
        color=INK,
        bold=True,
    )
    add_text(
        slide,
        7.0,
        6.08,
        5.7,
        0.6,
        "Модель кешируется в отдельном volume, поэтому пересборка контейнера "
        "не запускает скачивание заново.",
        size=11,
        color=SOFT,
        line_spacing=1.15,
    )


def slide_results(prs):
    slide = new_slide(prs, 7, "Демо-результат", "Что получилось на реальном потоке", title_size=31)

    stats = [
        ("890", "статей собрано", "9 RSS-фидов"),
        ("93", "прошли фильтр", "10,5% от уникальных"),
        ("67", "событий-кластеров", "4 warning + 63 incident"),
        ("87", "связей статья–событие", "у 93,5% релевантных"),
    ]
    x = 0.6
    for value, label, note in stats:
        add_rect(slide, x, 1.72, 3.0, 1.5, PAPER, line=LINE, radius=True)
        add_text(
            slide,
            x + 0.22,
            1.86,
            2.6,
            0.55,
            value,
            size=28,
            color=BLUE,
            bold=True,
            font=SERIF,
        )
        add_text(slide, x + 0.22, 2.43, 2.6, 0.3, label, size=12, color=INK, bold=True)
        add_text(slide, x + 0.22, 2.75, 2.6, 0.3, note, size=10, color=MUTED)
        x += 3.12

    add_card(slide, 0.6, 3.55, 6.1, 2.85, fill=PAPER)
    add_text(slide, 0.88, 3.78, 5.5, 0.3, "ЧТО ВИДНО В ДАННЫХ", size=10, color=BLUE, bold=True)
    add_paragraphs(
        slide,
        0.88,
        4.12,
        5.55,
        2.05,
        [
            "4 кластера предупреждений МЧС: по 5–8 публикаций.",
            "63 инцидента; большинство — синглтоны из-за короткого пула.",
            "45 событий помечены needs_review — честная диагностика.",
            "Демо собрано из живых RSS, а не из заранее размеченного набора.",
        ],
        size=12.5,
        space_after=8,
    )

    add_picture(
        slide,
        "review_crop.png",
        7.0,
        3.62,
        5.8,
        2.9,
        caption="Фильтр «Ревью»: 45 событий, требующих проверки",
    )


def slide_limits(prs):
    slide = new_slide(prs, 8, "Честно о качестве", "Ограничения и следующий шаг", title_size=32)

    add_card(slide, 0.6, 1.7, 5.85, 4.95, fill=PAPER)
    add_text(slide, 0.88, 1.94, 5.3, 0.3, "ОГРАНИЧЕНИЯ V0", size=10, color=BLUE_MID, bold=True)
    add_paragraphs(
        slide,
        0.88,
        2.3,
        5.3,
        4.15,
        [
            "Словарный baseline, а не ML-каскад: ложные срабатывания и пропуски не измерены.",
            "Нет gold-набора: precision/recall пока не посчитаны.",
            "Гео — газетир, не NER; severity — regex.",
            "Credibility и resonance — провизорные эвристики.",
            "K=1: одна статья — одна связь; M:N — шаг развития.",
        ],
        size=12.5,
        space_after=11,
    )

    add_card(slide, 6.75, 1.7, 6.0, 4.95, fill=PAPER)
    add_text(slide, 7.03, 1.94, 5.4, 0.3, "ЧТО ДАЛЬШЕ", size=10, color=BLUE_MID, bold=True)
    steps = [
        ("01", "Разметить 100 статей", "гайдлайны и IAA"),
        ("02", "Посчитать P/R и CI", "калибровка порогов"),
        ("03", "Добавить ML-каскад и NER", "класс и гео вместо словарей"),
        ("04", "Перейти к M:N", "и реестру независимых источников"),
        ("05", "Довести ревью в UI", "ручная правка класса и роли"),
    ]
    y = 2.3
    for number, title, note in steps:
        add_text(slide, 7.03, y, 0.45, 0.32, number, size=10, color=BLUE_MID, bold=True)
        add_text(slide, 7.48, y - 0.02, 4.85, 0.32, title, size=13, color=INK, bold=True)
        add_text(slide, 7.48, y + 0.27, 4.85, 0.3, note, size=10.5, color=MUTED)
        y += 0.82


def slide_final(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background
    background.fill.solid()
    background.fill.fore_color.rgb = CREAM
    add_header(slide)

    add_text(slide, 0.75, 0.62, 11.8, 0.3, "ИТОГ", size=9.5, color=BLUE, bold=True)
    add_text(
        slide,
        0.72,
        0.95,
        11.8,
        0.85,
        "Рабочий сквозной прототип, а не набор скриптов",
        size=30,
        color=INK,
        bold=True,
        font=SERIF,
    )

    checks = [
        ("01", "Событийная модель", "роль на связи статья–событие"),
        ("02", "Полный пайплайн", "RSS → фильтр → эмбеддинги → события"),
        ("03", "Интерфейс", "поток, события, ревью, источники, статьи"),
        ("04", "Воспроизводимость", "Docker Compose, миграции, 72 теста"),
    ]
    x = 0.72
    for number, title, note in checks:
        add_rect(slide, x, 2.42, 2.95, 1.62, PAPER, line=LINE, radius=True)
        add_text(slide, x + 0.2, 2.58, 0.5, 0.3, number, size=9, color=BLUE, bold=True)
        add_text(slide, x + 0.2, 2.88, 2.55, 0.38, title, size=14, color=INK, bold=True)
        add_text(slide, x + 0.2, 3.36, 2.55, 0.5, note, size=10.5, color=MUTED, line_spacing=1.12)
        x += 3.08

    add_text(
        slide,
        0.72,
        4.55,
        11.8,
        0.45,
        "Следующий шаг — измерить качество на размеченной выборке и откалибровать пороги.",
        size=16,
        color=SOFT,
        font=SERIF,
    )

    add_rect(slide, 0.72, 5.35, 11.85, 1.05, DARK, radius=True)
    add_text(
        slide,
        1.0,
        5.53,
        8.5,
        0.65,
        "Спасибо! Вопросы.",
        size=26,
        color=WHITE,
        bold=True,
        font=SERIF,
        anchor=MSO_ANCHOR.MIDDLE,
    )
    add_text(
        slide,
        9.55,
        5.55,
        2.7,
        0.6,
        "NewsFlow Analyzer\nпрототип v0",
        size=11,
        color=RGBColor(0xC9, 0xD4, 0xE8),
        align=PP_ALIGN.RIGHT,
        line_spacing=1.2,
    )
    add_footer(slide, 9)


def main() -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    slide_title(prs)
    slide_problem(prs)
    slide_idea(prs)
    slide_pipeline(prs)
    slide_ui(prs)
    slide_architecture(prs)
    slide_results(prs)
    slide_limits(prs)
    slide_final(prs)

    prs.core_properties.title = "NewsFlow Analyzer — прототип v0"
    prs.core_properties.subject = "Семантический анализ новостных потоков об опасных явлениях"
    prs.core_properties.author = "NewsFlow Analyzer"
    prs.save(OUT)
    print(f"Сохранено: {OUT}")


if __name__ == "__main__":
    main()
