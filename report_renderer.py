from __future__ import annotations

import base64
import re
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
from lxml import etree
from PIL import Image
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas


MONTHS_PT = [
    "jan", "fev", "mar", "abr", "mai", "jun",
    "jul", "ago", "set", "out", "nov", "dez",
]
WEEKDAYS_PT = [
    "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
    "sexta-feira", "sábado", "domingo",
]


def _css(style: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for part in (style or "").split(";"):
        if ":" not in part:
            continue
        key, value = part.split(":", 1)
        props[key.strip().lower()] = value.strip()
    return props


def _rgb(value: str | None, default=(0, 0, 0)):
    if not value:
        return default
    match = re.search(r"rgb\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", value)
    if not match:
        return default
    return tuple(max(0, min(255, int(v))) / 255 for v in match.groups())


def _font(props: dict[str, str]) -> tuple[str, float]:
    size_match = re.search(r"([0-9.]+)\s*pt", props.get("font-size", ""))
    size = float(size_match.group(1)) if size_match else 8.0
    bold = "bold" in props.get("font-weight", "").lower()
    italic = "italic" in props.get("font-style", "").lower()
    if bold and italic:
        name = "Helvetica-BoldOblique"
    elif bold:
        name = "Helvetica-Bold"
    elif italic:
        name = "Helvetica-Oblique"
    else:
        name = "Helvetica"
    return name, max(4.0, min(size, 18.0))


def _case_value(record: dict[str, Any], field_name: str | None):
    if not field_name:
        return None
    target = field_name.casefold()
    for key, value in record.items():
        if str(key).casefold() == target:
            return value
    return None


def _format_value(value: Any, output_format: str | None) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass

    fmt = (output_format or "").strip().lower()
    if isinstance(value, (pd.Timestamp, datetime, date)):
        dt = value.to_pydatetime() if isinstance(value, pd.Timestamp) else value
        if "yyyy" in fmt:
            return f"{dt.year:04d}"
        if "mmm/yy" in fmt:
            return f"{MONTHS_PT[dt.month - 1]}/{str(dt.year)[-2:]}"
        if "dd/mm/yyyy" in fmt:
            return dt.strftime("%d/%m/%Y")
        return dt.strftime("%d/%m/%Y")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "#,###" in fmt or "#,##0" in fmt:
            # Os RPX usam #,###; exibir separador de milhar no padrão brasileiro.
            return f"{value:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return str(value)

    return str(value)


def _extract_logo(root: etree._Element) -> ImageReader | None:
    controls = root.xpath('.//Control[@Type="AR.Image"]')
    if not controls:
        return None
    data_node = controls[0].find("Data")
    if data_node is None or not data_node.text:
        return None
    hex_data = re.sub(r"\s+", "", data_node.text)
    try:
        raw = bytes.fromhex(hex_data)
        bmp_at = raw.find(b"BM")
        if bmp_at < 0:
            return None
        bmp = Image.open(BytesIO(raw[bmp_at:])).convert("RGBA")
        image_buffer = BytesIO()
        bmp.save(image_buffer, format="PNG")
        image_buffer.seek(0)
        return ImageReader(image_buffer)
    except Exception:
        return None


def _draw_control(
    pdf: canvas.Canvas,
    control: etree._Element,
    section_top: float,
    page_height: float,
    left_margin: float,
    record: dict[str, Any] | None = None,
    aggregate: dict[str, Any] | None = None,
    page_number: int = 1,
    logo: ImageReader | None = None,
    status_color=None,
    generated_at: datetime | None = None,
    report_user: str = "STREAMLIT",
):
    ctype = control.get("Type", "")
    name = control.get("Name", "")

    if ctype == "AR.Line":
        x1 = left_margin + float(control.get("X1", 0)) / 20
        x2 = left_margin + float(control.get("X2", 0)) / 20
        y1 = page_height - (section_top + float(control.get("Y1", 0)) / 20)
        y2 = page_height - (section_top + float(control.get("Y2", 0)) / 20)
        pdf.setStrokeColorRGB(0, 0, 0)
        pdf.setLineWidth(0.35)
        pdf.line(x1, y1, x2, y2)
        return

    left = float(control.get("Left", 0)) / 20
    top = float(control.get("Top", 0)) / 20
    width = float(control.get("Width", 0)) / 20
    height = float(control.get("Height", 0)) / 20
    x = left_margin + left
    y = page_height - (section_top + top + height)

    if ctype == "AR.Image":
        if logo is not None:
            pdf.drawImage(logo, x, y, width=width, height=height, preserveAspectRatio=True, mask="auto")
        return

    props = _css(control.get("Style", ""))

    bg = _rgb(props.get("background-color"), default=None)
    if bg is not None:
        pdf.setFillColorRGB(*bg)
        pdf.rect(x, y, width, height, fill=1, stroke=0)

    if ctype in ("AR.Label", "AR.Field"):
        if ctype == "AR.Label":
            value = control.get("Caption", "")
        else:
            data_field = control.get("DataField")
            if control.get("SummaryType") == "3" and aggregate is not None and data_field:
                value = _case_value(aggregate, data_field)
            elif data_field and record is not None:
                value = _case_value(record, data_field)
            else:
                value = control.get("Text", "")

        if name == "LabelData" and generated_at is not None:
            d = generated_at.date()
            value = f"{WEEKDAYS_PT[d.weekday()]}, {d.day} de {MONTHS_PT[d.month - 1]} de {d.year}"
        elif name == "LabelUsuario":
            value = report_user
        elif name == "LabelHorario" and generated_at is not None:
            value = generated_at.strftime("%H:%M:%S")
        elif name == "txtPagina" or (ctype == "AR.Field" and control.get("Text") == "#"):
            value = str(page_number)

        out = _format_value(value, control.get("OutputFormat"))
        font_name, font_size = _font(props)
        color = _rgb(props.get("color"), default=(0, 0, 0))
        if status_color is not None and name in {
            *(f"Field{i}" for i in range(19, 38)), "Field39"
        }:
            color = status_color

        pdf.setFillColorRGB(*color)
        pdf.setFont(font_name, font_size)
        align = props.get("text-align", "left").lower()
        valign = props.get("vertical-align", "middle").lower()
        if valign == "top":
            baseline = y + height - font_size - 1
        elif valign == "bottom":
            baseline = y + 1
        else:
            baseline = y + max(1, (height - font_size) / 2 + 1)

        # Ajusta o tamanho em vez de cortar valores dos campos pequenos do RPX.
        max_width = max(0, width - 3)
        while out and pdfmetrics.stringWidth(out, font_name, font_size) > max_width and font_size > 4.2:
            font_size -= 0.25
            pdf.setFont(font_name, font_size)
        if out and pdfmetrics.stringWidth(out, font_name, font_size) > max_width:
            while out and pdfmetrics.stringWidth(out + "…", font_name, font_size) > max_width:
                out = out[:-1]
            out = out + "…" if out else ""

        if align == "center":
            pdf.drawCentredString(x + width / 2, baseline, out)
        elif align == "right":
            pdf.drawRightString(x + width - 2, baseline, out)
        else:
            pdf.drawString(x + 2, baseline, out)

    # As linhas de borda são extraídas individualmente do RPX.
    border_sides = [
        ("BorderTopStyle", x, y + height, x + width, y + height),
        ("BorderBottomStyle", x, y, x + width, y),
        ("BorderLeftStyle", x, y, x, y + height),
        ("BorderRightStyle", x + width, y, x + width, y + height),
    ]
    pdf.setStrokeColorRGB(0, 0, 0)
    pdf.setLineWidth(0.3)
    for attr, x1, y1, x2, y2 in border_sides:
        try:
            if int(control.get(attr, "0")) > 0:
                pdf.line(x1, y1, x2, y2)
        except ValueError:
            pass


def _draw_section(
    pdf: canvas.Canvas,
    section: etree._Element,
    top: float,
    page_height: float,
    left_margin: float,
    record: dict[str, Any] | None,
    aggregate: dict[str, Any] | None,
    page_number: int,
    logo: ImageReader | None,
    status_color=None,
    generated_at: datetime | None = None,
    report_user: str = "STREAMLIT",
) -> float:
    for control in section.findall("Control"):
        _draw_control(
            pdf, control, top, page_height, left_margin, record,
            aggregate, page_number, logo, status_color,
            generated_at, report_user,
        )
    return top + float(section.get("Height", 0)) / 20


def _sum_record(frame: pd.DataFrame) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for column in frame.columns:
        series = frame[column]
        if pd.api.types.is_numeric_dtype(series):
            result[column] = series.sum(min_count=1)
        elif pd.api.types.is_datetime64_any_dtype(series):
            result[column] = series.iloc[0] if not series.empty else None
        else:
            result[column] = series.iloc[0] if not series.empty else None
    return result


def _status_color(status: Any):
    text = str(status or "").strip().upper()
    if "ESTOQUE" in text:
        return (0, 0, 1)  # vbBlue do script do RPX
    if "PREVIS" in text:
        return (1, 0, 0)  # vbRed do script do RPX
    return (0, 0, 0)


def _section_by_name(root: etree._Element, name: str):
    found = root.xpath(f'.//Section[@Name="{name}"]')
    if not found:
        raise ValueError(f"A seção {name} não existe no layout RPX.")
    return found[0]


def build_rpx_pdf(
    report_number: str,
    frame: pd.DataFrame,
    rpx_path: str | Path,
    reference_date: date,
    report_user: str = "STREAMLIT",
) -> bytes:
    """Gera PDF a partir das posições/campos do RPX original.

    O arquivo RPX original permanece intacto. Este módulo interpreta os controles
    ActiveReports mais usados neste conjunto (Label, Field, Image e Line).
    """
    root = etree.parse(str(rpx_path)).getroot()
    page_width, page_height = landscape(A4)
    left_margin = float(root.find("PageSettings").get("LeftMargin", 0)) / 20
    top_margin = float(root.find("PageSettings").get("TopMargin", 0)) / 20
    bottom_margin = float(root.find("PageSettings").get("BottomMargin", 0)) / 20

    page_header = _section_by_name(root, "PageHeader")
    table_header = _section_by_name(root, "GroupHeader1")
    client_header = _section_by_name(root, "GroupHeader4")
    data_row = _section_by_name(root, "GroupFooter3")
    client_total = _section_by_name(root, "GroupFooter4")
    grand_total = _section_by_name(root, "GroupFooter1")
    page_footer = _section_by_name(root, "PageFooter")

    logo = _extract_logo(root)
    generated_at = datetime.now(ZoneInfo("America/Sao_Paulo"))
    first = frame.iloc[0].to_dict() if not frame.empty else {}
    all_summary = _sum_record(frame) if not frame.empty else {}

    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=(page_width, page_height), pageCompression=1)
    pdf.setTitle(f"Relatório UAU {report_number} - Medições a Receber")
    pdf.setAuthor("Painel de Relatórios UAU")

    page_number = 1
    footer_height = float(page_footer.get("Height", 0)) / 20
    bottom_limit = page_height - bottom_margin - footer_height - 2
    current_top = 0.0
    current_client: dict[str, Any] | None = None

    def start_page() -> float:
        y_top = top_margin
        y_top = _draw_section(
            pdf, page_header, y_top, page_height, left_margin, first,
            all_summary, page_number, logo, generated_at=generated_at,
            report_user=report_user,
        )
        y_top = _draw_section(
            pdf, table_header, y_top, page_height, left_margin, first,
            all_summary, page_number, logo, generated_at=generated_at,
            report_user=report_user,
        )
        return y_top

    def finish_page():
        footer_top = page_height - bottom_margin - footer_height
        _draw_section(
            pdf, page_footer, footer_top, page_height, left_margin, first,
            all_summary, page_number, logo, generated_at=generated_at,
            report_user=report_user,
        )
        pdf.showPage()

    def ensure_space(height: float, client_record: dict[str, Any] | None = None) -> float:
        nonlocal current_top, page_number
        if current_top + height <= bottom_limit:
            return current_top
        finish_page()
        page_number += 1
        current_top = start_page()
        if client_record is not None:
            current_top = _draw_section(
                pdf, client_header, current_top, page_height, left_margin,
                client_record, all_summary, page_number, logo,
                generated_at=generated_at, report_user=report_user,
            )
        return current_top

    current_top = start_page()

    if frame.empty:
        pdf.setFont("Helvetica-Oblique", 9)
        pdf.setFillColorRGB(0.35, 0.38, 0.42)
        pdf.drawString(left_margin + 8, page_height - current_top - 16, "Nenhum registro encontrado para os filtros informados.")
    else:
        # Preserva a ordenação que veio da consulta UAU.
        if "NomeF" in frame.columns:
            groups = frame.groupby("NomeF", sort=False, dropna=False)
        else:
            groups = [("", frame)]

        for _, group in groups:
            group = group.copy()
            client_record = group.iloc[0].to_dict()
            current_top = ensure_space(float(client_header.get("Height", 0)) / 20)
            current_top = _draw_section(
                pdf, client_header, current_top, page_height, left_margin,
                client_record, _sum_record(group), page_number, logo,
                generated_at=generated_at, report_user=report_user,
            )

            for _, row in group.iterrows():
                row_record = row.to_dict()
                row_height = float(data_row.get("Height", 0)) / 20
                current_top = ensure_space(row_height, client_record)
                status = _case_value(row_record, "STATUSMED")
                current_top = _draw_section(
                    pdf, data_row, current_top, page_height, left_margin,
                    row_record, _sum_record(group), page_number, logo,
                    status_color=_status_color(status),
                    generated_at=generated_at, report_user=report_user,
                )

            subtotal_height = float(client_total.get("Height", 0)) / 20
            current_top = ensure_space(subtotal_height, client_record)
            current_top = _draw_section(
                pdf, client_total, current_top, page_height, left_margin,
                client_record, _sum_record(group), page_number, logo,
                generated_at=generated_at, report_user=report_user,
            )

        grand_height = float(grand_total.get("Height", 0)) / 20
        current_top = ensure_space(grand_height)
        current_top = _draw_section(
            pdf, grand_total, current_top, page_height, left_margin,
            first, all_summary, page_number, logo,
            generated_at=generated_at, report_user=report_user,
        )

    finish_page()
    pdf.save()
    return output.getvalue()


def pdf_data_uri(pdf_bytes: bytes) -> str:
    encoded = base64.b64encode(pdf_bytes).decode("ascii")
    return f"data:application/pdf;base64,{encoded}"
