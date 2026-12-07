# Developer Guide

A Step Foundation executa componentes locais com contratos tipados. Este guia usa Linux, Python 3.11 ou superior e a CLI do repositório. A verificação da release usou Python 3.14.4. Como o package fixa o ambiente que o produziu, use a mesma versão exata do Python e os mesmos arquivos de dependências quando transportar um executável. Node.js 22 e Chromium são necessários para o harness de interface.

Na raiz do projeto, prepare o ambiente e abra o Studio.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m studio --data .studio --port 8765
```

Uma instalação que usa uv pode executar `uv venv .venv` e `uv pip install --python .venv/bin/python -r requirements.txt`. Acesse o endereço mostrado no terminal. Um processo por vez possui cada pasta de dados. Use uma pasta nova para testes. Definições e o histórico de execuções da biblioteca de referência podem ser carregados na sua própria pasta. [Biblioteca e comandos de publicação](../examples/reference_steps/README.md)

## Onde criar um Step

O SDK recebe o caminho explícito do arquivo, dentro ou fora do repositório. Use um diretório por componente. Um único `step.py` com um `@step` ou uma declaração `agent`, `human` ou `gate` é suficiente. Se houver múltiplas declarações, selecione pelo nome com `--component`. Para um projeto maior, esta estrutura é suportada.

```text
my-step/
├── src/
│   ├── step.py
│   └── helpers.py
├── tests/
│   └── test_unit.py
├── fixtures/
│   └── input.json
├── README.md
└── dependency.lock
```

Declare `source_root` para inventariar os módulos de `src/`. Declare `support_root` se os testes, fixtures e documentação estiverem fora da raiz da fonte. Só as dependências realmente usadas precisam de pins em `dependencies`. O arquivo de lock auxilia o provisionamento. A CLI gera a definição e registra o executável publicado. [Inferência, source roots e pins](sdk.md#raiz-de-fonte-e-dependências)

## Deterministic · primeiro componente

Em um segundo terminal, a partir da raiz do repositório, crie uma pasta para o seu componente.

```bash
DF_DEMO="$(mktemp -d)"
mkdir -p "$DF_DEMO/math/fixtures"

cat > "$DF_DEMO/math/step.py" <<'PY'
from factory import step

@step(id="tutorial.double", version="1.0.0")
def double(value: int) -> int:
    return value * 2
PY

cat > "$DF_DEMO/math/test_unit.py" <<'PY'
from step import double

assert double(5) == 10
assert double(-2) == -4
PY

PYTHONPATH=. .venv/bin/python "$DF_DEMO/math/test_unit.py"
.venv/bin/python -c 'import json; print(json.dumps(dict(inputs=dict(value=5), parameters={})))' > "$DF_DEMO/math/fixtures/input.json"
```

O SDK infere a entrada inteira `value` e a saída inteira `result`, com variante `COMPLETED`. O teste direto chama a função. O teste supervisionado também valida contratos e registra eventos.

```bash
.venv/bin/python -m factory step validate "$DF_DEMO/math/step.py"
.venv/bin/python -m factory step test "$DF_DEMO/math/step.py" --fixture "$DF_DEMO/math/fixtures/input.json"
.venv/bin/python -m factory step inspect "$DF_DEMO/math/step.py"
.venv/bin/python -m factory step build "$DF_DEMO/math/step.py" --output "$DF_DEMO/math/package"
.venv/bin/python -m factory step export "$DF_DEMO/math/step.py" --output "$DF_DEMO/double.dfstep"
.venv/bin/python -m factory step publish "$DF_DEMO/math/step.py" \
  --registry "$DF_DEMO/operator/implementations.json" --data "$DF_DEMO/state"
.venv/bin/python -m studio --port 8766 --data "$DF_DEMO/state" \
  --implementations "$DF_DEMO/operator/implementations.json"
```

Em `http://127.0.0.1:8766`, selecione **Double**, abra **Test**, preencha `value` com `5` e clique em **Run published step**. Em **Result**, confira `SUCCEEDED`, `COMPLETED` e `result: 10`. Timeline, Logs, Metrics e Artifacts mostram eventos, observações e saídas disponíveis. Em **Versions**, use **Export Step Package** ou **Open authoring files**. Para alterar o comportamento, pare a instância, aumente a versão no decorador, repita validate/test/publish e reinicie com os mesmos caminhos.

## Agentic · produzir um resumo de release

O arquivo completo declara a missão, o adaptador, `release` e `open_findings`, o artifact Markdown `brief` e o valor `risk`. As variantes `READY` e `REVIEW_REQUIRED` exigem as duas saídas. O manifesto do exemplo registra um agente simulado. [Código completo e fixture](../examples/m7/agent.py) · [Entrada](../examples/m7/agent.fixture.json) · [Manifesto do operador](../examples/m7/registry.json)

```bash
DF_AGENT="$(mktemp -d)"
cp examples/m7/agent.py "$DF_AGENT/step.py"
.venv/bin/python -m factory step validate "$DF_AGENT/step.py" --implementations examples/m7/registry.json
.venv/bin/python -m factory step test "$DF_AGENT/step.py" \
  --fixture examples/m7/agent.fixture.json --implementations examples/m7/registry.json
.venv/bin/python -m factory step build "$DF_AGENT/step.py" \
  --output "$DF_AGENT/package" --implementations examples/m7/registry.json
.venv/bin/python -m factory step publish "$DF_AGENT/step.py" \
  --data "$DF_AGENT/state" --implementations examples/m7/registry.json
```

O teste devolve `REVIEW_REQUIRED`, `risk: HIGH` e um ArtifactRef do resumo. Para testar no Studio, inicie com `--data "$DF_AGENT/state" --implementations examples/m7/registry.json`. Selecione **Prepare Brief** e use a entrada da fixture. A visualização de Artifacts permite ler e baixar o Markdown. O adaptador simulado produz respostas reproduzíveis. Para configuração do adaptador opcional, consulte a documentação específica. [Execução Agentic](agentic-execution.md)

## Human · revisar uma proposta

O formulário recebe um objeto `change`. Cada ação exige campos distintos. A fixture de resposta escolhe `REJECTED` e fornece `comment` e `risk`. [Código completo](../examples/m7/human.py) · [Entrada](../examples/m7/human.fixture.json) · [Resposta](../examples/m7/human-fields.json)

```bash
DF_HUMAN="$(mktemp -d)"
cp examples/m7/human.py "$DF_HUMAN/step.py"
.venv/bin/python -m factory step validate "$DF_HUMAN/step.py"
.venv/bin/python -m factory step test "$DF_HUMAN/step.py" \
  --fixture examples/m7/human.fixture.json --signal-result REJECTED --signal-fields examples/m7/human-fields.json
.venv/bin/python -m factory step build "$DF_HUMAN/step.py" --output "$DF_HUMAN/package"
.venv/bin/python -m factory step publish "$DF_HUMAN/step.py" --data "$DF_HUMAN/state"
```

O ensaio termina em `SUCCEEDED` com resultado `REJECTED`. Ao usar o Studio com `--data "$DF_HUMAN/state"`, inicie **Review Change**, espere WAITING, escolha a ação e preencha os campos. Uma execução publicada pode aguardar resposta durante um restart. O usuário local precisa corresponder ao papel do componente.

## Gate · classificar qualidade

O Gate recebe cobertura em `quality` e uma contagem `critical_findings`. Uma regra aprova quando cobertura e achados satisfazem os critérios. A outra rejeita quando há achados. O default é `REVIEW_REQUIRED`. [Código completo](../examples/m7/gate.py) · [Entrada](../examples/m7/gate.fixture.json)

```bash
DF_GATE="$(mktemp -d)"
cp examples/m7/gate.py "$DF_GATE/step.py"
.venv/bin/python -m factory step validate "$DF_GATE/step.py"
.venv/bin/python -m factory step test "$DF_GATE/step.py" --fixture examples/m7/gate.fixture.json
.venv/bin/python -m factory step build "$DF_GATE/step.py" --output "$DF_GATE/package"
.venv/bin/python -m factory step publish "$DF_GATE/step.py" --data "$DF_GATE/state"
```

A fixture retorna `APPROVED` com estado `SUCCEEDED`. Para variar cobertura e achados, abra **Quality Decision** no Test Lab ou gere uma fixture alternativa. Duas regras correspondentes produzem `GATE_AMBIGUOUS`. O exemplo de referência usa dois artifacts JSON projetados e inclui casos de limite e de entrada inválida. [Quality Gate e biblioteca](../examples/reference_steps/README.md)

## Autoria avançada

- Use `Input`, `Output` e retornos estruturados para várias portas. Use tipo semântico para versionar significados. `Optional[T]` permite null, enquanto o default da função define como lidar com ausência. `Parameter` define configuração resolvida antes da chamada. [Exemplo estruturado](../examples/m7/structured.py)
- Use `Artifact` para produzir bytes ou texto e `Input(..., representation="artifact")` para consumir uma referência. `StepContext.artifact_path()` acessa a cópia privada do input. Use projeção JSON em Gates. Transform CSV demonstra arquivos locais, subpackages e `attrs==26.1.0` provisionado. [Transform CSV](../examples/reference_steps/transform_csv/README.md)
- Declare `preconditions` na entrada e `Result(..., postconditions=...)` nas variantes. Use `StepOutcome` quando uma função precisar escolher resultado próprio. Use `policy` para prazos, backoff e tentativas. [SDK](sdk.md)
- `StepContext` usa `log`, `metric` e `progress` para observar a tentativa. Mensagens e nomes de métricas estáticos são inventariados. Use `cancelled()` para parada cooperativa. O supervisor impõe seus próprios prazos. [Exemplo instrumentado](../examples/m7/instrumented.py)

## Package e autoria visual

Use `inspect-package` para verificar inventário, `import` para recuperar arquivos para um diretório e `publish-package` depois de revisar e autorizar o conteúdo. O Studio mantém o ZIP original ao importar, oferece **Check authorization** depois de a CLI confirmar o digest e mostra os arquivos no Builder. Uma edição de fonte cria outro snapshot e exige novo teste. Em **Versions**, baixe o original ou abra seus arquivos. [Conteúdo e manifesto real](packaging.md) · [Tutorial dos quatro Builders e capturas](step-studio.md)

## Diagnóstico

| Sintoma | Causa e ação |
|---|---|
| `CONTRACT_INVALID` na definição | Confira o caminho reportado, schema, bindings e nomes de portas. Use Validate ou `factory step validate`. |
| Dependência ausente ou pin divergente | Provisione as versões exatas e reconstrua em ambiente compatível. Compare o manifesto com os pacotes instalados. |
| Aguardando autorização ou `IMPLEMENTATION_UNAVAILABLE` | Confirme pasta de dados e manifesto corretos. No Code Builder, autorize o digest exibido e clique em Check authorization. |
| `IMPLEMENTATION_CHANGED` | Python, dependências, registro ou adaptador divergiu do pin. Restaure o ambiente original ou publique uma versão nova com o ambiente revisado. |
| Digest do ZIP ou artifact divergente | Recupere o ZIP publicado em Versions ou exporte da origem. Para artifact, refaça a execução produtora e use a referência validada. |
| `CONFLICT` na publicação | ID e versão já representam outra revisão, ou o teste pertence a outro package. Aumente a versão quando editar e rode o snapshot novo. |
| Output inválido | Compare a variante e as saídas do executor com o contrato. Confira outputs obrigatórios, tipos e pós-condições. |
| Artifact inválido | Verifique formato real, checksum, seções exigidas, tamanho e semantic type. O runtime verifica o conteúdo e o binding. |
| Timeout ou lease expirado | Inspecione Timeline e Attempts para distinguir deadline, ausência de heartbeat e progresso. Ajuste o comportamento ou uma política justificada. |
| Gate falhou | Verifique campo, tipo, agrupamento e exclusividade das regras. Um resultado de negócio negativo ainda pode ser sucesso técnico. |
| Resposta Human inválida | Verifique ação, campos obrigatórios, papel, prazo e ID da assinatura. Use a interação correspondente ao WAITING atual. |
