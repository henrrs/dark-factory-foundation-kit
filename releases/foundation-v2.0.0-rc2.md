# Dark Factory Foundation v2.0.0-rc2

**Status: release candidate do perfil local.** M8 RC2 conclui as mudanças principais da fundação Step, mas não declara v2.0.0 final: a fonte do Code Builder visual não flui para build, draft testing e publicação como uma implementação autorizada; a importação visual de `.dfstep` ainda não restaura arquivos autorais no editor. O snapshot está identificado pelo [inventário SHA-256](foundation-v2.0.0-rc2.sha256). Esta árvore não possui Git, portanto não há commit ou tag.

## Notas desta RC

- Execução passa a registrar identidade separada de definição, implementação imutável, ambiente provisionado, package, protocolo e release supervisora.
- Revisões publicadas fixam e persistem o ZIP completo de forma transacional; package substituto sob a mesma revisão é conflito.
- SDK inclui inventário de fonte multimódulo determinístico e aceita dependências Python exatas já provisionadas, verificadas por versão e conteúdo. Nada instala durante execução.
- Oito componentes de referência independentes são construídos, publicados e executados pelo StepRunner comum.
- Step Studio oferece Build, Test e Versions; quatro Builders especializados; Test Lab usa o runtime real para Gate cases e interações Human; packages publicados podem ser exportados.
- Import permanece não confiável e scripts Python do browser não são executados. OpenCode é adapter opcional desacoplado; o smoke usa CLI real com provider simulado.

## Preparação e verificação local

Ambiente desta RC: Linux x86_64, Python 3.14.4, Node 22.22.1, Chromium Playwright, OpenCode CLI 1.19.5 e `attrs==26.1.0` previamente provisionado. Não é necessário acesso à internet para os testes depois da preparação do ambiente.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m studio --data .studio
```

Reproduzir a suíte, fixtures, exploração, interface Chromium e smokes OpenCode:

```bash
.venv/bin/python verification/run.py
.venv/bin/python verification/check_opencode.py /absolute/path/to/opencode
.venv/bin/python verification/check_opencode_tools.py /absolute/path/to/opencode
sha256sum -c releases/foundation-v2.0.0-rc2.sha256
```

Os smokes OpenCode são opcionais e dependem de instalação local de OpenCode e, no smoke de ferramenta, Bubblewrap. Ambos conectam provider de teste simulado; não avaliam modelo externo.

## Evidências

- Verificação completa aprovada: **83 testes Python em 44,830 s**, quatro fixtures e A20 com 12.169 estados, 23.055 arestas e 5.265 marcações terminais.
- Chromium publicou os oito componentes de referência num store temporário e confirmou seleção de todos no catálogo Studio.
- Chromium aprovou A19/M5/M6, os quatro caminhos existentes, Gate visual com cinco casos pelo StepRunner, export de package e viewport responsiva sem exceções.
- OpenCode CLI 1.19.5 e perfil de ferramenta passaram com provider simulado; logs confirmam resposta textual e `write` permitido no snapshot, com log/progress/métrica.
- [Relatório de runtime e matriz RC2](../verification/runtime-report.md#matriz-m8-rc2)
- [Checkpoint](../verification/m8-progress.md)
- [Log principal](../verification/evidence/m8-rc2-final.log)
- [Smoke OpenCode textual](../verification/evidence/m8-rc2-final-opencode-text.log)
- [Smoke OpenCode com ferramenta](../verification/evidence/m8-rc2-final-opencode-tools.log)
- Capturas Chromium reais: [Code](../verification/evidence/m8-rc2-builders/studio-m8-code-builder.png), [Agent](../verification/evidence/m8-rc2-builders/studio-m8-agent-builder.png), [Interaction](../verification/evidence/m8-rc2-builders/studio-m8-interaction-builder.png), [Decision](../verification/evidence/m8-rc2-builders/studio-m8-decision-builder.png).

O harness Chromium executa os fluxos anteriores, cria e publica visualmente um Gate de qualidade com dois artefatos JSON, executa cinco casos pelo StepRunner e verifica o link do package publicado. O Code Builder screenshot prova apenas o editor/analisador estático, não o aceite code-first integral.

## Upgrade e compatibilidade

Use uma cópia preservada do diretório de dados antes de testar esta RC. As tabelas de packages são adicionadas com migração SQLite não destrutiva; não substitua a instalação anterior sem backup. Reinicie usando a mesma versão do pacote de implementação confiável e as mesmas dependências pinadas.

Revisões antigas permanecem consultáveis. Uma revisão legada cujo manifest não separa definição, implementação e ambiente não recebe identidade nova inferida; se a integridade da implementação original não pode ser comprovada, o runtime a rejeita ou exige republish com nova versão conforme o erro reportado. Não atualize uma implementação existente sob o mesmo ID/digest. Publique uma versão de componente nova quando o executável mudar. Dependências externas devem ser preparadas previamente, com versão e arquivos idênticos ao pin publicado.

## Limitações e garantias

- O Code Builder ainda não testa/publica a fonte Python que o usuário digita; o caminho confiável atual passa pelo SDK/CLI local do operador. Import de package no Studio não recupera arquivos autorais para edição.
- SHA-256 é verificação de integridade local, não assinatura nem prova de procedência.
- Python executável continua confiável por operador e host; não há sandbox geral, isolamento de egress, autenticação multiusuário ou registry distribuído.
- Fakes determinísticos e provider stub testam contrato/protocolo; não demonstram qualidade de modelo real.
- A20 explora o lifecycle finito, não packages, sistema operacional, integrações externas ou UI como prova formal. A exploração permanece finita, não prova completa.
- Sem alegação de perfil de produção, alta disponibilidade, segurança distribuída ou integração com Kubernetes, credenciais ou infraestrutura Dark Factory.
- Workflow Engine, WorkPlanner, composition e recursos distribuídos permanecem fora do escopo.

O próximo gate para remover a designação RC é autoria visual determinística com uma autorização confiável revisável, equivalência source/package/executable, teste isolado do draft e round-trip de arquivos autorais; esse fluxo deve passar no Chromium antes de Foundation v2.0.0 final.

## Inventário

O arquivo `.sha256` cobre fontes, especificações, documentação, exemplos, testes e evidências da RC2, excluindo caches, ambientes locais e o próprio inventário. Como não há metadados Git, o inventário identifica o snapshot local; não é uma assinatura criptográfica nem prova de origem.
