# Dark Factory Foundation v2.0.0-rc1

**Status:** release candidate local, não versão final. Este identificador refere-se ao snapshot descrito no inventário [foundation-v2.0.0-rc1.sha256](foundation-v2.0.0-rc1.sha256). O checkout não possui metadados Git, portanto não há commit ou tag associado.

Esta RC contém parte do M8: SDK hardening, package local com imports relativos, Artifact JSON projection e OpenCode com ferramenta de filesystem restrita a snapshot descartável. Os gates essenciais de M8.3, M8.6 e M8.7 permanecem abertos. Não use esta RC como declaração de compatibilidade final nem como perfil de produção.

## Preparação local

Use Linux, Python 3.11+, Node.js 22+ e Chromium/Chrome. Instale as dependências do projeto:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m studio --version
```

Para reproduzir os gates concluídos:

```bash
.venv/bin/python verification/run.py
.venv/bin/python verification/check_opencode.py /absolute/path/to/opencode
.venv/bin/python verification/check_opencode_tools.py /absolute/path/to/opencode
sha256sum -c releases/foundation-v2.0.0-rc1.sha256
```

Os dois comandos OpenCode são opcionais. O segundo requer OpenCode e Bubblewrap locais. Ambos usam provider de teste; o modelo é simulado.

## Evidência desta RC

- 78 testes Python aprovados, incluindo 69 casos da baseline M7 e 9 casos M8.
- Quatro fixtures aprovadas.
- Exploração A20: 12.169 estados, 23.055 arestas, 5.265 marcações terminais.
- Chromium aprovou a UI operacional A19/M5/M6 existente.
- OpenCode CLI real completou smoke textual com provider loopback simulado.
- OpenCode e Bubblewrap executaram uma chamada `write` em snapshot descartável; o StepRunner materializou o Artifact e persistiu telemetria.
- Export/import preservou o package digest; o pacote importado foi executado após autorização local do operador pelo runtime existente.

Consulte o [relatório de verificação](../verification/runtime-report.md#m8--real-world-step-engineering--authoring-rc1) e o [checkpoint](../verification/m8-progress.md) para a matriz detalhada.

## Gates que mantêm o status RC

- **Workspace/resources:** não há WorkspaceRef, revisions Git, leases exclusivos, recurso compartilhado ou recovery de worktree.
- **Credentials/effects:** não há secret manager, permission enforcement ou API de efeito externo reutilizável. A fixture A16 é somente reconciliação local específica.
- **Dependencies:** source local multimódulo é bundleado; dependências Python externas são rejeitadas e não são preparadas em ambiente isolado.
- **Engineering library:** os oito componentes M8 não foram entregues; integração real Azure DevOps/Pull Request não foi executada.
- **Agent boundary:** o perfil OpenCode permite somente ferramentas de filesystem. Shell e testes não são executados pelo agente. A rede do host permanece compartilhada.
- **Studio:** não há quatro Builders especializados nem fluxos de autoria M8. A UI atual continua o inspetor universal M7; a página standalone é uma simulação offline.
- **Formal model:** M8 não altera as transições do lifecycle. A20 permanece exploração finita do modelo anterior, não prova dos mecanismos de package, OpenCode ou UI.
- **Operations:** laboratório local de usuário único; sem autenticação corporativa, execução distribuída, sandbox de produção ou garantia de egress.

Não há procedimento de upgrade para uma instalação de produção: o perfil de produção não foi definido nem validado. O comando de verificação usa estado temporário; preserve a base `.studio` do operador e valide futuras migrações separadamente.

## Inventário

O [inventário SHA-256](foundation-v2.0.0-rc1.sha256) cobre arquivos de fontes, especificações, exemplos, testes, documentação e evidências desta RC, excluindo `.studio/`, `.venv/`, caches e o próprio inventário. Como não há Git, esta lista é o mecanismo de identificação do snapshot, não uma assinatura criptográfica nem prova de procedência.
