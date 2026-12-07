# Step Studio · autoria e testes

O Studio organiza o catálogo à esquerda, o Builder no centro e a anatomia à direita. **Hide catalog** e **Hide anatomy** liberam espaço para autoria. O canvas reflete portas, parâmetros, implementação e saídas de controle da definição. O editor avançado contém contratos, bindings, política e JSON canônico.

## Build

### Code Builder

1. Selecione **Code Builder · Python source** e **Create draft**. Escreva uma função decorada com `@step`, como o exemplo inicial `double`.
2. Use **Add file** para editar helpers e arquivos de apoio. Se houver mais de um arquivo Python, selecione o arquivo que declara o Step e use **Use selected file as entry**. Inclua caminhos relativos e declare pins em `dependencies` no decorador.
3. Clique em **Analyze and snapshot** e confira a assinatura inferida estaticamente. Revise os arquivos e copie o comando `factory step authorize sha256:… --data …` para o terminal local do operador. Execute no mesmo ambiente Python do Studio.
4. Clique em **Check authorization**. O SDK constrói a definição e o ZIP vinculados ao digest, e a anatomia passa a mostrar as portas canônicas. Teste em **Test** e confira que a saída corresponde ao valor esperado. Volte a Build e publique.
5. Qualquer edição de fonte, helper, configurações ou dependências no draft exige outro snapshot. O Studio desvincula a execução anterior e desabilita execução e publicação até a próxima autorização. Depois que uma versão for publicada, aumente a versão no decorador antes de publicar a edição.

A análise estática lê AST. A CLI executa o build com as permissões do operador local e carrega apenas o conteúdo que ele decidiu autorizar. Confirme a origem antes dessa etapa. A supervisão do StepRunner limita o lifecycle da tentativa. Python autorizado roda como código confiável do host. [Code Builder em Chromium](../verification/evidence/foundation-v2.0.0-builders/studio-final-code-builder.png)

### Agent Builder

Crie um draft, selecione o adaptador registrado e o modelo. Escreva a missão em **Mission prompt**. Use os controles de **Inputs** e **Deliverables** para declarar nome, formato e obrigatoriedade. Em **Business results**, adicione variantes e marque as portas exigidas por cada uma. Teste com inputs tipados, inspecione Result e Artifacts e publique.

O fluxo Chromium usou `m8.reference-agent` com modelo **fixture**, marcado como simulado. Recebeu um Markdown pela porta `document` e publicou outro na porta `summary`. [Agent Builder em Chromium](../verification/evidence/foundation-v2.0.0-builders/studio-final-agent-builder.png)

### Interaction Builder

Crie um draft, escreva as instruções e defina o papel. Adicione os inputs apresentados, os campos de resposta e as ações. Marque campos exigidos para a ação correspondente e abra **Preview interaction** para conferir como o formulário se apresenta. Use **Test**, espere `WAITING`, selecione a ação no formulário real e envie a resposta. Em Result, confira a variante e os campos registrados. [Interaction Builder em Chromium](../verification/evidence/foundation-v2.0.0-builders/studio-final-interaction-builder.png)

### Decision Builder

Comece em **Blank Decision Builder**. Use **Add JSON input** para declarar os relatórios e forneça exemplos JSON para inferir as propriedades de cada artifact. Em **Decision rules**, selecione porta, campo, operador e valor, ou escreva uma referência como `parameters.limit`. Adicione condições com AND ou OR. Abra **Group boundaries** para associar parênteses aos limites de condições. Configure resultados de regras e o default.

A tabela em Test envia cada caso ao runtime. O Gate usa `UNIQUE`. Casos inválidos e múltiplas regras verdadeiras dão falha técnica. Um resultado default como `FAILED` pode ser sucesso técnico. Expressões canônicas que excedem a edição visual continuam disponíveis em **Advanced contract editor → Implementation**. A edição visual conserva bindings, contratos de saída e pós-condições existentes. [Decision Builder em Chromium](../verification/evidence/foundation-v2.0.0-builders/studio-final-decision-builder.png)

## Test e Versions

**Test** preenche campos com o contrato. Use a entrada de arquivo para fixtures textuais ou o fixture JSON avançado para descritores de artifacts existentes. Em drafts com output `result` de valor, é possível comparar um valor esperado. Result, Artifacts, Timeline, Logs, Metrics, Attempts e Manifest leem a execução real. Em caso de falha, consulte o erro terminal e o caminho do contrato. Para validar uma espera Human após reinício do servidor, publique e execute a revisão. Testes de draft usam stores temporárias.

**Versions** lista referências publicadas. **Export Step Package** recupera o ZIP persistido. **Open authoring files** abre a revisão com os arquivos disponíveis. A importação de `.dfstep` verifica integridade e mantém o ZIP original. Arquivos textuais são inspecionáveis e o Code Builder permite editar a cópia. Arquivos binários ficam disponíveis pelo ZIP. Uma declaração SDK de Gate, Agent ou Human é consultável como fonte de origem. Uma mudança feita nesses Builders grava o novo contrato JSON e conserva os arquivos originais. Crie outra versão antes de publicar.

**Save draft** mantém um rascunho no navegador. Snapshots e aprovações ficam na pasta de dados. Para usar um package importado sem modificações, autorize o digest do ZIP no terminal e clique em **Check authorization**. O mesmo digest pode ser exportado sem alterações. O teste e o publish usam o mesmo StepRunner e Registry da CLI. [Guia inicial](developer-guide.md) · [Ciclo de packages](packaging.md)
