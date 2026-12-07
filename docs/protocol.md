# Protocolo do laboratório v1

## Identidade e contratos

- **ComponentRef** identifica o contrato e a definição publicados por `id`, `version` e `digest` SHA-256 do JSON canônico. O executor ou o ambiente não são incorporados a esse digest.
- **ImplementationRef** contém `kind`, `id` e `digest`. A publicação grava a referência junto da definição. Para programa registrado, o digest cobre código Python, tipo, modelos permitidos, opções canônicas e allowlists. Bundles gerados pelo SDK também incluem a identidade do adapter SDK, os módulos locais de runtime, as versões verificadas das dependências declaradas e a versão exata do Python. Para estratégia nativa, o identificador é `studio.gate` ou `studio.human`, com digest do código de estratégia e interpretador. O catálogo expõe o pin. Para executar é preciso que a implementação disponível corresponda à publicação. Mudar o alias, suas opções ou o programa exige uma nova versão do componente ou a restauração do conteúdo pinado.
- **ExecutionManifest** copia as duas referências para uma ativação e acrescenta digests do núcleo e schemas, inputs, parâmetros resolvidos, política e, quando aplicável, prompt. `implementation_digest` continua sendo o digest do núcleo que supervisiona a execução. O campo de compatibilidade `adapter_digest` repete o digest da Implementação registrada. A autorização de retry e resume verifica o manifesto e a publicação antes de iniciar outro segmento.

A serialização canônica usa UTF-8, chaves ordenadas por Python, separadores compactos, Unicode direto, números finitos e nenhuma normalização Unicode. Clientes podem reutilizar a referência recebida na publicação. Repetir a publicação com o mesmo conteúdo e a mesma implementação é idempotente. Mudança em um dos dois com o mesmo ID e versão gera HTTP 409. Revisões M5 sem pin continuam disponíveis para consulta e histórico. Consulte as instruções de upgrade da [baseline Foundation v1.0](../releases/foundation-v1.0.md).

O limite por mensagem e por arquivo é 1 MiB, com até 32 níveis de nesting JSON. O parser rejeita chaves duplicadas, strings Unicode inválidas, números não finitos e campos ou valores que correspondam aos padrões de credenciais do laboratório. Erros retornam código, caminho e mensagem. Dados de teste devem ser não confidenciais. Segredos opacos em texto livre exigem classificação na origem.

| Documento | Uso |
|---|---|
| [Definição lab:1](../examples/step-definition.schema.json) | Estrutura pública de identidade, implementação discriminada, contrato e política |
| [Protocol v1](../examples/protocol-v1.schema.json) | Comandos, fixture, referência exata, sinal, proposta, erro, evento, instância, tentativa, manifesto e snapshot de execução |
| [Resultado lab:1](../examples/step-result.schema.json) | Envelope terminal, resultados discriminados e regra de outputs vazios em falha |
| [Validação do perfil](../studio/domain.py) | Estrutura das estratégias, direções, caminhos, schemas por porta, compatibilidade, resolução de parâmetros e guardas |

Campos opcionais ausentes permanecem ausentes. `null` só é um valor válido quando permitido. Parâmetros omissos com default são resolvidos uma vez. Portas desconhecidas, violações de schema, resultado desconhecido ou faltante e outputs obrigatórios ausentes falham. O schema da porta cobre o valor inteiro. Para `cardinality: "collection"`, esse valor é um array. Cada artefato ou referência também é validado individualmente. Uma referência lógica possui `kind=reference`, `semantic_type`, `locator` e `revision`. O laboratório transporta esses identificadores sem desreferenciar recursos externos.

O perfil admite tipo, propriedades, required, additionalProperties, items, enum/const, limites de valor, comprimento e cardinalidade. Expressões regulares aceitas incluem os dois padrões dos exemplos e padrões literais simples. Referências remotas a schemas e palavras-chave fora da lista fechada falham na publicação. Para artefatos, semantic type, formato/MIME, tamanho e digest devem coincidir. O consumidor pode exigir UTF-8, tamanho máximo, conteúdo não vazio e títulos Markdown. Formatos binários transportam bytes com identificação declarada. A validação semântica de PDF/Parquet depende de validadores específicos futuros.

## Estratégias e bindings

| Estratégia | Entrada privada e proposta |
|---|---|
| script | Executa a implementação registrada com JSON em stdin. O resultado de negócio e os valores vêm da resposta JSON, mesmo quando o processo retorna zero. |
| agent | Passa contrato, bindings, modelo e prompt enriquecido à implementação registrada. A mesma interpretação de resposta usada por script materializa saídas. `lab.fake-agent` é um programa determinístico de fixture. |
| human | A primeira invocação propõe Waiting. A assinatura é `<execution_id>.review`. Uma resposta validada e persistida fornece o checkpoint. `form_response.field` mapeia um campo na porta pública. Sem binding, usa-se o nome da porta. |
| gate | A forma anterior avalia um booleano e usa `on_true`/`on_false`. M7 acrescenta de uma a 32 regras `{when,result}`, `hit_policy=UNIQUE` e `default` explícito. Nenhuma correspondência seleciona o default; mais de uma é erro técnico. Bindings expression produzem dados e value repassa um input homônimo. |

Bindings de entrada aceitam `target=value`, `file` para um artefato individual ou `json_file`. Paths ficam abaixo de `inputs/`. As saídas de arquivo usam `source=file` ou `json_file` abaixo de `outputs/`. Saídas sem binding usam `value`. Agent também pode mapear `structured_response.field`. A publicação rejeita campos de resposta ambíguos, caminhos fora da área da tentativa e combinações indisponíveis. Para Gate, uma saída obrigatória comum ou exigida por uma das variantes configuradas precisa de expressão ou input homônimo. O passthrough requer identidade semântica, representação, formato e cardinalidade compatíveis e rejeita conjuntos explícitos de tipos JSON disjuntos. A análise não tenta provar valores produzidos por expressões, scripts ou agentes nem a presença de inputs opcionais em todas as execuções. A validação de saída continua obrigatória. Bindings de diretório, git_diff e comandos vindos do usuário ficam fora do perfil.

### Contrato privado das implementações registradas

O operador indica um manifesto adicional com `--implementations caminho/registry.json`. Cada entrada usa um ID, `kind` (script ou agent), `entry` (arquivo Python relativo ao pacote), e opcionalmente `models`, `logs`, `metrics` e `options`. O registro rejeita sobreposição de IDs e entradas fora do diretório. O processo lê o código na inicialização, calcula o digest e copia os bytes revisados para o staging da tentativa. O manifesto da execução fixa o digest da implementação e das opções, além dos digests do núcleo e dos schemas. Um retry ou resume só autoriza a implementação pinada. O cliente HTTP só seleciona IDs. O operador responde pela revisão do código e pela proteção dos arquivos locais.

O stdin contém `protocol_version`, request v1 validado, `contract`, `bindings` e `options`. Agent recebe também o nome do `model` e o `prompt` completo com contrato, campos de resposta e inputs/parâmetros resolvidos. Arquivos de entrada estão disponíveis nos caminhos dos bindings. As opções ficam do lado do operador e devem conter apenas configuração não confidencial. O stdout recebe um JSON com `result` e `outputs`. Um script pode emitir um `log` curto permitido de antemão. Stderr arbitrário é resumido sem revelar conteúdo. Agent pode retornar código 78 para indicar indisponibilidade. As demais saídas não zero representam falha técnica.

- Para `value` e `json_file`, devolva o valor JSON indexado pelo nome da porta. Em `json_file`, o runtime escreve e recolhe o arquivo usando o binding.
- Para `file`, devolva texto UTF-8 ou um objeto com `base64`. O runtime materializa os bytes no caminho do binding, valida conteúdo e publica a referência por hash. Arquivos binários inline ficam sujeitos ao limite da mensagem codificada.
- Para `structured_response`, devolva o valor usando o nome de campo indicado no binding. Use o nome da variante escolhida em `result`. O núcleo rejeita campos desconhecidos, variantes desconhecidas, ausência de outputs obrigatórios e pós-condições falsas.

A revisão M5 introduziu CSV UTF-8 como formato compartilhado. A validação usa parser CSV estrito e número consistente de colunas. As garantias por domínio continuam no contrato da porta, como limites de tamanho ou a exigência de um artefato para a variante VARIANCE. Os dois pacotes demonstram o mecanismo sem alterações no núcleo para instalar seus IDs ou adaptar seus bindings. [Registro e definições de exemplo](../examples/generalized/registry.json)

### Adapter gerado pelo Step SDK

Uma função determinística decorada vira uma entrada Python registrada do tipo `script`. O bundle contém os bytes do módulo autoral e o adapter privado, lê o mesmo pedido JSON de uma implementação registrada e devolve `result` e valores de saída. O executor continua no processo filho existente. stdout de autoria é capturado e descartado para reservar o canal da resposta; logs devem usar `StepContext`. O runtime converte Enum/dataclass de input para os tipos anotados, materializa arquivos pelos bindings, e converte dataclass/Enum retornados de volta para JSON.

O bundle aceita um único arquivo autoral com imports da biblioteca padrão e do pacote `factory`. Cada nome e digest de adapter é pinado. SDK e CLI criam uma entrada no manifesto do operador apenas localmente; o endpoint do Studio não aceita código. `factory.testing.run_step()` cria um `StepRunner` temporário, publica uma revisão temporária imutável e executa o worker real. A captura do resultado inclui a referência validada e os bytes de artifacts produzidos, mas apaga o estado temporário ao retornar. Para persistir a execução, passe um diretório `data=` deliberadamente.

O contexto não possui autoridade de lifecycle. `progress()` encaminha um marco pelo canal separado já existente. Logs e métricas seguem allowlists estáticas extraídas da fonte confiável, então o autor não implementa sockets, protocolo, heartbeat, rate limits ou backpressure. `cancelled()` é apenas um sinal cooperativo; o watchdog, o hard deadline e o encerramento do grupo continuam sob autoridade do runtime. Detalhes de inferência, APIs e comandos estão em [docs/sdk.md](sdk.md).

Precondições e invariantes são predicados booleanos sobre `inputs` e `parameters` imutáveis. Pós-condições recebem também `outputs` e `result`. O escopo do Gate acrescenta `rule` para bindings. A gramática admite acesso a propriedades declaradas por ponto, escalares, comparações, conjunção/disjunção, negação com `not` e ternário simples como `rule ? "APPROVED" : "REJECTED"`. Nomes e operações desconhecidos falham. Uma expressão tem até 400 caracteres e 64 nós AST. Chamadas, imports e acesso a objetos Python são rejeitados. As comparações ordenadas exigem operandos compatíveis. Predicados que dependem de fatos externos exigiriam outra implementação.

A política aceita heartbeat, prazo de progresso opcional, prazo da tentativa e da execução, prazo humano, backoff, número máximo de tentativas e grace. A execução inclui espera e retries, até 30 dias. O segmento de retomada humana recebe nova geração e conserva o orçamento de retry. O perfil recusa declarações não vazias de permissions, requirements ou effects. A única mutação injetada para reconciliação é um recibo em tabela local de teste, com chave estável por execução.

### Telemetria durante a execução

Um programa registrado pode criar `Telemetry(context)` depois de ler o stdin. O módulo é fornecido pelo host da tentativa. O descritor de datagrama e o limite da mensagem vêm do campo privado `telemetry` criado pelo runner. Um único frame JSON v1 cabe em um datagrama de até 2.048 bytes. A tentativa e a geração vêm do próprio canal e não são campos controlados pelo programa.

```python
from telemetry_client import Telemetry

observations = Telemetry(context)
observations.log("Reading inventory counts")
observations.progress(1)
observations.metric("inventory_delta", -3)
```

- **Log** aceita mensagem estática da lista `logs` do registro e nível `debug`, `info`, `warn` ou `error`.
- **Métrica** aceita nome da lista `metrics` e número finito entre −10¹⁵ e 10¹⁵. Não há rótulo ou payload livre.
- **Progresso** aceita inteiro positivo, crescente por tentativa, até 2³¹−1. A autoridade valida geração e prazos, registra `Progress` e atualiza o relógio de progresso. O marcador é relatado por código confiável. Ele não renova lease, não estende o hard deadline e não comprova correção do resultado.

O envio é não bloqueante e o SDK retorna `False` se o datagrama exceder o limite ou se não puder enfileirar. O receptor processa até 64 frames por janela de um segundo por tentativa, limita o drain após encerramento e descarta mensagens inválidas, acima da taxa ou fora das allowlists. Logs e métricas aceitos passam pela fila de 256 itens do publicador e são observações best effort. O contador de descartes cobre o que o runtime observou. Datagrama recusado no processo emissor pode ser contado pelo autor via retorno do SDK. O heartbeat e o watchdog usam canal próprio. O programa continua reservando stdout para o JSON de resultado.

O exemplo de conciliação usa o SDK com allowlists explícitas. Não coloque credenciais ou dados confidenciais em mensagens, medidas ou configuração. As allowlists e o filtro de padrões impedem que campos livres e mensagens arbitrárias entrem no journal. [Exemplo executável](../examples/generalized/reconcile.py)

## Interface HTTP

O servidor aceita loopback, Host local e Origin correspondente quando presente. Mutações usam `Content-Type: application/json`. A identidade humana é o papel passado ao iniciar o serviço. O navegador não pode escolher o ator de um sinal. Qualquer cliente local com acesso ao serviço age como esse papel. O laboratório não fornece autenticação individual.

| Operação | Entrada e retorno |
|---|---|
| GET /api/catalog | Templates, fixtures, revisões publicadas, papel local e até 100 execuções recentes |
| POST /api/parse | Validação sintática estrita e de conteúdo na entrada do editor |
| POST /api/validate | Definição, devolve referência candidata após validação completa |
| POST /api/definitions | Definição, publica ou devolve revisão idêntica |
| POST /api/runs | Comando `run` v1, devolve `execution_id`. Cada chamada cria nova execução. Inputs semanticamente inválidos produzem terminal FAILED com erro estruturado. |
| GET /api/runs/{id} | Snapshot com instância, manifesto, estado, tentativas, métricas e terminal quando disponível |
| GET /api/runs/{id}/events | SSE com snapshot e lote de eventos. `id` é o cursor persistido. A reconexão aceita Last-Event-ID ou `?after=N`. |
| POST /api/runs/{id}/cancel | Objeto com `protocol_version="1.0"`. Revoga a geração. A limpeza registra liberação ou quarentena. |
| POST /api/signals | Comando `signal` v1. Valida papel, assinatura, variante e campos antes de consumir. Uma duplicata idêntica recebe confirmação idempotente. |
| GET /api/runs/{id}/artifacts/{port} | Bytes publicados, após reverificar hash e tamanho. Para coleções, acrescentar /{index}. |

Exemplo de execução no console do navegador do próprio Studio, usando a referência efetivamente publicada:

```javascript
const catalog = await (await fetch("/api/catalog")).json();
const gate = catalog.templates.gate;
const activation = await (await fetch("/api/runs", {
  method: "POST",
  headers: {"Content-Type": "application/json"},
  body: JSON.stringify({
    protocol_version: "1.0",
    definition_ref: gate.ref,
    fixture: gate.fixture
  })
})).json();
const stream = new EventSource("/api/runs/" + activation.execution_id + "/events");
stream.onmessage = event => {
  const snapshot = JSON.parse(event.data);
  if (snapshot.run.terminal) {
    console.log(snapshot.run.terminal.status, snapshot.run.terminal.result);
    stream.close();
  }
};
```

## Autoridade e recuperação

A [tabela de transições](../studio/lifecycle.py) é usada a cada mudança de estado. O journal recebe a mudança junto com o snapshot em uma transação SQLite. Na conclusão, a transação inclui os bytes, descritores, evidência e evento terminal. O cursor do evento é a fonte de replay. A fila limitada de telemetria tem contador de descartes. O cliente exibe dados correlacionados por execução e geração. O status determina SUCCESS, FAILURE, CANCELLED ou SKIPPED. O campo separado `result` expressa a decisão de negócio.

O supervisor independente lança o worker em grupo de processos próprio. Ele usa relógio monotônico e recebe renovações por pipe privado. Perda do pai, vencimento ou STOP iniciam TERM e depois KILL conforme grace. Em Linux, o supervisor adota descendentes órfãos e recolhe seus estados de saída. O control plane indexa o próximo vencimento por execução. O heartbeat é sequenciado. Só a geração ativa e ainda autorizada o renova. Progresso exige marco crescente. Antes do commit são conferidos geração, lease, prazo absoluto, timeout de progresso e contrato.

Na recuperação, esperas e deadlines vêm do disco. Um segmento interrompido só é repetido dentro do orçamento e com recursos liberados. Um diretório sem recibo de parada fica em quarentena. Bytes em staging com recibo confirmado podem ser descartados após a reabertura porque nenhuma referência pública aponta para staging. Os digests do núcleo, da implementação registrada e dos schemas impedem retomar com código diferente. Revisões publicadas e terminais anteriores continuam consultáveis. O relógio deve permanecer confiável entre boots. Corrupção da base, indisponibilidade continuada de disco e falha simultânea do supervisor e host exigem recuperação operacional externa.

## Integrações opcionais de modelo

`local.model` usa `--model-port PORTA` e POST /api/generate em loopback com `stream=false` e `format=json`. O campo `response` contém a resposta do protocolo privado. A ponte lê ainda o formato histórico `markdown` e `metadata` da primeira fixture. A verificação usa um servidor HTTP stub.

O [adaptador para OpenCode](../adapters/opencode/entry.py) é instalado pelo mesmo registro de implementações. O perfil exercitado usa OpenCode 1.19.5, um binário real pinado por SHA-256 e um endpoint OpenAI-compatível já preparado em loopback. O adaptador inicia um processo supervisionado por tentativa, com configuração temporária, ferramentas negadas e plugins externos desabilitados. Ele passa o prompt por stdin e converte eventos JSON de texto em uma proposta. O runner ainda valida contrato, artefatos, pós-condições e lease. O comando de integração usa o binário real e um provedor de modelo simulado. A configuração e as instruções estão no [guia do adaptador](../adapters/opencode/README.md).

## Limites

A autoridade e o fencing são locais a uma execução e ao diretório de dados com lock exclusivo. A terminação de grupos cobre os programas confiáveis do registro em Linux. Isolamento entre tenants, código hostil, processos que escapam deliberadamente do grupo e fencing de recursos compartilhados requerem outro ambiente. A execução registra consumo do grupo onde mensurável, bytes inline e duração. Produção de tokens, custo de modelo, conteúdo de stdout arbitrário e qualidade intelectual do Markdown não são estimados. A19 testa a aplicação servida. O HTML offline original conserva exclusivamente seu papel de referência.
