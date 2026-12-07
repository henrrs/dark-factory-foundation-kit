# Dark Factory Foundation v1.0

Baseline **1.0.0** do Step Studio e do runtime local. Abrange a execução isolada de Step em Linux, a autoridade SQLite de dono único, o registro de programas confiáveis, contratos JSON v1, o armazenamento de artefatos, a supervisão POSIX, espera humana e inspeção por SSE.

## Executar e verificar

```bash
.venv/bin/python -m studio --version
.venv/bin/python -m studio --implementations examples/generalized/registry.json
.venv/bin/python verification/run.py
sha256sum -c releases/foundation-v1.0.sha256
```

O inventário de SHA-256 congela os arquivos da baseline. Execute a verificação na raiz do projeto. O diretório de dados, venv, caches e evidências geradas durante o uso são externos à identidade da baseline. Esta pasta foi entregue sem metadados Git. O identificador da release está no CLI e o inventário de hashes pode acompanhar o pacote em qualquer sistema de controle de versão.

## Passar do M5 para v1.0

O banco é aberto no mesmo diretório e ganha uma tabela de pins referenciada pelas definições. Publicações anteriores conservam identidade, conteúdo, resultados e histórico. Como o M5 fixava o programa apenas na ativação e não tinha registro do programa na publicação, essas revisões continuam legíveis e uma nova execução delas termina em `IMPLEMENTATION_UNPINNED` antes de autorizar uma tentativa. Duplique a revisão, revise a implementação instalada, publique e rode a nova versão. A primeira publicação nessa versão fixa o programa atual de modo explícito. As quatro definições fornecidas e os exemplos adicionais têm revisão `1.1.0` para esse corte. O protocolo público permanece v1.0.

Uma falha de disponibilidade após publicação não troca o pin. Restaure a implementação pinada para reusar a revisão ou publique outra revisão apontando para o novo código. A base retém o digest e a configuração entra no hash. A distribuição ou o arquivamento do pacote confiável cabe ao operador. Execuções em andamento iniciadas com outro digest do núcleo preservam o histórico e a recuperação exige o ambiente originalmente pinado para continuar.

## Evidência e limites

Verificação de fixtures, testes de runtime e navegador real, exploração limitada e logs da release. [Matriz de rastreabilidade e evidências](../verification/runtime-report.md) · [Protocolo e limites](../docs/protocol.md)

O perfil é adequado a um operador local com programas registrados e dados de teste. Autenticação multiusuário, sandbox para código hostil, fencing distribuído, Workflow Engine, WorkPlanner, composição e infraestrutura de produção permanecem fora da baseline. A exploração alcança estados de um modelo limitado. Os testes operacionais cobrem o backend e os adaptadores executados nesse ambiente.
