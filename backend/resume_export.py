"""Render the same ordered, owner-reviewed paragraphs in both formats."""
from io import BytesIO
import re
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from reportlab.lib.colors import HexColor
from docx.shared import Pt, RGBColor
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, CondPageBreak


FONTS = Path(__file__).with_name("fonts")
FAMILY = "Noto Sans"
pdfmetrics.registerFont(TTFont("HQM", str(FONTS / "NotoSans-Regular.ttf")))
pdfmetrics.registerFont(TTFont("HQMBold", str(FONTS / "NotoSans-Bold.ttf")))
MARGIN_X, MARGIN_Y = 50, 36
pdfmetrics.registerFont(TTFont("Carlito", str(FONTS / "Carlito-Regular.ttf")))
pdfmetrics.registerFont(TTFont("CarlitoBold", str(FONTS / "Carlito-Bold.ttf")))
NAVY, INK, MUTED, RULE = "19344E", "212932", "47586A", "456681"


class SectionHeading(Paragraph):
    def draw(self):
        super().draw()
        self.canv.setStrokeColor(HexColor("#" + RULE))
        self.canv.setLineWidth(1.5)
        self.canv.line(0, -3, self.width, -3)


def underline_heading(paragraph):
    borders = OxmlElement("w:pBdr")
    line = OxmlElement("w:bottom")
    for key, value in dict(val="single", sz="12", space="2", color=RULE).items():
        line.set(qn("w:" + key), value)
    borders.append(line)
    paragraph._p.get_or_add_pPr().append(borders)


class EmploymentLine(Paragraph):
    """The date is separate from the name, but remains in reading order."""
    def draw(self):
        super().draw()
        self.canv.setFillColor(HexColor("#" + MUTED))
        self.canv.setFont("Carlito", self.style.fontSize - 1.5)
        self.canv.drawRightString(self.width, self.height - self.style.fontSize, self.dates)



class PageLimit(ValueError):
    """A readable version could not fit without removing evidence."""


def list_marker(text):
    """Map the Symbol-font bullet only in list position, before validating both files."""
    if text.startswith(("\uf0b7", "▪", "•", "–", "-")) and text[1:2].isspace():
        return "• " + text[1:].lstrip()
    return text


def render(contact, title, highlights, body, emphasis=(), description="", *, ordered_skills=False, reconstructed=False, planned=False, expanded=False, focused=False):
    for compact in (False, True):
        files, pages = _layout(contact, title, highlights, body, emphasis, description, compact, ordered_skills, reconstructed, planned, expanded, focused)
        if pages <= 2:
            return files, pages
    raise PageLimit


def prioritize(rows, title, description, ordered_skills=False):
    """Rank within skill groups and contiguous bullets, never across job boundaries."""
    def tokens(text):
        return set(re.findall(r"[a-z][a-z0-9+#]+", text.lower())) - {
            "the", "and", "for", "of", "an", "to", "with", "in", "on", "as", "or", "at", "by"}

    target = tokens(title)
    wanted = tokens(description)
    section = ""
    i = 0
    while i < len(rows):
        text, kind = rows[i]
        if kind == 12:
            section = text.rstrip(":")
        skills = not ordered_skills and section in {"SKILLS", "CORE TECHNICAL EXPERTISE", "TECHNICAL SKILLS", "TECHNICAL EXPERTISE"}
        experience = section in {"EXPERIENCE", "PROFESSIONAL EXPERIENCE", "WORK EXPERIENCE", "EMPLOYMENT HISTORY"}
        start = i
        while i < len(rows) and rows[i][1] in (10, 11):
            line = rows[i][0]
            if not ((skills and ":" in line[:42]) or (experience and line.startswith("• "))):
                break
            i += 1
        if start == i:
            i += 1
            continue

        def match(row):
            words = tokens(row[0])
            return len(words & target), len(words & wanted)

        rows[start:i] = sorted(rows[start:i], key=match, reverse=True)


def focused_rows(text):
    """Split self-contained action sentences only, preserving all source text."""
    if not text.startswith("• "):
        return [text]
    parts = re.split(
        r"(?<=\.) +(?=(?:Built|Designed|Implemented|Established|Delivered|Developed|Led|Created|"
        r"Defined|Introduced|Measured|Automated|Integrated|Directed|Guided|Managed|Mentored|"
        r"Partnered|Helped|Collaborated|Contributed|Deployed|Migrated|Architected|Translated|"
        r"Extended|Centralized|Improved|Reduced|Promoted|Set|Used|Selected|Evaluated|Tracked|"
        r"Configured|Launched|Applied|Drove|Provided|Standardized|Coordinated|Supported|"
        r"Lead|Build|Design|Own|Define|Use|Drive|Manage|Guide|Develop|Measure|Mentor|Decide) )",
        text[2:])
    if any(len(part.split()) < 7 for part in parts):
        return [text]
    return ["• " + part for part in parts]


def balanced_rows(edits, ranges):
    """Prefer splitting long standalone pairs, without moving or dropping any text."""
    result = {}
    for role in ranges:
        keys = role["ids"]
        candidates = {}
        words = 0
        for key in keys:
            text = edits.get(key, "")
            words += len(text.removeprefix("• ").split())
            pair = focused_rows(text)
            if len(pair) == 2:
                candidates[key] = pair
        target = max(role["minimum"], min(role["maximum"], round(words / 23)))
        def benefit(key):
            sizes = [len(line.split()) - 1 for line in candidates[key]]
            return abs(sum(sizes) - 23) - sum(abs(n - 23) for n in sizes)
        for key in sorted(candidates, key=benefit, reverse=True)[:target - len(keys)]:
            result[key] = candidates[key]
    return result


def accomplishment_rows(text):
    """Separate independent actions without changing their role, wording or evidence."""
    if text.startswith("• ") and text.count(". ") == 1:
        first, second = text.split(". ")
        if (len(first.split()) >= 9 and len(second.split()) >= 8
                and re.match(r"^(Built|Designed|Implemented|Established|Delivered|Developed|Led|Created) ", second)):
            return [first + ".", "• " + second]
    return [text]


def _layout(contact, title, highlights, body, emphasis, description, compact, ordered_skills, reconstructed, planned, expanded, focused):
    rows = [(contact[0].upper(), 19), (title, 13)]
    if len(contact) >= 3 and "|" in contact[1] and "@" not in contact[1] and "@" in contact[2]:
        rows.append((contact[1], 13))
        contact = contact[:1] + contact[2:]
    if len(contact) > 1:
        rows.append((" | ".join(contact[1:]), 9))
    if highlights:
        rows.append(("RELEVANT HIGHLIGHTS", 12))
        for line in highlights:
            line = list_marker(line)
            rows.append((line if line.startswith("• ") else "• " + line, 10))
    credentials = False
    for i, line in enumerate(body):
        line = list_marker(line)
        heading = not line.startswith("• ") and line.lower().rstrip(":") in {
            "core technical expertise", "technical skills", "professional summary", "career summary", "work experience",
            "core competencies", "projects", "employment history", "selected achievements",
            "experience", "education", "professional experience", "skills", "summary", "certifications",
            "career highlights", "professional background", "technical expertise", "key skills",
            "leadership experience", "awards", "publications", "languages", "additional information",
            "education and certifications", "executive summary", "professional profile", "profile"}
        employer = "|" in line and len(line) < 110 and re.search(r"\b(?:19|20)\d{2}\b", line)
        kind = 12 if heading else 14 if employer else 11 if i in emphasis else 10
        if heading:
            credentials = line.lower().rstrip(":") in {"education and certifications", "certifications"}
        if (reconstructed and credentials and rows and rows[-1][0].endswith("|")
                and rows[-1][1] in (10, 11) and kind in (10, 11) and not line.startswith("• ")):
            previous, style = rows.pop()
            line, kind = previous + " " + line, style
        for part in accomplishment_rows(line) if expanded and not focused else [line]:
            rows.append((part.upper() if heading else part, kind))
    if not planned:
        prioritize(rows, title, description, ordered_skills)
    family, regular, strong = ("Carlito", "Carlito", "CarlitoBold") if focused else (FAMILY, "HQM", "HQMBold")
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = map(Pt, letter)
    section.left_margin = section.right_margin = Pt(MARGIN_X)
    section.top_margin = section.bottom_margin = Pt(MARGIN_Y)
    doc.styles["Normal"].font.name = family
    doc.styles["Normal"].font.size = Pt(9.5)
    pdf, word = BytesIO(), BytesIO()
    story = []
    balanced = reconstructed and not compact
    employers = 0
    for i, (text, size) in enumerate(rows):
        centered = size in (19, 13, 9)
        color = "1F3B63" if size == 12 else "000000"
        points = {19: 20, 13: 10.5, 12: 12, 14: 11}.get(size, 9.5)
        if balanced and size in (10, 11):
            points = 10.5
        if size == 14:
            employers += 1
            if balanced and employers > 1:
                story.append(CondPageBreak(300))
        role_title = reconstructed and i > 0 and rows[i-1][1] == 14 and not text.startswith("• ")
        if expanded and not focused:
            if size in (14, 13):
                color = "1F3B63"
            if size in (10, 11):
                points = 10 if compact else 11
            if size == 13:
                points = 11.5
        before = {12: 8, 14: 5}.get(size, 0)
        bullet = text.startswith("• ")
        leading = points + (2 if compact else 5)
        after = 1 if compact else (5 if balanced else 3)
        if expanded and not compact and not focused:
            leading = points + (5 if employers > 1 else 4.5)
            after = 7 if employers > 1 else 5
        indent = 15 if bullet else 0
        label = text.find(":")
        split = label+1 if size in (10, 11) and not bullet and 0 < label < (61 if reconstructed else 42) else 0
        bold = size >= 11 and not split and not (bullet and len(text) > 120)
        if expanded and role_title:
            bold = True
        dates = ""
        if focused:
            color = NAVY if size in (19, 13, 12, 14) else MUTED if size == 9 else INK
            points = {19: 25, 13: 13.5, 9: 10.5, 12: 11.5, 14: 12}.get(size, 11 if role_title else 11.5)
            if compact and size in (10, 11, 14):
                points = 10.5
            leading = points + (1.6 if compact else 2.7)
            before = {12: 8, 14: 6}.get(size, 0)
            after = 8 if size == 12 else 2 if compact or role_title or size == 14 else 3
            indent = 13 if bullet else 0
            bold = size in (19, 13, 12, 14) or role_title
            if size == 14:
                name, _, period = text.rpartition("|")
                if (re.search(r"\b(?:19|20)\d{2}\b", period)
                        and pdfmetrics.stringWidth(name, strong, points) +
                        pdfmetrics.stringWidth(period, regular, points-1.5) + 12 < letter[0]-2*MARGIN_X):
                    text, dates = name.rstrip(), period.strip()
                    # The right tab replaces only the source column separator.
                    rows[i] = (text+"\t"+dates, size)
                    split = 0
        p = doc.add_paragraph()
        p.alignment = 1 if centered else 0
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.line_spacing = Pt(leading)
        fmt.keep_with_next = size >= 12 or size == 9 or role_title
        if focused and bullet:
            fmt.keep_together = True
        if bullet:
            fmt.left_indent, fmt.first_line_indent = Pt(indent), Pt(-indent)
        if focused and size == 12:
            underline_heading(p)
        markup = ""
        for fragment, heavy in ((text[:split], True), (text[split:], bold)):
            if not fragment:
                continue
            font = p.add_run(fragment).font
            font.name, font.size, font.bold = family, Pt(points), heavy
            font.color.rgb = RGBColor.from_string(color)
            markup += ('<font name="' + strong + '">' + escape(fragment) + '</font>'
                       if heavy and not bold else escape(fragment))
        style = ParagraphStyle("resume", fontName=strong if bold else regular,
                               alignment=1 if centered else 0, fontSize=points, leading=leading, textColor="#"+color,
                               leftIndent=indent, firstLineIndent=-indent,
                               spaceBefore=before, spaceAfter=after, keepWithNext=size >= 12 or size == 9 or role_title)
        if size == 12 and text == "PROFESSIONAL EXPERIENCE" and not compact:
            story.append(CondPageBreak(190))
        if dates:
            fmt.tab_stops.add_tab_stop(Pt(letter[0]-2*MARGIN_X), WD_TAB_ALIGNMENT.RIGHT)
            date_font = p.add_run("\t"+dates).font
            date_font.name, date_font.size = family, Pt(points-1.5)
            date_font.color.rgb = RGBColor.from_string(MUTED)
            row = EmploymentLine(markup, style)
            row.dates = dates
        else:
            row = (SectionHeading if focused and size == 12 else Paragraph)(markup, style)
        if focused and bullet:
            row.keepTogether = True
        story.append(row)
    doc.save(word)
    SimpleDocTemplate(pdf, invariant=1, pagesize=letter, leftMargin=MARGIN_X-6, rightMargin=MARGIN_X-6,
                      topMargin=MARGIN_Y-6, bottomMargin=MARGIN_Y-6).build(story)
    pages = PdfReader(pdf).pages
    expected = "".join(t for t, _ in rows)
    for result in ("".join(p.extract_text() for p in pages),
                   "".join(p.text for p in Document(word).paragraphs)):
        if "".join(expected.split()) != "".join(result.split()):
            raise ValueError("Text verification failed")
    return {"pdf": pdf.getvalue(), "docx": word.getvalue()}, len(pages)
