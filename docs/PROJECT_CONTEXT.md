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
- RapidOCR para japonês e inglês.
- Argos local como padrão, com preparo de modelos sob demanda.
- Adaptadores opcionais para DeepL e Azure Translator.
- Caixas independentes, temas claro/escuro e popup compacto.
- Credenciais de serviços em nuvem armazenadas pelo Gerenciador de Credenciais do Windows.
- Testes unitários com dublês e workflow de CI no Windows.

## Limitações

- Compatibilidade varia conforme resolução, renderizador, fonte e modo de exibição. Não há garantia para todos os jogos.
- OCR visual pode falhar em texto pequeno, fontes estilizadas, efeitos ou animações.
- A rota japonesa disponível no Argos usa inglês como idioma intermediário e pode perder nuance.
- Captura em fullscreen exclusivo, múltiplos monitores, DPI e click-through precisam de validação em cada configuração.
- DeepL e Azure recebem texto OCR somente quando selecionados. Argos traduz localmente após a instalação dos modelos.

## Estrutura de módulos

- app: janela principal e coordenação da interface.
- capture: seleção de regiões e captura.
- ocr: adaptador RapidOCR.
- translation: Argos, DeepL e Azure.
- core: configuração, cache, credenciais e pipeline.
- overlay: legendas e popup.
- tests: testes automatizados.

## Comandos

Use Python 3.12. Crie um ambiente virtual, instale requirements-ocr.txt e execute python main.py. Para os testes, instale requirements-dev.txt e execute python -m pytest -q. O preparo dos modelos Argos requer internet; a tradução ocorre localmente depois da instalação.

## Empacotamento Windows

`requirements-build.txt` inclui o runtime e o PyInstaller. `Yomirai.spec` monta um bundle em pasta e `scripts/build_portable.ps1` cria o ZIP portátil; a opção `-SkipPyInstaller` atualiza avisos e recompacta sem repetir a análise demorada. `scripts/copy_runtime_licenses.py` copia arquivos de licença/aviso do ambiente de build para `THIRD_PARTY_LICENSES/` e gera `MANIFEST.txt`. `THIRD_PARTY_NOTICES.md` resume as licenças; o texto LGPLv3 está incluído para Qt/PySide. O pacote também preserva os avisos de RapidOCR e seus modelos incluídos, PyTorch, ONNX Runtime, Argos Translate e Inno Setup. Modelos de tradução Argos não são distribuídos. O código do Yomirai continua MIT.

A beta 0.1.0 foi publicada como prerelease `v0.1.0-beta` em https://github.com/LithLG/Yomirai/releases/tag/v0.1.0-beta. O GitHub confirmou o upload dos dois assets e seus SHA-256 correspondem aos valores locais. `dist/Yomirai-portable-windows-x64.zip`: 353,3 MiB; SHA-256 `635DD3B197D76D06BE3734B41959F94BDFCC12751046289D5F10B959D356F3D4`. `dist/Yomirai-Setup-windows-x64.exe`: 232,8 MiB; SHA-256 `D820EE011A7D4AADECEEBC3AC3B5342B07B90F33BB200F59D73563D88E534B63`. O ZIP passou pela inspeção de conteúdo, extração em perfil temporário e inicialização do app por 20 segundos. O instalador foi recompilado e sua assinatura foi confirmada como ausente, conforme solicitado. O teste de instalação isolada deste novo executável foi interrompido pelo guard porque já existe uma instalação Yomirai registrada; a versão anterior já passou por instalação, inicialização, atualização e desinstalação. OCR/tradução numa visual novel real e SmartScreen não foram validados nesta tarefa. Atualizações são manuais, executando uma versão nova do instalador sobre a existente.
