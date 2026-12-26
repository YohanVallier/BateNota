# Recursos: Arquitetura e Boas Práticas no BateNota

## Knowledge

- [The Clean Architecture — Robert C. Martin](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture)
  Separação por responsabilidade e regra de dependência apontando para dentro. Use for: entender por que `models/`, `services/`, `parsers/`, `storage/`, `reporters/` e `main.py` ficam separados.
- [How to Read Large Codebases — Code Reading](https://code-reading.org/how-to-read-large-codebases/)
  Método prático para se orientar em projetos reais: mapa de módulos, fluxo de execução e testes. Use for: visão macro sem ler cada linha no escuro.
- [The Role of Developer Skills in Agentic Coding — Birgitta Böckeler (martinfowler.com)](https://martinfowler.com/articles/exploring-gen-ai/13-role-of-developer-skills.html)
  Boas práticas de revisão, modularidade e qualidade técnica em projetos desenvolvidos com apoio de IA. Use for: julgar decisões de design e evitar dívida técnica.
- [Verify what agents produce — GitLab AI Native Playbook](https://about.gitlab.com/ai-native-playbook/topics/governing-and-scaling/verify-what-agents-produce/)
  Critérios objetivos de aceite e verificação em camadas. Use for: validar mudanças com testes e contratos em vez de confiança cega.

## Wisdom (Communities)

- [r/ExperiencedDevs](https://www.reddit.com/r/ExperiencedDevs/)
  Discussões de arquitetura, trade-offs e boas práticas em projetos reais. Use for: comparar escolhas de design.

## Gaps

- Fontes primárias específicas de segurança (OWASP XXE, SQL Injection, CSV Formula Injection) podem ser adicionadas na Aula 0003 e Aula 0005.
