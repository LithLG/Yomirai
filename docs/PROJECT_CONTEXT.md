# Contexto técnico

## Resumo

Yomirai é um aplicativo desktop para Windows que captura uma região da tela, reconhece diálogos em japonês ou inglês e mostra a tradução em caixas sobre a visual novel. Argos Translate é o provedor local padrão; DeepL e Azure Translator são opções de tradução em nuvem.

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
