# Recursos: ler projeto e julgar código com IA

## Knowledge

- [How to Read Large Codebases — Code Reading](https://code-reading.org/how-to-read-large-codebases/)
  Método: mapa → um fluxo real → testes como bússola. Use for: primeira leitura de pastas e o que ignorar agora.
- [The Clean Architecture — Robert C. Martin](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture)
  Separação por responsabilidade e a regra de dependência para dentro. Use for: entender por que `models` / `services` / `parsers` / `storage` / `reporters` existem.
- [Where to Draw the Line — ACM Queue](https://queue.acm.org/doi/fullHtml/10.1145/3834784)
  Automação verifica o que é objetivo; humano decide se o sistema faz o que o negócio precisa. Use for: o limite do que a IA não substitui.
- [Verify what agents produce — GitLab AI Native Playbook](https://about.gitlab.com/ai-native-playbook/topics/governing-and-scaling/verify-what-agents-produce/)
  Critérios de aceite e verificação em camadas. Use for: como pedir e checar trabalho da IA sem ler linha a linha no escuro.
- [Additional requirements for AI-assisted PRs — EON TECH](https://eonsr.com/en/additional-requirements-for-ai-assisted-pull-requests-make-the-merge-decision-accountable/)
  Responsabilidade humana na decisão de merge; começar pelo contrato, não pelo diff. Use for: hábito de revisão quando a IA “parece plausível”.

## Wisdom (Communities)

- [r/ExperiencedDevs](https://www.reddit.com/r/ExperiencedDevs/)
  Discussões de julgamento e trade-offs (mais sinal que fóruns de iniciante). Use for: “isso é responsabilidade humana ou da ferramenta?”
- Local / futuro: grupo de estudo ou mentor que revise um PR seu gerado com IA
  Use for: feedback de alguém de fora sobre se você consegue explicar o porquê da mudança.

## Gaps

- Ainda falta uma fonte curta, em pt-BR, só sobre “mapa de pastas de um projeto Python pequeno”. Até achar, o mapa do próprio BateNota + Code Reading cobrem a lacuna.
