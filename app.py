import base64
import datetime as dt

import pandas as pd
import streamlit as st

import config
import db
import reports
import store
from listas_padrao import GRUPOS, REPORT_GROUP
from rpx_engine import MESES

st.set_page_config(page_title="Medições a Receber", page_icon="📄", layout="wide")

st.markdown("""
<style>
.block-container{padding-top:1.6rem;max-width:1500px}
h1{font-size:1.55rem!important;font-weight:650!important;margin-bottom:.1rem}
.sub{color:#6b7a74;font-size:.9rem;margin-bottom:1.2rem}
.card-t{font-size:.78rem;letter-spacing:.06em;text-transform:uppercase;color:#6b7a74;font-weight:600;margin-bottom:.4rem}
div[data-testid="stVerticalBlockBorderWrapper"]{border-radius:12px}
.stDownloadButton button,.stButton button{border-radius:8px}
</style>""", unsafe_allow_html=True)

# ------------------------------------------------------------------ acesso (opcional)
_pwd = config.get("APP_PASSWORD")
if _pwd and not st.session_state.get("auth_ok"):
    st.markdown("# Medições a Receber")
    _c, _ = st.columns([1, 2])
    with _c:
        _p = st.text_input("Senha de acesso", type="password")
        if _p:
            if _p == _pwd:
                st.session_state["auth_ok"] = True
                st.rerun()
            else:
                st.error("Senha incorreta.")
    st.stop()

# ------------------------------------------------------------------ estado
GR = list(GRUPOS)
for g in GR:
    if f"lista_{g}" not in st.session_state:
        try:
            st.session_state[f"lista_{g}"] = store.load(g)
        except store.StoreError as e:
            st.error(str(e))
            st.caption("Nada foi alterado na lista salva. Verifique GITHUB_TOKEN / GIST_ID nos Secrets e recarregue.")
            st.stop()
        st.session_state[f"ver_{g}"] = 0
if "results" not in st.session_state:
    st.session_state.results = {}


def persist(g):
    try:
        store.save(g, st.session_state[f"lista_{g}"])
    except store.StoreError as e:
        st.error(f"⚠ Alteração NÃO salva: {e}")
        st.stop()
    st.session_state[f"ver_{g}"] += 1      # força o editor a redesenhar com os dados novos


@st.cache_data(ttl=300, show_spinner=False)
def _search(term: str, modo: str):
    return db.search_empresas(term) if modo == "Empresas" else db.search_obras(term)


@st.cache_data(ttl=3600, show_spinner=False)
def _names(codes: tuple):
    try:
        return db.company_names(list(codes))
    except Exception:
        return {}


def live_input(label, key, placeholder):
    try:
        from st_keyup import st_keyup
        return st_keyup(label, key=key, placeholder=placeholder, debounce=250,
                        label_visibility="collapsed") or ""
    except Exception:
        return st.text_input(label, key=key, placeholder=placeholder, label_visibility="collapsed")


def n_ativos(g):
    return sum(1 for i in st.session_state[f"lista_{g}"] if i.get("ativo", True))


# ------------------------------------------------------------------ cabeçalho
st.markdown("# Medições a Receber")
st.markdown('<div class="sub">Gere os relatórios 153, 155, 275 e 276 com o mesmo layout do UAU.</div>',
            unsafe_allow_html=True)

col_f, col_l = st.columns([1.35, 1.25], gap="large")

# ------------------------------------------------------------------ FILTROS
with col_f:
    with st.container(border=True):
        st.markdown('<div class="card-t">Relatórios</div>', unsafe_allow_html=True)
        sel = st.pills("Relatórios", list(reports.REPORTS), selection_mode="multi",
                       default=["275"], label_visibility="collapsed")
        st.caption("Selecione um, vários ou todos.  ·  " + "  ·  ".join(
            f"{'/'.join(v['relatorios'])} → lista {g}" for g, v in GRUPOS.items()))
        b1, b2 = st.columns(2)
        today = dt.date.today()
        mes = b1.selectbox("Mês de referência", range(1, 13), index=today.month - 1,
                           format_func=lambda m: MESES[m - 1].capitalize())
        ano = b2.number_input("Ano", 2015, 2100, today.year, step=1)
        usuario = st.text_input("Usuário (impresso no cabeçalho)", value="LOUZI")
        grupos_usados = sorted({REPORT_GROUP[r] for r in (sel or [])})
        vazios = [g for g in grupos_usados if n_ativos(g) == 0]
        gerar = st.button(f"Gerar relatório{'s' if len(sel or []) > 1 else ''}", type="primary",
                          width="stretch", disabled=not sel or bool(vazios))
        for g in vazios:
            st.warning(f"A lista {g} está sem empresas marcadas.")

# ------------------------------------------------------------------ LISTAS
def _match(term, emp, obra, desc):
    t = term.lower()
    return (emp.startswith(t) or t in desc.lower() or obra.lower().startswith(t)
            or f"{emp}/{obra}".lower().startswith(t))


with col_l:
    with st.container(border=True):
        top = st.columns([1, 0.14])
        top[0].markdown('<div class="card-t">Empresas e obras</div>', unsafe_allow_html=True)
        g = st.segmented_control(
            "Lista", GR, default=GR[0], label_visibility="collapsed",
            format_func=lambda x: f"{x} · {'/'.join(GRUPOS[x]['relatorios'])}  ({n_ativos(x)})") or GR[0]
        lista: list[dict] = st.session_state[f"lista_{g}"]

        # ---- gerenciar (importar / restaurar) escondido num botão discreto
        with top[1].popover("⚙", help="Importar, restaurar, limpar"):
            txt = st.text_area("Colar lista", height=90, placeholder="187\n510\n1/001", key=f"imp_{g}",
                               help="123 = empresa inteira · 1/001 = uma obra")
            if st.button("Importar", width="stretch", key=f"imp_b_{g}") and txt.strip():
                store.add(lista, store.parse_pairs(txt))
                persist(g)
                st.rerun()
            if st.button("Remover desmarcadas", width="stretch", key=f"rm_{g}"):
                st.session_state[f"lista_{g}"] = [i for i in lista if i.get("ativo", True)]
                persist(g)
                st.rerun()
            if st.button("Restaurar lista padrão", width="stretch", key=f"rs_{g}"):
                st.session_state[f"lista_{g}"] = store.padrao(g)
                persist(g)
                st.rerun()
            ok, msg = db.test_connection()
            (st.success if ok else st.error)(msg)
            if store.status() == "gist":
                st.caption("💾 Listas salvas no GitHub Gist (permanente).")
            else:
                st.warning("Listas em arquivo local (temporário na hospedagem). Configure GITHUB_TOKEN e GIST_ID.")

        # ---- pesquisa ao vivo
        term = live_input("Pesquisar", f"busca_{g}", "Pesquisar empresa ou obra (número ou nome)…").strip()
        com_obras = st.toggle("Buscar também por obra", key=f"obras_{g}")

        # ---- monta UMA tabela: itens da lista (filtrados) + resultados novos do UAU
        names = _names(tuple(i["empresa"] for i in lista if not i.get("desc_emp"))) if lista else {}

        def _desc(i):
            return (i.get("desc_emp") or names.get(i["empresa"], "")) + \
                   (f" · {i['desc_obr']}" if i.get("desc_obr") else "")

        rows = []
        for i in lista:
            d = _desc(i)
            if not term or _match(term, i["empresa"], "" if i["obra"] == "*" else i["obra"], d):
                rows.append({"item": i, "novo": False, "ativo": i.get("ativo", True), "desc": d})
        n_novos = 0
        if term:
            try:
                found = _search(term, "Obras" if com_obras else "Empresas")
            except Exception as e:  # noqa
                found = []
                st.error(f"Sem conexão com o banco: {str(e)[:120]}")
            have = {store.key(i) for i in lista}
            whole = {i["empresa"] for i in lista if i["obra"] == "*"}
            for f in found:
                if store.key(f) in have or f["empresa"] in whole:
                    continue
                d = f["desc_emp"] + (f" · {f['desc_obr']}" if f["desc_obr"] else "")
                if "n_obras" in f:
                    d += f"  ({f['n_obras']} obras)"
                rows.append({"item": f, "novo": True, "ativo": False, "desc": d})
                n_novos += 1

        # ---- barra de ações da tabela
        vis = len(rows)
        marc = sum(1 for r in rows if r["ativo"])
        info = st.columns([1.5, 1, 1])
        info[0].caption(f"{marc} de {vis} marcadas" + (f" · {n_novos} novas no UAU" if n_novos else "")
                        if term else f"{n_ativos(g)} de {len(lista)} marcadas")
        if info[1].button("Marcar todas", key=f"mt_{g}", width="stretch", disabled=not rows):
            store.add(lista, [r["item"] for r in rows if r["novo"]])
            for r in rows:
                r["item"]["ativo"] = True
            persist(g)
            st.rerun()
        if info[2].button("Limpar", key=f"lt_{g}", width="stretch", disabled=not rows):
            for r in rows:
                if not r["novo"]:
                    r["item"]["ativo"] = False
            persist(g)
            st.rerun()

        if rows:
            df = pd.DataFrame([{
                "✓": r["ativo"], "Emp.": r["item"]["empresa"],
                "Obra": "Todas" if r["item"]["obra"] == "*" else r["item"]["obra"],
                "Descrição": ("＋ " if r["novo"] else "") + r["desc"]} for r in rows])
            ed = st.data_editor(
                df, hide_index=True, width="stretch", height=380, disabled=["Emp.", "Obra", "Descrição"],
                key=f"ed_{g}_{st.session_state[f'ver_{g}']}_{term}_{com_obras}",
                column_config={"✓": st.column_config.CheckboxColumn("", width="small"),
                               "Emp.": st.column_config.TextColumn(width="small"),
                               "Obra": st.column_config.TextColumn(width="small")})
            novos, mudou = [], False
            for idx, flag in ed["✓"].items():
                r = rows[idx]
                if bool(flag) != r["ativo"]:
                    mudou = True
                    if r["novo"]:
                        novos.append(r["item"])
                    else:
                        r["item"]["ativo"] = bool(flag)
            if mudou:
                store.add(lista, novos)
                persist(g)
                st.rerun()
        elif term:
            st.caption("Nada encontrado.")
        else:
            st.info("Lista vazia. Pesquise acima para adicionar empresas.")

# ------------------------------------------------------------------ GERAÇÃO
if gerar:
    dataini = dt.date(int(ano), int(mes), 1)
    st.session_state.results = {}
    with st.status("Gerando relatórios…", expanded=True) as status:
        for rid in sel:
            grp = REPORT_GROUP[rid]
            ativos = [i for i in st.session_state[f"lista_{grp}"] if i.get("ativo", True)]
            st.write(f"Relatório {rid} · lista {grp}…")
            try:
                pdf, n = reports.generate(rid, dataini, ativos, usuario.strip().upper() or "USUARIO")
                st.session_state.results[rid] = {"pdf": pdf, "n": n, "ref": dataini}
            except Exception as e:  # noqa
                st.session_state.results[rid] = {"pdf": b"", "n": 0, "err": str(e)[:400], "ref": dataini}
        status.update(label="Concluído", state="complete", expanded=False)


# ------------------------------------------------------------------ PRÉVIA
def _iframe(pdf: bytes, height: str) -> str:
    b64 = base64.b64encode(pdf).decode()
    return (f'<iframe src="data:application/pdf;base64,{b64}#view=FitH&toolbar=1" '
            f'width="100%" style="height:{height};border:1px solid #dfe5e2;border-radius:10px"></iframe>')


@st.dialog("Pré-visualização", width="large")
def _full(rid: str, pdf: bytes):
    st.markdown(_iframe(pdf, "82vh"), unsafe_allow_html=True)


res = st.session_state.results
if res:
    st.divider()
    st.markdown('<div class="card-t">Prévia</div>', unsafe_allow_html=True)
    ok = {r: v for r, v in res.items() if v["pdf"]}
    tabs = st.tabs([f"Relatório {r}" for r in res])
    for tab, (rid, v) in zip(tabs, res.items()):
        with tab:
            if v.get("err"):
                st.error(f"Erro ao gerar: {v['err']}")
                continue
            if not v["pdf"]:
                st.warning("Nenhum dado para as obras e o mês selecionados.")
                continue
            ref = v["ref"]
            name = f"Relatorio_{rid}_{ref:%Y-%m}.pdf"
            a, b, _ = st.columns([1, 1, 3])
            a.download_button("⬇ Baixar PDF", v["pdf"], name, "application/pdf", key=f"dl_{rid}",
                              width="stretch")
            if b.button("⛶ Tela cheia", key=f"fs_{rid}", width="stretch"):
                _full(rid, v["pdf"])
            st.markdown(_iframe(v["pdf"], "720px"), unsafe_allow_html=True)
    if len(ok) > 1:
        merged = reports.merge([v["pdf"] for v in ok.values()])
        st.download_button("⬇ Baixar todos em um único PDF", merged,
                           f"Relatorios_{'_'.join(ok)}.pdf", "application/pdf")
