# M8 checkpoint · Finalization

A missão F1–F7 partiu da RC2 e manteve a arquitetura e as quatro estratégias. A baseline foi reproduzida com 83 testes Python, quatro fixtures, A20 com 12.169 estados e 23.055 arestas, Chromium e dois smokes OpenCode. Os artefatos anteriores continuam no inventário e no relatório histórico. [Evidência da RC2](evidence/m8-rc2-final.log)

| Etapa | Entrega, verificação e decisão |
|---|---|
| F1 | CLI authorize, Registry do operador e Test Lab fixam fonte, implementação e package por digest. Chromium demonstrou 5 × 2 e 5 × 3, bloqueio após edição e publicação vinculada ao teste. |
| F2 | Importação ZIP preserva bytes originais e restaura a árvore autoral. O layout identifica a entrada e inicializadores gerados. O teste Python verifica módulos e suporte de Transform CSV. Chromium publicou outra revisão e recuperou os bytes da versão anterior. |
| F3 | O editor conserva expressões canônicas e contratos. O teste Chromium distingue AND e OR nos artifacts, compara uma expressão mista agrupada com parâmetro, regras e default, e repete o caso com o package salvo pela UI na CLI. |
| F4 | Builder no painel principal, catálogo e preview recolhíveis, formulário Human e portas tipadas. Chromium verificou o layout em 390 px. |
| F5 | Chromium executou código novo, Agent com adaptador simulado, Human com ação customizada e Gate com artifacts JSON, incluindo erro técnico. Validou SDK → Studio → export e Studio → CLI → test/publish. Os oito Steps continuam na suíte. |
| F6 | Arquitetura, Developer Guide e referências SDK/packaging/Studio atualizados. Tutoriais executados em Python 3.14.4 recém-provisionado com uv offline e dados temporários. |
| F7 | Relatório e matriz consolidados, release local v2.0.0 e inventário de checksums. |

Os testes de draft são temporários ao processo. Uma execução publicada em WAITING pode retomar após reinício. Packages antigos conservam sua identidade e seus arquivos existentes. Alguns archives legados podem trazer fonte parcial ou layout de projeto inferido. O ZIP exportado continua idêntico nesses casos. O operador autoriza código de host. Os smokes OpenCode usam provider simulado. A20 continua limitado ao lifecycle modelado. [Relatório da finalização](runtime-report.md#m8-finalization)

## Checkpoint histórico da RC2

## Estado atual

RC2.1–RC2.4 estão implementados e têm testes de regressão. O Studio tem vistas Build/Test/Versions, quatro Builders especializados, Test Lab e histórico de packages. O M8 segue como **release candidate**: o Code Builder faz análise estática de assinatura, mas fonte digitada no navegador não vira implementação autorizada, não é executada no Test Lab e não é recuperada como arquivo autoral ao importar um package. Não declarar v2.0.0 final.

O diretório não possui `.git`. Logs reproduzíveis, este checkpoint, relatório e inventário SHA-256 são a trilha de release. Não há commit ou tag associado.

## Baseline e ambiente

- Baseline RC1 reproduzida antes das alterações: 78 testes Python, quatro fixtures, A20 12.169 estados / 23.055 arestas / 5.265 marcações terminais, Chromium A19/M5/M6 e dois smokes OpenCode com provider simulado.
- Ambiente: Linux x86_64, Python 3.14.4 em `.venv`, Node 22.22.1, Chromium Playwright e OpenCode CLI 1.19.5. Sem pip do ambiente; `attrs==26.1.0` já estava provisionado.
- Evidência de baseline: [m8-rc2-baseline.log](evidence/m8-rc2-baseline.log), [smoke textual](evidence/m8-rc2-baseline-opencode-text.log), [smoke de ferramentas](evidence/m8-rc2-baseline-opencode-tools.log).

## Submilestones

| Submilestone | Estado | Entrega / evidência |
|---|---|---|
| RC2.1 Executable Identity & Compatibility | Concluído | `step-execution:2` separa definição, pin executável, ambiente, package, protocolo e release supervisora; testes demonstram que mudança compatível de supervisor não invalida, pin alterado ou protocolo incompatível falha. |
| RC2.2 Immutable Step Package Persistence | Concluído | ZIP imutável associado à revisão em transação; recuperação depois de remover diretório autoral e reiniciar; exportação e instalação limpa em `test_RC2_published_package_is_immutable_recoverable_and_exportable`. |
| RC2.3 Packaging & Dependencies | Concluído no perfil local | Raiz explícita, inventário local determinístico, subpackages e pin exato de dependência previamente instalada. Transform CSV utiliza `attrs==26.1.0`; nenhum install por execução. |
| RC2.4 Reference Step Library | Concluído | Oito Steps SDK em `examples/reference_steps/`; build/package/publish/run isolados pelo mesmo StepRunner, incluindo artifact, Gate, Human, Agent fake e dependência external pinada. |
| RC2.5 Step Studio Redesign | Parcial | Build/Test/Versions, Agent/Interaction/Decision Builders e Code Builder com análise estática. Draft Test Lab usa runtime real; E2E cria/publica/roda Quality Gate. Fluxo visual code-first ainda sem implementação executável confiável. |
| RC2.6 Acceptance & Foundation Release | Release candidate | Regressão final aprovada, evidências registradas e inventário SHA-256 validado. Code Builder/SDK-UI equivalence permanece aberto; não emitir v2.0.0 final. |

## Verificação desta sessão

Comandos finais reproduzíveis:

```bash
.venv/bin/python verification/run.py
.venv/bin/python verification/check_opencode.py /home/henrique/.opencode/bin/opencode
.venv/bin/python verification/check_opencode_tools.py /home/henrique/.opencode/bin/opencode
```

O log final [m8-rc2-final.log](evidence/m8-rc2-final.log) registra **83 testes aprovados em 44,830 s**, quatro fixtures e A20 com 12.169 estados, 23.055 arestas e 5.265 terminais. Chromium seedou a biblioteca na store temporária e selecionou os oito Steps pelo catálogo; também passou os fluxos A19/M5/M6, Gate visual de cinco casos via StepRunner, publicação/exportação e viewport responsiva, sem exceções. Os smokes finais OpenCode passaram com provider simulado: [texto](evidence/m8-rc2-final-opencode-text.log), [ferramenta](evidence/m8-rc2-final-opencode-tools.log). As capturas reais dos quatro Builders ficam em `verification/evidence/m8-rc2-builders/`. O total cresce de 78 para 83 por cinco novos testes RC2, sem remover testes existentes.

## Decisões e limites

- A fonte Python no browser é analisada estaticamente e nunca executada; publicação de código determinístico continua sob CLI/manifesto confiável do operador.
- `attrs` deve estar provisionado com os arquivos exatos declarados pelo pacote. Não existe download, lock resolver, wheelhouse instalado automaticamente ou mudança global de ambiente.
- SHA-256 detecta adulteração, não é assinatura, origem confiável ou autorização. Import do package resulta em draft não confiável.
- A persistência de package é local SQLite, single-writer; sem registry distribuído, autenticação multiusuário ou garantia contra host administrador.
- Os fakes de Agent provam protocolo/contrato e repetibilidade, não qualidade de modelo real.
- OpenCode é adapter opcional desacoplado; os smokes usam provider simulado. A rede do host e demais limites estão em `docs/agentic-execution.md`.
- A20 permanece a exploração finita anterior. Não foi alterado para aumentar contagem; não cobre ZIP, plataforma Python, subprocesso real, provider externo ou interface visual.
- Workspace Manager, Git, Kubernetes, Credential Manager, efeitos externos, Workflow Engine e WorkPlanner seguem fora do escopo revisado.

## Arquivos principais

SDK/package: `factory/builder.py`, `factory/runtime.py`, `factory/runtime_identity.py`, `factory/packages.py`, `factory/cli.py`, `studio/store.py`, `studio/runner.py`.

Studio: `studio/server.py`, `ui/index.html`, `ui/studio.js`, `ui/studio.css`, `verification/browser.mjs`.

Referência e evidências: `examples/reference_steps/`, `verification/tests/test_m8_rc2.py`, `verification/evidence/m8-rc2-builders/`, `verification/runtime-report.md`, `releases/foundation-v2.0.0-rc2.md`.

## Próxima atividade concreta

Para tirar o status RC, implementar um caminho explicitamente confiável que leve fonte determinística da autoria visual ao SDK/registro autorizado, produza ports canônicos e permita draft testing do snapshot sem execução não autorizada, além de importar arquivos de autoria para o draft. Demonstrar equivalência UI/SDK em Chromium antes de fechar M8. Não abrir Workflow Engine ou infraestrutura de aplicação.
