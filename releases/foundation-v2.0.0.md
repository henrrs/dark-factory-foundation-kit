# Dark Factory Foundation v2.0.0

Release da Step Foundation para Linux no perfil local de um operador. A unidade Step tem quatro estratégias e as interfaces públicas do SDK, Studio, packages e protocolo JSON. O manifesto de release identifica esta árvore por SHA-256. [Inventário](foundation-v2.0.0.sha256)

## O que foi entregue

- Code Builder com fonte e arquivos auxiliares, análise estática, snapshot imutável, autorização explícita pela CLI, build pelo SDK, teste supervisionado e publicação vinculada ao package testado.
- Views Build, Test e Versions, com recuperação de arquivos de autoria e exportação do ZIP original. Edições de uma revisão publicada dão origem a uma nova revisão.
- Decision Builder com preservação de operadores, grupos, precedência, parâmetros, regras e contratos de resultado.
- Oito Steps de referência, quatro fluxos exercitados em Chromium e tutoriais executados em um ambiente novo.
- Documentação de arquitetura, Developer Guide, upgrades e diagnóstico. [Guia do desenvolvedor](../docs/developer-guide.md) · [Arquitetura](../docs/architecture.md)

## Upgrade de RC2

1. Pare o processo do Studio e faça uma cópia da pasta usada em `--data` e do manifesto de implementações com seus arquivos registrados.
2. Atualize os arquivos da aplicação. Mantenha o Python e as dependências que correspondem aos digests dos componentes publicados. Compare o inventário SHA-256 antes do primeiro uso.
3. Inicie com os mesmos `--data` e `--implementations`. O Registry conserva IDs, versões, pins, packages e histórico. O Studio cria a pasta `authoring/` sob a mesma pasta de dados quando necessário.
4. Abra **Versions** e confira uma revisão existente. Para editar, abra os arquivos do package ou importe o ZIP. Alterações de Python exigem autorização local do novo snapshot. Publique com outra versão.

Packages anteriores continuam sendo verificados pelos pins registrados. Uma revisão histórica que não possua package ou pin original conserva o histórico disponível. Para uma revisão nova, use a fonte original, o mesmo perfil de build quando exigido e outra versão. A exportação devolve os bytes que foram persistidos, inclusive quando o package legado tem somente fonte parcial. [Ciclo de packages](../docs/packaging.md)

Os 11 arquivos do SDK executável, worker e schemas que compõem o pin do ambiente mantêm os hashes da RC2. A release não exige reconstruir packages compatíveis para abrir a base existente.

## Verificação

- 86 testes Python aprovados, incluindo os 83 da RC2. Quatro fixtures e A20 com 12.169 estados, 23.055 transições e 5.265 terminais. [Log](../verification/evidence/foundation-v2.0.0.log)
- Chromium validou os quatro Builders, o catálogo da biblioteca, round-trips e os fluxos históricos. [Capturas e operação](../docs/step-studio.md)
- Tutoriais executados com Python 3.14.4, uv offline e dados temporários. [Log](../verification/evidence/foundation-v2.0.0-developer-guide.log)
- OpenCode 1.19.5 real com provider simulado. O perfil com Bubblewrap fez uma escrita no snapshot descartável e reportou eventos. [Texto](../verification/evidence/foundation-v2.0.0-opencode.log) · [Ferramenta](../verification/evidence/foundation-v2.0.0-opencode-tools.log)

## Limites operacionais

O perfil confia no operador e no host que executam o Python registrado. A autorização liga o conteúdo ao registro local. SHA-256 verifica integridade de bytes. Testes de drafts usam instâncias temporárias do Registry. Produção, multiusuário, isolamento de egress e coordenação distribuída requerem outro perfil de operação. O estudo A20 é uma exploração finita da semântica de referência. O adaptador simulado fornece repetibilidade de contrato e protocolo. [Matriz e limites](../verification/runtime-report.md#m8-finalization)
