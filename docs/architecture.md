# Arquitetura da Step Foundation

Um Step recebe dados e parâmetros explícitos, executa um comportamento isolável e devolve dados e um resultado de negócio. Seu contrato descreve o que aceita e o que garante. Essa interface permite usar o mesmo componente em diferentes domínios, com chamadas diretas ou por uma futura composição.

## Modelo conceitual

| Conceito | Responsabilidade |
|---|---|
| StepDefinition | Definição canônica JSON com identidade, contrato, bindings, implementação e política |
| ComponentRef | Referência exata a uma revisão, composta por ID, versão e digest da definição |
| StepInstance | Uso de uma revisão com parâmetros resolvidos e política aplicável à ativação |
| StepExecution | Uma ativação lógica com ID, manifesto, estado, histórico e resultado terminal |
| StepAttempt | Um segmento computacional com geração, prazo e autorização próprios |
| ExecutionManifest | Registra definição, implementação, package quando presente, ambiente, protocolo, release, inputs e parâmetros |

Entradas e saídas são portas tipadas. Valores JSON circulam no envelope. Um ArtifactRef identifica bytes verificados por checksum e traz formato e tipo semântico. Um binding faz a passagem entre o contrato público e o formato privado da implementação, como um arquivo no diretório da tentativa. Parâmetros configuram a ativação. O runtime resolve defaults e valida valores antes da execução.

Resultados de negócio discriminam saídas e pós-condições. São também as saídas de controle do diagrama. O estado técnico indica o que ocorreu com a execução. Um Gate pode devolver `REJECTED` com estado técnico `SUCCEEDED`.

## Estratégias

| Estratégia | Entrada e comportamento | Saída e limites |
|---|---|---|
| Deterministic | O supervisor inicia Python registrado e entrega valores e arquivos declarados. O wrapper do SDK converte argumentos e injeta `StepContext` quando solicitado. | A função propõe valores, artifacts ou um `StepOutcome`. Código Python executável exige confiança do operador local. |
| Agentic | Um adaptador registrado recebe missão, modelo, prompt, bindings e instruções do contrato. | O runner valida a proposta estruturada e os arquivos produzidos. As fixtures simuladas exercitam o protocolo. OpenCode é opcional e a qualidade de um modelo exige avaliação própria. |
| Human | A primeira tentativa persiste a assinatura e entra em `WAITING`. Um sinal correlacionado e aceito antes do prazo abre outro segmento. | A ação é o resultado de negócio. Campos e pós-condições da ação são validados. O perfil local usa o papel configurado no serviço. |
| Gate | O avaliador canônico usa inputs, valores extraídos de artifacts JSON e parâmetros. Hit policy `UNIQUE` evita decisões concorrentes. | Uma regra correspondente ou o default escolhe o resultado. Mais de uma correspondência, tipo inválido ou expressão inválida produz falha técnica. |

## Código e fronteiras

```mermaid
flowchart LR
    SDK["Python SDK / CLI"] --> Definition["StepDefinition e validador"]
    UI["Studio HTTP / Builders"] --> Definition
    UI --> Snapshot["Snapshot por digest"]
    Snapshot --> CLI["Autorização local pela CLI"]
    CLI --> SDK
    Definition --> Registry["Registry e package publicado"]
    Registry --> Runner["StepRunner"]
    Runner --> Strategies["Estratégias e supervisor"]
    Strategies --> Runner
    Runner --> SQLite["SQLite: execução, eventos e artifacts"]
    SQLite --> UI
```

| Área | Implementação |
|---|---|
| SDK, Definition Builder e inferência | `factory/model.py`, `factory/builder.py`, `factory/schema.py`, `factory/runtime.py` |
| Autorizações, pacote e CLI | `factory/authoring.py`, `factory/packages.py`, `factory/runtime_identity.py`, `factory/cli.py` |
| Definição, contratos e protocolo | `studio/domain.py`, `studio/wire.py`, schemas em `examples/` |
| Registry e persistência | `studio/store.py` e `studio/implementations.py` |
| Runner, estratégias e supervisão | `studio/runner.py`, `studio/lifecycle.py`, `studio/worker.py`, `studio/strategies.py`, `studio/supervisor.py`, `studio/expressions.py` |
| Artifacts, telemetria e interface | `studio/artifacts.py`, `studio/telemetry.py`, `studio/telemetry_client.py`, `studio/server.py`, `ui/` |
| Adaptadores, exemplos e testes | `adapters/opencode/`, `examples/implementations/`, `examples/reference_steps/`, `verification/` |

## Lifecycle e responsabilidade

1. **Autoria e build.** A CLI carrega fonte já confiável. No Studio, a análise estática apenas lê a assinatura. O operador autoriza o snapshot por digest e só então a CLI carrega a fonte e chama o SDK. Python importado pode executar código de módulo com as permissões locais do operador.
2. **Validação e teste.** O validador verifica a definição e a compatibilidade dos bindings. O Test Lab fixa uma revisão em um Registry isolado e roda o mesmo StepRunner usado para produção local de evidência.
3. **Publicação.** O Registry grava definição, pin da implementação, associação ao package e ZIP na mesma transação SQLite. O par ID e versão é imutável.
4. **Execução.** READY valida dados, parâmetros e precondições. O runner concede uma geração com lease e prazo absoluto. Heartbeats renovam a autorização vigente dentro do prazo. O watchdog do supervisor pode interromper o grupo de processos independentemente da lógica de negócio.
5. **Espera, retry e cancelamento.** Human libera a tentativa enquanto espera. Retry mantém o ID da execução e abre tentativa com geração nova. Cancelar revoga antes de terminar a limpeza. Fencing bloqueia commits de gerações anteriores. Um supervisor separado controla o encerramento local e registra o estado de limpeza.
6. **Commit.** Em FINALIZING, o runtime valida variante, portas, bytes e pós-condições sob autorização vigente. O commit associa o resultado, os artifacts e o evento terminal. Logs, progresso e métricas têm transporte independente e não concedem autoridade.

O desenvolvedor define e testa o comportamento e as propriedades do domínio. A plataforma verifica contratos e controla a execução e o commit no perfil local. Os testes A20 exploram um modelo finito com limites explícitos. A supervisão local e o registro de processos têm limites diferentes dos de um sandbox de host. Consulte a matriz e os testes de conformidade. [Relatório de verificação](../verification/runtime-report.md)

## Persistência e identidades

| Conteúdo | Local e recuperação |
|---|---|
| Rascunhos em edição | **Save draft** grava definição e estado do editor no armazenamento local do navegador. Uma aba pode retomar após recarregar com **Load draft**. |
| Snapshots, importações e aprovações | Diretórios `authoring/snapshots`, `authoring/packages` e `authoring/approvals` abaixo de `--data`. Sobrevivem ao restart. |
| Registro confiável | Manifesto opcional passado em `--implementations`, mais registro da CLI em `authoring/implementations.json` para a mesma pasta de dados. Scripts instalados ficam em `factory-implementations/` ao lado do manifesto correspondente. |
| Revisões e packages | `studio.sqlite3` no diretório de dados. Tabelas `definitions`, `implementation_pins`, `package_objects`, `package_pins`. Versions exporta o ZIP original. |
| Artefatos | Tabelas `blobs` e `descriptors` para bytes e descritores publicados. `attempts/` contém staging da tentativa. |
| Execuções, logs e telemetria | `runs` e `events` em SQLite. O Studio acompanha eventos via SSE com cursor. O processo restaura a autoridade local, incluindo execuções publicadas em WAITING. |
| Testes de drafts | `draft-runs/` sob `--data`, com um store temporário por teste. Permanecem disponíveis enquanto o servidor conserva o teste. Após restart, execute novamente o snapshot autorizado para habilitar publicação. |

O digest da definição identifica o JSON canônico. O digest da implementação identifica código registrado e configuração executável. O ambiente fixa Python e os arquivos das dependências. O digest lógico do package cobre o manifesto e seu inventário, enquanto o digest do arquivo cobre os bytes ZIP. O digest do snapshot de autoria cobre caminho de entrada, alterações e, se houver, o ZIP base. O digest da release supervisora serve à auditoria. O protocolo fixa a compatibilidade dos envelopes. [Step Packages](packaging.md)

## Histórico de decisões

## M0 · perfil local

O kit traz especificação, contratos iniciais, quatro pares de fixtures e um simulador offline. A checagem inicial `python3 verification/check_fixtures.py` aprovou os quatro pares. A evidência do simulador permanece em verification/VERIFICATION.md. O alvo de implementação é um serviço local com persistência entre inicializações.

| ADR | Decisão | Motivação e consequência |
|---|---|---|
| 01 | Python, SQLite, processos POSIX e HTML/JS servido em loopback | Um comando inicia o laboratório. Transações locais e um único dono do diretório tornam inspecionável a autoridade. Escala horizontal e sandbox multiusuário ficam para outro perfil. |
| 02 | Porta pública tipada, binding privado e referências por conteúdo | O schema inicial admite objetos de binding arbitrários. Um perfil fechado verifica direção, estratégia, caminho, predicados e capacidades efetivamente implementadas. Recursos ou permissões desconhecidos impedem publicação. |
| 03 | Catálogo imutável por id/versão, referência exata com SHA-256 | O editor mantém rascunhos. Uma execução fixa definição, instância, parâmetros resolvidos, política, inputs e implementação. Nova execução recebe nova identidade. |
| 04 | Estado, evento terminal e publicação dos bytes na mesma transação SQLite | Bytes de saída são preparados em diretório por tentativa. Resultados públicos só podem referenciar bytes verificados. O limite de tamanho permite a transação local única. |
| 05 | Relógio do receptor, prazo absoluto, geração crescente, supervisor fora do processo de negócio | Heartbeat renova uma autorização limitada. Progresso exige marco distinto. Suspensão humana encerra o segmento. Cancelar revoga antes de concluir a limpeza. |
| 06 | Estratégias registradas e privilégios mínimos | Deterministic usa script fixo, Agentic começa com adaptador fake identificado, Human usa um papel local configurado, Gate usa expressão declarativa limitada. Nenhuma credencial faz parte do envelope. |
| 07 | Eventos persistentes com cursor para SSE, telemetria separada | O cliente recupera a história mesmo se perder uma notificação. A instrumentação é do runner. |
| 08 | Semântica de referência finita, testes da implementação e experimento negativo | A conservação de tokens e a terminalidade podem ser exploradas dentro de limites. Composição, substituição e liveness distribuída exigem outras hipóteses. |

### Metamodelo e invariantes

A definição compõe identidade, metadata, contrato, estratégia, bindings e política. Uma instância referencia a revisão exata e fixa parâmetros. Uma ativação cria uma execução lógica com manifesto. Uma tentativa obtém geração e um diretório próprio. A retomada humana cria segmento novo sem gastar retry. O executor apenas propõe. O runner valida e publica.

O token de controle ocupa um único estado de E02. READY exige dados, predicados e autoridade. RUNNING e FINALIZING detêm a autorização atual. WAITING detém uma assinatura e um prazo. RETRY_WAIT conserva a identidade e aguarda backoff. CANCELLING revoga a autorização. Os quatro terminais são absorventes. Uma proposta exige a geração atual, lease vigente, outputs válidos e pós-condições verdadeiras. O recurso de computação é liberado ou colocado em quarentena. Os dados publicados são fatos imutáveis. A tabela executável ficará em studio/lifecycle.py.

### Ambiguidades resolvidas

* O pedido de estratégia agentic e a decisão D7 admitem o fake determinístico obrigatório. O catálogo e o manifesto devem explicitar o adaptador. Chamadas a provedores dependem de configuração e autorização externas.
* JSON Schema de definição não especifica linguagem de predicados, efeitos executáveis nem interpretação de referências. O perfil publicado em docs/protocol.md delimita a gramática, as representações e a validação.
* A aceitação distingue reinício de falha do host. O perfil suporta reabertura da base e supervisão de processos locais. A21–A27 permanecem requisitos futuros.
* Rejeição de negócio usa SUCCEEDED com variante REJECTED. Uma entrada inválida ou evidência insuficiente produz erro técnico. Não há executor EndEvent, serviço Handoff ou relógio de simulação na interface operacional.

### Sequência e matriz inicial de rastreabilidade

| Casos | Módulo responsável | Evidência prevista |
|---|---|---|
| A01–A03 | domain, registry, protocol | publicação, colisão, parâmetros, valores, referências e variantes |
| A04–A06 | executors, artifacts | processo real, Markdown, materialização e integridade |
| A07–A10 | runner, lifecycle | restart humano, guardas, sucesso negativo, retries |
| A11–A14 | runner, supervisor, store | tempo controlado, processo real travado, cancelamento e falhas de commit |
| A15–A18 | events, runner, store | cursor, métricas, fencing, reconciliação e manifesto |
| A19 | Studio e HTTP | navegador real contra serviço local |
| A20 | exploration | estados alcançados e contraexemplo mínimo |
| A21–A27 | composição e produção | adiados conforme verification/acceptance.md |

M1 valida o domínio antes do runtime. M2 exercita o protocolo antes da interface. M3 testa o navegador. M4 explora estados e injeta falhas. M5 revê discrepâncias e repete a suíte. O relatório final detalha testes e limites por ID.

M1 · `python3 -m unittest verification.tests.test_domain -v` aprovou 3 testes, incluindo os quatro pares completos, resolução dos parâmetros, referência imutável, coleções, ausência/null e erros com caminho. O núcleo usa validação estrutural e guardas sem acesso a rede ou filesystem.

M2 · `python3 -m unittest discover -s verification/tests -v` aprovou 18 testes em 5,390 s. O script rodou em processo separado. O agente de fixture publicou bytes UTF-8 e o consumidor os leu por binding. O teste de watchdog verificou ambos os PIDs após o término. A retomada humana reabriu a base e criou uma segunda tentativa sem consumir retry.

M3 · `python3 verification/run.py --browser` aprovou A19 nos quatro modelos em Chromium contra um servidor HTTP temporário. O teste baixou e reimportou as definições, baixou o Markdown, inspecionou tentativas, métricas e timeline, retomou Human após reload e exerceu cancelamento e falha. A fixture de cancelamento publica grace de 0 s para verificar encerramento forçado dentro da janela de teste.

M4 · `.venv/bin/python verification/run.py` aprovou as fixtures, 26 testes em 10,141 s, exploração de 1.057 estados/2.332 arestas e os fluxos Chromium. Foram injetadas saídas abruptas no staging, dentro da transação e após COMMIT antes da notificação. O ensaio independente suspendeu o processo inteiro do control plane com SIGSTOP e verificou a morte do grupo de negócio por outro processo.

## M5 · generalização e conformidade

| ADR | Decisão | Consequência |
|---|---|---|
| 09 | Registro de implementação no limite da infraestrutura | O domínio valida a definição sem conhecer IDs de fixtures. Publish e validate consultam o mesmo registro fornecido pelo operador. O processo filho recebe código congelado na inicialização. Cada ativação fixa o digest da implementação escolhida. |
| 10 | Resposta lógica de Script e Agent com coleta pelo binding | O programa propõe variante e valores nomeados. A infraestrutura aplica o path, formato e modo definidos, e o runner valida a variante, as portas e as pós-condições antes de publicar. |
| 11 | OpenCode como programa registrado opcional | O núcleo usa o mesmo protocolo JSON e o mesmo watchdog. O adaptador define perfil textual, executável pinado e provedor loopback. O ensaio usou binário real e provedor stub. |
| 12 | Comparação com modelo independente e traces do journal | O modelo distingue lease de reserva física e espera de cleanup. Os testes comparam arestas e traces observados. A implementação ignora recibos de limpeza de gerações obsoletas. |

A conciliação de estoque e o aviso de acessibilidade foram adicionados como pacote de exemplo. O núcleo ganhou suporte compartilhado a CSV. A instalação de cada componente usa o manifesto, a definição e a fixture, sem alterações no executor. O ensaio reproduziu o problema original mudando apenas os paths de saída do agente. O Markdown e o JSON passaram a ser gravados nos caminhos configurados.

A revisão final cobre A01–A20, as extensões M5a–M5d e os requisitos futuros A21–A27. [Matriz, evidências e limites](../verification/runtime-report.md)

## M6 · Foundation Release Hardening

| ADR | Decisão | Consequência |
|---|---|---|
| 13 | Identidade da publicação vincula identidade do componente e identidade da implementação | SQLite grava ambas na mesma transação. O digest do ComponentRef continua sendo o da definição. O programa ou a configuração resolvidos após restart têm de corresponder ao pin. Revisões anteriores sem pin permanecem históricas e exigem nova versão para executar. |
| 14 | Compatibilidade estática restrita a contratos estruturalmente verificáveis | Gate exige expressão ou passthrough homônimo para saídas obrigatórias comuns ou de uma das duas variantes selecionáveis. Passthrough valida identidade semântica, representação, formato, cardinalidade e disjunção de tipos JSON explícitos. Aceitação de valores e pós-condições continuam no commit. |
| 15 | Canal privado de observações por tentativa | Datagrama local não bloqueante, sem IDs definidos pelo emissor. Logs e métricas passam por allowlists e fila limitada. Só progresso monotônico da geração vigente vira evento de controle. Heartbeat, comando de parada e resposta terminal seguem canais próprios. |
| 16 | Evidência determinística do rollback e limpeza independente do harness | O teste de rollback usa relógio fixo, staging real e SQLite real para verificar ambos os commits sem espera de parede. Chromium preserva a falha primária e limita a espera de seus processos e conexão CDP. |

A suíte da release contrapõe pins antes e depois de restart, falha antiga sem pin, Gate impossível, observações live, backpressure e término real de tentativa travada. O explorador continua limitado ao lifecycle. [Matriz M6 e revisão de limites](../verification/runtime-report.md#m6--foundation-v10)

## M7 · Step SDK & Developer Experience

| ADR | Decisão | Consequência |
|---|---|---|
| 17 | `factory.build()` é o único Definition Builder Python | Funções e builders de Agent/Human/Gate geram o `StepDefinition` canônico e passam por `studio.domain.definition`. JSON continua sendo a interface do protocolo e nenhuma validação de contrato é duplicada no SDK. |
| 18 | Inferência estrutural conservadora com semantic types explícitos | Primitivos, Optional, listas/dicts, Enum/Literal, dataclasses e TypedDict têm projeções determinísticas. Missing, null, input opcional, default de função e Parameter permanecem distintos. Structured returns expandem para portas; um Output explícito mantém uma porta de objeto. Tipos incertos falham com caminho. |
| 19 | Wrapper Python como implementação confiável existente | Fonte autoral é embutida no entrypoint registrado, e os hashes do SDK/runtime e das dependências entram nas opções pinadas. Processo, request, supervisão, heartbeat, telemetria, contrato e commit permanecem os do M6. O SDK não possui autoridade ou worker próprios. |
| 20 | Gates M7 adotam hit policy UNIQUE e default explícito | Regras usam o parser restrito já utilizado pelo Gate. Nenhuma correspondência é decisão de negócio default. Dupla correspondência e erro de avaliação são falhas técnicas. A representação antiga de `rule`/`on_true`/`on_false` continua válida. |
| 21 | Lifecycle temporário de teste cria pin imutável sem publicar release | `run_step()` monta um registro e SQLite temporários e chama `StepRunner`. Resultado, artifacts e eventos vêm da execução real; nenhum `StepResult` sintético ou escrita persistente é usado por padrão. |

O pacote reduz a autoria mínima a um arquivo e uma função de cinco linhas. O builder materializa identity, metadata, schemas, bindings, resultado e política em JSON canônico. A tabela de esforço e os códigos completos estão em [docs/sdk.md](sdk.md); a análise anterior está em [docs/sdk-analysis.md](sdk-analysis.md).

A identidade da implementação gerada inclui os módulos do SDK e do runtime local que afetam sua execução, a lista de requisitos declarada, as versões instaladas e o Python exato. Import local ou de terceiro não é automaticamente empacotado. Alterar código ou a identidade do SDK em uma versão publicada retorna conflito ou `IMPLEMENTATION_CHANGED`; publique outra versão. Isso protege contra troca silenciosa, mas não preserva nem arquiva ambiente de host ou serviços externos.

O perfil Python é síncrono e de arquivo único. Não há sandbox e o CLI carrega código local confiável. `StepContext.cancelled()` fornece indicação cooperativa; o timeout e a terminação forçada ainda pertencem ao supervisor. Logs literais e nomes estáticos de métricas são extraídos da fonte e passam por allowlists. A UI e o schema público continuam sendo a fonte canônica; builders não mudam workflows, composição ou execução distribuída.

Os novos testes SDK não mudam o modelo abstrato de lifecycle. Regras do Gate adicionam avaliação de uma lista finita antes do mesmo resultado proposto e validado. A correspondência M7 e seus limites estão em [matriz de rastreabilidade](../verification/runtime-report.md#m7--step-sdk--developer-experience).

## M8 · SDK, packages e consumo de artifacts (release candidate)

| ADR | Decisão | Consequência |
|---|---|---|
| 22 | Bytes de Artifact seguem o staging privado existente | O wrapper grava bytes no path de saída declarado; checksum, limites, materialização e commit continuam no ArtifactStore e no runner. O envelope terminal não transporta binário em Base64. |
| 23 | Imports locais e dependências provisionadas são identificadas pelo conteúdo | A raiz explícita permite inventário multimódulo determinístico. Pins externos exatos são aceitos quando já provisionados; versão e hashes dos arquivos instalados participam da identidade de ambiente. Nenhum pacote é instalado durante uma execução. |
| 24 | Step Package é conteúdo verificável e sua associação à revisão é imutável | ZIP e manifesto são persistidos por conteúdo pelo Registry na publicação atômica. Import continua não confiável e `publish-package` exige ação local do operador. SHA-256 não é assinatura nem prova de origem. |
| 25 | Projeção de Artifact JSON é um binding da definição canônica | `project_json=True` valida o ArtifactRef e seu conteúdo, verifica checksum, faz parse e valida o schema da porta antes de entregar o valor tipado ao executor. O manifesto conserva a referência original. Não existe segundo contrato. |
| 26 | OpenCode continua sendo um adapter externo e opcional | O smoke usa o CLI real e Bubblewrap com provider simulado. Um perfil permite ferramentas apenas sobre snapshot descartável e publica atividade observada via telemetria existente. Shell permanece negado; rede do host não é isolada. |

O snapshot inicial **RC1** comprovou o que estava disponível naquela revisão; sua lacuna de UI e biblioteca foi posteriormente endereçada na RC2. O M8 revisado não inclui workspace management, credentials, efeitos externos ou integração com serviços de engenharia. Esses sistemas pertencem a camadas futuras e não são aceitação desta missão.

### RC2 · Step Foundation completion

A RC2 separa digest executável, ambiente, package, protocolo e release supervisora; fixa a implementação na revisão publicada; persiste o ZIP original no Registry; permite módulos locais e pins externos previamente provisionados; e executa oito componentes de referência pelo mesmo StepRunner. Build, Test e Versions têm vistas distintas; Agent, Human e Gate possuem Builders especializados ligados às definições canônicas.

O Code Builder, porém, só analisa estática e visualmente a assinatura do texto. Fonte arbitrária digitada no navegador não participa do package, do Test Lab ou da publicação. Esse fluxo foi deliberadamente mantido atrás da CLI confiável para preservar a fronteira de execução. A UI importa a definição do `.dfstep` como draft não confiável, mas ainda não restaura seus arquivos de autoria para edição. A RC2 permanece candidate até esse aceite visual/code-first ser completado através de uma autorização operacional revisável. Ver a [matriz M8 RC2](../verification/runtime-report.md#matriz-m8-rc2), [Step Studio](step-studio.md) e [release](../releases/foundation-v2.0.0-rc2.md).

Nenhuma transição de lifecycle abstrata foi adicionada; A20 continua explorando o mesmo modelo finito. A evidência empírica de package, telemetria, Chromium e adapters não é prova formal completa, assinatura de publisher, isolamento de host, registry distribuído ou perfil de produção.
