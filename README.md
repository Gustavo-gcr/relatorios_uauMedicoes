# Medições a Receber – Streamlit (UAU)

Gera os relatórios **153, 155, 275 e 276** com o layout exato dos `.rpx` do UAU.

## Rodar na sua máquina
1. Instale o *ODBC Driver 17 for SQL Server* (Windows: baixar da Microsoft).
2. `pip install -r requirements.txt`
3. Confira o `.env` (já preenchido com o acesso ao UAU).
4. `streamlit run app.py`

## Estrutura
- `rpx/` layouts originais (o PDF é desenhado lendo estes arquivos – para mudar o layout, troque o `.rpx`)
- `sql/` consultas originais (só o `<dataini>` e `<EmpresaObra>` viram parâmetros)
- `data/obras_selecionadas.json` lista de empresas/obras (salva sozinha)
- `.env` credenciais locais (não vai para o Git)

## Subir no Streamlit Cloud
Cadastre em *Secrets* as chaves `DB_SERVER, DB_DATABASE, DB_USER, DB_PASSWORD, DB_DRIVER`
(o código já lê `st.secrets` automaticamente). Adicione `packages.txt` com `unixodbc`
e instale o driver 17/18 conforme a documentação do Streamlit Cloud.
