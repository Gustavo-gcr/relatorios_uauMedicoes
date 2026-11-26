"""Registro dos relatórios e geração do PDF (SQL + layout RPX)."""
import datetime as dt
import io
from pathlib import Path

from pypdf import PdfWriter, PdfReader

import db
from rpx_engine import render_pdf, header_overrides

BASE = Path(__file__).parent
REPORTS = {
    "153": "Medições a Receber · 153",
    "155": "Medições a Receber · 155",
    "275": "Medições a Receber · 275",
    "276": "Medições a Receber · 276",
}


def generate(rid: str, dataini: dt.date, items: list[dict], user: str) -> tuple[bytes, int]:
    rows = db.run_report(rid, dataini, items)
    if not rows:
        return b"", 0
    pdf = render_pdf(str(BASE / "rpx" / f"{rid}.rpx"), rows,
                     overrides=header_overrides(user), title=f"Relatório {rid}")
    return pdf, len(rows)


def merge(pdfs: list[bytes]) -> bytes:
    w = PdfWriter()
    for p in pdfs:
        for pg in PdfReader(io.BytesIO(p)).pages:
            w.add_page(pg)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()
