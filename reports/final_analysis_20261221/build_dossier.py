"""Build a standalone PDF from the generated dossier and verified figures.

Use an ephemeral environment; no project dependencies need to be changed:
uv run --no-project --with reportlab --with pillow python reports/final_analysis_20261221/build_dossier.py
"""

import re
from html import escape
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

HERE = Path(__file__).resolve().parent
FONT = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
BOLD = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
pdfmetrics.registerFont(TTFont("Study", str(FONT)))
pdfmetrics.registerFont(TTFont("StudyBold", str(BOLD)))
pdfmetrics.registerFontFamily(
    "Study", normal="Study", bold="StudyBold", italic="Study", boldItalic="StudyBold"
)
styles = getSampleStyleSheet()
for key in styles.byName:
    styles[key].fontName = "Study"
styles["Normal"].fontSize = 9.5
styles["Normal"].leading = 13
styles["Normal"].spaceAfter = 7
styles["Title"].fontName = "StudyBold"
styles["Title"].fontSize = 20
styles["Title"].leading = 24
styles["Heading2"].fontName = "StudyBold"
styles["Heading2"].fontSize = 13
styles["Heading2"].leading = 17
styles["Heading2"].spaceBefore = 12
styles.add(
    ParagraphStyle("Cell", fontName="Study", fontSize=7, leading=9, wordWrap="CJK")
)
styles.add(
    ParagraphStyle(
        "SmallNote",
        fontName="Study",
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#444444"),
    )
)
WIDTH = A4[0] - 82


def inline(value):
    value = re.sub(r"\[([^]]+)\]\(([^)]+)\)", r"\1 (\2)", value)
    value = escape(value)
    value = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", value)
    value = value.replace("`", "")
    return value


def table(lines):
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines]
    rows = [
        row
        for row in rows
        if not all(re.fullmatch(r"[:\- ]+", cell or "-") for cell in row)
    ]
    cells = [[Paragraph(inline(c), styles["Cell"]) for c in row] for row in rows]
    widths = [WIDTH / len(rows[0])] * len(rows[0])
    if len(rows[0]) == 6:
        widths = [WIDTH * w for w in (0.1, 0.27, 0.05, 0.17, 0.17, 0.24)]
    result = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eee4e8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.HexColor("#912338")),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#f6f6f6")],
                ),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return result


def markdown(text):
    lines = text.splitlines()
    result = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if line.startswith("|"):
            group = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                group.append(lines[i])
                i += 1
            result.extend([table(group), Spacer(1, 10)])
            continue
        if line.startswith("# "):
            result.append(Paragraph(inline(line[2:]), styles["Title"]))
            i += 1
            continue
        if line.startswith("## "):
            result.append(Paragraph(inline(line[3:]), styles["Heading2"]))
            i += 1
            continue
        group = [line]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].strip().startswith(("#", "|"))
        ):
            group.append(lines[i].strip())
            i += 1
        result.append(Paragraph(inline(" ".join(group)), styles["Normal"]))
    return result


def footer(canvas, doc):
    canvas.setFont("Study", 8)
    canvas.setFillColor(colors.HexColor("#555555"))
    canvas.drawString(
        41, 24, "PHYS440 · Full production backend · Separate study outputs"
    )
    canvas.drawRightString(A4[0] - 41, 24, str(doc.page))


def main():
    story = markdown((HERE / "results_and_discussion.md").read_text())
    for stem, title in [
        ("01_population_histories", "Population histories"),
        ("02_post_launch_growth", "Century growth factors"),
        ("03_large_debris_budget", "Late production and removal"),
        ("04_growth_frequency", "Finite-horizon growth frequencies"),
        ("06_regional_growth", "Regional patterns"),
        ("07_numerical_sensitivity", "Numerical sensitivity"),
        ("13_numerical_histories", "Numerical trajectories and observed seed ranges"),
        ("08_physical_sensitivity", "Physical sensitivity screens"),
        (
            "15_speed_histories",
            "Different size outcomes in an illustrative speed screen",
        ),
        ("09_grid_sensitivity", "Discretization screens"),
        ("10_launch_sensitivity", "Launch-projection screens"),
        ("16_pyssem_endpoints", "Comparison with native reference endpoints"),
        ("17_continuous_history", "Illustrative continuous-source history"),
        ("11_drag_discretization", "Analytic transport discretization"),
        ("12_launch_drivers", "Analytic launch forcing"),
        (
            "14_avoidance_and_disabling",
            "Size-dependent avoidance and mission loss inputs",
        ),
    ]:
        path = HERE / "figures" / f"{stem}.png"
        if not path.exists():
            continue
        story.extend([PageBreak(), Paragraph(title, styles["Heading2"])])
        with PILImage.open(path) as img:
            w, h = img.size
        scale = min(WIDTH / w, 660 / h)
        story.append(Image(str(path), width=w * scale, height=h * scale))
    SimpleDocTemplate(
        str(HERE / "results_dossier.pdf"),
        pagesize=A4,
        leftMargin=41,
        rightMargin=41,
        topMargin=40,
        bottomMargin=40,
        title="PHYS440 full-backend results and sensitivity dossier",
        author="PHYS440 analysis study",
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    print(HERE / "results_dossier.pdf")


if __name__ == "__main__":
    main()
