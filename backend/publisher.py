"""Convert Markdown reports to journal-quality PDF and editable DOCX."""
from __future__ import annotations
import re
import os
from pathlib import Path
from datetime import datetime

PDF_STYLE = """
@page {
    size: A4;
    margin: 2.2cm 2.5cm 2.2cm 2.5cm;
    @top-center {
        content: element(header);
        font-size: 9px;
        color: #888;
        font-family: "PingFang SC", "Microsoft YaHei", sans-serif;
    }
    @bottom-center {
        content: counter(page);
        font-size: 9px;
        color: #888;
        font-family: "PingFang SC", "Microsoft YaHei", sans-serif;
    }
}
body {
    font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", "SimSun", sans-serif;
    font-size: 11pt;
    line-height: 1.8;
    color: #333;
}
h1 {
    font-size: 20pt;
    text-align: center;
    margin: 24px 0 12px 0;
    padding-bottom: 8px;
    border-bottom: 2px solid #1a5276;
    color: #1a5276;
}
h2 {
    font-size: 14pt;
    margin: 20px 0 8px 0;
    padding: 6px 0 6px 12px;
    border-left: 4px solid #2980b9;
    color: #2c3e50;
    background: #f0f4f8;
}
h3 {
    font-size: 12pt;
    margin: 14px 0 6px 0;
    color: #34495e;
}
table {
    width: 100%;
    border-collapse: collapse;
    margin: 12px 0;
    font-size: 9.5pt;
}
th {
    background: #1a5276;
    color: white;
    padding: 8px 10px;
    text-align: left;
    font-weight: 600;
}
td {
    padding: 6px 10px;
    border-bottom: 1px solid #ddd;
}
tr:nth-child(even) td { background: #f8f9fa; }
p { margin: 6px 0; }
blockquote {
    border-left: 3px solid #95a5a6;
    padding-left: 12px;
    color: #555;
    margin: 10px 0;
}
strong { color: #2c3e50; }
ul, ol { padding-left: 24px; margin: 6px 0; }
li { margin: 3px 0; }
.header {
    font-size: 9px;
    color: #888;
    text-align: center;
    border-bottom: 1px solid #ccc;
    padding-bottom: 4px;
    margin-bottom: 20px;
}
"""

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>{style}</style>
</head>
<body>
<div class="header">{header_text}</div>
{body}
</body>
</html>"""


def _md_to_html(md_text: str) -> str:
    """Convert Markdown to styled HTML."""
    lines = md_text.split('\n')
    html_lines = []
    in_table = False
    in_list = False
    in_quote = False

    i = 0
    while i < len(lines):
        line = lines[i]

        # Headers
        if line.startswith('#### '):
            html_lines.append(f'<h4>{line[5:]}</h4>')
        elif line.startswith('### '):
            html_lines.append(f'<h3>{line[4:]}</h3>')
        elif line.startswith('## '):
            html_lines.append(f'<h2>{line[3:]}</h2>')
        elif line.startswith('# '):
            html_lines.append(f'<h1>{line[2:]}</h1>')

        # Table
        elif '|' in line and line.strip().startswith('|'):
            cells = [c.strip() for c in line.split('|')[1:-1]]
            if all(c.replace('-', '').replace(':', '').strip() == '' for c in cells if c):
                # Separator row, skip
                if not in_table:
                    html_lines.append('<table>')
                    in_table = True
                i += 1
                continue
            tag = 'th' if not in_table else 'td'
            html_lines.append('<tr>' + ''.join(f'<{tag}>{c}</{tag}>' for c in cells) + '</tr>')
            if not in_table:
                html_lines.insert(-1, '<table>')
                in_table = True

        else:
            if in_table:
                html_lines.append('</table>')
                in_table = False

            stripped = line.strip()

            # Block quote
            if stripped.startswith('> '):
                if not in_quote:
                    html_lines.append('<blockquote>')
                    in_quote = True
                html_lines.append(f'<p>{stripped[2:]}</p>')

            # Unordered list
            elif re.match(r'^[\-\*]\s', stripped):
                if not in_list:
                    html_lines.append('<ul>')
                    in_list = 'ul'
                item_text = re.sub(r"^[\-\*]\s", "", stripped)
                html_lines.append(f'<li>{_inline_format(item_text)}</li>')

            # Ordered list
            elif re.match(r'^\d+[\.\)]\s', stripped):
                if in_list != 'ol':
                    if in_list:
                        html_lines.append(f'</{in_list}>')
                    html_lines.append('<ol>')
                    in_list = 'ol'
                item_text = re.sub(r"^\d+[\.\)]\s", "", stripped)
                html_lines.append(f'<li>{_inline_format(item_text)}</li>')

            else:
                if in_quote:
                    html_lines.append('</blockquote>')
                    in_quote = False
                if in_list:
                    html_lines.append(f'</{in_list}>')
                    in_list = False
                if stripped:
                    html_lines.append(f'<p>{_inline_format(stripped)}</p>')
                elif html_lines and html_lines[-1] != '<br>':
                    html_lines.append('<br>')

        i += 1

    # Close any open tags
    if in_table:
        html_lines.append('</table>')
    if in_quote:
        html_lines.append('</blockquote>')
    if in_list:
        html_lines.append(f'</{in_list}>')

    return '\n'.join(html_lines)


def _inline_format(text: str) -> str:
    """Format inline markdown: **bold**, links."""
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', text)
    return text


def to_pdf(md_content: str, output_path: str, title: str = "月报",
           header_text: str = "") -> str:
    """Convert Markdown to PDF via WeasyPrint. Returns output path."""
    try:
        from weasyprint import HTML
    except ImportError:
        raise RuntimeError("需要安装 weasyprint: pip install weasyprint")

    body = _md_to_html(md_content)
    html = HTML_TEMPLATE.format(
        title=title,
        style=PDF_STYLE,
        header_text=header_text or title,
        body=body,
    )

    HTML(string=html).write_pdf(output_path)
    return output_path


def to_docx(md_content: str, output_path: str, title: str = "月报") -> str:
    """Convert Markdown to editable DOCX via python-docx. Returns output path."""
    try:
        from docx import Document
        from docx.shared import Pt, Cm, RGBColor, Inches
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
    except ImportError:
        raise RuntimeError("需要安装 python-docx: pip install python-docx")

    doc = Document()

    # Page setup
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.2)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)

    # Default font
    style = doc.styles['Normal']
    font = style.font
    font.name = 'SimSun'
    font.size = Pt(11)
    style.element.rPr.rFonts.set(qn('w:eastAsia'), 'SimSun')

    lines = md_content.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i]

        # Heading levels
        if line.startswith('# ') or line.startswith('## ') or line.startswith('### '):
            level = line.count('#')
            text = _clean_text(line.lstrip('#').strip())
            heading = doc.add_heading(text, level=min(level, 3))

        # Table
        elif '|' in line and line.strip().startswith('|'):
            rows = []
            while i < len(lines) and '|' in lines[i]:
                row = [c.strip() for c in lines[i].split('|')[1:-1]]
                # Skip separator rows
                if not all(c.replace('-', '').replace(':', '').strip() == '' for c in row if c):
                    rows.append(row)
                i += 1
            i -= 1

            if rows:
                table = doc.add_table(rows=len(rows), cols=len(rows[0]))
                table.style = 'Light Grid Accent 1'
                for ri, row in enumerate(rows):
                    for ci, cell_text in enumerate(row):
                        cell = table.cell(ri, ci)
                        cell.text = cell_text
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.font.size = Pt(9)
                doc.add_paragraph()  # spacing

        # Block quote
        elif line.strip().startswith('> '):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1)
            run = p.add_run(_clean_text(line.strip()[2:]))
            run.font.color.rgb = RGBColor(100, 100, 100)
            run.font.italic = True

        # List item
        elif re.match(r'^[\-\*]\s', line.strip()):
            text = _clean_text(re.sub(r'^[\-\*]\s', '', line.strip()))
            p = doc.add_paragraph(text, style='List Bullet')

        elif re.match(r'^\d+[\.\)]\s', line.strip()):
            text = _clean_text(re.sub(r'^\d+[\.\)]\s', '', line.strip()))
            p = doc.add_paragraph(text, style='List Number')

        # Regular text
        elif line.strip():
            p = doc.add_paragraph()
            _add_formatted_run(p, _clean_text(line))

        i += 1

    doc.save(output_path)
    return output_path


def _clean_text(text: str) -> str:
    """Remove markdown formatting for docx."""
    return text.replace('**', '').replace('*', '')


def _add_formatted_run(paragraph, text: str):
    """Add text with bold detection."""
    parts = re.split(r'(\*\*.+?\*\*)', text)
    for part in parts:
        if part.startswith('**') and part.endswith('**'):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        else:
            paragraph.add_run(part)


def publish_report(md_content: str, output_dir: str, filename_base: str,
                   title: str = "", header: str = "") -> dict:
    """Publish a report to both PDF and DOCX. Returns paths."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    result = {}
    pdf_path = str(out / f"{filename_base}.pdf")
    try:
        to_pdf(md_content, pdf_path, title=title, header_text=header)
        result["pdf"] = pdf_path
    except Exception as e:
        result["pdf_error"] = str(e)

    docx_path = str(out / f"{filename_base}.docx")
    try:
        to_docx(md_content, docx_path, title=title)
        result["docx"] = docx_path
    except Exception as e:
        result["docx_error"] = str(e)

    return result
