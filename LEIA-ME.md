# Medições a Receber – publicação no Streamlit Cloud

Este pacote NÃO contém senhas nem consultas SQL. Elas vão em **Secrets** (arquivo `secrets.toml` enviado à parte).

## 1) Criar o armazenamento das listas (uma vez)
1. GitHub → Settings → Developer settings → *Personal access tokens (classic)* → **Generate new token**, marque só **gist**. Copie o token.
2. https://gist.github.com → crie um gist **secreto** com um arquivo qualquer (ex.: `leia-me.txt`, conteúdo `listas`).
   Copie o **ID** (o código no fim da URL do gist).
3. No `secrets.toml`, preencha `GITHUB_TOKEN`, `GIST_ID` e `APP_PASSWORD`.
   Cada alteração nas listas é gravada nesse gist e permanece para sempre.

## 2) Publicar
1. Crie um repositório **privado** no GitHub e envie o conteúdo desta pasta (sem `secrets.toml`).
2. share.streamlit.io → New app → escolha o repositório, arquivo `app.py`.
   Em *Advanced settings* → Python 3.12 e cole o `secrets.toml` inteiro em **Secrets**.
3. Deploy.

## Plano B (se o campo Secrets recusar o tamanho)
Remova o bloco `[sql]` do secrets e, no mesmo gist, crie 4 arquivos com o texto de cada consulta:
`sql_r153.sql`, `sql_r155.sql`, `sql_r275.sql`, `sql_r276.sql`. O app lê de lá automaticamente.

## Observações
- O servidor SQL do UAU precisa aceitar conexões vindas do Streamlit Cloud (firewall).
- Para rodar na sua máquina, salve o mesmo `secrets.toml` em `.streamlit/secrets.toml`
  e use: `python -m streamlit run app.py --server.port 8510`.
