# Contexto técnico

## Resumo

Yomirai é um aplicativo desktop para Windows que captura uma região da tela, reconhece diálogos em japonês ou inglês e mostra a tradução em caixas sobre a visual novel. Argos Translate é o provedor local padrão; DeepL e Azure Translator são opções de tradução em nuvem.

O README público é a página de entrada para jogadores: apresenta o logotipo da marca com versões adequadas a temas claro/escuro, links de download da beta, primeiros passos, provedores, privacidade, compatibilidade e licenças. Instruções de desenvolvimento detalhadas permanecem em `CONTRIBUTING.md`.

## Arquitetura

1. MSS captura as regiões configuradas.
2. RapidOCR reconhece o texto.
3. O pipeline usa cache SQLite e escolhe o adaptador de tradução.
4. A interface Qt recebe resultados de tarefas executadas no QThreadPool.
5. Overlays independentes mostram o original, a tradução ou ambos.

Captura, OCR, tradução, cache e interface ficam em módulos separados. A captura visual é o caminho geral; não há integração obrigatória com engines de jogos.

## Funcionalidades implementadas

- Captura de uma ou mais regiões e tradução automática de novos textos reconhecidos.
- A opção persistente **Incluir legendas do Yomirai em capturas de tela** permite OBS/NVIDIA capturarem overlays, popup e cadeado. Durante cada screenshot OCR, a afinidade muda temporariamente para excluir as janelas apenas da imagem interna e depois restaura `WDA_NONE`, mantendo-as visíveis. Se a API Win32 falhar, a ocultação física é fallback e pode piscar. A ajuda informa que cliques ao mover ou ajustar as legendas podem chegar ao jogo e avançar diálogos; a beta instalada ainda não contém a correção do flicker.
- RapidOCR para japonês e inglês.
- Argos local como padrão, com preparo de modelos sob demanda.
- Adaptadores opcionais para DeepL e Azure Translator.
- Caixas independentes, temas claro/escuro e popup compacto.
- Os ícones da janela, do popup e das legendas usam 18 SVGs Lucide locais; dois recortes compactos atendem aos pequenos seletores Qt. `ui_icons.py` renderiza e recolore com `QSvgRenderer`, mantém cache e não adiciona pacote Python. O PyInstaller leva os SVGs no bundle; o ZIP/instalador copia as licenças ISC e MIT necessárias.
- Área **Atalhos de teclado** no fim da interface, acessível pela navegação lateral, com seis comandos editáveis nesta ordem de prioridade: selecionar região, iniciar/pausar captura, mostrar/ocultar legendas, reprocessar diálogo, alternar entre original + tradução/somente tradução e abrir/fechar popup. Padrões: `Ctrl+Shift+R`, `Ctrl+Shift+C`, `Ctrl+Shift+H`, `Ctrl+Shift+D`, `Ctrl+Shift+M` e `Ctrl+Shift+P`. As configurações persistem e podem ser restauradas. No Windows, os atalhos são globais; seleção também está disponível no popup. Combinações exigem Ctrl, uma tecla final suportada e precisam ser únicas; conflitos com outros programas são informados. O texto introdutório orienta usar Ctrl/Shift/Alt e uma tecla final; cada comando tem uma descrição específica. Reprocessar diálogo requer captura ativa.
- Credenciais de serviços em nuvem armazenadas pelo Gerenciador de Credenciais do Windows.
- O código-fonte inclui o botão **Verificar atualização** ao lado do tema. Ele lê `updates/latest.json`, baixa o instalador oficial em segundo plano, verifica endereço, tamanho e SHA-256, e pede confirmação antes de abrir o Inno Setup. Não consulta a API REST de releases nem usa token. `scripts/generate_update_manifest.py` calcula os dados do instalador; publique a release antes de atualizar o manifesto. A beta `v0.1.0-beta` ainda não contém o botão; será necessário empacotar uma versão posterior.
- Testes unitários com dublês e workflow de CI no Windows.

## Limitações

- Compatibilidade varia conforme resolução, renderizador, fonte e modo de exibição. Não há garantia para todos os jogos.
- OCR visual pode falhar em texto pequeno, fontes estilizadas, efeitos ou animações.
- A rota japonesa disponível no Argos usa inglês como idioma intermediário e pode perder nuance.
- Captura em fullscreen exclusivo, múltiplos monitores, DPI e click-through precisam de validação em cada configuração.
- Fullscreen exclusivo pode ocultar popup e seletor; a ordem topmost é melhor esforço e não garante sobreposição nesse modo.
- DeepL e Azure recebem texto OCR somente quando selecionados. Argos traduz localmente após a instalação dos modelos.

## Estrutura de módulos

- app: janela principal e coordenação da interface.
- capture: seleção de regiões e captura.
- ocr: adaptador RapidOCR.
- translation: Argos, DeepL e Azure.
- core: configuração, cache, credenciais e pipeline.
- overlay: legendas e popup.
- tests: testes automatizados.
- `core/update_manager.py` e `core/version.py`: consulta ao manifesto estático, versão embutida e verificação do instalador.
- `scripts/generate_update_manifest.py` e `updates/latest.json`: cria os dados da release e informa a versão/instalador para o botão.
- `ui_icons.py` e `assets/icons/lucide/`: renderização e SVGs Lucide locais usados pelas janelas.

## Validação mais recente

- Atualização mais recente: **220 testes passaram** na raiz e na cópia pública, incluindo 21 testes de SVGs Lucide/renderização de ícones.
- A troca para `updates/latest.json` passou em 24 testes focados e em 199 testes na suíte completa à época, tanto na árvore principal quanto em `github/`.
- O gerador foi executado com o instalador beta já existente; o tamanho e o SHA-256 calculados corresponderam ao arquivo publicado. A pasta temporária foi removida.
- `py_compile` dos arquivos Python do atualizador passou e `git diff --check` passou; há apenas avisos do Windows sobre normalização LF/CRLF.
- Os testes usam respostas simuladas. A consulta remota e a instalação num build congelado não foram verificadas. Nenhum ZIP ou instalador novo foi criado.
- Teste visual no Windows com OBS/NVIDIA e jogo em execução ainda pendente; os testes automatizados usam dublês da API Win32.
- Ajuste textual mais recente: rótulo **Incluir legendas do Yomirai em capturas de tela** e aviso curto sobre cliques que podem chegar ao jogo. Teste focado passou nas duas cópias; compilação estática e `git diff --check` passaram.
- Seis descrições e introdução da seção de atalhos foram ajustadas; `test_shortcut_workspace` passou nas duas cópias. Comportamento dos atalhos inalterado.
- Atalhos continuam limitados ao teclado; suporte aos botões laterais do mouse foi cancelado antes da implementação.
- Atualizador: testes do manifesto e botão passaram na raiz e na cópia pública; download real/instalador em build congelado ainda não foram exercitados. Nenhum artefato foi criado.
- Ícones Lucide: suíte atual → **220 passed** em cada cópia; 20 SVGs por árvore validados por XML e prévia Qt. O bundle/executável não foi criado; validar visualmente no Windows após próximo build.

## Comandos

Use Python 3.12. Crie um ambiente virtual, instale requirements-ocr.txt e execute python main.py. Para os testes, instale requirements-dev.txt e execute python -m pytest -q. O preparo dos modelos Argos requer internet; a tradução ocorre localmente depois da instalação.

## Empacotamento Windows

`requirements-build.txt` inclui o runtime e o PyInstaller. `Yomirai.spec` monta um bundle em pasta e inclui os SVGs Lucide; `scripts/build_portable.ps1` cria o ZIP portátil e copia os avisos ISC/MIT necessários junto aos demais arquivos de licença. A opção `-SkipPyInstaller` atualiza avisos e recompacta sem repetir a análise demorada. `scripts/copy_runtime_licenses.py` copia arquivos de licença/aviso do ambiente de build para `THIRD_PARTY_LICENSES/` e gera `MANIFEST.txt`. `THIRD_PARTY_NOTICES.md` resume as licenças; o texto LGPLv3 está incluído para Qt/PySide. O pacote também preserva os avisos de RapidOCR e seus modelos incluídos, PyTorch, ONNX Runtime, Argos Translate e Inno Setup. Modelos de tradução Argos não são distribuídos. O código do Yomirai continua MIT.

A beta 0.1.0 foi publicada como prerelease `v0.1.0-beta` em https://github.com/LithLG/Yomirai/releases/tag/v0.1.0-beta. O GitHub confirmou o upload dos dois assets e seus SHA-256 correspondem aos valores locais. `dist/Yomirai-portable-windows-x64.zip`: 353,3 MiB; SHA-256 `635DD3B197D76D06BE3734B41959F94BDFCC12751046289D5F10B959D356F3D4`. `dist/Yomirai-Setup-windows-x64.exe`: 232,8 MiB; SHA-256 `D820EE011A7D4AADECEEBC3AC3B5342B07B90F33BB200F59D73563D88E534B63`. O ZIP passou pela inspeção de conteúdo, extração em perfil temporário e inicialização do app por 20 segundos. O instalador foi recompilado e sua assinatura foi confirmada como ausente, conforme solicitado. O teste de instalação isolada deste novo executável foi interrompido pelo guard porque já existe uma instalação Yomirai registrada; a versão anterior já passou por instalação, inicialização, atualização e desinstalação. OCR/tradução numa visual novel real e SmartScreen não foram validados nesta tarefa. Atualizações são manuais, executando uma versão nova do instalador sobre a existente.
