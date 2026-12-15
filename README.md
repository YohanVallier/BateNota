<a id="top"></a>
<div align="center">

# 📒 BateNota

### NF-e Reconciliation Engine · Motor de Conciliação de NF-e

<p>
  <a href="#english"><kbd>🇺🇸 English Version</kbd></a>
  &nbsp;&nbsp;
  <a href="#portugues"><kbd>🇧🇷 Versão em Português</kbd></a>
</p>

<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=20&duration=3200&pause=1000&color=A855F7&center=true&vCenter=true&width=760&lines=NF-e+reconciliation+without+real+taxpayer+data;Decimal-safe+money+matching+%28never+float%29;XXE-hardened+XML+%2B+SQLite+audit+%2B+FastAPI;Excel+%2B+HTML+reports+%2B+n8n+workflow" alt="Project Typing Banner" />

<p>
  <kbd>🧪 Modules 3.1–3.9 ready</kbd>
  &nbsp;
  <kbd>🐍 Python 3.12+ · tested on 3.14</kbd>
  &nbsp;
  <kbd>🔒 LGPD-aware · synthetic samples</kbd>
  &nbsp;
  <kbd>📄 MIT License</kbd>
</p>

<p>
  <img src="https://skillicons.dev/icons?i=py,fastapi,sqlite,linux,bash,git,github&theme=dark" alt="Tech Stack" />
</p>

<p>
  <kbd>Pydantic v2</kbd>
  &nbsp;<kbd>uvicorn</kbd>
  &nbsp;<kbd>httpx</kbd>
  &nbsp;<kbd>lxml</kbd>
  &nbsp;<kbd>pandas</kbd>
  &nbsp;<kbd>openpyxl</kbd>
  &nbsp;<kbd>Jinja2</kbd>
  &nbsp;<kbd>pytest</kbd>
  &nbsp;<kbd>python-dotenv</kbd>
  &nbsp;<kbd>n8n</kbd>
</p>

</div>

---

<a id="english"></a>

## 🇺🇸 English Documentation

> **Reconcile Brazilian NF-e XML against finance spreadsheets locally — with Decimal precision, XXE-safe parsing, SQLite audit, and offline Excel/HTML reports.**

BateNota is a Python workspace for **tax document reconciliation** aimed at accounting/BPO demos and portfolio work. The runnable application lives under [`batenota/`](batenota/). It loads **synthetic** NF-e (model 55) XMLs and a finance CSV/XLSX, classifies each item into one of four statuses, persists processed access keys in SQLite, emits local Excel/HTML reports, exposes a local **FastAPI** HTTP API (`GET /health`, `POST /conciliar`), and ships an importable **n8n** workflow (`batenota/n8n/batenota-workflow.json`).

<p align="center">
  <a href="#en-overview"><kbd>Overview</kbd></a>
  ·
  <a href="#en-features"><kbd>Features</kbd></a>
  ·
  <a href="#en-stack"><kbd>Stack</kbd></a>
  ·
  <a href="#en-architecture"><kbd>Architecture</kbd></a>
  ·
  <a href="#en-install"><kbd>Install</kbd></a>
  ·
  <a href="#en-usage"><kbd>Usage</kbd></a>
  ·
  <a href="#en-testing"><kbd>Testing</kbd></a>
  ·
  <a href="#en-security"><kbd>Security</kbd></a>
  ·
  <a href="#en-roadmap"><kbd>Roadmap</kbd></a>
  ·
  <a href="#en-license"><kbd>License</kbd></a>
</p>

---

<a id="en-overview"></a>
### 🎯 Overview

<table>
<tr>
<td width="50%" valign="top">

<h4>Problem solved</h4>

<ul>
  <li>Manual matching of NF-e XML vs. payable ledgers is slow and error-prone.</li>
  <li>Binary floats corrupt cent precision in Brazilian reais.</li>
  <li>Untrusted XML can carry XXE payloads.</li>
  <li>Real fiscal files must not leak into Git (LGPD / tax secrecy).</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Audience</h4>

<ul>
  <li>Accounting / BPO portfolio demos with <strong>100% synthetic</strong> data.</li>
  <li>Developers learning layered Python with AI assistance (see <code>MISSION.md</code>).</li>
  <li>Operators who need local Excel + HTML outputs and an n8n-ready KPI payload.</li>
</ul>

</td>
</tr>
</table>

> [!NOTE]
> Application code, tests, `.env.example`, and sample data generators are under **`batenota/`**. Root folders such as `lessons/`, `learning-records/`, and `assets/` support the learning mission around this lab — they are not part of the runtime pipeline.

---

<a id="en-features"></a>
### ✨ Key Features

<table>
<tr>
<td width="33%" valign="top">

<h4>Typed domain</h4>

<ul>
  <li><code>NotaFiscal</code>, <code>LancamentoFinanceiro</code>, <code>ItemConciliado</code>, <code>ResumoLote</code> (Pydantic v2, frozen).</li>
  <li>Shared normalizers for CNPJ, access key, dates, and money.</li>
  <li>Four statuses: <code>CONCILIADA</code>, <code>DIVERGENCIA_VALOR</code>, <code>DUPLICADA_OU_INVALIDA</code>, <code>SEM_CORRESPONDENCIA</code>.</li>
</ul>

</td>
<td width="33%" valign="top">

<h4>Safe I/O</h4>

<ul>
  <li>XXE-hardened <code>lxml</code> parser (<code>resolve_entities=False</code>, <code>no_network=True</code>, DOCTYPE/ENTITY reject).</li>
  <li>Finance CSV/XLSX via pandas with <strong>all columns as text</strong> (no float / no CNPJ zero-stripping).</li>
  <li>SQLite audit of executions + processed keys (money stored as TEXT).</li>
</ul>

</td>
<td width="33%" valign="top">

<h4>Outputs</h4>

<ul>
  <li>Excel: 3 sheets (summary / pending / matched) with formula-injection guard.</li>
  <li>Self-contained HTML report (Jinja2 autoescape, print CSS).</li>
  <li><code>ResumoLote.to_payload_n8n()</code> minimal LGPD-aware alert dicts.</li>
</ul>

</td>
</tr>
</table>

<details>
<summary><strong>Reconciliation precedence (ConciliadorService)</strong></summary>

1. Map each `ErroLeituraXml` → `DUPLICADA_OU_INVALIDA` / `XML_INVALIDO`.
2. Look up access keys already in SQLite history.
3. Walk valid notes deterministically; detect historical or in-batch duplicates (do not consume finance rows).
4. Match remaining notes 1:1 — priority by `chave_acesso`, then `chave_composta` `(cnpj, numero, serie)`; compare `Decimal` vs. tolerance.
5. Leftover finance rows → `SEM_CORRESPONDENCIA` / `APENAS_FINANCEIRO`.
6. Build `ResumoLote` and optionally `registrar_execucao`.

</details>

---

<a id="en-stack"></a>
### 🧰 Technology Stack

| Layer | Technology | Role in BateNota |
| --- | --- | --- |
| Language | Python 3.12+ (also exercised on 3.14) | Runtime |
| Config | `python-dotenv` + `src/config.py` | `.env` load, Decimal tolerance, dirs |
| Models | Pydantic v2 | Immutable validated contracts |
| XML | `lxml` | Secure NF-e parse |
| Spreadsheets | `pandas` + `openpyxl` | Finance read / Excel write |
| Templates | Jinja2 | HTML report |
| Persistence | `sqlite3` (stdlib) | Execution + key history |
| HTTP API | `FastAPI` + `uvicorn` | Local REST surface (`GET /health`, `POST /conciliar`) |
| Automation | `n8n` (`batenota-workflow.json`) | Batch trigger, Google Sheets pendencies, Telegram alerts |
| Dependencies | `requirements.txt` + `requirements.lock.txt` | Compatible ranges + pinned `pip freeze` lockfile (33 packages) |
| Tests | `pytest` + `httpx` | Parsers, conciliator, reporters, FastAPI `TestClient` |

---

<a id="en-architecture"></a>
### 🏗️ Architecture & Flows

```mermaid
flowchart LR
  subgraph Inputs["Inputs"]
    XML["NF-e XML (model 55)"]
    FIN["financeiro.csv / .xlsx"]
  end
  subgraph Parsers["Parsers"]
    XP["NFeXmlParser"]
    FP["FinanceiroParser"]
  end
  subgraph Core["Core"]
    CS["ConciliadorService"]
    MD["Pydantic models"]
    DB[("SqliteRepository")]
  end
  subgraph Outputs["Outputs"]
    XLSX["ExcelReporter"]
    HTML["HtmlReporter"]
    API["FastAPI /conciliar"]
    N8N["n8n (Sheets + Telegram)"]
  end
  XML --> XP --> CS
  FIN --> FP --> CS
  CS --> MD
  CS --> DB
  CS --> XLSX
  CS --> HTML
  CS --> API
  API --> N8N
```

```mermaid
flowchart TD
  A["Load XMLs + finance sheet"] --> B{"XML valid?"}
  B -->|"No"| C["DUPLICADA_OU_INVALIDA / XML_INVALIDO"]
  B -->|"Yes"| D{"Key in SQLite or batch?"}
  D -->|"Yes"| E["DUPLICADA_OU_INVALIDA"]
  D -->|"No"| F{"Match finance by key or composite?"}
  F -->|"No"| G["SEM_CORRESPONDENCIA / APENAS_XML"]
  F -->|"Yes"| H{"abs(delta) <= TOLERANCIA_VALOR?"}
  H -->|"Yes"| I["CONCILIADA"]
  H -->|"No"| J["DIVERGENCIA_VALOR"]
  K["Unmatched finance rows"] --> L["SEM_CORRESPONDENCIA / APENAS_FINANCEIRO"]
  I --> M["ResumoLote + optional persist + reports"]
  J --> M
  E --> M
  C --> M
  G --> M
  L --> M
```

<details>
<summary><strong>API &amp; n8n orchestration sequence</strong></summary>

```mermaid
sequenceDiagram
  participant Trig as n8n Trigger (Manual / Schedule)
  participant API as FastAPI (src/main.py)
  participant Core as ConciliadorService + SQLite
  participant Out as Excel / HTML + Notifications
  Trig->>API: POST /conciliar (lote, gerar_relatorios, persistir)
  alt Valid batch and path
    API->>Core: Run matching and optional SQLite persist
    API->>Out: Generate optional .xlsx / .html reports
    API-->>Trig: 200 OK (ResumoLote.to_payload_n8n)
    Trig->>Out: Telegram summary + Google Sheets Pendencias (if > 0)
  else Connection or HTTP error (400 / 404 / 422 / 500)
    API-->>Trig: Error response (no host paths leaked)
    Trig->>Out: Telegram technical failure alert
  end
```

</details>

<details>
<summary><strong>Repository layout (application under <code>batenota/</code>)</strong></summary>

```text
BateNota/
├── LICENSE                   # MIT License (2026 Yohan Vallier)
├── README.md                 # This file
├── MISSION.md / NOTES.md / RESOURCES.md
├── assets/                   # Learning UI helpers (not runtime)
├── lessons/                  # Study lessons (not runtime)
├── learning-records/         # Learning notes (not runtime)
├── reference/                # Folder map reference (not runtime)
└── batenota/                 # Application root
    ├── .env.example
    ├── .gitignore
    ├── requirements.txt
    ├── requirements.lock.txt # Pinned pip freeze lockfile (33 packages)
    ├── scripts/gerar_dados_sinteticos.py
    ├── data/
    │   ├── sample/           # Synthetic XML + financeiro.csv
    │   ├── input/            # Local client drops (.gitkeep)
    │   └── output/           # Generated reports (gitignored)
    ├── src/
    │   ├── config.py
    │   ├── main.py           # FastAPI app (GET /health, POST /conciliar)
    │   ├── models/           # nfe, financeiro, resultado
    │   ├── parsers/          # nfe_xml_parser, financeiro_parser
    │   ├── storage/          # sqlite_repo
    │   ├── services/         # conciliador
    │   └── reporters/        # excel + html + templates
    ├── tests/                # test_nfe_parser, test_conciliador, test_reporters, test_api
    └── n8n/
        └── batenota-workflow.json  # Importable n8n workflow (Sheets + Telegram)
```

</details>

---

<a id="en-install"></a>
### 🚀 Prerequisites, Installation & Configuration

> [!IMPORTANT]
> Prefer **Python 3.12** as documented in `requirements.txt`. On Python **3.14**, `lxml` installs via the `>=6,<7` marker (no cp314 wheel for 5.x). Create the venv from **`batenota/`**. Use `requirements.lock.txt` (33 pinned packages from `pip freeze`) for exact reproducible installs.

<table>
<tr>
<td width="50%" valign="top">

<h4>Setup</h4>

```bash
cd batenota
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
# Or install exact pinned versions:
# pip install -r requirements.lock.txt
cp .env.example .env
```

</td>
<td width="50%" valign="top">

<h4>Synthetic sample (optional)</h4>

```bash
# From batenota/ with venv active
python3 -m scripts.gerar_dados_sinteticos
# Writes data/sample/xmls/*.xml + data/sample/financeiro.csv
```

</td>
</tr>
</table>

<details>
<summary><strong>Environment variables (<code>.env.example</code>)</strong></summary>

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` | Runtime label |
| `LOG_LEVEL` | `INFO` | `DEBUG`…`CRITICAL` |
| `DATA_SAMPLE_DIR` | `data/sample` | Demo inputs |
| `DATA_INPUT_DIR` | `data/input` | Local intake (gitignored contents) |
| `DATA_OUTPUT_DIR` | `data/output` | Report output |
| `SQLITE_DB_PATH` | `data/historico.db` | Audit DB path |
| `TOLERANCIA_VALOR` | `0.00` | Money tolerance as `Decimal` (never float) |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Local FastAPI server bind host and port (`src/main.py`) |

> [!WARNING]
> Never commit `.env`, `*.db`, or client files under `data/input/` / `data/output/`. They are listed in `batenota/.gitignore`.

</details>

---

<a id="en-usage"></a>
### 💻 Usage, Commands & Examples

<details>
<summary><strong>Run reconciliation on <code>data/sample/</code> and print n8n payload</strong></summary>

```bash
cd batenota
source .venv/bin/activate
python3 -c '
import json
from pathlib import Path
from src.services import ConciliadorService
from src.storage import SqliteRepository

with SqliteRepository(":memory:") as repo:
    resumo = ConciliadorService(repo=repo).processar_diretorio(
        "sample_demo", Path("data/sample")
    )
    print(json.dumps(resumo.to_payload_n8n(), indent=2, ensure_ascii=False))
'
```

On the bundled synthetic batch with tolerance `0.00`, expected KPIs are: **20** items → **13** matched, **2** value gaps, **3** duplicate/invalid, **2** unmatched (**7** pendencies).

</details>

<details>
<summary><strong>Generate Excel + HTML into <code>data/output/</code></strong></summary>

```bash
python3 -c '
from pathlib import Path
from src.services import ConciliadorService
from src.storage import SqliteRepository
from src.reporters import ExcelReporter, HtmlReporter

with SqliteRepository(":memory:") as repo:
    resumo = ConciliadorService(repo=repo).processar_diretorio(
        "sample_demo", Path("data/sample")
    )
    print(ExcelReporter().gerar(resumo))
    print(HtmlReporter().gerar(resumo))
'
```

Filenames look like `batenota_<lote>_<YYYYMMDD_HHMMSS>.xlsx|.html`. Batch names are sanitized to `[A-Za-z0-9_-]` before path join.

</details>

<details>
<summary><strong>Run local FastAPI API (<code>GET /health</code>, <code>POST /conciliar</code>)</strong></summary>

Start the ASGI server from **`batenota/`** with the virtual environment active:

```bash
cd batenota
source .venv/bin/activate
uvicorn src.main:app --host 127.0.0.1 --port 8000
# Alternative module entrypoint (uses API_HOST / API_PORT from .env):
# python3 -m src.main
```

Test the endpoints locally:

```bash
curl -s http://127.0.0.1:8000/health
curl -s -X POST http://127.0.0.1:8000/conciliar \
  -H "Content-Type: application/json" \
  -d '{"lote": "sample", "gerar_relatorios": true, "persistir": true}'
```

**API Contract (`batenota/src/main.py`)**:

- **`GET /health`** → HTTP `200`: returns `{"status": "ok", "service": "batenota", "env": "<APP_ENV>", "timestamp": "<UTC ISO-8601>"}`.
- **`POST /conciliar`** (`ConciliarRequest` JSON body):
  - `lote` (`string`, required, min length `1`, pattern `^[A-Za-z0-9_-]+$`): `"sample"` resolves to `DATA_SAMPLE_DIR`; any other valid name resolves strictly under `DATA_INPUT_DIR/<lote>`. Path traversal (`../`, slashes, empty/whitespace) and symlinks escaping `DATA_INPUT_DIR` are rejected (`400`/`422`); missing folders or missing finance sheets return `404` without leaking host paths.
  - `gerar_relatorios` (`boolean`, default `true`): generates Excel and HTML reports inside `DATA_OUTPUT_DIR`.
  - `persistir` (`boolean`, default `true`): records execution and processed access keys in `SQLITE_DB_PATH`.
- **Response (`200`, `ResumoLote.to_payload_n8n()`)**:
  - `lote`, `executado_em` (UTC ISO-8601 string)
  - `kpis`: `total_itens`, `total_conciliadas`, `total_divergencia_valor`, `total_duplicadas_ou_invalidas`, `total_sem_correspondencia`, plus `valor_total_xml`, `valor_total_financeiro`, `valor_total_conciliado` (serialized as `Decimal` strings)
  - `arquivos_gerados`: `caminho_excel`, `caminho_html` (`null` when `gerar_relatorios: false`)
  - `pendencias`: LGPD-minimized alert items (`status`, `origem`, `numero_nf`, `fornecedor`, `arquivo_xml`, `id_lancamento`, `valor_xml`, `valor_financeiro`, `diferenca_valor`, `motivo`) — omitting `chave_acesso` and `cnpj_emitente`.

</details>

<details>
<summary><strong>Import &amp; configure the n8n workflow (<code>batenota/n8n/batenota-workflow.json</code>)</strong></summary>

1. Start the local FastAPI API (`uvicorn src.main:app --host 127.0.0.1 --port 8000`).
2. In n8n, go to **Workflows → Import from File** and select `batenota/n8n/batenota-workflow.json` (`BateNota — Conciliação Fiscal NF-e`).
3. Replace the shipped placeholders before enabling the workflow:
   - `SEU_SPREADSHEET_ID_AQUI` in node **Registrar Pendências (Google Sheets)** (target sheet tab name: `Pendencias`).
   - `SEU_CHAT_ID_AQUI` in nodes **Telegram — Resumo Gerencial** and **Alerta de Falha Técnica**.
   - Bind n8n credentials for **Google Sheets (Configurar)** (`googleSheetsOAuth2Api`) and **Telegram Bot (Configurar)** (`telegramApi`).
4. Review node **Definir Lote** defaults (`lote: "sample"`, `gerar_relatorios: true`, `persistir: true`, `api_base_url: "http://127.0.0.1:8000"`). If n8n runs in Docker while FastAPI runs on the host, point `api_base_url` to your host-accessible URL (e.g., `http://host.docker.internal:8000`).
5. Run via **Manual Trigger** (or enable **Schedule Trigger**, preconfigured weekly on Friday at `17:00`). On success, KPIs go to Telegram and any pendencies are exploded into **Google Sheets**; on HTTP/connection failure, **Alerta de Falha Técnica** notifies Telegram.

</details>

<details>
<summary><strong>Public Python entry points</strong></summary>

| Module | Exports |
| --- | --- |
| `src.main` | `app`, `ConciliarRequest`, `health`, `conciliar`, `get_settings`, `get_output_dir`, `get_repo` |
| `src.models` | `NotaFiscal`, `ErroLeituraXml`, `LancamentoFinanceiro`, `StatusConciliacao`, `ItemConciliado`, `ResumoLote` |
| `src.parsers` | `NFeXmlParser`, `FinanceiroParser`, `parse_financeiro` |
| `src.storage` | `SqliteRepository` |
| `src.services` | `ConciliadorService` |
| `src.reporters` | `ExcelReporter`, `HtmlReporter` |

</details>

---

<a id="en-testing"></a>
### 🧪 Testing & Quality

```bash
cd batenota
.venv/bin/pytest -v
```

| Suite | File | Tests | Focus |
| --- | --- | --- | --- |
| Parsers | `tests/test_nfe_parser.py` | 8 | Valid NF-e, truncated XML, missing `vNF` / non-55, XXE block, sample dir counts, finance CSV/XLSX |
| Conciliator | `tests/test_conciliador.py` | 15 | Full sample KPIs, cent tolerance, historical duplicates, composite key, both unmatched sides |
| Reporters | `tests/test_reporters.py` | 6 | 3 Excel sheets, formula injection, HTML totals/XSS, path traversal on batch name |
| FastAPI API | `tests/test_api.py` | 14 | `/health`, `/conciliar` on `sample` & `input/`, flags, LGPD payload checks, 404/400/422 path-traversal & symlink escape, historical duplicates |

> [!TIP]
> Reporter and API tests isolate I/O with pytest `tmp_path`, `SqliteRepository(":memory:")`, and `app.dependency_overrides[get_settings]` so they never dirty `data/output/` or `data/historico.db`. Verified suite output (Python 3.14.4, pytest 8.4.2): **43 passed, 1 warning** (1 `StarletteDeprecationWarning` from `fastapi.testclient`).

---

<a id="en-security"></a>
### 🛡️ Security & Limitations

<table>
<tr>
<td width="50%" valign="top">

<h4>Security controls present</h4>

<ul>
  <li>XML parser: no network, no entity resolve, DOCTYPE/ENTITY rejected.</li>
  <li>Money: <code>Decimal</code> only — raw <code>float</code> rejected at model boundaries.</li>
  <li>SQL: parameterized queries only in <code>SqliteRepository</code>.</li>
  <li>Excel: formula-injection prefix for dangerous leading characters.</li>
  <li>HTML: Jinja2 <code>select_autoescape</code>; XSS covered in tests.</li>
  <li>Outputs: sanitized batch names; <code>data/output/*</code> gitignored.</li>
  <li>FastAPI API: strict <code>lote</code> regex, <code>DATA_INPUT_DIR</code> boundary &amp; symlink-escape checks, no host-path leaks in errors, LGPD-minimized JSON.</li>
  <li>Samples: fictitious CNPJs / keys only (LGPD-friendly demos).</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Limitations (honest)</h4>

<ul>
  <li>Local FastAPI binds to <code>127.0.0.1</code> without built-in authentication (add auth/TLS before exposing beyond localhost).</li>
  <li>Shipped n8n workflow contains credential/ID placeholders (<code>SEU_SPREADSHEET_ID_AQUI</code>, <code>SEU_CHAT_ID_AQUI</code>) to configure in n8n.</li>
  <li>No CI workflow files in this repository at the time of writing.</li>
  <li>Not a SEFAZ-authorized validator — synthetic / demo schemas only.</li>
  <li>Report screenshots are not stored under <code>assets/</code> (generated locally).</li>
</ul>

</td>
</tr>
</table>

---

<a id="en-roadmap"></a>
### 🗺️ Roadmap

<table>
<tr>
<td width="50%" valign="top">

<h4>Done (modules 3.1–3.9)</h4>

<ul>
  <li>Config + logging + synthetic generator</li>
  <li>Typed models + secure parsers</li>
  <li>SQLite audit repository</li>
  <li>Conciliation engine + tests</li>
  <li>Excel + HTML reporters</li>
  <li>Local FastAPI API (<code>GET /health</code>, <code>POST /conciliar</code>) + API tests</li>
  <li>n8n workflow JSON (<code>batenota/n8n/batenota-workflow.json</code>)</li>
  <li>Pinned lockfile (<code>requirements.lock.txt</code>) + MIT <code>LICENSE</code></li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Next</h4>

<ul>
  <li>CI workflow for automated <code>pytest</code> and JSON checks</li>
  <li>Optional Docker / Compose setup pairing API and n8n</li>
  <li>Optional auth middleware if API is exposed beyond localhost</li>
  <li>Optional sample report screenshots in <code>assets/</code></li>
</ul>

</td>
</tr>
</table>

---

<a id="en-license"></a>
### 📄 License

Licensed under the **MIT License** — see [`LICENSE`](LICENSE) (Copyright &copy; 2026 Yohan Vallier).

<div align="center">

[⬆️ Back to top](#top) · [🇧🇷 Ir para a versão em Português](#portugues)

</div>

---

<a id="portugues"></a>

## 🇧🇷 Documentação em Português

> **Concilie XML de NF-e com planilhas financeiras localmente — com precisão Decimal, parser anti-XXE, auditoria SQLite e relatórios Excel/HTML offline.**

O BateNota é um workspace Python de **conciliação fiscal** para demos de escritório/BPO e portfólio. A aplicação executável fica em [`batenota/`](batenota/). Ele lê XMLs **sintéticos** de NF-e (modelo 55) e CSV/XLSX financeiro, classifica cada item em um de quatro status, grava chaves processadas no SQLite, gera relatórios locais em Excel/HTML, expõe uma API HTTP local em **FastAPI** (`GET /health`, `POST /conciliar`) e inclui um workflow **n8n** pronto para importação (`batenota/n8n/batenota-workflow.json`).

<p align="center">
  <a href="#pt-overview"><kbd>Visão Geral</kbd></a>
  ·
  <a href="#pt-features"><kbd>Funcionalidades</kbd></a>
  ·
  <a href="#pt-stack"><kbd>Stack</kbd></a>
  ·
  <a href="#pt-architecture"><kbd>Arquitetura</kbd></a>
  ·
  <a href="#pt-install"><kbd>Instalação</kbd></a>
  ·
  <a href="#pt-usage"><kbd>Uso</kbd></a>
  ·
  <a href="#pt-testing"><kbd>Testes</kbd></a>
  ·
  <a href="#pt-security"><kbd>Segurança</kbd></a>
  ·
  <a href="#pt-roadmap"><kbd>Roadmap</kbd></a>
  ·
  <a href="#pt-license"><kbd>Licença</kbd></a>
</p>

---

<a id="pt-overview"></a>
### 🎯 Visão Geral

<table>
<tr>
<td width="50%" valign="top">

<h4>Problema resolvido</h4>

<ul>
  <li>Cruzar XML de NF-e com contas a pagar na mão é lento e falho.</li>
  <li><code>float</code> binário corrompe centavos em reais.</li>
  <li>XML não confiável pode carregar XXE.</li>
  <li>Arquivos fiscais reais não podem vazar no Git (LGPD / sigilo).</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Público-alvo</h4>

<ul>
  <li>Demos de contabilidade/BPO com dados <strong>100% sintéticos</strong>.</li>
  <li>Quem aprende Python em camadas com apoio de IA (ver <code>MISSION.md</code>).</li>
  <li>Operação local com Excel + HTML e payload de KPIs para n8n.</li>
</ul>

</td>
</tr>
</table>

> [!NOTE]
> Código, testes, `.env.example` e gerador de amostra ficam em **`batenota/`**. Pastas da raiz como `lessons/`, `learning-records/` e `assets/` apoiam a missão de aprendizado — não entram no pipeline de execução.

---

<a id="pt-features"></a>
### ✨ Principais Funcionalidades

<table>
<tr>
<td width="33%" valign="top">

<h4>Domínio tipado</h4>

<ul>
  <li><code>NotaFiscal</code>, <code>LancamentoFinanceiro</code>, <code>ItemConciliado</code>, <code>ResumoLote</code> (Pydantic v2, imutáveis).</li>
  <li>Normalizadores compartilhados de CNPJ, chave, data e dinheiro.</li>
  <li>Quatro status: <code>CONCILIADA</code>, <code>DIVERGENCIA_VALOR</code>, <code>DUPLICADA_OU_INVALIDA</code>, <code>SEM_CORRESPONDENCIA</code>.</li>
</ul>

</td>
<td width="33%" valign="top">

<h4>I/O seguro</h4>

<ul>
  <li>Parser <code>lxml</code> anti-XXE (<code>resolve_entities=False</code>, <code>no_network=True</code>, rejeita DOCTYPE/ENTITY).</li>
  <li>CSV/XLSX financeiro via pandas com <strong>todas as colunas em texto</strong>.</li>
  <li>Auditoria SQLite de execuções + chaves (valores monetários em TEXT).</li>
</ul>

</td>
<td width="33%" valign="top">

<h4>Saídas</h4>

<ul>
  <li>Excel: 3 abas (resumo / pendências / conciliadas) com proteção contra fórmula.</li>
  <li>HTML autocontido (Jinja2 com autoescape e CSS de impressão).</li>
  <li><code>ResumoLote.to_payload_n8n()</code> com alertas mínimos (LGPD).</li>
</ul>

</td>
</tr>
</table>

<details>
<summary><strong>Precedência da conciliação (ConciliadorService)</strong></summary>

1. Cada `ErroLeituraXml` → `DUPLICADA_OU_INVALIDA` / `XML_INVALIDO`.
2. Consulta chaves já existentes no histórico SQLite.
3. Percorre notas válidas de forma determinística; detecta duplicata histórica ou no lote (não consome lançamento).
4. Casa notas restantes 1:1 — prioridade por `chave_acesso`, depois `chave_composta` `(cnpj, numero, serie)`; compara `Decimal` com a tolerância.
5. Lançamentos sobrando → `SEM_CORRESPONDENCIA` / `APENAS_FINANCEIRO`.
6. Monta `ResumoLote` e, se pedido, `registrar_execucao`.

</details>

---

<a id="pt-stack"></a>
### 🧰 Stack Tecnológica

| Camada | Tecnologia | Papel no BateNota |
| --- | --- | --- |
| Linguagem | Python 3.12+ (também exercitado em 3.14) | Runtime |
| Configuração | `python-dotenv` + `src/config.py` | `.env`, tolerância Decimal, pastas |
| Modelos | Pydantic v2 | Contratos imutáveis validados |
| XML | `lxml` | Parse seguro de NF-e |
| Planilhas | `pandas` + `openpyxl` | Leitura financeira / escrita Excel |
| Templates | Jinja2 | Relatório HTML |
| Persistência | `sqlite3` (stdlib) | Histórico de execução e chaves |
| API HTTP | `FastAPI` + `uvicorn` | Superfície REST local (`GET /health`, `POST /conciliar`) |
| Automação | `n8n` (`batenota-workflow.json`) | Gatilho de lote, Google Sheets de pendências e alertas no Telegram |
| Dependências | `requirements.txt` + `requirements.lock.txt` | Faixas compatíveis + lockfile de versões fixadas via `pip freeze` (33 pacotes) |
| Testes | `pytest` + `httpx` | Parsers, conciliador, reporters e `TestClient` da API |

---

<a id="pt-architecture"></a>
### 🏗️ Arquitetura e Fluxos

```mermaid
flowchart LR
  subgraph Entradas["Entradas"]
    XML["XML NF-e (modelo 55)"]
    FIN["financeiro.csv / .xlsx"]
  end
  subgraph Parsers["Parsers"]
    XP["NFeXmlParser"]
    FP["FinanceiroParser"]
  end
  subgraph Nucleo["Núcleo"]
    CS["ConciliadorService"]
    MD["Modelos Pydantic"]
    DB[("SqliteRepository")]
  end
  subgraph Saidas["Saídas"]
    XLSX["ExcelReporter"]
    HTML["HtmlReporter"]
    API["FastAPI /conciliar"]
    N8N["n8n (Sheets + Telegram)"]
  end
  XML --> XP --> CS
  FIN --> FP --> CS
  CS --> MD
  CS --> DB
  CS --> XLSX
  CS --> HTML
  CS --> API
  API --> N8N
```

```mermaid
flowchart TD
  A["Carrega XMLs + planilha financeira"] --> B{"XML válido?"}
  B -->|"Não"| C["DUPLICADA_OU_INVALIDA / XML_INVALIDO"]
  B -->|"Sim"| D{"Chave no SQLite ou no lote?"}
  D -->|"Sim"| E["DUPLICADA_OU_INVALIDA"]
  D -->|"Não"| F{"Casa financeiro por chave ou composta?"}
  F -->|"Não"| G["SEM_CORRESPONDENCIA / APENAS_XML"]
  F -->|"Sim"| H{"abs(diferença) <= TOLERANCIA_VALOR?"}
  H -->|"Sim"| I["CONCILIADA"]
  H -->|"Não"| J["DIVERGENCIA_VALOR"]
  K["Lançamentos sem XML"] --> L["SEM_CORRESPONDENCIA / APENAS_FINANCEIRO"]
  I --> M["ResumoLote + persistência opcional + relatórios"]
  J --> M
  E --> M
  C --> M
  G --> M
  L --> M
```

<details>
<summary><strong>Sequência de orquestração API e n8n</strong></summary>

```mermaid
sequenceDiagram
  participant Trig as Gatilho n8n (Manual / Agenda)
  participant API as FastAPI (src/main.py)
  participant Core as ConciliadorService + SQLite
  participant Out as Excel / HTML + Notificações
  Trig->>API: POST /conciliar (lote, gerar_relatorios, persistir)
  alt Lote e caminho válidos
    API->>Core: Executa conciliação e gravação opcional no SQLite
    API->>Out: Gera relatórios .xlsx / .html opcionais
    API-->>Trig: 200 OK (ResumoLote.to_payload_n8n)
    Trig->>Out: Resumo no Telegram + Google Sheets Pendencias (se > 0)
  else Falha de conexão ou erro HTTP (400 / 404 / 422 / 500)
    API-->>Trig: Resposta de erro (sem vazar caminhos do host)
    Trig->>Out: Alerta de falha técnica no Telegram
  end
```

</details>

<details>
<summary><strong>Estrutura do repositório (aplicação em <code>batenota/</code>)</strong></summary>

```text
BateNota/
├── LICENSE                   # Licença MIT (2026 Yohan Vallier)
├── README.md                 # Este arquivo
├── MISSION.md / NOTES.md / RESOURCES.md
├── assets/                   # Apoio ao aprendizado (fora do runtime)
├── lessons/                  # Lições de estudo (fora do runtime)
├── learning-records/         # Registros de aprendizado (fora do runtime)
├── reference/                # Guia de mapa de pastas (fora do runtime)
└── batenota/                 # Raiz da aplicação
    ├── .env.example
    ├── .gitignore
    ├── requirements.txt
    ├── requirements.lock.txt # Lockfile exato via pip freeze (33 pacotes)
    ├── scripts/gerar_dados_sinteticos.py
    ├── data/
    │   ├── sample/           # XML sintético + financeiro.csv
    │   ├── input/            # Entrada local (.gitkeep)
    │   └── output/           # Relatórios gerados (ignorado pelo Git)
    ├── src/
    │   ├── config.py
    │   ├── main.py           # App FastAPI (GET /health, POST /conciliar)
    │   ├── models/           # nfe, financeiro, resultado
    │   ├── parsers/          # nfe_xml_parser, financeiro_parser
    │   ├── storage/          # sqlite_repo
    │   ├── services/         # conciliador
    │   └── reporters/        # excel + html + templates
    ├── tests/                # test_nfe_parser, test_conciliador, test_reporters, test_api
    └── n8n/
        └── batenota-workflow.json  # Workflow n8n importável (Sheets + Telegram)
```

</details>

---

<a id="pt-install"></a>
### 🚀 Pré-requisitos, Instalação e Configuração

> [!IMPORTANT]
> Prefira **Python 3.12**, como documentado em `requirements.txt`. Em Python **3.14**, o `lxml` entra pela faixa `>=6,<7` (não há wheel cp314 da série 5.x). Crie o venv a partir de **`batenota/`**. Use `requirements.lock.txt` (33 pacotes fixados via `pip freeze`) quando precisar de instalação reproduzível exata.

<table>
<tr>
<td width="50%" valign="top">

<h4>Instalação</h4>

```bash
cd batenota
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
# Ou instale as versões exatas fixadas:
# pip install -r requirements.lock.txt
cp .env.example .env
```

</td>
<td width="50%" valign="top">

<h4>Amostra sintética (opcional)</h4>

```bash
# Em batenota/ com o venv ativo
python3 -m scripts.gerar_dados_sinteticos
# Gera data/sample/xmls/*.xml + data/sample/financeiro.csv
```

</td>
</tr>
</table>

<details>
<summary><strong>Variáveis de ambiente (<code>.env.example</code>)</strong></summary>

| Variável | Padrão | Função |
| --- | --- | --- |
| `APP_ENV` | `development` | Rótulo do ambiente |
| `LOG_LEVEL` | `INFO` | `DEBUG`…`CRITICAL` |
| `DATA_SAMPLE_DIR` | `data/sample` | Entradas de demo |
| `DATA_INPUT_DIR` | `data/input` | Entrada local (conteúdo ignorado pelo Git) |
| `DATA_OUTPUT_DIR` | `data/output` | Saída de relatórios |
| `SQLITE_DB_PATH` | `data/historico.db` | Caminho do banco de auditoria |
| `TOLERANCIA_VALOR` | `0.00` | Tolerância monetária em `Decimal` (nunca float) |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Host e porta do servidor FastAPI local (`src/main.py`) |

> [!WARNING]
> Nunca versione `.env`, `*.db` ou arquivos de cliente em `data/input/` / `data/output/`. Eles estão no `batenota/.gitignore`.

</details>

---

<a id="pt-usage"></a>
### 💻 Uso, Comandos e Exemplos

<details>
<summary><strong>Conciliar <code>data/sample/</code> e imprimir payload n8n</strong></summary>

```bash
cd batenota
source .venv/bin/activate
python3 -c '
import json
from pathlib import Path
from src.services import ConciliadorService
from src.storage import SqliteRepository

with SqliteRepository(":memory:") as repo:
    resumo = ConciliadorService(repo=repo).processar_diretorio(
        "sample_demo", Path("data/sample")
    )
    print(json.dumps(resumo.to_payload_n8n(), indent=2, ensure_ascii=False))
'
```

No lote sintético com tolerância `0.00`, os KPIs esperados são: **20** itens → **13** conciliadas, **2** divergências, **3** duplicadas/inválidas, **2** sem correspondência (**7** pendências).

</details>

<details>
<summary><strong>Gerar Excel + HTML em <code>data/output/</code></strong></summary>

```bash
python3 -c '
from pathlib import Path
from src.services import ConciliadorService
from src.storage import SqliteRepository
from src.reporters import ExcelReporter, HtmlReporter

with SqliteRepository(":memory:") as repo:
    resumo = ConciliadorService(repo=repo).processar_diretorio(
        "sample_demo", Path("data/sample")
    )
    print(ExcelReporter().gerar(resumo))
    print(HtmlReporter().gerar(resumo))
'
```

Os nomes ficam no formato `batenota_<lote>_<YYYYMMDD_HHMMSS>.xlsx|.html`. O lote é sanitizado para `[A-Za-z0-9_-]` antes de montar o caminho.

</details>

<details>
<summary><strong>Rodar a API FastAPI local (<code>GET /health</code>, <code>POST /conciliar</code>)</strong></summary>

Suba o servidor ASGI a partir de **`batenota/`** com o ambiente virtual ativo:

```bash
cd batenota
source .venv/bin/activate
uvicorn src.main:app --host 127.0.0.1 --port 8000
# Alternativa pelo módulo (lê API_HOST / API_PORT do .env):
# python3 -m src.main
```

Teste os endpoints localmente:

```bash
curl -s http://127.0.0.1:8000/health
curl -s -X POST http://127.0.0.1:8000/conciliar \
  -H "Content-Type: application/json" \
  -d '{"lote": "sample", "gerar_relatorios": true, "persistir": true}'
```

**Contrato da API (`batenota/src/main.py`)**:

- **`GET /health`** → HTTP `200`: retorna `{"status": "ok", "service": "batenota", "env": "<APP_ENV>", "timestamp": "<UTC ISO-8601>"}`.
- **`POST /conciliar`** (corpo JSON `ConciliarRequest`):
  - `lote` (`string`, obrigatório, tamanho mínimo `1`, padrão `^[A-Za-z0-9_-]+$`): `"sample"` aponta para `DATA_SAMPLE_DIR`; qualquer outro identificador válido aponta estritamente para `DATA_INPUT_DIR/<lote>`. Path traversal (`../`, barras, vazio/espaços) e symlinks apontando para fora de `DATA_INPUT_DIR` são bloqueados (`400`/`422`); pasta ou planilha ausente retorna `404` sem vazar caminhos do host.
  - `gerar_relatorios` (`boolean`, padrão `true`): gera relatórios Excel e HTML em `DATA_OUTPUT_DIR`.
  - `persistir` (`boolean`, padrão `true`): grava execução e chaves processadas em `SQLITE_DB_PATH`.
- **Resposta (`200`, `ResumoLote.to_payload_n8n()`)**:
  - `lote`, `executado_em` (timestamp UTC ISO-8601)
  - `kpis`: `total_itens`, `total_conciliadas`, `total_divergencia_valor`, `total_duplicadas_ou_invalidas`, `total_sem_correspondencia`, além de `valor_total_xml`, `valor_total_financeiro`, `valor_total_conciliado` (serializados como strings `Decimal`)
  - `arquivos_gerados`: `caminho_excel`, `caminho_html` (`null` quando `gerar_relatorios: false`)
  - `pendencias`: lista de alertas enxutos pela LGPD (`status`, `origem`, `numero_nf`, `fornecedor`, `arquivo_xml`, `id_lancamento`, `valor_xml`, `valor_financeiro`, `diferenca_valor`, `motivo`) — omitindo `chave_acesso` e `cnpj_emitente`.

</details>

<details>
<summary><strong>Importar e configurar o workflow n8n (<code>batenota/n8n/batenota-workflow.json</code>)</strong></summary>

1. Mantenha a API FastAPI local em execução (`uvicorn src.main:app --host 127.0.0.1 --port 8000`).
2. No n8n, acesse **Workflows → Import from File** e selecione `batenota/n8n/batenota-workflow.json` (`BateNota — Conciliação Fiscal NF-e`).
3. Substitua os placeholders antes de ativar o fluxo:
   - `SEU_SPREADSHEET_ID_AQUI` no nó **Registrar Pendências (Google Sheets)** (nome da aba esperada: `Pendencias`).
   - `SEU_CHAT_ID_AQUI` nos nós **Telegram — Resumo Gerencial** e **Alerta de Falha Técnica**.
   - Configure no n8n as credenciais **Google Sheets (Configurar)** (`googleSheetsOAuth2Api`) e **Telegram Bot (Configurar)** (`telegramApi`).
4. Revise os padrões do nó **Definir Lote** (`lote: "sample"`, `gerar_relatorios: true`, `persistir: true`, `api_base_url: "http://127.0.0.1:8000"`). Se o n8n rodar em Docker com a API no host, ajuste `api_base_url` para o endereço acessível do host (ex.: `http://host.docker.internal:8000`).
5. Dispare pelo **Manual Trigger** (ou ative o **Schedule Trigger**, pré-configurado para toda sexta-feira às `17:00`). No sucesso, o resumo vai para o Telegram e eventuais pendências são explodidas no **Google Sheets**; em falha HTTP/conexão, **Alerta de Falha Técnica** avisa no Telegram.

</details>

<details>
<summary><strong>Pontos de entrada Python públicos</strong></summary>

| Módulo | Exportações |
| --- | --- |
| `src.main` | `app`, `ConciliarRequest`, `health`, `conciliar`, `get_settings`, `get_output_dir`, `get_repo` |
| `src.models` | `NotaFiscal`, `ErroLeituraXml`, `LancamentoFinanceiro`, `StatusConciliacao`, `ItemConciliado`, `ResumoLote` |
| `src.parsers` | `NFeXmlParser`, `FinanceiroParser`, `parse_financeiro` |
| `src.storage` | `SqliteRepository` |
| `src.services` | `ConciliadorService` |
| `src.reporters` | `ExcelReporter`, `HtmlReporter` |

</details>

---

<a id="pt-testing"></a>
### 🧪 Testes e Qualidade

```bash
cd batenota
.venv/bin/pytest -v
```

| Suíte | Arquivo | Testes | Foco |
| --- | --- | --- | --- |
| Parsers | `tests/test_nfe_parser.py` | 8 | NF-e válida, XML truncado, sem `vNF` / não-55, XXE, contagens da amostra, CSV/XLSX financeiro |
| Conciliador | `tests/test_conciliador.py` | 15 | KPIs da amostra, tolerância de centavos, duplicata histórica, chave composta, ambos os lados sem match |
| Reporters | `tests/test_reporters.py` | 6 | 3 abas Excel, injeção de fórmula, HTML/XSS, path traversal no nome do lote |
| API FastAPI | `tests/test_api.py` | 14 | `/health`, `/conciliar` em `sample` e `input/`, flags, validação LGPD, 404/400/422 path traversal e symlink externo, duplicidade histórica |

> [!TIP]
> Os testes de reporters e da API isolam I/O com `tmp_path`, `SqliteRepository(":memory:")` e `app.dependency_overrides[get_settings]` para não sujar `data/output/` nem `data/historico.db`. Resultado verificado (Python 3.14.4, pytest 8.4.2): **43 testes aprovados, 1 aviso** (1 `StarletteDeprecationWarning` em `fastapi.testclient`).

---

<a id="pt-security"></a>
### 🛡️ Segurança e Limitações

<table>
<tr>
<td width="50%" valign="top">

<h4>Controles presentes</h4>

<ul>
  <li>Parser XML: sem rede, sem entidades, rejeita DOCTYPE/ENTITY.</li>
  <li>Dinheiro: só <code>Decimal</code> — <code>float</code> cru barrado nos modelos.</li>
  <li>SQL: apenas queries parametrizadas no <code>SqliteRepository</code>.</li>
  <li>Excel: prefixo contra injeção de fórmula.</li>
  <li>HTML: autoescape Jinja2; XSS coberto nos testes.</li>
  <li>Saídas: lote sanitizado; <code>data/output/*</code> no <code>.gitignore</code>.</li>
  <li>API FastAPI: regex estrita em <code>lote</code>, checagem de fronteira em <code>DATA_INPUT_DIR</code> e bloqueio de symlink externo, sem vazamento de caminhos em erros, JSON enxuto pela LGPD.</li>
  <li>Amostras: CNPJs/chaves fictícios (demo alinhada à LGPD).</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Limitações (honestas)</h4>

<ul>
  <li>FastAPI local escuta em <code>127.0.0.1</code> sem autenticação embutida (adicione auth/TLS antes de expor além do localhost).</li>
  <li>Workflow n8n inclui placeholders (<code>SEU_SPREADSHEET_ID_AQUI</code>, <code>SEU_CHAT_ID_AQUI</code>) e credenciais em branco para configurar no n8n.</li>
  <li>Sem workflows de CI versionados neste momento.</li>
  <li>Não é validador autorizado SEFAZ — schemas sintéticos/demo.</li>
  <li>Capturas dos relatórios não estão em <code>assets/</code> (geração local).</li>
</ul>

</td>
</tr>
</table>

---

<a id="pt-roadmap"></a>
### 🗺️ Roadmap

<table>
<tr>
<td width="50%" valign="top">

<h4>Feito (módulos 3.1–3.9)</h4>

<ul>
  <li>Config + logging + gerador sintético</li>
  <li>Modelos tipados + parsers seguros</li>
  <li>Repositório SQLite de auditoria</li>
  <li>Motor de conciliação + testes</li>
  <li>Relatórios Excel + HTML</li>
  <li>API FastAPI local (<code>GET /health</code>, <code>POST /conciliar</code>) + testes de API</li>
  <li>Workflow n8n em JSON (<code>batenota/n8n/batenota-workflow.json</code>)</li>
  <li>Lockfile fixado (<code>requirements.lock.txt</code>) + <code>LICENSE</code> MIT</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Próximo</h4>

<ul>
  <li>Workflow de CI para <code>pytest</code> e validação JSON automatizados</li>
  <li>Setup opcional em Docker / Compose integrando API e n8n</li>
  <li>Middleware opcional de autenticação caso a API saia do localhost</li>
  <li>Capturas opcionais dos relatórios em <code>assets/</code></li>
</ul>

</td>
</tr>
</table>

---

<a id="pt-license"></a>
### 📄 Licença

Licenciado sob a **Licença MIT** — veja [`LICENSE`](LICENSE) (Copyright &copy; 2026 Yohan Vallier).

<div align="center">

[⬆️ Voltar ao topo](#top) · [🇺🇸 Switch to English](#english)

</div>
