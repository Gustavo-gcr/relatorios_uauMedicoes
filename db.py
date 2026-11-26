"""Acesso ao SQL Server (UAU) e execução dos SQLs dos relatórios."""
import re
import datetime as dt
from pathlib import Path

import config

SQL_DIR = Path(__file__).parent / "sql"
_FORMATS = ["{emp}/{obra}", "{emp};{obra}", "{emp}-{obra}", "{emp}.{obra}", "{emp} {obra}", "{emp}|{obra}"]
_detected: str | None = None


def _backend() -> str:
    b = config.get("DB_BACKEND", "auto").lower()
    if b in ("pyodbc", "pymssql"):
        return b
    try:
        import pyodbc
        if config.db_settings()["driver"] in pyodbc.drivers():
            return "pyodbc"
    except Exception:
        pass
    return "pymssql"          # não precisa de driver ODBC (funciona no Streamlit Cloud)


def connect():
    s = config.db_settings()
    if _backend() == "pyodbc":
        import pyodbc
        cs = (f"DRIVER={{{s['driver']}}};SERVER={s['server']};DATABASE={s['database']};"
              f"UID={s['user']};PWD={s['pwd']};TrustServerCertificate=yes;Encrypt=yes;")
        return pyodbc.connect(cs, timeout=15)
    import pymssql
    return pymssql.connect(server=s["server"], user=s["user"], password=s["pwd"],
                           database=s["database"], login_timeout=15, timeout=0, charset="UTF-8")


def run(cur, sql: str, *params):
    """execute() com parâmetros '?' para os dois drivers."""
    if not params:
        return cur.execute(sql)
    if _backend() == "pymssql":
        return cur.execute(sql.replace("?", "%s"), params)
    return cur.execute(sql, *params)


def _rows(cur) -> list[dict]:
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_connection() -> tuple[bool, str]:
    try:
        with connect() as cn:
            cur = cn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
        return True, "Conectado ao UAU"
    except Exception as e:  # noqa
        return False, str(e)[:300]


# ------------------------------------------------------------------ SQL dos relatórios
def _literal(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def load_sql(rid: str) -> str:
    text = config.get_sql(rid)
    # remove apenas linhas inteiras comentadas; o restante do SQL fica intacto
    return "\n".join(l for l in text.split("\n") if not l.lstrip().startswith("--"))


def build_sql(rid: str, dataini: dt.date, empobr: str) -> str:
    if not re.fullmatch(r"[\w/;,.\- |]*", empobr):
        raise ValueError("Lista de empresa/obra contém caracteres inválidos")
    body = load_sql(rid)
    body = re.sub(r"<dataini>", "@dataini", body, flags=re.I)
    body = re.sub(r"<EmpresaObra>", "@EmpresaObra", body, flags=re.I)
    head = (f"SET NOCOUNT ON;\nDECLARE @dataini DATETIME = {_literal(dataini.strftime('%Y-%m-%dT00:00:00'))};\n"
            f"DECLARE @EmpresaObra VARCHAR(MAX) = {_literal(empobr)};\n")
    return head + body


def empobr_string(items: list[dict], fmt: str) -> str:
    return ",".join(fmt.format(emp=i["empresa"], obra=i["obra"]) for i in items)


def detect_format(sample: dict) -> str:
    """Descobre como Fn_ListEmpObr espera cada item (empresa/obra)."""
    global _detected
    fixed = config.get("EMPOBR_FORMAT")
    if fixed:
        return fixed
    if _detected:
        return _detected
    with connect() as cn:
        cur = cn.cursor()
        for f in _FORMATS:
            val = f.format(emp=sample["empresa"], obra=sample["obra"])
            try:
                cur.execute(f"SELECT COUNT(*) FROM Fn_ListEmpObr({_literal(val)}, ',')")
                n = cur.fetchone()[0]
                if n:
                    _detected = f
                    return f
            except Exception:
                continue
    _detected = _FORMATS[0]
    return _detected


def run_report(rid: str, dataini: dt.date, items: list[dict]) -> list[dict]:
    items = expand_items(items)
    if not items:
        return []
    fmt = detect_format(items[0])
    sql = build_sql(rid, dataini, empobr_string(items, fmt))
    with connect() as cn:
        cur = cn.cursor()
        cur.execute(sql)
        while cur.description is None and cur.nextset():
            pass
        return _rows(cur)


# ------------------------------------------------------------------ busca / expansão
def search_empresas(term: str, limit: int = 300) -> list[dict]:
    term = term.strip()
    if not term:
        return []
    sql = f"""
    SELECT TOP {int(limit)} e.Codigo_emp AS empresa, e.Desc_emp AS desc_emp,
           (SELECT COUNT(*) FROM OBRAS o WHERE o.empresa_obr = e.Codigo_emp) AS n_obras
    FROM EMPRESAS e
    WHERE CAST(e.Codigo_emp AS VARCHAR(20)) LIKE ? OR e.Desc_emp LIKE ?
    ORDER BY e.Codigo_emp"""
    with connect() as cn:
        cur = cn.cursor()
        run(cur, sql, term + "%", f"%{term}%")
        out = _rows(cur)
    return [{"empresa": str(r["empresa"]), "obra": "*", "desc_emp": (r["desc_emp"] or "").strip(),
             "desc_obr": "", "n_obras": r["n_obras"]} for r in out]


def search_obras(term: str, limit: int = 300) -> list[dict]:
    term = term.strip()
    if not term:
        return []
    like = f"%{term}%"
    sql = f"""
    SELECT TOP {int(limit)} e.Codigo_emp AS empresa, e.Desc_emp AS desc_emp,
           o.cod_obr AS obra, o.descr_obr AS desc_obr
    FROM EMPRESAS e
    INNER JOIN OBRAS o ON e.Codigo_emp = o.empresa_obr
    WHERE CAST(e.Codigo_emp AS VARCHAR(20)) LIKE ? OR e.Desc_emp LIKE ? OR o.descr_obr LIKE ?
       OR o.cod_obr LIKE ? OR CAST(e.Codigo_emp AS VARCHAR(20)) + '/' + o.cod_obr LIKE ?
    ORDER BY e.Codigo_emp, o.cod_obr"""
    with connect() as cn:
        cur = cn.cursor()
        run(cur, sql, term + "%", like, like, like, term + "%")
        out = _rows(cur)
    return [{"empresa": str(r["empresa"]), "obra": str(r["obra"]).strip(),
             "desc_emp": (r["desc_emp"] or "").strip(), "desc_obr": (r["desc_obr"] or "").strip()}
            for r in out]


def company_names(codes: list[str]) -> dict:
    """{codigo_empresa: descrição} para exibir nas listas."""
    codes = [str(c) for c in codes if str(c).isdigit()]
    res = {}
    if not codes:
        return res
    with connect() as cn:
        cur = cn.cursor()
        for i in range(0, len(codes), 500):
            part = ",".join(codes[i:i + 500])
            cur.execute(f"SELECT Codigo_emp, Desc_emp FROM EMPRESAS WHERE Codigo_emp IN ({part})")
            for c, d in cur.fetchall():
                res[str(c)] = (d or "").strip()
    return res


def expand_items(items: list[dict]) -> list[dict]:
    """Empresa inteira ('*') vira todas as obras dela; obras avulsas passam direto."""
    out = [{"empresa": str(i["empresa"]), "obra": str(i["obra"])} for i in items if i["obra"] != "*"]
    whole = [str(i["empresa"]) for i in items if i["obra"] == "*" and str(i["empresa"]).isdigit()]
    if whole:
        with connect() as cn:
            cur = cn.cursor()
            for k in range(0, len(whole), 500):
                part = ",".join(whole[k:k + 500])
                cur.execute(f"SELECT empresa_obr, cod_obr FROM OBRAS WHERE empresa_obr IN ({part})")
                out += [{"empresa": str(e), "obra": str(o).strip()} for e, o in cur.fetchall()]
    seen, uniq = set(), []
    for i in out:
        k = (i["empresa"], i["obra"])
        if k not in seen:
            seen.add(k)
            uniq.append(i)
    return uniq
