"""
Motor de renderização de layouts ActiveReports 2 (.rpx) para PDF.

Lê o próprio arquivo .rpx (seções, controles, posições, estilos, bordas, grupos e
somatórios) e desenha o PDF com ReportLab. Nenhuma posição/fonte/cor é escrita à mão
aqui: tudo vem do RPX, então o layout permanece idêntico ao usado no UAU.

Unidades do RPX: twips (1/1440 pol). 1 twip = 1/20 pt.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

TW = 1 / 20.0  # twips -> pontos
PAGE_W_TW, PAGE_H_TW = 16838, 11906  # A4 paisagem (Orientation=2)
PAGE_MARGIN_MM = 10  # margem mínima uniforme em volta de todo o relatório

LOGO_ALT_MAX_W_TW = 2800  # largura máx. (twips) do logo substituto (o da ANAX é mais largo que o da LCM)

MESES_ABREV = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]
DIAS = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira",
        "Sexta-feira", "Sábado", "Domingo"]


# --------------------------------------------------------------------------- modelo
@dataclass
class Control:
    kind: str                       # Label | Field | Line | Image
    name: str
    l: int = 0
    t: int = 0
    w: int = 0
    h: int = 0
    caption: str | None = None
    text: str | None = None
    datafield: str | None = None
    fmt: str | None = None
    style: dict = field(default_factory=dict)
    borders: dict = field(default_factory=dict)   # L,T,R,B -> estilo (int)
    backstyle: int = 0
    multiline: bool = True
    sum_type: int | None = None
    sum_group: str | None = None
    x1: int = 0
    y1: int = 0
    x2: int = 0
    y2: int = 0
    image: Image.Image | None = None


@dataclass
class Section:
    kind: str                       # PageHeader|GroupHeader|Detail|GroupFooter|PageFooter
    name: str
    height: int
    visible: bool = True
    datafield: str | None = None
    keep_together: bool = False
    repeat: int = 0
    controls: list[Control] = field(default_factory=list)


@dataclass
class Layout:
    margins: tuple[int, int, int, int]            # esq, dir, topo, base
    sections: list[Section]
    default_style: dict


def _parse_style(s: str | None) -> dict:
    d: dict[str, str] = {}
    for part in (s or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            d[k.strip().lower()] = v.strip().strip("'")
    return d


def _rgb(v: str | None, default=None):
    m = re.match(r"rgb\((\d+),\s*(\d+),\s*(\d+)\)", v or "")
    if not m:
        return default
    return tuple(int(x) / 255 for x in m.groups())


def _decode_logo(raw: str) -> Image.Image | None:
    try:
        b = bytes.fromhex(re.sub(r"\s+", "", raw))
        i = b.find(b"BM")
        return Image.open(io.BytesIO(b[i:])).convert("RGB")
    except Exception:
        return None


def load_layout(path: str) -> Layout:
    raw = open(path, "rb").read().decode("utf-8", "replace")
    images = re.findall(r"<Data><!\[CDATA\[(.*?)\]\]>\s*</Data>", raw, flags=re.S)
    raw_clean = re.sub(r"<Data>.*?</Data>", "<Data/>", raw, flags=re.S)
    root = ET.fromstring(raw_clean.encode("utf-8"))

    ps = root.find("PageSettings").attrib
    margins = (int(ps.get("LeftMargin", 0)), int(ps.get("RightMargin", 0)),
               int(ps.get("TopMargin", 0)), int(ps.get("BottomMargin", 0)))

    normal = {}
    for st in root.iter("Style"):
        if st.attrib.get("Name") == "Normal":
            normal = _parse_style(st.attrib.get("Value"))
    default_style = {"font-family": "Arial", "font-size": "10pt", "color": "rgb(0,0,0)", **{
        k: v for k, v in normal.items() if v != "inherit"}}

    img_i = 0
    sections: list[Section] = []
    for s in root.find("Sections"):
        a = s.attrib
        sec = Section(
            kind=a["Type"], name=a["Name"], height=int(a.get("Height", 0)),
            visible=a.get("Visible", "-1") != "0",
            datafield=a.get("DataField"),
            keep_together=a.get("KeepTogether") == "-1",
            repeat=int(a.get("RepeatStyle", 0)),
        )
        for c in s.findall("Control"):
            ca = c.attrib
            kind = ca["Type"].split(".")[-1]
            ctl = Control(kind=kind, name=ca["Name"])
            for attr, key in (("Left", "l"), ("Top", "t"), ("Width", "w"), ("Height", "h"),
                              ("X1", "x1"), ("Y1", "y1"), ("X2", "x2"), ("Y2", "y2")):
                if attr in ca:
                    setattr(ctl, key, int(ca[attr]))
            ctl.caption = ca.get("Caption")
            ctl.text = ca.get("Text")
            ctl.datafield = ca.get("DataField")
            ctl.fmt = ca.get("OutputFormat")
            ctl.style = _parse_style(ca.get("Style"))
            ctl.backstyle = int(ca.get("BackStyle", 0))
            ctl.multiline = ca.get("Multiline", "-1") != "0"
            for side, key in (("L", "Left"), ("T", "Top"), ("R", "Right"), ("B", "Bottom")):
                ctl.borders[side] = int(ca.get(f"Border{key}Style", 0))
            if "SummaryType" in ca:
                ctl.sum_type = int(ca["SummaryType"])
                ctl.sum_group = ca.get("SummaryGroup")
            if kind == "Image":
                if img_i < len(images):
                    ctl.image = _decode_logo(images[img_i])
                img_i += 1
            sec.controls.append(ctl)
        sections.append(sec)
    return Layout(margins, sections, default_style)


# --------------------------------------------------------------------------- formatação
def _to_dec(v) -> Decimal:
    if v is None or v == "":
        return Decimal(0)
    try:
        return Decimal(str(v))
    except Exception:
        return Decimal(0)


def format_value(v: Any, fmt: str | None) -> str:
    if v is None:
        return ""
    if isinstance(v, (dt.datetime, dt.date)):
        if fmt == "yyyy":
            return str(v.year)
        if fmt == "mmm/yy":
            return f"{MESES_ABREV[v.month - 1]}/{v.year % 100:02d}"
        if fmt == "dd/mm/yyyy":
            return v.strftime("%d/%m/%Y")
        return v.strftime("%d/%m/%Y")
    if fmt == "#,###":
        q = _to_dec(v).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        if q == 0:          # VB: Format(0, "#,###") -> ""
            return ""
        return f"{int(q):,}".replace(",", ".")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def data_extenso(now: dt.datetime) -> str:
    return f"{DIAS[now.weekday()]}, {now.day} de {MESES[now.month - 1]} de {now.year}"


# --------------------------------------------------------------------------- renderer
class _Renderer:
    def __init__(self, layout: Layout, rows: list[dict], overrides: dict[str, str], title: str,
                 margin_mm: float = PAGE_MARGIN_MM, logos: dict[str, Image.Image] | None = None):
        self.L = layout
        self.logos = logos or {}
        self.rows = [{k.lower(): v for k, v in r.items()} for r in rows]
        self.over = overrides
        buf = io.BytesIO()
        self.buf = buf
        self.c = canvas.Canvas(buf, pagesize=(PAGE_W_TW * TW, PAGE_H_TW * TW))
        self.c.setTitle(title)
        self.c.setAuthor("LCM Construção e Comércio S/A")
        self.page = 0
        self.y = 0
        lm, rm, tm, bm = layout.margins
        self.lm, self.tm, self.bm = lm, tm, bm

        by_kind = lambda k: [s for s in layout.sections if s.kind == k]
        self.page_header = (by_kind("PageHeader") or [None])[0]
        self.page_footer = (by_kind("PageFooter") or [None])[0]
        self.group_headers = by_kind("GroupHeader")
        self.group_footers = {s.name.replace("GroupFooter", ""): s for s in by_kind("GroupFooter")}
        self.detail = (by_kind("Detail") or [None])[0]
        self.body_limit = PAGE_H_TW - bm - (self.page_footer.height if self.page_footer else 0)

        # extensão horizontal do conteúdo (todas as seções) e do corpo (moldura da tabela)
        def extent(secs):
            xs = []
            for sec in secs:
                for ct in sec.controls:
                    if ct.kind == "Line":
                        xs += [ct.x1, ct.x2]
                    else:
                        xs += [ct.l, ct.l + ct.w]
            return (min(xs), max(xs)) if xs else (0, 0)
        self.minl, self.maxr = extent(layout.sections)
        body = [s for s in layout.sections if s.kind in ("GroupHeader", "GroupFooter", "Detail")]
        self.body_l, self.body_r = extent(body)

        # margem uniforme: reduz o conteúdo proporcionalmente para caber dentro das margens
        M = margin_mm / 25.4 * 72
        Wp, Hp = PAGE_W_TW * TW, PAGE_H_TW * TW
        cw = (self.maxr - self.minl) * TW
        ch = (PAGE_H_TW - tm - bm) * TW
        self.scale = min(1.0, (Wp - 2 * M) / cw, (Hp - 2 * M) / ch)
        x0 = (lm + self.minl) * TW
        y_t0 = Hp - tm * TW
        offx = (Wp - 2 * M - cw * self.scale) / 2
        offy = (Hp - 2 * M - ch * self.scale) / 2
        self.tx = M + offx - self.scale * x0
        self.ty = Hp - M - offy - self.scale * y_t0
        self.printed_headers: list[Section] = []
        self._prefix: dict[str, list[Decimal]] = {}

    # ---- somatórios
    def _prefix_sums(self, f: str) -> list[Decimal]:
        p = self._prefix.get(f)
        if p is None:
            p = [Decimal(0)]
            for r in self.rows:
                p.append(p[-1] + _to_dec(r.get(f)))
            self._prefix[f] = p
        return p

    # ---- primitivas
    def _style(self, ctl: Control) -> dict:
        d = dict(self.L.default_style)
        d.update(ctl.style)
        return d

    def _draw_box(self, ctl: Control, x, y_top, w, h):
        c = self.c
        st = self._style(ctl)
        yb = y_top - h
        if ctl.backstyle == 1:
            col = _rgb(st.get("background-color"), (1, 1, 1))
            c.setFillColorRGB(*col)
            c.rect(x, yb, w, h, stroke=0, fill=1)
        c.setStrokeColorRGB(0, 0, 0)
        c.setDash()
        for side, (x1, y1, x2, y2) in {
            "L": (x, yb, x, y_top), "R": (x + w, yb, x + w, y_top),
            "T": (x, y_top, x + w, y_top), "B": (x, yb, x + w, yb),
        }.items():
            s = ctl.borders.get(side, 0)
            # 1..5 = traço fino (sólido/tracejado/pontilhado); 6 e 7 = moldura grossa do UAU
            # (era ignorada, e por isso a caixa de totais saía sem as bordas externas)
            if s in (1, 2, 3, 4, 5, 6, 7):
                if s == 2:
                    c.setDash(3, 2)
                elif s == 3:
                    c.setDash(1, 1)
                else:
                    c.setDash()
                c.setLineWidth(1.0 if s in (6, 7) else 0.5)
                c.line(x1, y1, x2, y2)
        c.setDash()
        c.setLineWidth(0.5)

    def _draw_text(self, ctl: Control, text: str, x, y_top, w, h):
        if not text:
            return
        c = self.c
        st = self._style(ctl)
        m = re.match(r"([\d.]+)", st.get("font-size", "10pt"))
        fs = float(m.group(1)) if m else 10.0
        bold = st.get("font-weight", "normal") in ("bold", "700", "800", "900")
        italic = st.get("font-style", "normal") == "italic"
        font = "Helvetica" + ("-BoldOblique" if bold and italic else "-Bold" if bold else "-Oblique" if italic else "")
        text = text.encode("cp1252", "replace").decode("cp1252")
        pad = 0.6
        avail = max(w - 2 * pad, 1)

        if ctl.multiline:
            lines = self._wrap(text, font, fs, avail)
        else:
            lines = [text]
        lh = fs * 1.15
        block = lh * len(lines)
        va = st.get("vertical-align", "top")
        if va == "middle":
            top = y_top - (h - block) / 2
        elif va == "bottom":
            top = y_top - (h - block) - 0.6
        else:
            top = y_top - 0.6
        col = _rgb(st.get("color"), (0, 0, 0))
        c.saveState()
        p = c.beginPath()
        p.rect(x, y_top - h, w, h)
        c.clipPath(p, stroke=0, fill=0)
        c.setFillColorRGB(*col)
        c.setFont(font, fs)
        ta = st.get("text-align", "left")
        for i, ln in enumerate(lines):
            base = top - (i + 1) * lh + 0.21 * fs
            if ta == "right":
                c.drawRightString(x + w - pad, base, ln)
            elif ta == "center":
                c.drawCentredString(x + w / 2, base, ln)
            else:
                c.drawString(x + pad, base, ln)
        c.restoreState()

    @staticmethod
    def _wrap(text: str, font: str, fs: float, width: float) -> list[str]:
        out: list[str] = []
        for para in text.split("\n"):
            words = para.split(" ")
            cur = ""
            for wd in words:
                trial = wd if not cur else cur + " " + wd
                if stringWidth(trial, font, fs) <= width or not cur:
                    cur = trial
                    # palavra isolada maior que a largura: quebra por caractere
                    while stringWidth(cur, font, fs) > width and len(cur) > 1:
                        k = len(cur)
                        while k > 1 and stringWidth(cur[:k], font, fs) > width:
                            k -= 1
                        out.append(cur[:k])
                        cur = cur[k:]
                else:
                    out.append(cur)
                    cur = wd
            out.append(cur)
        return out

    # ---- seção
    def _value(self, ctl: Control, ctx: dict) -> str:
        if ctl.name in self.over:
            return self.over[ctl.name]
        if ctl.kind == "Label":
            return ctl.caption or ""
        if ctl.sum_type == 4:                       # número da página
            return str(self.page)
        if ctl.datafield:
            key = ctl.datafield.lower()
            if ctl.sum_type == 3 and ctl.sum_group and ctx.get("groups"):
                g = ctx["groups"].get(ctl.sum_group.replace("GroupHeader", ""))
                if g is not None:
                    s, e = g
                    pre = self._prefix_sums(key)
                    return format_value(pre[e + 1] - pre[s], ctl.fmt)
            row = ctx.get("row")
            return format_value(row.get(key) if row else None, ctl.fmt)
        return ctl.text or ""

    def _draw_section(self, sec: Section, y_top_tw: int, ctx: dict):
        c = self.c
        for ctl in sec.controls:
            if ctl.kind == "Line":
                c.setStrokeColorRGB(0, 0, 0)
                c.setLineWidth(0.5)
                c.setDash()
                X = lambda v: (self.lm + v) * TW
                Y = lambda v: (PAGE_H_TW - (y_top_tw + v)) * TW
                c.line(X(ctl.x1), Y(ctl.y1), X(ctl.x2), Y(ctl.y2))
                continue
            x = (self.lm + ctl.l) * TW
            yt = (PAGE_H_TW - (y_top_tw + ctl.t)) * TW
            w, h = ctl.w * TW, ctl.h * TW
            if ctl.kind == "Image":
                alt = self.logos.get(ctl.name)
                if alt is not None:
                    # logo diferente do gravado no RPX (ex.: ANAX): mantém proporção, ancorado à esquerda
                    bw = max(w, LOGO_ALT_MAX_W_TW * TW)
                    k = min(bw / alt.width, h / alt.height)
                    iw, ih = alt.width * k, alt.height * k
                    c.drawImage(ImageReader(alt), x, yt - h + (h - ih) / 2, iw, ih)
                elif ctl.image is not None:
                    c.drawImage(ImageReader(ctl.image), x, yt - h, w, h)
                continue
            self._draw_box(ctl, x, yt, w, h)
            self._draw_text(ctl, self._value(ctl, ctx), x, yt, w, h)

    # ---- fluxo de páginas
    def _new_page(self, last=False):
        if self.page:
            self._finish_page()
            self.c.showPage()
        self.page += 1
        self.c.saveState()
        self.c.translate(self.tx, self.ty)
        self.c.scale(self.scale, self.scale)
        self.y = self.tm
        if self.page_header:
            self._draw_section(self.page_header, self.y, {})
            self.y += self.page_header.height
        self.frame_top = self.y
        # cabeçalhos de grupo repetidos (ex.: títulos das colunas)
        for gh in self.printed_headers:
            if gh.repeat:
                self._draw_section(gh, self.y, self._hdr_ctx.get(gh.name, {}))
                self.y += gh.height

    def _frame(self):
        """Fecha a tabela em todas as páginas: topo, base, esquerda e direita."""
        if self.y <= self.frame_top:
            return
        c = self.c
        xl, xr = (self.lm + self.body_l) * TW, (self.lm + self.body_r) * TW
        yt, yb = (PAGE_H_TW - self.frame_top) * TW, (PAGE_H_TW - self.y) * TW
        c.setStrokeColorRGB(0, 0, 0)
        c.setLineWidth(0.5)
        c.setDash()
        c.line(xl, yt, xr, yt)
        c.line(xl, yb, xr, yb)
        c.line(xl, yb, xl, yt)
        c.line(xr, yb, xr, yt)

    def _finish_page(self):
        self._frame()
        if self.page_footer:
            top = PAGE_H_TW - self.bm - self.page_footer.height
            self._draw_section(self.page_footer, top, {})
        self.c.restoreState()

    def _put(self, sec: Section, ctx: dict):
        if not sec.visible or sec.height <= 0 and not sec.controls:
            return
        if self.y + sec.height > self.body_limit:
            self._new_page()
        self._draw_section(sec, self.y, ctx)
        self.y += sec.height

    # ---- execução
    def render(self) -> bytes:
        groups = self.group_headers
        n = len(groups)
        self._hdr_ctx: dict[str, dict] = {}
        self._new_page()
        if not self.rows:
            self._finish_page()
            self.c.save()
            return self.buf.getvalue()

        keys = [g.datafield.lower() for g in groups]
        cur_start: list[int] = [0] * n          # índice inicial de cada grupo aberto
        last = [None] * n
        opened = False

        def close_from(level: int, end_idx: int):
            """fecha grupos do mais interno até `level` (inclusive)"""
            for k in range(n - 1, level - 1, -1):
                num = groups[k].name.replace("GroupHeader", "")
                ft = self.group_footers.get(num)
                if ft is not None:
                    ctx = {"row": self.rows[end_idx],
                           "groups": {groups[j].name.replace("GroupHeader", ""): (cur_start[j], end_idx)
                                      for j in range(n)}}
                    self._put(ft, ctx)
                if groups[k] in self.printed_headers:
                    self.printed_headers.remove(groups[k])

        for i, row in enumerate(self.rows):
            vals = [row.get(k) for k in keys]
            brk = n  # nível mais externo que mudou
            if not opened:
                brk = 0
            else:
                for k in range(n):
                    if vals[k] != last[k]:
                        brk = k
                        break
            if opened and brk < n:
                close_from(brk, i - 1)
            if brk < n:
                for k in range(brk, n):
                    cur_start[k] = i
                    sec = groups[k]
                    ctx = {"row": row, "groups": {}}
                    self._hdr_ctx[sec.name] = ctx
                    self._put(sec, ctx)
                    if sec.visible:
                        self.printed_headers.append(sec)
                opened = True
            last = vals
            if self.detail is not None and self.detail.visible:
                self._put(self.detail, {"row": row, "groups": {}})
        close_from(0, len(self.rows) - 1)
        self._finish_page()
        self.c.save()
        return self.buf.getvalue()


def render_pdf(rpx_path: str, rows: list[dict], *, overrides: dict[str, str] | None = None,
               title: str = "Relatório", margin_mm: float = PAGE_MARGIN_MM,
               logos: dict[str, Image.Image] | None = None) -> bytes:
    layout = load_layout(rpx_path)
    return _Renderer(layout, rows, overrides or {}, title, margin_mm, logos).render()


def header_overrides(user: str, now: dt.datetime | None = None) -> dict[str, str]:
    """Campos de cabeçalho que o UAU preenche em tempo de execução."""
    now = now or dt.datetime.now()
    return {
        "LabelData": data_extenso(now),
        "LabelUsuario": user,
        "LabelHorario": now.strftime("%H:%M:%S"),
    }
