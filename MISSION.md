# Mission: Entender arquitetura, código e boas práticas do BateNota

## Why
Entender como o BateNota funciona de ponta a ponta — da arquitetura em camadas às decisões técnicas dentro de cada arquivo — para conseguir ler, avaliar, evoluir e sustentar projetos reais com segurança.

## Success looks like
- Explicar como o projeto funciona do XML/CSV até os relatórios, API FastAPI e workflow n8n
- Justificar por que cada pasta de `batenota/` existe e como as dependências fluem entre elas
- Identificar e explicar as boas práticas de engenharia aplicadas no código (imutabilidade, `Decimal`, injeção de dependência, segurança anti-XXE/XSS/path traversal, LGPD e isolamento de testes)

## Constraints
- **Sem ensinar lógica de programação** (não focar em `if`, `for` ou `SE/ENTÃO` básico)
- **Sem repetir explicações:** cada aula avança para um módulo/conceito novo
- Ancorar sempre nos arquivos e decisões reais de `batenota/`
- Comunicação e materiais em pt-BR

## Out of scope
- Curso introdutório de lógica de programação ou sintaxe básica de Python
- Refatorações não solicitadas no código de produção durante as aulas
