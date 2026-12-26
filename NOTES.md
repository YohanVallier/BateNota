# Notes

- Idioma: pt-BR em toda comunicação e material de ensino.
- **Não focar em lógica de programação** (o usuário já conhece ou não quer foco nisso).
- **Foco principal:** como o projeto funciona, por que as pastas são separadas daquela forma, boas práticas de engenharia de software e explicação direta do código real em `batenota/`.
- **Sem repetição:** explicar cada conceito/módulo uma única vez e avançar linearmente.
- **Exercícios HTML:** assim que clicar em conferir/concluir no quiz, gerar e exibir resumo pronto com botões para **copiar para o chat** e **guardar em `.txt`** (implementado de forma reutilizável em `assets/quiz.js` e `assets/course.css`).
- **Trilha planejada:**
  1. `0001`: Visão do projeto, fluxo geral e arquitetura em camadas (por que as pastas existem).
  2. `0002`: `src/config.py` e `src/models/` (imutabilidade, `Decimal`, validação na borda, normalizadores).
  3. `0003`: `src/parsers/` e `src/storage/` (defesa anti-XXE, leitura em texto, SQL parametrizado, dinheiro como `TEXT`).
  4. `0004`: `src/services/conciliador.py` (determinismo, injeção de dependência, idempotência e precedência).
  5. `0005`: `src/reporters/` e `src/main.py` (injeção de fórmula, XSS, path traversal, symlinks, LGPD).
  6. `0006`: `tests/` e `n8n/` (isolamento de testes, `dependency_overrides` e orquestração segura).
