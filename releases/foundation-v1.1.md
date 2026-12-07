# Dark Factory Foundation v1.1

Baseline **1.1.0**, acrescentando o Step SDK Python e o lifecycle de desenvolvimento code-first ao perfil local Foundation v1.0. O SDK constrói a mesma StepDefinition canônica e usa Registry, implementação confiável, protocolo e StepRunner existentes. Não introduz runtime alternativo nem altera a experiência visual do Studio.

## Instalação e uso

Na raiz do projeto, com Python 3.11 ou superior:

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m studio --version

Para desenvolver um Step, consulte o guia SDK. Exemplo do ciclo local:

    .venv/bin/python -m factory step validate examples/m7/minimal.py
    .venv/bin/python -m factory step inspect examples/m7/minimal.py
    .venv/bin/python -m factory step build examples/m7/minimal.py --output /tmp/minimal-build
    .venv/bin/python -m factory step test examples/m7/minimal.py --fixture examples/m7/minimal.fixture.json

A publicação grava o pacote gerado no registro local sob ação do operador e publica a definição no diretório de dados indicado:

    .venv/bin/python -m factory step publish examples/m7/minimal.py --registry .factory/implementations.json --data .studio
    .venv/bin/python -m studio --implementations .factory/implementations.json

O runtime e o SDK devem usar o mesmo diretório de dados e manifesto. Para um servidor que já esteja aberto, pare-o antes de publicar e inicie-o novamente com o manifesto acima. A edição manual do JSON não é necessária no caminho comum. Um operador ainda precisa revisar e confiar em código autoral e instalá-lo localmente.

## Identidades e imutabilidade

- **Identidade do componente**: ComponentRef combina ID, versão e digest da definição canônica. A definição inclui contratos, política, bindings e seleção da implementação.
- **Identidade da implementação**: o registro pinado identifica o pacote executável e as opções confiáveis. Bundles SDK incluem o arquivo autoral, a identidade das fontes SDK/core usadas, versão exata de Python e versões das dependências suportadas.
- **ExecutionManifest**: snapshot da definição e da implementação autorizadas, mais o contexto de execução coberto pelo manifesto. Retry e resume continuam presos a esse snapshot.

Mudar código ou comportamento configurado requer nova identidade/publicação; substituir arquivos sob o mesmo registro é rejeitado. Isso protege identidade local verificável, não a integridade de todo o host nem de serviços externos. Importações locais e de terceiros, dependências não pinadas, async e código hostil não pertencem ao perfil SDK desta release.

## Verificação desta baseline

Executado em Linux com Python **3.14.4**, Node e Chromium locais:

    .venv/bin/python verification/run.py
    .venv/bin/python verification/check_opencode.py /caminho/absoluto/opencode
    sha256sum -c releases/foundation-v1.1.sha256

A suíte completa executou os 47 testes preservados de M6 e 22 testes M7: **69 testes aprovados em 32,146 s**. A validação das quatro fixtures passou, a exploração limitada percorreu 12.169 estados e 23.055 arestas, e os fluxos Chromium finalizaram sem exceções. O comando opcional OpenCode foi executado com o binário local e provedor compatível em loopback simulado; isso confirma o protocolo do adaptador, não qualidade de modelo real ou uso de ferramentas remotas.

O smoke de CLI executou os sete componentes de aceitação pelo runtime supervisionado. Todos terminaram em SUCCEEDED; o Artifact retornou referência com checksum; o Human Step suspendeu e retomou para ação estruturada; o Step instrumentado publicou eventos de log, progresso e métrica durante RUNNING. [Resumo estruturado das execuções](../verification/evidence/factory-sdk-v1.1-cli.json) · [Suíte completa, Chromium e exploração](../verification/evidence/foundation-v1.1.log) · [OpenCode com provedor stub](../verification/evidence/foundation-v1.1-opencode.log) · [Captura do Studio](../verification/evidence/studio-v1.1.png)

O inventário [foundation-v1.1.sha256](foundation-v1.1.sha256) identifica os arquivos desta baseline, exceto o próprio inventário, ambientes locais e caches. O inventário v1.0 continua sendo histórico e não descreve o conteúdo evoluído desta árvore.

## Limites

Esta é uma baseline para desenvolvimento local, usuário único e implementações confiáveis registradas pelo operador. Não demonstra sandbox, autenticação multiusuário, operação distribuída, fencing global, alta disponibilidade, durabilidade fora do host, desempenho em produção, qualidade de LLM, nem prova formal do runtime. Gates usam o parser restrito existente e hit policy UNIQUE; ambiguidades e erros de avaliação são falhas técnicas. A exploração A20 é finita e abstraída. Workflow Engine, WorkPlanner, composição, joins, Kubernetes e registry multiusuário permanecem fora de escopo.
