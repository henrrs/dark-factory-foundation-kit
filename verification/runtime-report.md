# Dark Factory · relatório de verificação do runtime

## Resultado do M5

A suíte aprovou os 31 testes Python anteriores e 10 novos testes, totalizando **41 testes Python em 18,553 s**. Passaram as quatro fixtures originais, os fluxos Chromium das quatro estratégias e a publicação e execução no navegador dos dois componentes instalados por manifesto externo. O modelo de referência revisado percorreu **12.169 estados**, **23.055 arestas** e **5.265 marcações terminais**. Todos os estados alcançáveis oferecem um caminho até um terminal dentro da abstração limitada. A mutação que aceita resultado revogado produziu um contraexemplo mínimo de quatro transições. [Log da suíte](evidence/acceptance.log) · [Captura do Studio](evidence/studio.png)

```bash
.venv/bin/python verification/run.py
.venv/bin/python verification/check_opencode.py /caminho/absoluto/opencode
```

A segunda linha é opcional e usa o executável real de OpenCode com um provedor simulado. Foi executada com OpenCode 1.19.5 e devolveu `COMPLETE`, com `classification=accessible`. O teste confirmou o prompt derivado do contrato, a chamada ao endpoint loopback e o resultado terminal validado. A qualidade de modelos reais e a integração com provedores remotos permanecem fora da evidência. [Log OpenCode](evidence/opencode.log) · [Harness](check_opencode.py)

## Matriz de rastreabilidade

**P** é o comando `.venv/bin/python -m unittest discover -s verification/tests -v`. **C** é `.venv/bin/python verification/run.py --browser`. **E** é `.venv/bin/python verification/explore.py`. Os arquivos abaixo ficam em `verification/tests` quando indicados apenas pelo nome. A suíte acima executa P, C, E e `verification/check_fixtures.py`. O log identifica as funções pelo ID.

| ID | Em execução / teste | Comando | Resultado e limite |
|---|---|---|---|
| A01 | domain, Registry / test_domain.py `test_A01_four_templates_immutable_registry` | P | Passou. Quatro definições, reenvio idempotente e colisão de digest rejeitada. |
| A02 | domain, Implementations / test_domain.py A02 e test_generalization.py registro | P | Passou. Campos inválidos, estratégia e IDs ausentes ou incompatíveis, falta de parâmetro, nome de resposta duplicado e escape de caminho rejeitados. |
| A03 | domain, schemas / test_domain.py A03 e test_generalization.py contrato de saída | P | Passou. Valores, referências, coleções, ausência e null, variantes e portas inválidas exercitados. |
| A04 | supervisor, worker, strategies / test_runtime.py A04 e test_generalization.py script | P, C | Passou. Programa registrado rodou em processo filho, publicou JSON por binding e registrou saída permitida. Saída não zero classificada. Diagnósticos arbitrários são resumidos. |
| A05 | strategies, ArtifactStore / test_runtime.py A05/A06 e teste de seções, test_generalization.py caminho renomeado | P, C | Passou. Fake identificado, Markdown real e SHA-256, ausência de arquivo rejeitada e títulos em bloco de código ignorados. Binding novo gerou `custom.md`. |
| A06 | ArtifactStore / test_runtime.py A05/A06 e A17, browser.mjs | P, C | Passou. Execução distinta materializou Markdown por descritor. Alteração dos bytes e symlink rejeitados. |
| A07 | runner, store / test_runtime.py A07, test_hardening.py sinal e ausência de checkpoint, test_conformance.py Human | P, C | Passou. WAITING sem processo, recuperação, retomada e sinais inválidos, antecipados, duplicados e obsoletos. Papel local configurado no servidor. |
| A08 | gate, expression / test_runtime.py A08 | P, C | Passou. Limiar exato, aprovação e rejeição como sucesso técnico, expressão com tipo incorreto e input inválido. |
| A09 | domain, runner / test_runtime.py A09, test_conformance.py proposta inválida | P | Passou. Output ausente ou pós-condição falsa impediu publicação mesmo com executor encerrado com sucesso. |
| A10 | runner / test_runtime.py A10, test_conformance.py retry e limpeza | P | Passou. Retry mantém ID, incrementa geração e respeita orçamento e liberação. Rerun usa ID novo. |
| A11 | runner, supervisor / test_runtime.py A11, test_conformance.py expiração no commit | P | Passou. Renovações reais, progresso distinto, sequência antiga, expiração na espera e limite absoluto. |
| A12 | runner, store / test_runtime.py A12, test_conformance.py recibo de limpeza obsoleto | P, C | Passou. Cancelamento durante finalização impede publicação. Recibo antigo não encerra geração nova. |
| A13 | watchdog e grupo POSIX / test_runtime.py A13, test_hardening.py A13 | P | Passou em Linux. Processo e descendente terminaram com perda de heartbeat. Outro teste pausou a autoridade com SIGSTOP e o watchdog independente encerrou o grupo. Cobertura de programas confiáveis dentro do grupo. |
| A14 | transação SQLite e recovery / test_hardening.py A14 e falha injetada de armazenamento, test_runtime.py A14/A16 | P | Passou. Crash antes, durante e após commit. Antes e durante deixaram zero blobs públicos. Depois preservou um commit durável mesmo sem notificação. |
| A15 | store, SSE e telemetria / test_runtime.py A15, test_hardening.py HTTP e cursor, browser.mjs | P, C | Passou. Reconexão por cursor, eventos correlacionados e terminal preservado quando telemetria falha. |
| A16 | runner, lineage / test_runtime.py A14/A16 e A16, test_conformance.py retry | P | Passou. Tentativa velha rejeitada e reconciliação da fixture de efeito usou um único recibo SQLite. A simulação cobre essa mutação local específica. |
| A17 | subprocess, domain, artifacts / test_runtime.py A17, test_hardening.py origin, test_generalization.py registro | P | Passou. Sem script/argv escolhidos pelo cliente. Host e origin inválidos, symlink e padrões de credencial rejeitados. Papel e processos são locais e confiáveis. |
| A18 | runner e registry / test_runtime.py A18, test_generalization.py digest | P | Passou. Manifesto fixa definição, prompt, parâmetros, inputs, código do núcleo, schemas e adapter. Troca do programa impede nova autorização de execução antiga. |
| A19 | HTTP e UI / browser.mjs | C | Passou. Criar, editar, importar, exportar, validar e publicar todas as estratégias. Reload, tarefa humana, cancelamento, inspeção, artefatos e largura de 390 px. Dois componentes adicionais importados da mesma forma. |
| A20 | explore.py / test_hardening.py A20, todos os testes de test_conformance.py | P, E | Passou. Exploração finita, contraexemplo e projeção de traces reais. Os limites estão descritos abaixo. |
| A21 | Infraestrutura distribuída | — | Adiado. Persistência, timer e SSE desta entrega operam em um host. |
| A22 | Composição e joins | — | Adiado ao Workflow Engine. |
| A23 | EndState composto | — | Adiado ao Workflow Engine. |
| A24 | Contrato encapsulado de workflow | — | Adiado ao Workflow Engine. |
| A25 | Workspace compartilhado e fencing global | — | Adiado. A geração atual protege apenas a execução lógica local. |
| A26 | WorkPlanner, replanejamento | — | Adiado. |
| A27 | Loops, scatter e soundness de composição | — | Adiado ao perfil de composição. |
| M5a | strategies, bindings / test_generalization.py caminho renomeado | P | Antes, publicar `outputs/custom.md` passava e a execução falhava com `outputs.specification: required value missing`. Agora publica referência `custom.md` com bytes verificados. |
| M5b | registro externo, schemas e UI / test_generalization.py script e agent, browser.mjs | P, C | Passou. CSV, materialização JSON em caminho alternativo, texto, objeto por alias e referência tipada. Quatro variantes de negócio, com artefatos por resultado. |
| M5c | adaptador OpenCode | Comando opcional acima | Passou com o CLI 1.19.5 e stub de modelo local. |
| M5d | lifecycle, runner e modelo independente / test_conformance.py | P, E | Passou. Arestas alcançadas no modelo coincidem com a tabela de transições. Traces observados cobrem retry condicionado à limpeza, sinal antecipado/resume, proposta inválida e expiração durante a publicação. |

Os snapshots abaixo preservam os outputs efetivamente publicados. A conciliação devolveu `VARIANCE` com linha `LINK-20,9,6,-3` e `BALANCED` com delta zero. O aviso devolveu `DIVERT` com texto e referência `ServiceBulletin@1` na revisão `r3`, e `AVAILABLE` com dados estruturados. [Evidência de generalização](evidence/generalization.json) · [Evidência anterior de materialização](evidence/materialization.json)

## Correspondência formal e limites

O modelo anterior fazia a limpeza instantânea em todas as expirações, permitia cancelar antes de avaliar o prazo no mesmo instante e não distinguia espera humana de uma tentativa computacional comum. O modelo revisado distingue autorização lógica de ocupação física. Tentativas expiradas podem entrar em RETRY_WAIT com permit retido. A liberação e o backoff habilitam outro segmento. Falha terminal pode ser registrada com limpeza física em andamento, seguida por um evento de limpeza sem mudar status, resultado ou autoridade. Cancelamento revoga antes de aguardar liberação ou quarentena. O runtime agora ignora recibos de limpeza de geração anterior.

O modelo aplica ordem de prazo no receptor, progresso separado da liveness, prazo de espera humana e consumo único de um sinal previamente aceito. A implementação pode persistir duas transições na mesma transação, como Suspended e SignalConsumed, e o teste compara a sequência de estados dos eventos persistidos. O modelo inclui SKIPPED como ramo inativo da especificação. A API de execução isolada não admite uma ativação de branch inativo. A simulação inclui o orçamento de uma repetição em até dois segmentos, um único permit, cinco buckets de tempo, até dois heartbeats por segmento e um inbox com um sinal. O runtime admite mais mensagens, mais tentativas e processos paralelos independentes. Telemetria, conteúdo de artefatos, resolução real de contratos, SQLite e processos são verificados nos testes de implementação correspondentes.

A exploração verifica conservação do permit, exclusão da autoridade, ausência de ressurgimento terminal, no máximo um commit, commit condicionado à geração e ao prazo, orçamento e existência de caminho de conclusão. As transições concretas de recuperação e a execução distribuída não estão enumeradas no modelo. O contraexemplo é `admit computation → authorize → cancel/revoke → BUG accept revoked result`. Alcance de terminal no grafo não garante que um ambiente injusto agende os passos necessários.

## Revisão final

- O domínio valida estrutura e semântica. O registro da infraestrutura valida disponibilidade e tipo do programa. O executor privado transforma uma resposta lógica usando bindings. A autoridade continua exclusivamente no runner. O agente e o script podem propor qualquer variante declarada e só publicam após as mesmas validações terminais.
- O código confiável é registrado explicitamente. Os arquivos do manifesto ficam fora da API. O worker recebe snapshot dos bytes e usa argv fixo. A versão pinada cobre um arquivo Python autônomo e sua configuração. Dependências de host e serviços externos ainda precisam de proveniência e controle operacional próprios. O adaptador OpenCode exige o hash do executável utilizado.
- CSV passou a integrar o perfil compartilhado com validação sintática. Os novos componentes foram instalados como dados e programas de pacote. Novos formatos semânticos, conectores ou dependências arbitrárias demandam outra extensão de perfil.
- Valores e artefatos continuam validados em duas camadas. Diretórios de staging permanecem privados. Resultado, descritores, bytes e evento final compartilham transação. A aprovação humana se baseia em um papel local. O filtro de credenciais cobre padrões conhecidos e dados declarados como teste.
- A verificação preserva o catálogo original, as quatro fixtures executáveis, os ensaios de falha e o fluxo de materialização. As restrições de distribuição e composição registradas nos casos A21–A27 continuam no escopo futuro.

## M6 · Foundation v1.0

A suíte Foundation v1.0 aprovou 47 testes Python em 20,257 s, incluindo seis novos testes. As verificações anteriores de fixtures, runtime, modelo e navegador passaram. A execução do Chromium cobre os quatro templates, a materialização e os dois pacotes do M5. Para o inventário também inspeciona progresso, log e métrica emitidos pelo programa registrado. A suíte Python usa uma tentativa mantida aberta por sincronização de teste para provar que as três observações chegam com status RUNNING e sem terminal. [Log Foundation v1.0](evidence/foundation-v1.0.log) · [Baseline](../releases/foundation-v1.0.md)

| ID | Cenário / teste | Comando | Resultado e limite |
|---|---|---|---|
| M6a · A01/A18 | Publicação, troca de programa e reinício / `test_M6_same_component_ref_cannot_execute_replaced_program` | P | A revisão antiga segue legível. Mesmo ComponentRef não inicia tentativa com o programa alterado e republish retorna conflito. Somente versão nova publicada executa com o novo digest. |
| M6b · A01/A14 | Migração de SQLite M5 / `test_M6_legacy_publication_stays_readable_and_unpinned` | P | Revisão histórica segue consultável. Falha `IMPLEMENTATION_UNPINNED` antecede tentativa. O upgrade não infere pin a partir de um alias atual. |
| M6c · A02/A08/A09 | Gate sem produtor compatível / `test_M6_gate_requires_producer_for_common_and_branch_outputs` | P | Rejeita saída comum ou exigida por variante sem expressão nem input homônimo, e passthrough com tipos JSON disjuntos. Aceita passthrough estruturalmente compatível. Runtime conserva validação de valores e pós-condições. |
| M6d · A11/A15/A17/A19 | Canal privado e observações live / `test_M6_live_program_logs_progress_and_metrics_precede_terminal` e `test_M6_telemetry_backpressure_uses_nonblocking_sends` | P, C | RUNNING com log, métrica e progresso antes do commit. Geração atribuída pelo receptor, sequência duplicada e campos não permitidos descartados, inbox do kernel saturado sem bloqueio. O Chromium exibe os dados nas abas existentes. |
| M6e · A11/A13 | Programa travado emitindo logs / `test_M6_log_flood_cannot_extend_deadline_or_block_forced_stop` e ensaios A13 anteriores | P | O relógio controlado vence o hard deadline após confirmar o processo em atividade. O supervisor real encerra o PID e registra a limpeza. A13 cobre expiração física e supervisão com a autoridade suspensa. |
| M6f · A14/A19 | Rollback determinístico e falha de inicialização do navegador / `test_injected_database_failure_rolls_back_blob_and_retries`, browser.mjs | P, C | Falha `STORAGE_ERROR` injetada após staging. Zero blobs e descritores no rollback. Retry publica um blob e um único ResultCommitted. Navegador com executável que sai com código 1 preserva o diagnóstico original. [Falha injetada do harness](evidence/foundation-v1.0-browser-startup-failure.log) |

A referência de implementação congela código e opções do registro na publicação. O manifesto protege também o ambiente lógico da ativação ao tentar retry ou resume. O runtime mantém o digest publicado na falha por indisponibilidade. Um serviço de modelo por trás de um endpoint pode mudar sem trocar o endereço, e o pin do executável ou do adaptador não garante a identidade dos pesos, do ambiente do host ou da resposta fornecida por esse serviço.

A análise estática é parcial. Ela rejeita incompatibilidades de origem e de tipos explícitos quando o próprio Gate apenas copia valor. O interpretador, os validadores de porta e a validação terminal continuam responsáveis por predicados, conteúdo e outputs dinâmicos. O socket, o orçamento de frames e a fila de observações limitam o trabalho do canal novo. Queda de log ou métrica não altera a decisão de negócio. O programa confiável pode indicar progresso, mas não ganha autoridade sobre relógio, geração ou commit.

A exploração limitada A20 continua com 12.169 estados no modelo de referência. A publicação imutável, o transporte privado, a validação de frames e o cleanup do navegador têm evidência de implementação e não foram adicionados à abstração formal. A persistência é de um único dono. A baseline não mede autenticação, operação distribuída ou qualidade de um provedor real. A integração opcional repetiu OpenCode real sobre provedor simulado em loopback. [Log de integração v1.0](evidence/foundation-v1.0-opencode.log)

O smoke test após reiniciar sobre a base local do M5 confirmou quatro execuções terminais anteriores, quatro templates da revisão 1.1.0 com pins e HTTP 422 em `bindings.outputs.decision` para o Gate sem produtor.


## M7 — Step SDK & Developer Experience

Foundation v1.1 adiciona autoria code-first sem trocar a definição JSON canônica nem o runtime. @step, agent, human e gate constroem o mesmo modelo validado por studio.domain.definition. factory.testing.run_step utiliza Registry temporário, pacote imutável, banco/artifact store isolados e o StepRunner supervisionado; não chama a função para fabricar um resultado terminal.

**Verificação reproduzível (P + C + E):**

    .venv/bin/python verification/run.py
    .venv/bin/python -m unittest verification.tests.test_sdk -v
    .venv/bin/python verification/check_opencode.py /caminho/absoluto/opencode
    sha256sum -c releases/foundation-v1.1.sha256

A execução final da suíte completa aprovou **69 testes Python em 32,146 s**: 47 testes preservados de M6 e 22 novos testes SDK. As quatro fixtures passaram. A exploração A20 revisitou **12.169 estados, 23.055 arestas e 5.265 marcações terminais**. Os ensaios Chromium existentes terminaram sem exceções, incluindo criação/publicação/execução/reload e viewport responsivo. [Log completo](evidence/foundation-v1.1.log) · [Captura](evidence/studio-v1.1.png)

Um smoke separado usou factory step test para executar os sete exemplos pelo runtime: minimal, structured, artifact, agent, human, gate e instrumented. Todos retornaram SUCCEEDED; a [evidência CLI](evidence/factory-sdk-v1.1-cli.json) registra resultado, outputs e tipos de evento. O Artifact publicou referência com checksum. O Human Step passou por WAITING/sinal/resume e terminou com ação estruturada REJECTED. O Gate retornou APPROVED como resultado de negócio tecnicamente bem-sucedido. O instrumented Step emitiu ProgramLog, Progress e ProgramMetric enquanto RUNNING.

| ID | Requisito / evidência | Resultado e limite |
|---|---|---|
| M7.1 | Esforço, acoplamentos e API mínima / [sdk-analysis.md](../docs/sdk-analysis.md) | Registrado antes da construção: repetição de contrato/bindings/policy, fronteira segura de inferência e decisões da API pública. |
| M7.2 | Builder e schemas / test_sdk.py inference e publicação canônica | Passou. Tipos JSON suportados inferidos; Enum, Literal, dataclass e TypedDict; required/null/ausente distintos; parâmetro apenas por anotação explícita; tipos não suportados falham com erro localizado. Definições e bundles são determinísticos. |
| M7.3 | APIs determinística, agente, humano, Gate e contexto / SDKExecution | Passou. Saída estruturada expande sob regra explícita ou preserva objeto como porta única; Artifact é materializado; adaptador agente usa contrato diferente das fixtures; Human espera sem manter worker e retoma por sinal; Gate suporta UNIQUE/default e falha tecnicamente em sobreposição ou erro; contexto emite observabilidade durante a execução real. |
| M7.4 | validate/inspect/build/test/publish, registro confiável / SDKPublication | Passou. Publicação local do operador é atômica/idempotente, exige registro confiável e rejeita mudança do bundle sob a mesma identidade. O teste CLI publica em armazenamento temporário. |
| M7.5 | Sete exemplos novos, execução e conformidade / smoke CLI, suíte P/C/E | Passou sem editar o núcleo para os exemplos. O registry.json do agente é um fake visível. OpenCode real 1.19.5 também foi acionado por [harness com provedor stub](evidence/foundation-v1.1-opencode.log); não foi consultado modelo nem ferramenta real. |
| M7.6 | Revisão DX / [sdk.md](../docs/sdk.md), [README](../README.md) | Tabela revisada com contagem de arquivos, passos, conceitos e linhas físicas dos exemplos. O normalizador tem cinco linhas no arquivo de autoria; os exemplos complexos declaram explicitamente schemas/regras quando inferência não é segura. |

Os exemplos e o API público estão em [factory/](../factory/) e [examples/m7/](../examples/m7/). O ciclo de publicação opera no perfil confiável do operador local. publish gera a entrada do registro e instala o programa; a API do navegador continua sem capacidade para submeter código. A execução do agent fake prova contrato e fluxo, enquanto o teste OpenCode com servidor stub prova integração CLI/protocolo. Nenhum dos dois demonstra qualidade, previsibilidade ou segurança de um LLM real.

### Correspondência formal e limites de M7

O modelo A20 de referência permanece inalterado: o SDK não adiciona estados de lifecycle. Todos os quatro builders encaminham ao mesmo validador e ao mesmo StepRunner; uma definição construída não recebe autoridade extra. Gates de lista avaliam regras restritas antes da proposta de resultado existente. Sem match seleciona o default de negócio; múltiplos matches e avaliação inválida produzem falha técnica. O teste de Gate confirma esses casos, mas a exploração A20 não modela a inferência Python, a geração de bundle, a publicação CLI ou o transporte de telemetria.

O pin de bundle cobre identidade do source, runtime SDK/core declarado, Python e dependências admitidas no perfil. Não transforma ambiente local em sandbox: operador, host, interpretador, sistema operacional e serviços externos permanecem confiáveis. Funções do SDK são síncronas e de arquivo único; imports locais/terceiros não autorizados, async, Pydantic, sets, unions arbitrárias, composição e efeitos/permissões declarativos não são oferecidos. Erros no código confiável continuam falhas técnicas supervisionadas.

A documentação descreve os níveis atuais de autoria, não capacidades futuras prometidas. Workflow Engine, WorkPlanner, composição, execução distribuída, package registry multiusuário e redesign do Studio permanecem adiados. Nenhuma garantia de produção ou prova formal nova é reivindicada. A baseline local e seu inventário de arquivos estão em [Foundation v1.1](../releases/foundation-v1.1.md).

## M8 · RC1 histórico (snapshot anterior)

### Resultado da release candidate

Este conteúdo registra o snapshot RC1 como histórico. As lacunas listadas abaixo foram em parte endereçadas na revisão RC2 e não representam o estado atual. A RC1 continua identificada pelo seu próprio inventário e não é reescrita.

### Matriz M8

| Requisito | Código / teste | Tipo de evidência | Resultado e limite |
|---|---|---|---|
| M8.1: bytes binários, resolução Agent e colisões de portas | `factory/runtime.py`, `factory/builder.py`, `test_sdk.py` (`test_M8_binary_artifact_bytes_materialize_without_base64`, external registration e duplicate ports) | P | Passou. Bytes vão para staging privado e pelo ArtifactStore; os fluxos do CLI resolvem o mesmo registro; nomes, paths e resultados ambíguos são rejeitados. |
| M8.1: pré/pós-condições e invariants compatíveis com o core | `factory/model.py`, `factory/builder.py`, `test_M8_preconditions_and_input_invariants_use_core_evaluator` | P | Passou usando a gramática fechada já existente. Não reivindica invariants contínuas de estado mutável. |
| M8.2: build, manifest, export, import e publicação local confiável | `factory/packages.py`, `factory/cli.py`, `test_packages.py` (`test_M8_sdk_build_exports_and_imports_identical_verified_package`) | P | Passou em instalação temporária: digest idêntico após export/import, `trusted=false` antes da ação do operador e execução após publicação pelo mesmo StepRunner. Import rejeita traversal, tamper e destino com outro conteúdo. |
| M8.2: múltiplos módulos e portabilidade de fonte local | `factory/builder.py`, `factory/runtime.py`, `examples/m8_multimodule/`, `test_M8_multimodule_sources_are_bundled_and_execute_from_the_pinned_package` | P | Passou com helper relativo executado pelo pacote pinado. O escopo limita fontes a 64 módulos/4 MiB. Dependências Python de terceiros são rejeitadas; lock presente é inventariado, não resolvido/instalado. |
| M8.2: revisão executável permanece imutável | `studio/store.py`, package pin/digest, testes M6 e package import | P | O runtime mantém pin da implementação e o package cobre fontes locais. O digest é integridade local, não assinatura ou atestado; dependências externas não pertencem ao perfil suportado. |
| M8.3: workspace com identidade, revisão, lease exclusivo e recovery | `docs/workspaces.md` | — | Não implementado. O adapter usa ZIP imutável e diretório descartável por tentativa; não há WorkspaceRef compartilhado, Git worktree ou lease/fencing de recurso. |
| M8.3: credenciais e permissões aplicadas | `docs/workspaces.md` | — | Não implementado. O filtro de conteúdo sensível do snapshot é uma defesa limitada, não secret manager. Permissões declarativas não são enforcement. |
| M8.3: efeitos externos idempotentes/reconciliáveis | `test_A16_unknown_effect_reconciliation` é histórico M6 | E parcial | A fixture A16 demonstra uma reconciliação SQLite local específica, não uma API reutilizável para efeitos dos componentes de engenharia nem uma integração de PR. |
| M8.4: OpenCode real com ferramenta autorizada e observabilidade | `adapters/opencode/entry.py`, `verification/check_opencode_tools.py` | P | CLI 1.19.5 real, Bubblewrap real e provider determinístico simulado: ferramenta `write` alterou snapshot, arquivo retornou como Artifact, e log/progress/métrica chegaram pelo canal existente. Shell e outras ferramentas são negadas. |
| M8.4: evidência de modelo real e isolamento amplo | `docs/agentic-execution.md` | — | Modelo real não testado. Rede do host permanece compartilhada para o endpoint loopback; adapter não executa shell/testes nem opera em workspace Git. Não é sandbox de produção nem egress isolation. |
| M8.5: ArtifactRef validado e JSON projetado para Gate | `factory/model.py`, `factory/builder.py`, `studio/domain.py`, `studio/runner.py`, `test_M8_gate_projects_verified_json_artifacts_to_typed_inputs` | P | Passou com dois JSON Artifacts: checksum, parsing e schema ocorrem antes da execução; Gate decide aprovação/rejeição e boundary. Conteúdo ausente/inválido/checksum divergente falha tecnicamente. Manifest guarda o ArtifactRef. |
| M8.6: oito componentes reais em packages SDK | biblioteca não entregue | — | 0/8 componentes do escopo M8. Não reclassificar exemplos do M7 ou ferramentas do adapter como biblioteca concluída. Integrações ADO/PR reais não foram executadas. |
| M8.7: Code, Agent, Interaction e Decision Builders | `ui/index.html`, `ui/studio.js`, `docs/step-studio.md` | — | Não implementado. A UI operacional permanece inspetor genérico M7; `ui/step-studio.html` é simulação offline. Sem test lab draft real nem fluxos visuais M8. |
| M8.8: regressão e revisão de arquitetura | `verification/run.py`, `verification/m8-progress.md`, esta matriz | P | A suíte M7/M8, fixtures, A20 e Chromium rodaram; revisão descreve explicitamente os gates sem evidência. |

### Execução de verificação

`.venv/bin/python verification/run.py` terminou com **78 testes Python aprovados em 36,070 s**, quatro fixtures aprovadas, exploração A20 de 12.169 estados / 23.055 arestas / 5.265 marcações terminais e fluxos Chromium operacionais A19/M5/M6 sem exceções. O conjunto contém os 69 casos M7 e nove casos M8. Não houve remoção de testes; três assertions históricas que exigiam texto de prompt em evidência foram atualizadas para confirmar o digest e a ausência de `prompt_preview`.

Smokes adicionais passaram com OpenCode 1.19.5: o adapter textual completou contra provider loopback simulado; o perfil de ferramenta completou uma escrita real no diretório Bubblewrap controlado e persistiu `ProgramLog`, `Progress` e `ProgramMetric`. Nenhum modelo real foi avaliado. [Log completo](evidence/m8-rc1-verification.log) · [OpenCode textual](evidence/m8-rc1-opencode-text.log) · [OpenCode com ferramenta](evidence/m8-rc1-opencode-tools.log).

### Arquitetura, semântica e limites

- StepDefinition continua a identidade pública canônica. O SDK usa o mesmo validador, Registry, implementação registrada e StepRunner; package import não autoautoriza código.
- O manifest de package separa ComponentRef/definition digest, implementation ref, fontes suportadas e package digest. SHA-256 detecta alteração em conteúdo inventariado, mas não comprova origem nem assina um publisher.
- ArtifactRef continua distinto de bytes e do valor JSON projetado. A projeção usa seu binding, o verificador do ArtifactStore e o schema do contrato existente; nenhuma leitura de path arbitrário é introduzida.
- Os smokes de OpenCode usam o processo CLI real, mas o modelo/provedor é simulado. Bubblewrap limita o root filesystem e diretório gravável; namespace de rede compartilhado e confiança no host permanecem. O agente não recebe autoridade de controle do Step.
- O pacote multimódulo ainda não pode declarar/instalar dependências Python externas de forma reproduzível. A implementação é confiável por registro local do operador e pode ler o host fora de uma sandbox geral.
- Workspaces compartilhados, fencing de recurso, credential grants, external effect protocol, oito componentes de engenharia e Builders visuais estão ausentes. O M7 A16 é um teste de reconciliação de fixture/local, não evidência de API externa reconciliável.
- M8 não adicionou transições de lifecycle; A20 continua explorando o lifecycle M7. A exploração finita não é prova formal completa e não cobre pacotes, ZIP, processo OpenCode ou UI especializada.
- A UI Chromium exercitada é a interface operacional M7. Os fluxos visuais M8 e screenshots dos quatro Builders não existem; a referência offline é declaradamente simulada.

A tabela acima é o registro histórico RC1. O estado atual está na matriz seguinte.

## M8 RC2 · Step Foundation Completion

### Resultado

O M8 revisado entrega identidade executável separada da release supervisora, packages integrais imutavelmente associados a revisões, suporte controlado a módulos e dependências provisionadas, oito componentes de referência e vistas operacionais Build/Test/Versions. O mesmo Registry e StepRunner atendem SDK, UI e testes; nenhum segundo runtime foi criado. O status continua **v2.0.0-rc2** porque autoria visual determinística não prova equivalência de source/package/executable: o Code Builder é preview estático e não executa nem persiste o texto de código digitado. Import de `.dfstep` no Studio restaura a definição como draft não confiável, mas não restaura os arquivos autorais no editor.

### Matriz M8 RC2

| Requisito | Código e teste/evidência | Classe | Resultado e limite |
|---|---|---:|---|
| RC2.1 identidade de componente, implementação, ambiente, package, protocolo e release | `factory/runtime_identity.py`, `studio/runner.py`, `test_RC2_supervisor_release_change_does_not_replace_component_identity`, `test_RC2_dependency_identity_is_exact_and_detects_environment_change` | E | Passou. ExecutionManifest inclui identidades executáveis separadas; mudança de supervisor compatível não altera pin, ambiente dependente é comparado por versão e hashes de arquivos. Release supervisor é registrada para auditoria. |
| RC2.1 imutabilidade e compatibilidade de protocolo | `studio/implementations.py`, `studio/store.py`, testes M6 de pin e testes RC2 | E | Pin de publicação permanece fonte da implementação; incompatibilidade detectável é rejeitada com erro técnico. Código alterado exige novo registro/revisão. Releases legadas sem perfil separado continuam consultáveis, mas não são migradas inferindo integridade original ausente. |
| RC2.2 persistência imutável do package | `package_objects`, `package_pins` em `studio/store.py`; `test_RC2_published_package_is_immutable_recoverable_and_exportable` | E | ZIP e association são commitados na mesma transação. README modificado muda package digest e a mesma revisão rejeita substituição. Package sobrevive à remoção das pastas autorais e ao restart. |
| RC2.2 import/export e instalação limpa | `factory/packages.py`, `factory/cli.py`, `studio/server.py`; teste anterior e browser Versions | E | Package original é recuperado e exportado; import valida arquivo e conteúdo, mantém `trusted=false`, e execução só ocorre depois de publicação/autorização local. Instalação temporária compatível executou o pacote importado no mesmo StepRunner. |
| RC2.3 módulos e subpackages | `source_root`/`support_root` em `factory/builder.py`, `factory/runtime.py`, `examples/reference_steps/transform_csv/` | E | Inventário determinístico (limites 64 Python files/4 MiB), suporta imports absolutos internos e relativos. Rejeita symlinks e escape das raízes. Fonte auxiliar incluída no package e no digest executável. |
| RC2.3 dependências de terceiro fixadas | `factory/runtime_identity.py`, referência Transform CSV e `test_RC2_dependency_identity_is_exact_and_detects_environment_change` | E | `attrs==26.1.0` usa ambiente previamente provisionado sem internet/install durante execução; versão e conteúdo dos arquivos da distribuição são pinados. Não há resolver, instalação, wheelhouse ou isolamento de ambiente neste perfil. |
| RC2.4 Calculate Statistics | `examples/reference_steps/calculate_statistics.py`, integração `test_RC2_reference_library_runs_eight_steps_through_one_runtime` | E | Lista numérica, outputs mínimo/máximo/média/contagem e pré-condição; caso vazio falha tecnicamente antes do terminal de negócio. |
| RC2.4 Transform CSV | `examples/reference_steps/transform_csv/` e integração RC2 | E | Artifact CSV entra/sai, parâmetro escolhe coluna, contagem sai como valor, subpackage e attrs são incluídos; runtime publica progresso, log e métrica. |
| RC2.4 Generate Report e Summarize Document | `generate_report.py`, `summarize_document.py` e integração RC2 | E | JSON estruturado vira Artifact Markdown; Agent consome o Artifact e produz resumo validado usando fake agent. O fake não prova LLM real. |
| RC2.4 Classify Requirements | `classify_requirements.py` e integração RC2 | E | Saída JSON estruturada e resultados `CLASSIFIED` / `INSUFFICIENT_INFORMATION`; fake reproduzível. |
| RC2.4 Review Document | `review_document.py` e integração RC2 | E | Human recebe Artifact, espera sem worker ativo, runtime reinicia, signal válido com múltiplos campos retoma a execução. |
| RC2.4 Quality Gate e Complexity Gate | `quality_gate.py`, `complexity_gate.py`, integração RC2 | E | JSON Artifacts são verificados/projetados; AND, thresholds, limites, decisão default e conflito são testados. Input estrutural inválido resulta falha técnica, não resultado FAILED. |
| RC2.4 referência inspecionável no Studio | `verification/run.py::seed_reference_catalog`, `verification/browser.mjs` | E | A suíte Chromium publica os oito packages numa instalação temporária e seleciona cada definição pelo catálogo Studio, sem gravar na base local do operador. O [README da biblioteca](../examples/reference_steps/README.md) contém instruções de publicação local voluntária. |
| RC2.4 publicação pela CLI pública | `test_RC2_reference_library_publishes_through_the_public_cli` | E | Publica as oito definições com `factory step publish` para Registry/implementations e packages temporários, depois verifica sua recuperação no catálogo local. |
| RC2.5 Agent/Interaction/Decision Builders e arquitetura visual | `ui/studio.js`, `ui/index.html`, screenshots reais e `verification/browser.mjs` | E | Formulários especializados escrevem a mesma definição canônica; Chromium faz create/edit/validate/publish/run/reload para Agent, Human e Gate. Quality Gate é criado visualmente com dois inputs, cinco casos executados via StepRunner e package exportável. |
| RC2.5 drafts sem publicação e Test Lab | `/api/draft-runs` em `studio/server.py`, Test Lab do browser e endpoints `/api/runs` | E | Runner temporário e store isolada usam implementação confiável existente, bindings e ArtifactStore reais. Human wait/resume e Gate case suite são executados sem publicação final. |
| RC2.5 Code Builder seguro | `/api/analyze-code`, `verification/browser.mjs` | E parcial | Análise de AST sem importar/executar texto; top-level statements fora de import/docstring/função são rejeitados. O preview não altera source pinado, contratos executáveis nem package; fluxo visual code-first continua aberto. |
| RC2.5 import/package round-trip visual | `POST /api/packages/import`, tela Versions e E2E | E parcial | Package publicado é recuperável/exportável e import é `trusted=false`. A definição volta como draft; arquivos fonte e testes não são ainda ligados ao editor para autoria/republicação. |
| RC2.6 regressão RC1/M7 | `verification/run.py`, `evidence/m8-rc2-final.log` | E | Confirmado: **83 testes passaram em 44,830 s**, quatro fixtures; A20 12.169 estados / 23.055 arestas / 5.265 marcações terminais; Chromium A19/M5/M6, catálogo dos oito Steps e fluxo visual Quality Gate sem exceções. Nenhum dos 78 testes baseline foi removido. |
| RC2 OpenCode opcional | `check_opencode.py`, `check_opencode_tools.py`, `evidence/m8-rc2-final-opencode-*.log` | E | Smoke textual e ferramenta limitados passam com OpenCode local real e provider simulado; ferramenta grava apenas no snapshot previsto. Não foi avaliado modelo/provider real. |

**Classe da evidência:** F = explorada no modelo finito; E = executada/testada em implementação ou ambiente controlado; I = implementada mas não verificada no escopo; — = fora do escopo. As linhas RC2 são majoritariamente E. Nenhuma prova formal cobre os artefatos listados.

### Revisão arquitetural e correspondência formal

- A identidade lógica `id + version` nomeia o componente; `definition_digest` fixa o contrato; `implementation_digest` fixa o registro executável; `environment_digest` fixa Python/dependências; `package_digest` fixa todo o ZIP inclusive documentação; `protocol_version` fixa o envelope; `runtime_release_digest` identifica infraestrutura supervisora apenas para auditoria. O `ExecutionManifest` registra esses valores para reproduzir a seleção efetuada. A identidade da release não é pin de comportamento.
- A revisão publicada associa de maneira atômica definição, pin e package imutável. SHA-256 não prova publisher, assinatura ou segurança. O Registry atual é local SQLite de usuário único.
- A verificação estática não prova correção de scripts ou agentes. Contrato terminal, bindings reais e checksums de artifacts continuam sendo avaliados no runtime antes do commit de estado terminal.
- M0–M7 lifecycle não sofreu alterações. A20 permanece 12.169 estados, 23.055 arestas e 5.265 marcações terminais. Conformance e testes empíricos cobrem o runtime local e fixtures descritas; não são uma prova geral de transições, ZIP, sistema operacional, dependências, browsers ou concorrência distribuída.
- **Formalmente explorado:** modelo finito lifecycle A20 e seus invariantes enumerados no relatório A20.
- **Demonstrado experimentalmente:** pacote/revision pin local, smoke OpenCode com stub, E2E Chromium, oito componentes de referência, artefatos e restart de Human.
- **Implementado, mas com aceitação incompleta:** Code Builder preview seguro, análise sintática, import draft de package sem recuperação autoral. O fluxo UI→source→package→test→publication não foi comprovado.
- **Fora do escopo:** Workflow Engine/WorkPlanner/composição, marketplace/registry distribuído, credenciais, Kubernetes, workspaces, segurança de egress, sandbox de produção e modelos externos reais.

### Revisão final da arquitetura

| Aspecto | Avaliação desta RC |
|---|---|
| Simplicidade de autoria | Um Step determinístico simples continua sendo uma função `@step`; raiz explícita, subpackages e dependências só aparecem quando o componente precisa deles. |
| Universalidade | Os oito exemplos variam entradas, artefatos, parâmetros, estruturas JSON, ações humanas, resultados e bindings. Todos são construídos/publicados/executados sem ramo do core que reconheça seus IDs. |
| Encapsulamento | Contrato e bindings definem fronteira de dados; ArtifactRef conserva identidade e checksum; resultado de negócio permanece distinto de status técnico. Os exemplos Agent usam adapter registrado, nunca workflow predecessor/successor. |
| Reutilização | A referência publicada recupera o package completo após restart e remove dependência da pasta de autoria. Export/import funciona entre stores locais compatíveis depois da autorização do operador. |
| Integridade e segurança local | Implementation/environment/package digests são separados, e source do navegador não executa. SHA-256 não atesta origem; Python registrado segue confiável no host. |
| Experiência visual | Build/Test/Versions e os Builders Agent, Interaction e Decision reduzem edição de JSON e têm cobertura Chromium. Code é preview apenas; não atende integração completa SDK/UI. |
| Modelo e extensibilidade | Quatro estratégias continuam suficientes; SDK e Studio geram a mesma definição JSON e usam o mesmo Registry/StepRunner. A composição permanece fora da plataforma entregue. |

Não há garantia de produção, isolamento de execução Python, autenticação, alta disponibilidade, atestado de build ou prova formal completa. A release permanece RC conforme o DoD de M8 revisado. Consulte [checkpoint](m8-progress.md), [Step Studio](../docs/step-studio.md), [packaging](../docs/packaging.md) e [Foundation v2.0.0-rc2](../releases/foundation-v2.0.0-rc2.md).

## M8 Finalization

A verificação partiu da RC2 e manteve seus 83 testes. Os testes novos usam `verification/tests/test_m8_final.py` e a ampliação de `verification/browser.mjs`. O A20 conserva 12.169 estados, 23.055 transições e 5.265 marcações terminais. A mutação que admite commit revogado ainda produz o contraexemplo de quatro passos.

| Etapa | Evidência executada | Resultado e limite |
|---|---|---|
| F1 · código e autorização | `test_static_stage_has_no_import_authority`, `test_approval_pins_source_and_exact_package_across_restart`, Chromium | Snapshot por digest, 403 antes da autorização, 5 × 2 = 10 e 5 × 3 = 15. Edição invalida liberação e teste anteriores no draft. O pacote registrado corresponde à fonte e à definição que o Test Lab executou. |
| F2 · arquivos e portabilidade | `test_sdk_package_import_preserves_archive_and_authoring_layout`, Chromium | Recuperação de fonte, helper, pin, testes e support. ZIP sem alterações permanece byte por byte. Chromium publica e recupera duas revisões. O teste Python reabre a autoridade com a publicação original. |
| F3 · Gate e contratos | Chromium, testes anteriores de contrato e UNIQUE | AND e OR divergiram no caso limite previsto. Condições agrupadas mistas, parâmetros, duas regras e default preservaram comportamento da CLI à UI e de volta à CLI. Required outputs, pós-condições, tipo semântico e bindings permaneceram iguais. Expressões fora da gramática visual ficam em edição avançada. |
| F4 · interface | Chromium e capturas | Builder com área central, anatomy e catálogo recolhíveis, arquivos, contrato, autorização, teste e histórico. Viewport estreita verificada. |
| F5 · quatro fluxos e equivalência | `verification/browser.mjs` | Python escreveu e autorizou código novo. Agent simulado recebeu Markdown e publicou resumo. Human aguardou e aceitou ação e campo novos. Gate decidiu a partir de artifacts JSON e distinguiu falhas técnicas. Packages SDK e Studio passaram pelo fluxo inverso. |
| F6 · documentação | `bash verification/check_developer_guide.sh` em venv e dados temporários | Tutoriais Deterministic, Agent, Human e Gate executados. O ambiente 3.14.4 foi criado com uv offline e pins de requirements. A revisão didática rodou pelo Studio com result=10. |
| F7 · regressão e release | `verification/run.py`, dois smokes OpenCode, `sha256sum -c` | Fixtures, 86 testes Python, exploração e Chromium. OpenCode CLI real com provider local simulado, nos perfis textual e com ferramenta de arquivo. O inventário cobre o snapshot local. |

Comandos reproduzíveis a partir da raiz:

```bash
.venv/bin/python verification/run.py
bash verification/check_developer_guide.sh
.venv/bin/python verification/check_opencode.py /caminho/para/opencode
.venv/bin/python verification/check_opencode_tools.py /caminho/para/opencode
sha256sum -c releases/foundation-v2.0.0.sha256
```

Os limites estão registrados em Arquitetura e Release. As evidências verificam o build e as decisões nas execuções exercitadas. A aprovação exige uma decisão do operador local, cujo Python roda nas permissões do host. Telemetria de programas é observacional. A exploração formal é finita e tem escopo de lifecycle e autoridade. [Log da suíte](evidence/foundation-v2.0.0.log) · [Guia reproduzido](evidence/foundation-v2.0.0-developer-guide.log) · [Release](../releases/foundation-v2.0.0.md)

Em uma rodada, Chromium anunciou o endpoint CDP no stderr e o harness expirou esperando o arquivo de porta. O harness agora aceita o anúncio de loopback do processo que iniciou, além de verificar o arquivo. O diagnóstico foi retido. [Falha de inicialização](evidence/foundation-v2.0.0-chromium-startup.log)
