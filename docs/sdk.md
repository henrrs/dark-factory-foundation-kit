# Step SDK · autoria, execução e publicação

O SDK Python é uma camada de autoria sobre `StepDefinition` JSON. `factory.build()` produz a mesma definição que o runtime já publica. A função Python não cria uma classe de Step, um executor alternativo ou uma máquina de estados.

## Instalação local

Na raiz deste repositório, use o ambiente preparado para a Foundation:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

O SDK é importado diretamente do repositório e não precisa de dependência de empacotamento adicional. Os comandos começam por `.venv/bin/python -m factory step`.

```bash
.venv/bin/python -m factory step validate examples/m7/minimal.py
.venv/bin/python -m factory step inspect examples/m7/minimal.py
.venv/bin/python -m factory step build examples/m7/minimal.py --output /tmp/normalize-build
.venv/bin/python -m factory step test examples/m7/minimal.py --fixture examples/m7/minimal.fixture.json
.venv/bin/python -m factory step publish examples/m7/minimal.py --registry .factory/implementations.json --data .studio
```

Steps that use an externally registered Agent adapter must pass the same operator manifest to each lifecycle operation that resolves implementation availability:

```bash
.venv/bin/python -m factory step validate examples/m7/agent.py --implementations examples/m7/registry.json
.venv/bin/python -m factory step build examples/m7/agent.py --output /tmp/agent-build --implementations examples/m7/registry.json
.venv/bin/python -m factory step test examples/m7/agent.py --fixture examples/m7/agent.fixture.json --implementations examples/m7/registry.json
.venv/bin/python -m factory step publish examples/m7/agent.py --implementations examples/m7/registry.json --data /tmp/agent-state
```

Para um Step com imports relativos locais, use o caminho do arquivo de entrada como de costume. Módulos locais alcançáveis e inicializadores de pacote são incluídos no código executável pinado. Veja [o exemplo multimódulo](../examples/m8_multimodule/README.md).

`validate`, `inspect` e `build` carregam o módulo de autoria local. `test` executa por um `StepRunner` temporário com SQLite, supervisor, processos, validação, bindings e armazenamento de artefatos reais. Human pode receber `--signal-result APPROVED --signal-fields arquivo.json`; sem sinal, `test` devolve o snapshot durável `WAITING`. `--scenario retry_once`, `--scenario hang`, `--cancel-after 0.5` e uma política de teste curta permitem exercitar recovery, timeout e cancelamento.

`publish` grava um pacote confiável e a entrada correspondente em um manifesto de operador com rename atômico e lock local. Depois publica definição e pin no banco SQLite informado. Apenas um runtime pode possuir o diretório de dados. Pare o Step Studio antes de publicar em `.studio`, depois inicie o serviço usando o mesmo manifesto:

```bash
.venv/bin/python -m studio --implementations .factory/implementations.json
```

O Studio recebe fonte como snapshot para análise estática. A operação `factory step authorize DIGEST --data DIRETÓRIO`, executada pela CLI local, constrói e registra o executável que corresponde ao snapshot. O Test Lab e a publicação validam a identidade do mesmo package. Uma revisão publicada que já tenha um `script_ref` não pode substituir o arquivo daquele nome; altere a versão do componente. O CLI registra pacotes Python confiáveis no host. Essa confiança não é uma sandbox.

## Step determinístico mínimo

Código completo em [minimal.py](../examples/m7/minimal.py):

```python
from factory import step

@step(id="text.normalize", version="1.0.0")
def normalize(text: str) -> str:
    return text.strip().lower()
```

A função permanece invocável como Python comum:

```python
assert normalize("  DARK FACTORY  ") == "dark factory"
```

O builder gera o input `text`, o output `result`, schemas, resultado `COMPLETED`, política, bindings de valor e um identificador determinístico para a implementação. Nenhum JSON é escrito pelo autor.

## Múltiplos inputs, configuração e outputs

`Input` e `Output` podem sobrescrever semantic type, schema, representação, formato, cardinalidade, requiredness e path. Retorno `dataclass` ou `TypedDict` gera uma porta por campo. Um `Output` explícito mantém um objeto completo dentro de uma só porta.

Exemplo completo em [structured.py](../examples/m7/structured.py):

```python
from typing import Annotated
from factory import Output, Parameter, StepContext, step

@step(
    id="finance.summarize-balance",
    version="1.0.0",
    outputs=[Output("net", type=float, semantic_type="NetAmount@1"), Output("line_count", type=int)],
)
def summarize(
    credits: list[float],
    debits: list[float],
    rounding: Annotated[int, Parameter(default=2)],
    ctx: StepContext,
) -> dict[str, float]:
    net = round(sum(credits) - sum(debits), rounding)
    ctx.log.info("Balance summary computed")
    return {"net": net, "line_count": len(credits) + len(debits)}
```

O default Python `title="untitled"` é uma entrada opcional. Para configuração use `Annotated[T, Parameter(default=...)]`. Assim, default e ausência continuam distintos e um default de função não vira silenciosamente configuração.

## Artifact produtor

`Artifact` declara um output imutável e escolhe um path seguro como `outputs/report.md`. O runtime aplica os limites, verifica conteúdo e checksum, grava os bytes e só publica a referência JSON no commit terminal. Para `format="binary"`, uma função pode retornar `bytes`; o adapter grava os bytes diretamente no staging privado e a saída JSON contém somente a referência do artefato.

Código completo em [artifact.py](../examples/m7/artifact.py):

```python
from factory import Artifact, step

@step(
    id="report.render-coverage",
    version="1.0.0",
    outputs=[Artifact("report", format="markdown", constraints={"encoding": "utf-8", "nonempty": True})],
)
def render_coverage(component: str, coverage: float) -> str:
    return f"# Coverage report\n\nComponent: {component}\n\nCoverage: {coverage:.1f}%\n"
```

Para `format="json"`, o retorno de objeto vira JSON canônico antes de materializar o artifact. Para formatos textuais, retorne `str` ou `bytes`. Para `format="binary"`, retorne `bytes`; eles não são convertidos para Base64 no resultado terminal. A leitura de artifacts de input pode usar `ctx.artifact_path("nome_da_porta")`; o argumento de dados ainda é a referência tipada.

## Projeção de Artifact JSON

Um `Input` Artifact JSON pode declarar `project_json=True`. A referência continua sendo a entrada do protocolo e do fixture; na ativação, o runtime valida checksum, formato e semantic type, lê os bytes imutáveis, faz parse limitado e valida o conteúdo JSON com o schema desse mesmo input. Gates e Steps então recebem o valor projetado. O exemplo [m8_artifact_projection.py](../examples/m8_artifact_projection.py) recebe `coverage.json` e `sonar.json`, e o Gate seleciona `APPROVED` ou `REJECTED` sem output `decision` duplicado. Referências não autorizam caminhos de arquivo e a projeção não aceita JSON inválido ou conteúdo fora do contrato.

## Agent

O autor escolhe um adapter já registrado pelo operador, inputs, outputs, resultados e prompt. O adapter existente deriva instruções de contrato, materializa arquivos, recebe JSON e deixa o runner validar cada output. Prompt passado como caminho é lido no build e incorporado à definição canônica.

Código completo em [agent.py](../examples/m7/agent.py):

```python
from typing import Literal
from factory import Artifact, Input, Output, Result, agent

release_brief = agent(
    id="release.prepare-brief",
    version="1.0.0",
    executor="m7.fake-release-agent",
    model="fixture",
    inputs=[
        Input(
            "release",
            type=dict,
            semantic_type="ReleaseCandidate@1",
            schema={
                "type": "object",
                "required": ["version", "change_summary"],
                "properties": {"version": {"type": "string"}, "change_summary": {"type": "string"}},
                "additionalProperties": False,
            },
        ),
        Input("open_findings", type=int, semantic_type="FindingCount@1"),
    ],
    outputs=[
        Artifact("brief", format="markdown", semantic_type="ReleaseBrief@1", constraints={"encoding": "utf-8", "required_sections": ["Release", "Risk"]}),
        Output("risk", type=Literal["LOW", "HIGH"], semantic_type="ReleaseRisk@1"),
    ],
    results=[
        Result("READY", required_outputs=("brief", "risk")),
        Result("REVIEW_REQUIRED", required_outputs=("brief", "risk")),
    ],
    prompt="Summarize the release candidate and its open findings. Return a concise risk brief.",
)
```

`m7.fake-release-agent` é intencionalmente um fake reproduzível, instalado por [registry.json](../examples/m7/registry.json) e implementado em [fake_release_agent.py](../examples/m7/fake_release_agent.py). Essa verificação exercita o adapter e o runtime com outro contrato. Ela não mede qualidade de LLM. Um executor real como OpenCode precisa estar no manifesto local fornecido ao CLI/runtime; consulte [o guia do adapter](../adapters/opencode/README.md).

## Human Step

Campos são portas de saída. Cada ação é um `Result`; a lista de campos obrigatórios por ação pode diferir. A primeira execução grava `WAITING`, termina o segmento e libera o processo. O signal validado retoma a mesma execução pelo mecanismo existente.

Código completo em [human.py](../examples/m7/human.py):

```python
from typing import Literal
from factory import Input, Output, Result, human

review_change = human(
    id="governance.review-change",
    version="1.0.0",
    inputs=[
        Input(
            "change",
            type=dict,
            semantic_type="ChangeProposal@1",
            schema={
                "type": "object",
                "required": ["title", "impact"],
                "properties": {"title": {"type": "string"}, "impact": {"type": "string"}},
                "additionalProperties": False,
            },
        )
    ],
    fields=[
        Output("comment", type=str, required=False),
        Output("risk", type=Literal["LOW", "MEDIUM", "HIGH"], required=False),
    ],
    actions=[
        Result("APPROVED", required_outputs=("risk",)),
        Result("CHANGES_REQUESTED", required_outputs=("comment",)),
        Result("REJECTED", required_outputs=("comment", "risk")),
    ],
    instructions="Review the change, record a risk rating, and choose the action that best matches your assessment.",
    assignee="repository-owner",
)
```

Exemplo de campos para CLI em [human-fields.json](../examples/m7/human-fields.json):

```bash
.venv/bin/python -m factory step test examples/m7/human.py \
  --fixture examples/m7/human.fixture.json \
  --signal-result REJECTED \
  --signal-fields examples/m7/human-fields.json
```

## Gate

Gate usa expressões restritas existentes. M7 adiciona uma lista limitada com hit policy `UNIQUE`. Zero correspondências selecionam `default`; mais de uma correspondência ou falha de avaliação produz falha técnica. O resultado de negócio já é uma saída de controle futura, portanto não é necessário criar uma porta `decision` redundante.

Código completo em [gate.py](../examples/m7/gate.py):

```python
from factory import Input, Parameter, Rule, gate

quality_gate = gate(
    id="release.quality-decision",
    version="1.0.0",
    inputs=[
        Input(
            "quality",
            type=dict,
            semantic_type="QualityReport@1",
            schema={
                "type": "object",
                "required": ["coverage"],
                "properties": {"coverage": {"type": "number", "minimum": 0, "maximum": 100}},
                "additionalProperties": False,
            },
        ),
        Input("critical_findings", type=int, semantic_type="FindingCount@1"),
    ],
    parameters=[Parameter("minimum_coverage", type=float, default=85.0)],
    rules=[
        Rule("inputs.quality.coverage >= parameters.minimum_coverage && inputs.critical_findings == 0", "APPROVED"),
        Rule("inputs.critical_findings > 0", "REJECTED"),
    ],
    default="REVIEW_REQUIRED",
)
```

## StepContext instrumentado

`StepContext` é injetado somente quando o tipo aparece na assinatura. Progress, logs, métricas, cancelamento cooperativo e paths de artifacts usam as interfaces existentes. O watchdog conserva autoridade sobre heartbeat, lease, prazo e kill.

Código completo em [instrumented.py](../examples/m7/instrumented.py):

```python
from factory import StepContext, step

@step(
    id="records.count-instrumented",
    version="1.0.0",
    policy={"progress_timeout_s": 30},
)
def count_records(records: list[int], ctx: StepContext) -> int:
    ctx.log.info("Counting records")
    for index, _record in enumerate(records, start=1):
        ctx.progress(index, len(records))
        ctx.metric("records_seen", index)
    return len(records)
```

Mensagens literais de log e nomes de métricas são coletados do arquivo confiável durante o build e colocados nas allowlists da implementação. Eventos rejeitados não mudam o estado terminal. Para chamadas diretas em teste unitário use `StepContext.for_test()`; para contract e execution tests use `factory.testing.run_step`.

## Tipos e convenções

O inferidor estrutural aceita `str`, `int`, `float`, `bool`, `list`, `dict`, `Optional[T]`, `Enum`, `Literal`, dataclasses e `TypedDict`. Valores JSON de Enum e dataclass são convertidos para os objetos Python anotados antes da chamada. Um `dataclass` retornado expande seus campos por padrão; um único `Output("statistics", type=Statistics)` mantém o objeto em uma porta. Outputs múltiplos explícitos recebem um mapping cujas chaves são os nomes declarados. Para resultado ou portas dinâmicas, use `StepOutcome` e declare os variantes.

`Optional[T]` permite `null`; requiredness é separada. Argumento com default Python fica como input opcional. Somente `Parameter` cria configuração. JSON Schema explícito prevalece sobre inferência e ainda passa pelo validador único do domínio. Labels semânticos convencionais (`string@1`, `number@1`, `array@1`) são estruturais; use `semantic_type="Temperature@1"` para identidade de domínio. Artifacts usam `<component-id>.<port>@1` por convenção quando nenhum semantic type é declarado.

`preconditions` e `invariants` no decorator aceitam expressões da gramática restrita do core. Ambas são avaliadas pelo runtime sobre inputs e parameters validados antes da tentativa. Como esses valores formam um snapshot imutável, uma invariant declarada somente sobre eles permanece verdadeira durante o Step. Isso não verifica estado mutável de workspace nem expressões Python arbitrárias. `Result(postconditions=...)` usa o mesmo avaliador antes do commit terminal.

Outputs de artifact criam `outputs/<nome>.<extensão>`. Inputs de artifact criam `inputs/<nome>.<extensão>`. Sobrescreva com `path=` quando necessário. A validação core ainda aplica paths seguros, tamanho máximo, MIME, hash, conteúdo e atomicidade. Arquivos não passam codificados em Base64 dentro do terminal JSON.

## Testes, publicação e segurança

- **Unit test** chama a função diretamente, sem infraestrutura.
- **Contract test** chama `build()` e a validação central `studio.domain.definition`; `validate` e `inspect` usam esse caminho.
- **Execution test** `run_step()` cria pacote imutável temporário, publica a revisão temporária no `Registry` e inicia `StepRunner`. Ele não fabrica `StepResult` chamando a função diretamente.
- **Publish** registra o pacote somente por ação local do operador, gera a entrada JSON do registro e publica a definição com o pin atômico do runtime. Código alterado sob a mesma versão entra em conflito.

Bundles determinísticos incluem a fonte autoral, a raiz explícita de módulos locais quando declarada, a identidade do adapter SDK, a versão exata de Python e os pins externos permitidos pelo perfil. O pacote também leva documentação, testes, fixtures e arquivos auxiliares dentro do limite configurado. Dependências de terceiros exigem pins exatos e já provisionados no host; versão e hashes dos arquivos instalados entram na identidade executável. Nada é instalado em cada execução. O perfil continua confiando no operador e no host; não isola código hostil. Funções são síncronas. A autoria Python não limita o protocolo JSON usado por outros SDKs.

## Raiz de fonte e dependências

Um arquivo simples continua usando o caminho automático, sem manifesto ou lock obrigatório. Para pacote maior, `source_root` define uma raiz determinística que inclui módulos e subpackages Python encontrados nela. `support_root` inclui testes, fixtures e documentação. Imports absolutos internos, relativos e subpackages são preservados no bundle. Limites: 64 módulos Python e 4 MiB de fonte; symlinks e arquivos que escapem das raízes são rejeitados.

```python
from pathlib import Path
from factory import Artifact, Input, Output, Parameter, StepContext, step

PROJECT = Path(__file__).resolve().parent.parent

@step(
    id="reference.transform-csv",
    version="1.0.0",
    inputs=[Input("source_csv", type=bytes, representation="artifact", format="csv")],
    outputs=[Artifact("transformed_csv", format="csv"), Output("records_processed", type=int)],
    parameters=[Parameter("uppercase_column", type=str, default="")],
    source_root=Path(__file__).resolve().parent,
    support_root=PROJECT,
    dependencies=("attrs==26.1.0",),
)
def transform_csv(source_csv: dict, uppercase_column: str, ctx: StepContext) -> dict:
    source = ctx.artifact_path("source_csv").read_bytes()
    transformed, count = normalize_csv(source, uppercase_column)
    ctx.metric("records_processed", count)
    return {"transformed_csv": transformed, "records_processed": count}
```

Veja [Transform CSV completo](../examples/reference_steps/transform_csv/). Esse exemplo usa `attrs` para um valor computacional local; nenhum serviço externo é acessado. O ambiente precisa possuir `attrs==26.1.0` antes do build e da execução. O manifesto verifica a versão e os arquivos instalados, detectando alteração de ambiente.

## Biblioteca de referência M8

`examples/reference_steps/` contém oito Steps isolados pelo SDK e executados pelo `StepRunner` comum. O [README da biblioteca](../examples/reference_steps/README.md) lista as estratégias, mostra como publicá-los num catálogo Studio local e explica o fake Agent:

- `calculate_statistics.py` — determinístico, lista de números, quatro outputs e precondição.
- `transform_csv/` — Artifact CSV, parâmetro, output de contagem, progress/log/métrica, subpackage e dependência `attrs`.
- `generate_report.py` — JSON estruturado para Artifact Markdown.
- `summarize_document.py` — Agent com Artifact de entrada/saída usando fake agent nomeado.
- `classify_requirements.py` — Agent estruturado, resultados `CLASSIFIED` e `INSUFFICIENT_INFORMATION`.
- `review_document.py` — Human com múltiplos campos e ações, incluindo campos requeridos por ação.
- `quality_gate.py` — dois inputs JSON e regra AND de cobertura/itens críticos.
- `complexity_gate.py` — faixas LOW/MEDIUM/HIGH com fronteiras explícitas.

Os agentes de referência usam um fake determinístico; isso demonstra contratos, adaptação e validação, não qualidade de LLM. As definições e implementações são exemplos, não casos especiais no core. Testes diretos ficam ao lado de Transform CSV; `test_RC2_reference_library_runs_eight_steps_through_one_runtime` constrói, empacota, registra e executa todos os oito, e `test_RC2_reference_library_publishes_through_the_public_cli` exercita sua publicação pelo CLI público.

## Medida de esforço

As seis definições que acompanhavam o M6 somavam 764 linhas de JSON, além de 71 linhas de fixtures e manifestos. Esse custo é o preço do contrato canônico e do runtime, mas não deve ser pago manualmente em cada nova função.

| Componente novo | Arquivos de autoria | Código no arquivo principal | Etapas locais comuns | Conhecimento necessário |
|---|---:|---:|---|---|
| Normalizador | 1 | 5 linhas | validate, test, publish | Decorator, função, tipo Python |
| Transformação estruturada | 1 | 17 linhas | validate, test, publish | Input/output, `Annotated Parameter`, `StepContext` opcional |
| Artifact Markdown | 1 | 9 linhas | validate, test, publish | Um `Artifact` e seu formato |
| Agent | 1 de definição + adapter confiável compartilhado | 32 linhas | validate, test, publish | Adapter existente, prompt, portas e variantes |
| Human | 1 | 31 linhas | validate, test, publish | Campos, ações e responsável |
| Gate | 1 | 26 linhas | validate, test, publish | Expressões suportadas e `UNIQUE` |

As contagens são linhas físicas dos arquivos de exemplo, incluindo linhas em branco e comentários, e não incluem fixtures. O artefato de build gera definição, wrapper, manifesto e convenções. Comparadas às 100–147 linhas de cada definição JSON do M5, as tarefas comuns removem a edição manual do documento, dos bindings, da política e do protocolo. Agent ainda requer que o operador instale um adapter confiável. Um prompt real também precisa de validação do modelo e não é certificado pela fixture.

## Limites explícitos

O SDK não suporta async, instalação de dependências em execução, Pydantic, `set`, unions além de `Optional`, inferência sem annotation, composição, Workflow Engine, WorkPlanner, recursos/efeitos/permissões declarativas ou um package registry multiusuário. Imports locais entram no inventário explícito ou relativo pinado; dependências de terceiros são aceitas somente com pin `name==version` e conteúdo já provisionado e hasheado pelo perfil local. Limites: até 64 arquivos Python e 4 MiB de fonte. Gates têm até 32 regras e até 400 caracteres por expressão, no limite de complexidade já validado pelo core. Invariants de estado mutável exigem isolamento/enforcement que o perfil local atual não fornece. A interface de autoria Python não é obrigatória para runtimes nem formatos futuros.

Comece pelo [Developer Guide](developer-guide.md). Para trabalhar com Code Builder, snapshots e ZIPs de autoria, consulte [Step Studio](step-studio.md) e [Step Packages](packaging.md).
