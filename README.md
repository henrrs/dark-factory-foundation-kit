# Dark Factory Foundation v2.0.0 · Step SDK e Step Studio

> A Foundation v2.0.0 é a release para o perfil local. O Code Builder gera e testa packages autorizados por digest. O Studio recupera arquivos autorais e preserva as regras e os contratos na edição visual de Gates. [Release e upgrade](releases/foundation-v2.0.0.md)

O Step Studio permite criar, publicar e executar componentes versionados em um laboratório local. O canvas mostra as portas públicas, o contrato, os parâmetros, a estratégia e o estado da execução. O runtime valida o resultado antes de publicar valores e artefatos.

> A release candidate local preserva a arquitetura Step-first e não implementa Workflow Engine, WorkPlanner, infraestrutura distribuída ou integração específica de engenharia de software.

## Iniciar

Em Linux, a partir deste diretório, prepare um ambiente Python 3.11 ou superior. O ambiente verificado usou Python 3.14.4.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Se o ambiente usa `uv`, os equivalentes são `uv venv .venv` e `uv pip install --python .venv/bin/python -r requirements.txt`.

```bash
.venv/bin/python -m studio
```

Abra [Step Studio em localhost](http://127.0.0.1:8765). As definições, execuções, esperas humanas e publicações ficam em `.studio/`. Reiniciar com o mesmo diretório restaura a autoridade local. `--port`, `--data` e `--actor` configuram porta, diretório e papel local. A interface e as quatro fixtures funcionam sem acesso à internet após a instalação.

## Experimentar

1. No catálogo, selecione **Generate Specification**, abra **Test** e clique em **Run published step**. Em **Result**, examine `GENERATED`. Em **Artifacts**, abra a prévia ou baixe o Markdown. O adaptador `lab.fake-agent` é uma fixture determinística.
2. Para consumir o arquivo em outra execução, importe [a definição de inspeção](examples/materialize/inspect.step.json), publique-a e cole o descritor inteiro de `outputs.specification` em `inputs.specification` da fixture. Use `{}` em `parameters`. O script lê os bytes materializados e devolve tamanho e títulos.
3. Em **Approve Plan**, execute e recarregue a página durante `WAITING`. Informe o feedback e a decisão. A resposta abre outro segmento da mesma execução. Em **Quality Gate**, compare coberturas de 79 e 80 com limiar 80. Os dois resultados de negócio são sucessos técnicos.
4. Em **Create component**, selecione uma estratégia e crie o rascunho. Edite portas, bindings ou política, valide e publique. **Duplicate version** inicia uma nova versão. **Save draft** mantém o rascunho neste navegador. O catálogo publicado e o histórico pertencem ao serviço.
5. Para um ensaio curto de supervisão, duplique **Run Tests** e publique uma política com interval/timeout de heartbeat de 1/2 s, attempt/execution timeout de 5/12 s e grace de 0 s. Execute **Fault · heartbeat loss once**. A timeline registra expiração e retry. Compare com **Fault · heartbeat without progress** e `progress_timeout_s=3`. O supervisor usa tempo real nesses ensaios.

**Run Tests** executa um programa confiável do registro que transforma a cobertura da fixture em um relatório. O valor de cobertura é fornecido pelo autor do teste. O relatório de verificação do próprio Studio vem da suíte abaixo.

## Registrar componentes adicionais

Inicie com o manifesto de exemplo para disponibilizar duas implementações instaladas fora do núcleo.

```bash
.venv/bin/python -m studio --implementations examples/generalized/registry.json
```

Importe e publique [a conciliação de estoque](examples/generalized/inventory.step.json) e [o aviso de acessibilidade](examples/generalized/transit.step.json). Cole a fixture correspondente no Test Lab. Estoque produz `VARIANCE` e um CSV, ou `BALANCED` sem relatório de discrepâncias. Acessibilidade produz `DIVERT` com aviso em texto e referência de boletim, ou `AVAILABLE` com dados estruturados. O catálogo mantém as definições publicadas. O arquivo de registro deve continuar disponível ao reiniciar para autorizar novas execuções dessas definições.

O [protocolo privado das implementações](docs/protocol.md) explica como registrar código próprio. O [adaptador opcional de OpenCode](adapters/opencode/README.md) usa esse mesmo mecanismo.

## Criar Steps em Python

O [Step SDK](docs/sdk.md) cria definições canônicas e packages usando o mesmo domínio e runtime. Uma função `@step` infere portas, cria contrato JSON, inclui módulos locais e pode ser validada, testada supervisionada e publicada por CLI. Os oito componentes de referência e instruções de catálogo local ficam em [examples/reference_steps](examples/reference_steps/README.md).

```bash
.venv/bin/python -m factory step validate examples/m7/minimal.py
.venv/bin/python -m factory step test examples/m7/minimal.py --fixture examples/m7/minimal.fixture.json
.venv/bin/python -m factory step publish examples/m7/minimal.py --registry .factory/implementations.json --data .studio
```

O SDK registra programas apenas através de um manifesto do operador. Para publicar no mesmo `.studio` que o servidor usa, pare o servidor local, publique e reinicie com o manifesto gerado. O SDK não oferece isolamento para código Python hostil.

## Verificar

A suíte inclui o navegador. Instale Node.js 22+ e Chromium ou Chrome. O teste localiza `/usr/bin/chromium`, `/usr/bin/google-chrome` ou o Chromium do cache Playwright. Para outro caminho, defina `CHROMIUM_PATH`. Cada execução usa diretórios temporários próprios.

```bash
.venv/bin/python verification/run.py
```

Os exemplos também podem ser exercitados por HTTP conforme o [protocolo](docs/protocol.md). Para repetir apenas o teste de interface, acrescente `--browser`. A [captura Chromium da baseline v1.1](verification/evidence/studio-v1.1.png) mostra uma execução real do laboratório.

## Arquitetura e evidências

- [Baseline local Foundation v1.0 e upgrade a partir do M5](releases/foundation-v1.0.md)
- [Release Foundation v1.1 e limites do SDK](releases/foundation-v1.1.md)
- [Foundation v2.0.0, upgrade e evidências](releases/foundation-v2.0.0.md)
- [Developer Guide, do primeiro Step à publicação](docs/developer-guide.md)
- [Step Studio e os quatro Builders](docs/step-studio.md)
- [Ciclo de Step Packages](docs/packaging.md)
- [Step SDK, convenções e lifecycle de desenvolvimento](docs/sdk.md)
- [Análise de esforço M7.1](docs/sdk-analysis.md)
- [Decisões arquiteturais, invariantes e gates M0–M7](docs/architecture.md)
- [Protocolo, schemas, estratégias e limites operacionais](docs/protocol.md)
- [Matriz A01–A27/M8, resultados e revisão arquitetural](verification/runtime-report.md)
- [Especificação do Step](spec/01-step.md), [protocolo normativo](spec/02-execution.md) e [semântica de referência](spec/04-formal-semantics.md)
- [Protótipo offline original](ui/step-studio.html), [relatório do kit original](verification/VERIFICATION.md) e [missão de implementação](CODEX_PROMPT.md)

A composição de workflows e o WorkPlanner continuam especificados para etapas futuras. O laboratório é de usuário único, com programas registrados e dados de teste locais. As garantias e os casos adiados estão discriminados na matriz.
