# Changelog

## Lançamento da beta 0.3.0 — 2026-12-08

- Perfis de jogo selecionáveis manualmente guardam idioma, provedor, modo, região Azure e caixas/estilos. O botão para criar um perfil agora se chama **Criar perfil**.
- Glossário global aplica substituições sem diferenciar maiúsculas/minúsculas no resultado traduzido, inclusive após uma resposta da cache; aceita até 500 regras.
- Atualizador mostra versões instalada e publicada, distingue builds locais mais novos, explica as etapas e informa quando a verificação SHA-256 foi concluída.
- Prerelease publicada: [v0.3.0-beta](https://github.com/LithLG/Yomirai/releases/tag/v0.3.0-beta). O manifesto `updates/latest.json` aponta para esta versão e permite que o botão **Verificar atualização** encontre o instalador publicado.
- O slogan do README foi traduzido para **Cada história, mais perto de você.**
- ZIP portátil: 227.039.203 bytes (216,5 MiB), SHA-256 `3FC9BB64027765BFC0C0E210E705F066FF0284B4C64556B20DE6A60D49FFBECC`. Inspeção, extração e inicialização por 20 s passaram.
- Instalador Windows: 146.136.206 bytes (139,4 MiB), SHA-256 `28771987A819EA2CA8EEBF16CD56E399E2EC2D8DE9F3A99AF2328CEC18FB3354`; produto 0.3.0, sem assinatura digital.
- As suítes completas passaram nas duas cópias: **236 testes** na raiz e **236** em `github/`. O teste automatizado de instalação foi interrompido pelo guard porque já existe uma instalação registrada; ela não foi alterada.

## Publicação da beta 0.2.2 — 2026-12-07

- O usuário relatou que a instalação iniciada pelo botão falha com uma mensagem de caracteres inválidos no caminho. O atualizador passava o argumento `/DIR` a `subprocess.Popen` com aspas embutidas em um argumento de lista; no Windows, a conversão da lista para linha de comando escapava essas aspas e o Inno Setup interpretava o destino incorretamente.
- A linha de comando agora usa a sintaxe documentada `/DIR="caminho"`, mantendo o executável identificado separadamente. Isso preserva o diretório atual da instalação e funciona com caminhos que contêm espaços.
- Release publicada: [v0.2.2-beta](https://github.com/LithLG/Yomirai/releases/tag/v0.2.2-beta). ZIP: 227.024.567 bytes, SHA-256 `3C54D537318A55BA94B3F42A7DAC4CD4B20787358936DD9A42E1B7A35E471893`. Instalador: 146.136.617 bytes, SHA-256 `021DF46FFC79A301EB06A436F7ADFEA086C2C29AFCD07A76121C4227C102435A`; Inno Setup 6.7.3, `AppVersion 0.2.2`, sem assinatura.
- CI Windows run `47963855072` passou com 221 testes e auditoria. O ZIP foi inspecionado, extraído e o app permaneceu aberto por 20 s. A instalação real não foi executada porque o guard encontrou uma instalação já registrada.
- Instalações 0.2.0/0.2.1 precisam instalar manualmente a 0.2.2 uma vez; os instaladores anteriores não podem ser corrigidos no lugar. A validação da atualização em uma instalação existente ainda está pendente.

## Publicação da beta 0.2.1 — 2026-12-07

- Atualizado o runtime Argos para 1.11.1, que usa MiniSBD quando Stanza não está instalada. Isso remove do pacote a dependência vulnerável Stanza 1.10.1 e PyTorch; a interface e os recursos do Yomirai não mudaram. Consulte o alerta [PYSEC-2026-3075](https://osv.dev/vulnerability/PYSEC-2026-3075) e o [commit oficial do Argos](https://github.com/argosopentech/argos-translate/commit/17ed1a9b055c5ba1b51d76b683bbb0c64e2a4a88).
- Release publicada como prerelease: [v0.2.1-beta](https://github.com/LithLG/Yomirai/releases/tag/v0.2.1-beta). ZIP: 227.023.863 bytes, SHA-256 `7341EBAAC89718BDA84100F2529B1F5C3BDF409BD703D549637C7BF9545FD28B`. Instalador: 146.121.564 bytes, SHA-256 `B465379FEC4D87686E77A34F7E29105B195AB1AE2CFDC87042E9B45A8B51DFA1`; Inno Setup 6.7.3, `AppVersion 0.2.1`, sem assinatura.
- `updates/latest.json` foi enviado em `cd23c64`; o endpoint raw confirmou a versão `0.2.1-beta`, tamanho e SHA-256. O CI Windows desse commit passou no run `47960598747` (220 testes e auditoria).
- O teste de instalação isolada foi interrompido pelo guard por existir uma instalação Yomirai registrada; ela não foi modificada. A atualização a partir de uma cópia já instalada ainda precisa de validação manual.

## 2026-12-07 — Correção da auditoria de dependências no Windows

- A execução `47942802547` confirmou que os testes estavam passando; a auditoria falhava porque Argos 1.11.0 do PyPI exige Stanza 1.10.1, afetado por um alerta de segurança.
- Os requisitos fixam o commit upstream oficial `17ed1a9` (Argos 1.11.1), que deixa Stanza/PyTorch opcionais. O build agora rejeita Argos antigo e dependências opcionais residuais; o guia explica que Git é necessário e que builds devem usar ambiente limpo.
- Validação local: 220 testes passaram nas duas cópias. Instalação limpa Windows/Python 3.12.10 instalou e importou Argos 1.11.1, não instalou Stanza e `pip-audit` não encontrou vulnerabilidades nas dependências auditáveis.
- CI após o push: run `47954653220` terminou com sucesso; no Windows, 220 testes passaram em 12,24 s e a etapa de auditoria passou. Como Argos vem de uma URL Git, `pip-audit` informa que não encontrou esse pacote no PyPI e o pula; as dependências transitivas são auditadas. Commit `1b07464` em `main`.
- A beta publicada `0.2.0` não foi reconstruída; seus assets ainda correspondem ao runtime anterior.

## 0.2.0-beta — 2026-12-07

- Publicada como prerelease `v0.2.0-beta`: [baixar no GitHub](https://github.com/LithLG/Yomirai/releases/tag/v0.2.0-beta). Inclui os recursos e correções pendentes desde a 0.1.0, entre eles atalhos globais configuráveis, ícones Lucide locais e verificação de atualização por manifesto com checagem SHA-256.
- ZIP portátil: 370.572.598 bytes (353,4 MiB), SHA-256 `3c36d49fc421feebd2cf1623f8193cafb46b822f29000a946ff147abdded4852`.
- Instalador Windows: 244.204.496 bytes (232,9 MiB), SHA-256 `b3e97beefe71978c36d59da7728f3fed0405ebee91f6f862547b72f7951a3ab8`; Inno Setup 6.7.3, versão 0.2.0, sem assinatura digital.
- Testes: suíte → 220 passed; validação do ZIP, incluindo conteúdo, licenças, ícones, extração e inicialização por 20 s → aprovada. Teste do instalador isolado não prosseguiu porque já existe uma instalação Yomirai registrada; ela não foi modificada.
- Ainda pendente: validar manualmente a atualização pelo aplicativo e OCR/tradução com uma visual novel real.

## Aplicativo — 2026-12-07 — Ícones da interface com Lucide

- Substituídos os ícones desenhados à mão por 18 ícones Lucide na janela principal, popup e caixas, mais dois chevrons compactos para seletores Qt. As cores acompanham o estado/tema; o renderizador usa escala 2× e cache; nenhuma dependência Python nova foi adicionada.
- O PyInstaller inclui os SVGs; ZIP/instalador preservam as licenças ISC e MIT necessárias aos ícones derivados do Feather.
- Testes completos: **220 passaram** na raiz e na cópia pública. `py_compile`, validação XML dos assets e prévia Qt também passaram. A verificação do bundle e do ZIP aparece na entrada `0.2.0-beta` acima.

## Aplicativo — 2026-12-07 — Consulta de atualização sem API REST

- O botão agora lê a versão e os dados do instalador de `updates/latest.json`, evitando a API do GitHub que bloqueou uma consulta mesmo após um único clique. O download continua conferindo o endereço, o tamanho e o SHA-256.
- Adicionado `scripts/generate_update_manifest.py` para calcular tamanho e SHA-256 do instalador. A release precisa ser publicada antes de atualizar o manifesto.
- A beta 0.1.0 instalada ainda não contém o atualizador novo. Nenhum pacote foi gerado ou publicado.
- Testes direcionados de consulta e geração do manifesto: 24 passaram; suítes completas: 199 passaram na raiz e em `github/`.

## Aplicativo — 2026-12-07 — Mensagens para limite da API de atualização

- O atualizador distingue respostas 403/429 de limite, mostra o tempo estimado a partir dos cabeçalhos do GitHub e oferece o link manual de releases. Ele não repete chamadas até o período indicado e não inclui token pessoal.
- Testes focados → 96 passed; suíte completa → 188 passed na raiz e em `github/`; compilação dos arquivos Python passou; `git diff --check` passou (avisos apenas de normalização LF/CRLF).
- Nenhum pacote foi criado. O app já instalado só recebe a nova mensagem após ser reconstruído.

## Aplicativo — 2026-12-07 — Verificação manual de atualizações

- Adicionado ao código o botão **Verificar atualização**, junto ao controle de tema. A consulta de releases e o download são executados em segundo plano; o instalador só é iniciado depois de confirmar e verificar HTTPS, tamanho e SHA-256.
- A beta `v0.1.0-beta` publicada ainda não contém o recurso. Não foram criados ou publicados novos pacotes.
- Testes focados: `tests/test_update_manager.py tests/test_main_window.py` → 95 passed. Suíte completa → 187 passed na raiz e em `github/`; `py_compile` dos seis módulos/testes passou. `git diff --check` passou (apenas avisos de normalização LF/CRLF no Windows).

## Aplicativo — 2026-12-07 — Descrições da seção de atalhos

- Atualizados somente o texto introdutório e as descrições das seis ações conforme enviados pelo responsável. A ideia de usar botões laterais do mouse foi cancelada antes da implementação; atalhos de teclado não mudaram.
- `tests/test_main_window.py -k shortcut_workspace` → 3 passed na raiz e na cópia pública (78 não selecionados).

## Aplicativo — 2026-12-07 — Texto da opção de captura de tela

- O rótulo passou a ser **Incluir legendas do Yomirai em capturas de tela**.
- O aviso sobre o popup foi substituído por uma nota curta sobre cliques nas legendas poderem chegar ao jogo durante o movimento ou ajuste.
- Teste direcionado da interface: 1 passou em cada cópia (80 não selecionados); `py_compile` dos quatro arquivos Python e `git diff --check` passaram. A suíte completa não foi repetida porque a alteração é textual.

## Aplicativo — 2026-12-07 — Correção do flicker das legendas

- Com a inclusão em gravações externas ativada, os overlays permanecem visíveis durante o OCR. A afinidade é alternada apenas para a captura interna e restaurada imediatamente; ocultação física é fallback caso a API falhe.
- Testes: 5 focados e 173 na suíte completa passaram nas duas árvores; `py_compile` dos seis arquivos Python alterados e `git diff --check` passaram. Teste real com OBS/NVIDIA pendente.
- Nenhum pacote novo foi criado.

## Aplicativo — 2026-12-07 — Legendas em gravações de tela

- Adicionada preferência para OBS/NVIDIA gravarem as janelas flutuantes do Yomirai.
- Implementação inicial: com a opção ativada, o Yomirai ocultava as janelas durante o OCR; essa ocultação foi removida na correção registrada acima.
- Testes locais da primeira implementação: 172 passaram nas árvores principal e pública. Teste manual com OBS/NVIDIA pendente.

## Aplicativo — 2026-12-07 — Atalhos personalizáveis

- Adicionada área de atalhos, em ordem de importância: selecionar região, iniciar/pausar captura, mostrar/ocultar legendas, reprocessar diálogo, alternar modo de legenda, abrir/fechar popup.
- Combinações configuráveis, persistidas entre execuções e com opção para restaurar padrões. Registro global no Windows; conflitos são informados.
- Testes locais: 165 passaram tanto na árvore principal quanto na cópia pública; compilação estática passou. Validação manual com jogo em foco continua pendente.

## Aplicativo — 2026-12-07

- Adicionado o atalho global `Ctrl+Shift+R` para selecionar região com a janela principal minimizada e um botão **Selecionar área de diálogo** no popup.
- A janela principal volta ao estado que tinha antes da seleção. Popup e seletor reaplicam prioridade topmost no Windows; fullscreen exclusivo ainda pode impedir sua exibição.
- Testes: 158 passaram na suíte local; registro/ordem das janelas Win32 foram verificados com dublês. Teste manual em jogo pendente.

## Documentação — 2026-12-06

- Reorganizado o README público para destacar os downloads Windows, explicar a primeira utilização e resumir provedores, privacidade, compatibilidade e licenças.
- Incluído o logotipo oficial do Yomirai, alternando entre os arquivos preto e branco conforme o tema do GitHub.

## 0.1.0-beta — 2026-12-06

### Produto e distribuição

- Primeira versão beta pública do Yomirai para Windows x64, com captura visual, RapidOCR, Argos local e opções DeepL/Azure.
- Publicada como prerelease `v0.1.0-beta`: [página da release](https://github.com/LithLG/Yomirai/releases/tag/v0.1.0-beta). O GitHub confirmou o upload do ZIP e do instalador; seus metadados de SHA-256 correspondem aos hashes listados abaixo.
- ZIP portátil: `Yomirai-portable-windows-x64.zip`, 353,3 MiB. SHA-256: `635DD3B197D76D06BE3734B41959F94BDFCC12751046289D5F10B959D356F3D4`.
- Instalador Inno Setup: `Yomirai-Setup-windows-x64.exe`, 232,8 MiB. SHA-256: `D820EE011A7D4AADECEEBC3AC3B5342B07B90F33BB200F59D73563D88E534B63`. O instalador não tem assinatura digital.
- Instalação por usuário em `%LOCALAPPDATA%\Programs\Yomirai`; atualizações são manuais, executando uma versão mais nova do instalador sobre a existente.

### Licenças

- O código original do Yomirai continua sob MIT. O README agora distingue a licença do projeto das licenças próprias de dependências e modelos.
- Criados `THIRD_PARTY_NOTICES.md`, o texto completo LGPLv3 e `scripts/copy_runtime_licenses.py`, que coleta arquivos de licença/aviso dos pacotes instalados no ambiente de build e gera um manifesto de versões.
- ZIP e instalador incluem avisos de PySide6/Qt, RapidOCR e seus modelos OCR incluídos, Argos Translate, PyTorch, ONNX Runtime e Inno Setup, além dos arquivos entregues pelas demais dependências.
- Nenhum pacote de tradução Argos é distribuído; o usuário os prepara separadamente no aplicativo.

### Validação

- Coleta de avisos: 81 distribuições, 186 arquivos de licença/aviso e 1.120.652 bytes no ambiente usado para build.
- Build do bundle PyInstaller 6.22.3/Python 3.12.10 concluído. O ZIP passou na verificação de conteúdo, foi extraído em pasta temporária e o app permaneceu aberto por 20 segundos.
- O instalador foi recompilado e o build confirmou estado `NotSigned`, conforme solicitado. A instalação isolada deste novo executável não foi repetida porque o teste detectou uma instalação Yomirai já registrada e a interrompeu para protegê-la. O teste de instalação/atualização/desinstalação da versão anterior já havia passado.
- OCR e tradução com uma visual novel real não foram verificados nesta validação de release.
