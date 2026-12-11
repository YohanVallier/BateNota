<a id="top"></a>
<div align="center">

# 📒 BateNota

### NF-e Reconciliation Engine · Motor de Conciliação de NF-e

<p>
  <a href="#english"><kbd>🇺🇸 English Version</kbd></a>
  &nbsp;&nbsp;
  <a href="#portugues"><kbd>🇧🇷 Versão em Português</kbd></a>
</p>

<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=20&duration=3200&pause=1000&color=A855F7&center=true&vCenter=true&width=760&lines=NF-e+reconciliation+without+real+taxpayer+data;Decimal-safe+money+matching+%28never+float%29;XXE-hardened+XML+parsers+%2B+SQLite+audit;Excel+%2B+HTML+reports+ready+for+n8n" alt="Project Typing Banner" />

<p>
  <kbd>🧪 Modules 3.1–3.7 ready</kbd>
  &nbsp;
  <kbd>🐍 Python 3.12+ · tested on 3.14</kbd>
  &nbsp;
  <kbd>🔒 LGPD-aware · synthetic samples</kbd>
  &nbsp;
  <kbd>📄 License TBD</kbd>
</p>

<p>
  <img src="https://skillicons.dev/icons?i=py,sqlite,linux,bash,git,github&theme=dark" alt="Tech Stack" />
</p>

<p>
  <kbd>Pydantic v2</kbd>
  &nbsp;<kbd>lxml</kbd>
  &nbsp;<kbd>pandas</kbd>
  &nbsp;<kbd>openpyxl</kbd>
  &nbsp;<kbd>Jinja2</kbd>
  &nbsp;<kbd>pytest</kbd>
  &nbsp;<kbd>python-dotenv</kbd>
</p>

</div>

---

<a id="english"></a>

## 🇺🇸 English Documentation

> **Reconcile Brazilian NF-e XML against finance spreadsheets locally — with Decimal precision, XXE-safe parsing, SQLite audit, and offline Excel/HTML reports.**

BateNota is a Python workspace for **tax document reconciliation** aimed at accounting/BPO demos and portfolio work. The runnable application lives under [`batenota/`](batenota/). It loads **synthetic** NF-e (model 55) XMLs and a finance CSV/XLSX, classifies each item into one of four statuses, persists processed access keys in SQLite, and emits local reports plus a compact n8n-oriented JSON payload. FastAPI (`API_HOST` / `API_PORT`) is reserved for a future module and is **not** implemented yet.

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
| Tests | pytest | Parsers, conciliator, reporters |

---

<a id="en-architecture"></a>
### 🏗️ Architecture & Flows

```mermaid
flowchart LR
  subgraph Inputs
    XML[NF-e XML model 55]
    FIN[financeiro.csv / .xlsx]
  end
  subgraph Parsers
    XP[NFeXmlParser]
    FP[FinanceiroParser]
  end
  subgraph Core
    CS[ConciliadorService]
    MD[Pydantic models]
    DB[(SqliteRepository)]
  end
  subgraph Outputs
    XLSX[ExcelReporter]
    HTML[HtmlReporter]
    N8N[to_payload_n8n JSON]
  end
  XML --> XP --> CS
  FIN --> FP --> CS
  CS --> MD
  CS --> DB
  CS --> XLSX
  CS --> HTML
  CS --> N8N
```

```mermaid
flowchart TD
  A[Load XMLs + finance sheet] --> B{XML valid?}
  B -->|No| C[DUPLICADA_OU_INVALIDA / XML_INVALIDO]
  B -->|Yes| D{Key in SQLite or batch?}
  D -->|Yes| E[DUPLICADA_OU_INVALIDA]
  D -->|No| F{Match finance by key or composite?}
  F -->|No| G[SEM_CORRESPONDENCIA / APENAS_XML]
  F -->|Yes| H{abs delta <= TOLERANCIA_VALOR?}
  H -->|Yes| I[CONCILIADA]
  H -->|No| J[DIVERGENCIA_VALOR]
  K[Unmatched finance rows] --> L[SEM_CORRESPONDENCIA / APENAS_FINANCEIRO]
  I --> M[ResumoLote + optional persist + reports]
  J --> M
  E --> M
  C --> M
  G --> M
  L --> M
```

<details>
<summary><strong>Repository layout (application under <code>batenota/</code>)</strong></summary>

```text
BateNota/
├── README.md                 # This file
├── MISSION.md / NOTES.md / RESOURCES.md
├── assets/                   # Learning UI helpers (not runtime)
└── batenota/                 # Application root
    ├── .env.example
    ├── .gitignore
    ├── requirements.txt
    ├── scripts/gerar_dados_sinteticos.py
    ├── data/
    │   ├── sample/           # Synthetic XML + financeiro.csv
    │   ├── input/            # Local client drops (.gitkeep)
    │   └── output/           # Generated reports (gitignored)
    ├── src/
    │   ├── config.py
    │   ├── models/           # nfe, financeiro, resultado
    │   ├── parsers/          # nfe_xml_parser, financeiro_parser
    │   ├── storage/          # sqlite_repo
    │   ├── services/         # conciliador
    │   └── reporters/        # excel + html + templates
    ├── tests/
    └── n8n/                  # Reserved folder (empty for now)
```

</details>

---

<a id="en-install"></a>
### 🚀 Prerequisites, Installation & Configuration

> [!IMPORTANT]
> Prefer **Python 3.12** as documented in `requirements.txt`. On Python **3.14**, `lxml` installs via the `>=6,<7` marker (no cp314 wheel for 5.x). Create the venv from **`batenota/`**.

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
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Reserved for future FastAPI module |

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
<summary><strong>Public Python entry points</strong></summary>

| Module | Exports |
| --- | --- |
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
source .venv/bin/activate
pytest -v
```

| Suite | File | Focus |
| --- | --- | --- |
| Parsers | `tests/test_nfe_parser.py` | Valid NF-e, truncated XML, missing `vNF` / non-55, XXE block, sample dir counts, finance CSV |
| Conciliator | `tests/test_conciliador.py` | Full sample KPIs, cent tolerance, historical duplicates, composite key, both unmatched sides |
| Reporters | `tests/test_reporters.py` | 3 Excel sheets, formula injection, HTML totals/XSS, path traversal on batch name |

> [!TIP]
> Reporter tests use pytest `tmp_path` and `SqliteRepository(":memory:")` so they never dirty `data/output/` or `data/historico.db`. Current collected suite size: **29** tests.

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
  <li>Samples: fictitious CNPJs / keys only (LGPD-friendly demos).</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Limitations (honest)</h4>

<ul>
  <li>No FastAPI / HTTP API yet (<code>API_*</code> placeholders only).</li>
  <li>No CI workflow files in this repository at the time of writing.</li>
  <li>No <code>LICENSE</code> file committed yet.</li>
  <li>n8n folder exists but has no shipped workflow JSON.</li>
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

<h4>Done (modules 3.1–3.7)</h4>

<ul>
  <li>Config + logging + synthetic generator</li>
  <li>Typed models + secure parsers</li>
  <li>SQLite audit repository</li>
  <li>Conciliation engine + tests</li>
  <li>Excel + HTML reporters</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Next</h4>

<ul>
  <li>Module 3.8: local FastAPI surface using <code>API_HOST</code>/<code>API_PORT</code></li>
  <li>Optional n8n workflow artifacts under <code>batenota/n8n/</code></li>
  <li>Pin exact versions via <code>pip freeze &gt; requirements.lock.txt</code></li>
  <li>Choose and publish a license file</li>
</ul>

</td>
</tr>
</table>

---

<a id="en-license"></a>
### 📄 License

No `LICENSE` file is present in the repository yet. Treat the code as **all rights reserved** until the owner publishes terms.

<div align="center">

[⬆️ Back to top](#top) · [🇧🇷 Ir para a versão em Português](#portugues)

</div>

---

<a id="portugues"></a>

## 🇧🇷 Documentação em Português

> **Concilie XML de NF-e com planilhas financeiras localmente — com precisão Decimal, parser anti-XXE, auditoria SQLite e relatórios Excel/HTML offline.**

O BateNota é um workspace Python de **conciliação fiscal** para demos de escritório/BPO e portfólio. A aplicação executável fica em [`batenota/`](batenota/). Ele lê XMLs **sintéticos** de NF-e (modelo 55) e CSV/XLSX financeiro, classifica cada item em um de quatro status, grava chaves processadas no SQLite e gera relatórios locais mais um JSON enxuto orientado a n8n. FastAPI (`API_HOST` / `API_PORT`) está reservado para um módulo futuro e **ainda não** existe.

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
| Config | `python-dotenv` + `src/config.py` | `.env`, tolerância Decimal, pastas |
| Modelos | Pydantic v2 | Contratos imutáveis validados |
| XML | `lxml` | Parse seguro de NF-e |
| Planilhas | `pandas` + `openpyxl` | Leitura financeira / escrita Excel |
| Templates | Jinja2 | Relatório HTML |
| Persistência | `sqlite3` (stdlib) | Histórico de execução e chaves |
| Testes | pytest | Parsers, conciliador, reporters |

---

<a id="pt-architecture"></a>
### 🏗️ Arquitetura e Fluxos

```mermaid
flowchart LR
  subgraph Entradas
    XML[XML NF-e modelo 55]
    FIN[financeiro.csv / .xlsx]
  end
  subgraph Parsers
    XP[NFeXmlParser]
    FP[FinanceiroParser]
  end
  subgraph Nucleo
    CS[ConciliadorService]
    MD[Modelos Pydantic]
    DB[(SqliteRepository)]
  end
  subgraph Saidas
    XLSX[ExcelReporter]
    HTML[HtmlReporter]
    N8N[to_payload_n8n JSON]
  end
  XML --> XP --> CS
  FIN --> FP --> CS
  CS --> MD
  CS --> DB
  CS --> XLSX
  CS --> HTML
  CS --> N8N
```

```mermaid
flowchart TD
  A[Carrega XMLs + planilha financeira] --> B{XML valido?}
  B -->|Nao| C[DUPLICADA_OU_INVALIDA / XML_INVALIDO]
  B -->|Sim| D{Chave no SQLite ou no lote?}
  D -->|Sim| E[DUPLICADA_OU_INVALIDA]
  D -->|Nao| F{Casa financeiro por chave ou composta?}
  F -->|Nao| G[SEM_CORRESPONDENCIA / APENAS_XML]
  F -->|Sim| H{abs diferenca <= TOLERANCIA_VALOR?}
  H -->|Sim| I[CONCILIADA]
  H -->|Nao| J[DIVERGENCIA_VALOR]
  K[Lancamentos sem XML] --> L[SEM_CORRESPONDENCIA / APENAS_FINANCEIRO]
  I --> M[ResumoLote + persistencia opcional + relatorios]
  J --> M
  E --> M
  C --> M
  G --> M
  L --> M
```

<details>
<summary><strong>Estrutura do repositório (aplicação em <code>batenota/</code>)</strong></summary>

```text
BateNota/
├── README.md                 # Este arquivo
├── MISSION.md / NOTES.md / RESOURCES.md
├── assets/                   # Apoio ao curso (não é runtime)
└── batenota/                 # Raiz da aplicação
    ├── .env.example
    ├── .gitignore
    ├── requirements.txt
    ├── scripts/gerar_dados_sinteticos.py
    ├── data/
    │   ├── sample/           # XML sintético + financeiro.csv
    │   ├── input/            # Entrada local (.gitkeep)
    │   └── output/           # Relatórios gerados (gitignored)
    ├── src/
    │   ├── config.py
    │   ├── models/           # nfe, financeiro, resultado
    │   ├── parsers/          # nfe_xml_parser, financeiro_parser
    │   ├── storage/          # sqlite_repo
    │   ├── services/         # conciliador
    │   └── reporters/        # excel + html + templates
    ├── tests/
    └── n8n/                  # Pasta reservada (ainda vazia)
```

</details>

---

<a id="pt-install"></a>
### 🚀 Pré-requisitos, Instalação e Configuração

> [!IMPORTANT]
> Prefira **Python 3.12**, como documentado em `requirements.txt`. Em Python **3.14**, o `lxml` entra pela faixa `>=6,<7` (não há wheel cp314 da série 5.x). Crie o venv a partir de **`batenota/`**.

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
| `DATA_INPUT_DIR` | `data/input` | Entrada local (conteúdo gitignored) |
| `DATA_OUTPUT_DIR` | `data/output` | Saída de relatórios |
| `SQLITE_DB_PATH` | `data/historico.db` | Caminho do banco de auditoria |
| `TOLERANCIA_VALOR` | `0.00` | Tolerância monetária em `Decimal` (nunca float) |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Reservado para o futuro módulo FastAPI |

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
<summary><strong>Pontos de entrada Python públicos</strong></summary>

| Módulo | Exportações |
| --- | --- |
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
source .venv/bin/activate
pytest -v
```

| Suíte | Arquivo | Foco |
| --- | --- | --- |
| Parsers | `tests/test_nfe_parser.py` | NF-e válida, XML truncado, sem `vNF` / não-55, XXE, contagens da amostra, CSV financeiro |
| Conciliador | `tests/test_conciliador.py` | KPIs da amostra, tolerância de centavos, duplicata histórica, chave composta, ambos os lados sem match |
| Reporters | `tests/test_reporters.py` | 3 abas Excel, injeção de fórmula, HTML/XSS, path traversal no nome do lote |

> [!TIP]
> Os testes de reporters usam `tmp_path` e `SqliteRepository(":memory:")` para não sujar `data/output/` nem `data/historico.db`. Suíte coletada hoje: **29** testes.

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
  <li>Saídas: lote sanitizado; <code>data/output/*</code> no gitignore.</li>
  <li>Amostras: CNPJs/chaves fictícios (demo alinhada à LGPD).</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Limitações (honestas)</h4>

<ul>
  <li>Ainda sem FastAPI / API HTTP (só placeholders <code>API_*</code>).</li>
  <li>Sem workflows de CI versionados neste momento.</li>
  <li>Sem arquivo <code>LICENSE</code> commitado.</li>
  <li>Pasta <code>n8n/</code> existe, mas sem workflow JSON.</li>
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

<h4>Feito (módulos 3.1–3.7)</h4>

<ul>
  <li>Config + logging + gerador sintético</li>
  <li>Modelos tipados + parsers seguros</li>
  <li>Repositório SQLite de auditoria</li>
  <li>Motor de conciliação + testes</li>
  <li>Relatórios Excel + HTML</li>
</ul>

</td>
<td width="50%" valign="top">

<h4>Próximo</h4>

<ul>
  <li>Módulo 3.8: superfície FastAPI local com <code>API_HOST</code>/<code>API_PORT</code></li>
  <li>Artefatos opcionais de n8n em <code>batenota/n8n/</code></li>
  <li>Fixar versões com <code>pip freeze &gt; requirements.lock.txt</code></li>
  <li>Escolher e publicar arquivo de licença</li>
</ul>

</td>
</tr>
</table>

---

<a id="pt-license"></a>
### 📄 Licença

Ainda não há arquivo `LICENSE` no repositório. Trate o código como **todos os direitos reservados** até o autor publicar os termos.

<div align="center">

[⬆️ Voltar ao topo](#top) · [🇺🇸 Switch to English](#english)

</div>
