"""Configuração. Local: lê variáveis de ambiente / arquivo .env.
Na hospedagem (Streamlit Cloud): lê automaticamente de st.secrets, sem mudar o código."""
import os
from pathlib import Path

BASE = Path(__file__).parent


def _load_dotenv():
    f = BASE / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def get(key: str, default: str = "") -> str:
    try:
        import streamlit as st
        if key in st.secrets:          # produção
            return str(st.secrets[key])
    except Exception:
        pass
    return os.environ.get(key, default)


def db_settings() -> dict:
    return {
        "server": get("DB_SERVER"),
        "database": get("DB_DATABASE", "UAU"),
        "user": get("DB_USER"),
        "pwd": get("DB_PASSWORD"),
        "driver": get("DB_DRIVER", "ODBC Driver 17 for SQL Server"),
    }


def get_sql(rid: str) -> str:
    """SQL do relatório: Streamlit Secrets ([sql] r153 = ...) ou, local, arquivo sql/<rid>.sql."""
    try:
        import streamlit as st
        if "sql" in st.secrets and f"r{rid}" in st.secrets["sql"]:
            return str(st.secrets["sql"][f"r{rid}"])
    except Exception:
        pass
    # plano B: arquivo sql_r<rid>.sql dentro do mesmo Gist privado das listas
    tok, gid = get("GITHUB_TOKEN"), get("GIST_ID")
    if tok and gid:
        txt = _gist_sql(tok, gid, rid)
        if txt:
            return txt
    f = BASE / "sql" / f"{rid}.sql"
    if f.exists():
        return f.read_text(encoding="utf-8")
    raise FileNotFoundError(f"SQL do relatório {rid} não encontrado (configure [sql].r{rid} nos Secrets).")


def _gist_sql(tok: str, gid: str, rid: str) -> str:
    try:
        import requests
        r = requests.get(f"https://api.github.com/gists/{gid}", timeout=20,
                         headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
        r.raise_for_status()
        f = r.json().get("files", {}).get(f"sql_r{rid}.sql")
        if not f:
            return ""
        if f.get("truncated") or f.get("content") is None:
            return requests.get(f["raw_url"], timeout=20).text
        return f["content"]
    except Exception:
        return ""
