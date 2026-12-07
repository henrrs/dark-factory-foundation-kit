# Step Packages · formato local v1

Um Step Package é um ZIP determinístico com `package-manifest.json`, a definição canônica e um inventário SHA-256 dos arquivos. O Registry persiste os bytes do ZIP e associa seu digest à revisão publicada na mesma transação que grava a definição e o pin da implementação. README ou fixtures podem mudar o digest integral do pacote sem alterar o digest executável; uma revisão já publicada ainda rejeita a substituição do pacote.

O manifesto distingue ComponentRef/versão, digest da definição, digest da implementação publicada, identidade de ambiente, adaptador SDK, protocolo e digest integral do pacote. A identidade da infraestrutura supervisora é registrada para auditoria, mas não substitui a identidade executável. Veja também [runtime report](../verification/runtime-report.md#matriz-m8-rc2).

## Construir e publicar

Para uma função simples, o caminho continua sem manifesto ou `pyproject.toml` obrigatório:

```bash
.venv/bin/python -m factory step validate examples/m7/minimal.py
.venv/bin/python -m factory step test examples/m7/minimal.py --fixture examples/m7/minimal.fixture.json
.venv/bin/python -m factory step publish examples/m7/minimal.py --registry .factory/implementations.json --data .studio
```

Um componente multimódulo pode fixar uma raiz de fonte e dependências que já estejam provisionadas localmente:

```python
@step(
    id="reference.transform-csv",
    version="1.0.0",
    source_root=".",
    support_root="..",
    dependencies=("attrs==26.1.0",),
)
def transform_csv(...):
    ...
```

O [exemplo Transform CSV](../examples/reference_steps/transform_csv/) demonstra subpackages, arquivos auxiliares, fixture, testes, `pyproject.toml` informativo e lock explícito. O build inventaria arquivos Python deterministicamente dentro da raiz (limite de 64 arquivos e 4 MiB), rejeita symlinks e caminhos que escapem da raiz, e inclui arquivos de suporte. Dependências devem ter pins exatos e estar instaladas no ambiente provisionado. O build verifica versão e hashes dos arquivos da distribuição; nenhuma dependência é instalada durante a execução.

```bash
.venv/bin/python -m factory step build examples/reference_steps/transform_csv/src/step.py --output /tmp/transform-csv-build
.venv/bin/python -m factory step inspect-package /tmp/transform-csv-build
.venv/bin/python -m factory step export examples/reference_steps/transform_csv/src/step.py --output /tmp/transform-csv.dfstep
.venv/bin/python -m factory step import /tmp/transform-csv.dfstep --output /tmp/transform-csv-imported
.venv/bin/python -m factory step publish-package /tmp/transform-csv-imported --registry /tmp/trusted/implementations.json --data /tmp/transform-csv-state
```

`import` valida manifesto, digest, inventário, caminhos e identidades internas; retorna `trusted=false` e não instala nem executa código. `publish-package` é uma ação local do operador: valida o perfil, registra a implementação confiável, persiste o pacote completo e publica pelo Registry existente. Para exportar uma revisão já publicada, use `factory step export-published --id ... --version ... --data ... --output ...` ou o link na tela Versions.

## Persistência e portabilidade

- Pacotes publicados são recuperáveis pelo Registry depois que a pasta de autoria desaparece ou o processo reinicia.
- Definição, pin da implementação e associação do digest do pacote são publicados atomicamente no SQLite local.
- A importação em um diretório novo é executável quando a máquina tem protocolo, Python e dependências exatas compatíveis e o operador autoriza o pacote.
- Pacotes Agent preservam prompt e configuração, mas ainda dependem do adaptador confiável instalado localmente.
- O pacote local não é um registry distribuído ou marketplace.
- SHA-256 detecta alterações nos bytes; não é assinatura, atestado de procedência nem autorização.
- A execução confia no operador e no host local. Não existe sandbox geral para Python hostil.

## APIs compartilhadas

O builder é o mesmo `factory.build()`, a publicação e a execução usam o mesmo `Registry` e `StepRunner`, e o Studio chama esses mecanismos para validar e testar drafts. Importar um ZIP no Studio inspeciona o conteúdo e abre a definição como draft não confiável; não aprova automaticamente os arquivos executáveis. A autorização para registrar código continua no CLI local do operador.

## Arquivos e identidades de um package real

O tutorial `tutorial.double` no Developer Guide produz este inventário. `__init__.py` é acrescentado na área de módulos quando necessário para execução. O layout identifica arquivos gerados para que o editor mostre a fonte autoral de forma fiel. [ZIP gerado no tutorial](../verification/evidence/tutorial-double.dfstep)

```text
double.dfstep
├── author-source.py
├── author-source-files/
│   ├── __init__.py
│   └── step.py
├── authoring-layout.json
├── definition.json
├── implementation.py
├── package-manifest.json
├── registry.json
└── support/
    └── fixtures/
        └── input.json
```

Em `package-manifest.json`, `identity.component_ref` é a revisão canônica e `identity.implementation_ref` fixa o wrapper e a configuração do registro. `identity.runtime_identity` contém o SDK executável e o ambiente verificado. `files` associa tamanho e SHA-256 por membro. `package_digest` cobre a identidade e o inventário, inclusive documentos e fixtures. O digest do ZIP é uma identidade adicional dos bytes originais. A definição JSON contém o prompt resolvido de um Agent. O layout e os arquivos de suporte permitem recuperar a fonte e materiais auxiliares presentes no package.

| Campo selecionado do manifesto | Valor do tutorial |
|---|---|
| `identity.component_ref.id` e `.version` | `tutorial.double` · `1.0.0` |
| `identity.package_version` | `1` · versão do formato ZIP |
| `identity.entry_point` | `implementation.py` · wrapper usado pelo supervisor |
| `files["author-source.py"].size` | `123` bytes |
| `files["author-source.py"].sha256` | `sha256:d7fde97d7de00600b04e316026ae89a6c50a32b45749a4dd1d01b030a6576891` |
| `package_digest` | `sha256:1ac1d21025f12b224d41409b69bfefa4782774f2a8dff51939ffd6806d263aec` |

Packages produzidos pelo Code Builder trazem ainda `authoring/` com a árvore autoral exata e vinculam a implementação ao digest do snapshot. No Studio, editar esse conteúdo produz outro snapshot. Packages importados conservam sua representação ZIP original ao exportar, inclusive arquivos binários.

Depois de revisar um package criado no Studio, a CLI pode executar exatamente o ZIP comparando seu SHA-256 e usando um Registry temporário. Para o exemplo determinístico com entrada 5 do Developer Guide:

```bash
.venv/bin/python -m factory step inspect-package "$DF_DEMO/double.dfstep"
DF_ARCHIVE_DIGEST="sha256:$(sha256sum "$DF_DEMO/double.dfstep" | cut -d' ' -f1)"
.venv/bin/python -m factory step test-package "$DF_DEMO/double.dfstep" \
  --digest "$DF_ARCHIVE_DIGEST" --fixture "$DF_DEMO/math/fixtures/input.json"
```

A mesma autoridade local pode usar `publish-package` para uma instalação compatível. Esse comando instala o registro confiável do executável e publica o ZIP original. [Autorização no Studio](step-studio.md#code-builder) · [Guia do desenvolvedor](developer-guide.md)
