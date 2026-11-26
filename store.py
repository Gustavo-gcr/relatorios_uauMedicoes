"""Listas de empresas/obras (uma por grupo: LCM e ANAX), salvas em JSON.
Item: {"empresa": "1", "obra": "*" (= todas as obras) ou código, "desc_emp", "desc_obr", "ativo"}"""
import json
import re
from pathlib import Path

import config
from listas_padrao import PADRAO

DATA = Path(__file__).parent / "data"
ALL = "*"


class StoreError(Exception):
    pass


def _gist():
    tok, gid = config.get("GITHUB_TOKEN"), config.get("GIST_ID")
    return (tok, gid) if tok and gid else None


def status() -> str:
    return "gist" if _gist() else "local"


def _headers(tok):
    return {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def _name(grupo: str) -> str:
    return f"lista_{grupo.lower()}.json"


def padrao(grupo: str) -> list[dict]:
    return [{"empresa": str(e), "obra": ALL, "desc_emp": "", "desc_obr": "", "ativo": True}
            for e in PADRAO.get(grupo, [])]


def load(grupo: str) -> list[dict]:
    """Lê a lista salva. Só semeia a lista padrão se o arquivo AINDA NÃO existe;
    se a leitura falhar, levanta erro (nunca sobrescreve a lista salva)."""
    g = _gist()
    if g:
        import requests
        try:
            r = requests.get(f"https://api.github.com/gists/{g[1]}", headers=_headers(g[0]), timeout=20)
            r.raise_for_status()
            f = r.json().get("files", {}).get(_name(grupo))
            if f is None:
                items = padrao(grupo)
                save(grupo, items)
                return items
            content = f.get("content")
            if f.get("truncated") or content is None:
                content = requests.get(f["raw_url"], headers=_headers(g[0]), timeout=20).text
            return json.loads(content)
        except StoreError:
            raise
        except Exception as e:  # noqa
            raise StoreError(f"Não foi possível ler a lista salva no GitHub Gist: {e}") from e
    f = DATA / _name(grupo)
    if not f.exists():
        items = padrao(grupo)
        save(grupo, items)
        return items
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:  # noqa
        raise StoreError(f"Arquivo da lista corrompido: {e}") from e


def _sortkey(x):
    return (int(x["empresa"]) if str(x["empresa"]).isdigit() else 10**9, str(x["empresa"]),
            "" if x["obra"] == ALL else str(x["obra"]))


def save(grupo: str, items: list[dict]) -> None:
    payload = json.dumps(sorted(items, key=_sortkey), ensure_ascii=False, indent=2)
    g = _gist()
    if g:
        import requests
        try:
            r = requests.patch(f"https://api.github.com/gists/{g[1]}", headers=_headers(g[0]), timeout=20,
                               json={"files": {_name(grupo): {"content": payload}}})
            r.raise_for_status()
        except Exception as e:  # noqa
            raise StoreError(f"Não foi possível salvar no GitHub Gist: {e}") from e
        return
    DATA.mkdir(exist_ok=True)
    tmp = DATA / (_name(grupo) + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(DATA / _name(grupo))


def key(it: dict) -> tuple:
    return (str(it["empresa"]), str(it["obra"]))


def add(items: list[dict], new: list[dict]) -> list[dict]:
    have = {key(i) for i in items}
    for n in new:
        k = (str(n["empresa"]), str(n.get("obra", ALL)))
        if k in have:
            continue
        # empresa inteira já na lista cobre as obras dela
        if (k[0], ALL) in have and k[1] != ALL:
            continue
        if k[1] == ALL:                      # empresa inteira substitui obras avulsas dela
            items[:] = [i for i in items if str(i["empresa"]) != k[0]]
        items.append({"empresa": k[0], "obra": k[1], "desc_emp": n.get("desc_emp", ""),
                      "desc_obr": n.get("desc_obr", ""), "ativo": True})
        have = {key(i) for i in items}
    return items


def parse_pairs(text: str) -> list[dict]:
    """'123' = empresa inteira · '1/001' = obra específica (linha, vírgula ou ;)."""
    out = []
    for tok in re.split(r"[\n,;]+", text):
        tok = tok.strip()
        m = re.match(r"^(\d+)\s*[/\-\s]\s*(\S+)$", tok)
        if m:
            out.append({"empresa": m.group(1), "obra": m.group(2)})
        elif tok.isdigit():
            out.append({"empresa": tok, "obra": ALL})
    return out
