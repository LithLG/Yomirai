# Yomirai

**Tradutor de visual novels em tempo real para Windows.**

> Every story deserves to be understood.

Yomirai é um aplicativo desktop que captura a região de diálogo de uma visual novel, reconhece o texto exibido, traduz a fala para português brasileiro e apresenta o resultado em um overlay sobre o jogo. O objetivo é oferecer uma experiência fluida, com equilíbrio entre velocidade e qualidade, sem exigir alterações nos arquivos do jogo.

A janela principal usa os arquivos de marca em `Yomirai_Identity`: o logotipo alterna entre a versão clara e escura, e `Yomirai.ico` identifica a janela no Windows. Os arquivos originais da identidade permanecem nesse diretório.

A interface organiza captura, caixas de legenda, escolha de provedor e prévia da tradução. Argos Translate é o padrão e executa a tradução localmente; DeepL e Azure Translator são alternativas opcionais em nuvem. Temas claro/escuro, nomes acessíveis e ações com atalhos continuam disponíveis.

O código original do Yomirai é distribuído sob a licença permissiva [MIT](LICENSE), escolhida para permitir reutilização e redistribuição, inclusive em projetos comerciais, mantendo o aviso de copyright e a licença. As bibliotecas, modelos OCR e o código do instalador têm licenças próprias; consulte [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) e os arquivos de licença incluídos nos pacotes antes de redistribuí-los.

Este repositório contém o MVP inicial e deve ser tratado como uma versão beta experimental. **Não considere o produto universal nem estável.** A compatibilidade depende das condições de captura da janela, do renderizador, da resolução, da fonte e do idioma.

## Documentação

- [Guia de contribuição](CONTRIBUTING.md)
- [Contexto técnico](docs/PROJECT_CONTEXT.md)
- [Changelog](docs/CHANGELOG.md)

## Beta para Windows

A versão beta **0.1.0** está disponível na página de [releases](https://github.com/LithLG/Yomirai/releases/tag/v0.1.0-beta):

- [Baixar ZIP portátil](https://github.com/LithLG/Yomirai/releases/download/v0.1.0-beta/Yomirai-portable-windows-x64.zip)
- [Baixar instalador](https://github.com/LithLG/Yomirai/releases/download/v0.1.0-beta/Yomirai-Setup-windows-x64.exe)

O instalador não tem assinatura digital. O Windows pode exibir um aviso ao abri-lo.

## Visão do produto

O usuário deve conseguir:

1. Abrir uma visual novel no PC.
2. Abrir o Yomirai em paralelo.
3. Selecionar a janela ou, inicialmente, a região da tela que contém o diálogo.
4. Ativar a captura automática.
5. Ver a fala original reconhecida e sua tradução em português brasileiro.
6. Alternar entre dois modos de exibição:
   - **Original + tradução (`both`):** mantém a fala original visível e mostra a tradução na mesma área do overlay.
   - **Substituição visual (`replace`):** desenha um painel opaco/semitransparente sobre a região selecionada e mostra a tradução. Isso apenas cobre a imagem; não apaga, reconstrói ou altera os pixels/arquivos do jogo.

A experiência desejada deve ser simples, discreta, configurável e não bloquear os controles do jogo.

## Objetivos e princípios

- **Windows-first:** Windows 10/11 é a plataforma inicial. Não assumir compatibilidade equivalente com macOS ou Linux.
- **Compatibilidade ampla por captura visual:** OCR é o caminho geral e não deve depender de uma engine específica. Isso não significa garantir funcionamento em absolutamente todos os jogos; fullscreen exclusivo, conteúdo protegido, renderizadores e overlays podem impedir a captura.
- **Arquitetura extensível:** OCR e tradução devem continuar atrás de interfaces/adaptadores para permitir novos provedores.
- **Equilíbrio entre velocidade e qualidade:** evitar trabalho repetido sem sacrificar a legibilidade/contexto das falas.
- **Processamento responsivo:** tarefas pesadas não podem congelar a interface.
- **Privacidade por padrão:** capturas e cache ficam locais. Argos traduz localmente; DeepL ou Azure recebem o texto reconhecido somente quando selecionados. Não adicionar telemetria sem decisão explícita.
- **Sem modificação do jogo:** não editar arquivos do jogo nem injetar código no processo do jogo como requisito do fluxo universal.
- **Honestidade técnica:** documentar limitações reais e distinguir recurso implementado, experimental e planejado.

## Escopo inicial

### Dentro do escopo do MVP

- Windows 10/11.
- Interface desktop em Python/PySide6.
- Captura visual de uma região selecionada.
- Detecção de mudanças e estabilidade do texto na tela.
- OCR para japonês (`JA`) e inglês (`EN`), selecionável na interface.
- Tradução de japonês ou inglês → português brasileiro (`PT-BR`).
- Argos Translate local como provedor principal; DeepL e Azure Translator são alternativas opcionais.
- Overlays sempre no topo: caixas destravadas recebem interação; caixas travadas passam cliques ao jogo.
- Modo `both` e modo `replace`.
- Cache local para evitar traduções repetidas.
- Pequeno contexto recente para ajudar a manter coerência.

### Fora do escopo imediato

- Prometer suporte perfeito a todos os jogos e engines.
- Extração de texto da memória/processo do jogo como caminho padrão.
- Bypass de DRM, anti-cheat, proteção de conteúdo ou mecanismos de segurança.
- Tradução de voz/áudio, dublagem ou geração de fala.
- Reconstrução/inpainting do fundo coberto pelo overlay.
- Reconhecimento automático perfeito de personagens, caixas de diálogo, menus e escolhas.

## Arquitetura desejada

Fluxo principal:

```text
Janela / região do jogo
        │
        ▼
Captura de tela (MSS inicialmente)
        │
        ▼
Comparação de frames + estabilização
        │
        ▼
Pré-processamento / normalização
        │
        ▼
OCR adapter (RapidOCR para japonês e inglês)
        │
        ▼
Limpeza e validação do texto
        │
        ▼
Cache SQLite ─────── cache hit ──────┐
        │                              │
        ▼                              │
Translation adapter (Argos local / DeepL ou Azure opcionais) │
        │                              │
        ▼                              │
Context manager                       │
        │                              │
        └──────────────┬───────────────┘
                       ▼
                Overlay PySide6
                       │
                       ▼
             Interface / preferências
```

### Stack atual

| Área | Tecnologia atual | Observação |
|---|---|---|
| Linguagem | Python 3.12 | Recomendada para compatibilidade do Argos e dependências nativas |
| Interface e overlay | PySide6 / Qt | Interface desktop e janela click-through |
| Captura | MSS | Captura da região selecionada |
| Imagem | Pillow | Comparação e preparação de imagens |
| OCR | RapidOCR | Usado para japonês com reconhecimento `japan`/PP-OCRv4 e para inglês com a configuração padrão do RapidOCR; o primeiro uso japonês pode baixar o modelo |
| Tradução principal | Argos Translate + CTranslate2 | Local, sem chave; modelos são baixados pelo usuário dentro do app |
| Tradução alternativa | DeepL REST API e Azure Translator Text | `JA` ou `EN` → `PT-BR`; requer chave configurada pelo usuário |
| HTTP | requests | Comunicação com DeepL/Azure; Argos usa o catálogo/download próprio |
| Configuração | Windows Credential Manager + JSON | Chaves DeepL/Azure protegidas pelo Windows; região Azure, provedor e preferências em JSON |
| Cache | SQLite | Evita repetir traduções e mantém namespaces separados por provedor |
| Testes | pytest | Testes unitários existentes |

Não introduza uma dependência pesada ou um serviço pago sem explicar o motivo, o impacto de instalação, a licença e uma alternativa quando razoável.

## Estrutura atual do repositório

```text
Yomirai/
├── CONTRIBUTING.md
├── README.md
├── LICENSE
├── main.py
├── ui_icons.py
├── .env.example
├── .gitignore
├── requirements.txt
├── requirements-dev.txt
├── requirements-ocr.txt
├── .github/
│   ├── dependabot.yml
│   └── workflows/ci.yml
├── app/
│   └── main_window.py
├── Yomirai_Identity/
│   ├── Yomirai_Logo_Black.png
│   ├── Yomirai_Logo_White.png
│   ├── Yomirai.ico
│   └── ...
├── capture/
│   ├── region_selector.py
│   └── window_exclusion.py
├── core/
│   ├── argos_setup_task.py
│   ├── cache.py
│   ├── config.py
│   ├── credentials.py
│   ├── context_manager.py
│   └── pipeline.py
├── ocr/
│   ├── base.py
│   └── rapid_ocr_engine.py
├── overlay/
│   ├── translation_overlay.py
│   └── floating_popup.py
├── translation/
│   ├── base.py
│   ├── argos_provider.py
│   ├── argos_models.py
│   ├── deepl_provider.py
│   └── azure_provider.py
├── tests/
│   ├── test_cache.py
│   ├── test_capture_recovery.py
│   ├── test_argos_models.py
│   ├── test_deepl_provider.py
│   ├── test_region_selector.py
│   ├── test_config.py
│   ├── test_credentials.py
│   ├── test_context_manager.py
│   ├── test_main_window.py
│   └── test_pipeline.py
└── docs/
    ├── PROJECT_CONTEXT.md
    └── CHANGELOG.md
```

A estrutura pode evoluir. Ao mudar pastas ou módulos, atualize este mapa e o contexto do projeto.

## Estado atual do MVP

O código existente já contém uma fundação funcional com:

- seleção manual de região;
- a janela principal se oculta enquanto a região é selecionada e retorna após confirmar ou cancelar;
- overlays e popup também são ocultados durante a seleção e os que estavam abertos reaparecem ao concluir ou cancelar;
- captura periódica usando MSS;
- pausar a captura limpa e oculta as caixas de legenda; ao retomar, elas aguardam uma nova tradução;
- detecção simples de estabilidade para evitar OCR em cada frame;
- captura automática mantém sua frequência interna padrão e traduz imediatamente cada texto novo reconhecido, inclusive fragmentos parciais;
- execução do pipeline em `QThreadPool`;
- RapidOCR com carregamento sob demanda é o único mecanismo OCR; japonês usa reconhecimento `japan`/PP-OCRv4 e inglês usa a configuração padrão;
- adaptador Argos local como padrão, com descoberta e instalação sob demanda dos modelos necessários;
- adaptadores REST opcionais de DeepL (com contexto recente) e Azure Translator (sem contexto);
- cache SQLite;
- overlay com os modos `both` e `replace` (apresentado na interface como **Tradução**);
- múltiplas caixas independentes com região de captura e geometria próprias; cada legenda permite ajustar fonte, tamanho, cor da fonte, cor e opacidade do fundo, ou restaurar esses ajustes visuais ao padrão. As configurações são salvas ao alterar e ao fechar o app. Apagar uma caixa pede confirmação e informa que suas configurações também serão removidas. A barra da legenda oferece seleção da região, opções, trava e remoção; a tradução acontece pela captura automática;
- popup compacto sempre no topo que aparece ao minimizar a janela principal, fica semitransparente recolhido, pode ser movido e expande ao passar o mouse; após 1 segundo sem hover, retrai com fade e permanece na tela até ser fechado explicitamente ou o Yomirai ser encerrado. No popup é possível escolher o idioma do texto reconhecido (japonês ou inglês), sincronizado com a janela principal;
- ícones de ação com dicas curtas ao passar o mouse; o ponteiro indica a seleção da área de diálogo;
- interface com tema claro/escuro persistido;
- atalho `Ctrl+Shift+H` (mostrar/ocultar legendas);
- configuração local em JSON.

Ainda precisa de validação manual em jogos reais no Windows. Configurações e cache agora usam `~/.yomirai`; na primeira inicialização, arquivos existentes em `~/.visual_novel_translator` são copiados apenas quando o arquivo correspondente ainda não existe no destino. A origem antiga não é apagada.

Selecionar uma nova região cria outra caixa. Caixas usam o mesmo pipeline e são processadas em sequência para evitar concorrência entre OCR e tradução. A configuração legada `region` migra para a primeira caixa sem apagar os dados anteriores.

### Limitações conhecidas

- A região do diálogo é selecionada manualmente.
- A captura automática traduz o texto novo reconhecido, inclusive fragmentos parciais. Não há ação manual de “Traduzir agora” na janela ou nas caixas.
- RapidOCR pode falhar com fontes estilizadas, efeitos, texto pequeno ou regiões inadequadas. Para japonês, a tradução costuma funcionar melhor com DeepL ou Azure, que traduzem diretamente para português; Argos permanece local, mas pode perder sentido ao usar inglês intermediário.
- Os overlays e o popup tentam ser excluídos da captura no Windows. Se isso não estiver disponível, essas janelas são ocultadas brevemente durante o screenshot; jogos/renderizadores podem variar.
- A posição e o tamanho iniciais do overlay acompanham a região selecionada; cada caixa pode ser destravada e arrastada pelo cabeçalho. Validação em múltiplos monitores/DPI continua pendente.
- `replace` cobre visualmente toda a região selecionada; não preserva o fundo que estiver atrás do texto.
- O comportamento de captura/overlay deve ser verificado com janelas em modo janela e borderless; fullscreen exclusivo pode não funcionar.
- Monitores com escalas DPI diferentes podem exigir ajustes.
- O contexto atual é pequeno e não equivale a memória narrativa de longo prazo ou glossário de personagens.
- Argos não recebe contexto de diálogo; sua tradução japonesa usa o pivô pelo inglês no catálogo atual. DeepL e Azure Translator enviam o texto reconhecido à nuvem; Azure não usa o contexto recente do Yomirai.
- A compatibilidade universal ainda não foi comprovada por uma matriz de jogos.

## Instalação e execução (Windows)

Requisitos: Windows 10/11, Python 3.12 recomendado, conexão com a internet para instalar dependências, baixar modelos OCR e preparar os modelos Argos. A tradução Argos roda localmente depois da instalação dos modelos.

No PowerShell, na raiz do repositório:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-ocr.txt
```

`requirements-ocr.txt` instala também o `requirements.txt`, Argos Translate e RapidOCR. A instalação completa inclui dependências de ML e pode ocupar centenas de MB. O modelo RapidOCR japonês pode ser baixado automaticamente no primeiro uso. Argos usa CTranslate2 em CPU por padrão; os modelos de tradução são baixados separadamente pelo botão **Preparar modelos**. Para japonês, o catálogo disponível usa um idioma intermediário, o que pode reduzir a qualidade em comparação com um modelo direto. Argos [faz automaticamente a tradução por idiomas intermediários](https://argos-translate.readthedocs.io/en/latest/). Preparar os modelos requer internet; depois de prontos, a tradução ocorre localmente. Argos Translate é MIT, mas cada pacote de modelo pode ter termos próprios; revise-os antes de redistribuir modelos.

Argos e sua dependência de segmentação têm uma [incompatibilidade conhecida com Python 3.14](https://github.com/argosopentech/argos-translate/issues/517). Use Python 3.12 para a instalação recomendada; a interface apresenta uma mensagem explicativa se o runtime Argos não carregar.

Execute:

```powershell
python main.py
```

Na janela do Yomirai, escolha o idioma do texto em **Idioma do texto** (japonês ou inglês). A escolha fica salva nas preferências; o padrão é japonês. Argos Translate já vem selecionado. Clique em **Preparar modelos** para baixar os pacotes necessários ao idioma selecionado. O processo roda em segundo plano e informa o progresso por pacote; apenas o primeiro preparo precisa de internet. Para usar DeepL, selecione-o em **Traduzir com** e conecte uma chave:

1. Entre na sua conta DeepL e escolha um plano **DeepL API** que inclua acesso à API. Um plano apenas do tradutor não inclui esse acesso.
2. Na conta, abra **Chaves de API e Limites** e selecione **Criar chave**. Consulte as [instruções oficiais para chaves de API](https://support.deepl.com/hc/pt-br/articles/360020695820-Chave-de-API-para-a-API-do-DeepL) e os [planos DeepL API](https://support.deepl.com/hc/pt-br/articles/360021200939-Planos-da-API-do-DeepL).
3. Copie a chave, cole no campo de conexão do Yomirai e clique em **Salvar chave**. Ela fica oculta por padrão; use **Mostrar** somente para conferir o conteúdo.
4. Selecione uma região, inicie a captura e confira o resultado reconhecido e traduzido.

A chave DeepL fica no Gerenciador de Credenciais do Windows, protegida para a conta atual, e não no arquivo JSON do Yomirai. OCR e Argos funcionam sem chave; DeepL e Azure precisam das próprias chaves. Confira os limites e condições do plano DeepL.

Para usar Azure Translator, selecione-o em **Traduzir com** e abra **Como criar e conectar o Azure Translator**. Crie um recurso Translator no [portal do Azure](https://learn.microsoft.com/azure/ai-services/translator/how-to/create-translator-resource?tabs=translator), copie uma chave em **Chaves e Ponto de Extremidade** e informe a região quando o recurso for regional ou multisserviço. Para um recurso global de serviço único, a região pode ficar vazia. A chave é ocultada na interface e salva separadamente no Gerenciador de Credenciais do Windows; a região fica nas preferências locais. O serviço recebe o texto reconhecido, não a imagem capturada; recursos pagos podem gerar cobrança. O Yomirai não acompanha o consumo. A documentação oficial lista atualmente 2 milhões de caracteres por mês no nível F0; confira [preços e cota](https://azure.microsoft.com/en-us/pricing/details/translator/) e os [limites por solicitação e hora](https://learn.microsoft.com/en-us/azure/ai-services/translator/service-limits), pois condições e limites podem mudar.

Chaves DeepL já definidas em `.env` continuam sendo aceitas como compatibilidade. Ao salvar uma chave DeepL pela interface, o Yomirai a grava no Credential Manager e remove `DEEPL_AUTH_KEY` do `.env`, se houver uma cópia antiga. O endereço da API é selecionado pelo formato da chave: chaves Free terminadas em `:fx` usam `https://api-free.deepl.com`; as demais usam `https://api.deepl.com`. `DEEPL_API_BASE`, se definido, só aceita esses dois hosts oficiais por HTTPS. Chaves Azure não são lidas de `.env`. Nunca coloque chaves em arquivos versionados, logs, screenshots ou contexto de IA.

Para executar os testes:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

O CI executa a suíte no Windows com Python 3.12 e audita as dependências da instalação completa com `pip-audit`.

## Configuração e dados locais

- Gerenciador de Credenciais do Windows: chaves DeepL e Azure Translator salvas pela interface e protegidas para o usuário atual.
- Modelos Argos: instalados no diretório de dados padrão do Argos Translate, separado das preferências do Yomirai.
- `.env`: opções avançadas e fallback de instalações antigas até migrar a chave pela interface; nunca versionar.
- Configuração JSON: `~/.yomirai/config.json` (provedor selecionado e região Azure; migração não destrutiva de `~/.visual_novel_translator/config.json`).
- Cache SQLite: `~/.yomirai/history.db` (migração não destrutiva do cache antigo).
- O histórico local pode ser removido pelo botão **Limpar histórico de traduções** na seção de provedores; a ação pede confirmação e apaga apenas o cache de traduções.
- Não apagar/migrar configurações e cache do usuário sem migração explícita ou backup.

## Roadmap sugerido

Priorize validar a instalação local e o fluxo completo antes de ampliar integrações ou adicionar novos provedores.

1. **Validação do runtime Argos:** usar Python 3.12, instalar modelos inglês/japonês, testar tradução offline, falhas de rede, espaço em disco e latência.
2. **Validação no Windows:** testar captura, popup, clique do cadeado, pausa, seleção de região, DPI, múltiplos monitores e encerramento em modo janela/borderless.
3. **Qualidade e desempenho:** medir precisão/latência do RapidOCR e Argos em diferentes VNs; comparar traduções japonesas com DeepL/Azure sem enviar texto sem escolha explícita.
4. **Manutenção:** separar responsabilidades de `app/main_window.py` em etapas pequenas e medir screenshot/digest antes de alterar sua execução na thread Qt.
5. **Distribuição:** manter atualizado o inventário de licenças e validar ZIP/instalador em instalações limpas. A beta 0.1.0 inclui os avisos de terceiros e mantém o instalador sem assinatura digital.

Não execute todo o roadmap de uma vez. Trabalhe em incrementos pequenos, testáveis e revisáveis.

## Critérios de qualidade

Uma alteração está pronta quando:

- resolve o objetivo específico sem quebrar o fluxo existente;
- mantém a interface responsiva;
- trata erros de captura, OCR, rede e configuração de forma compreensível;
- não expõe nem registra segredos;
- adiciona/atualiza testes quando a lógica pode ser testada;
- executa os testes relevantes e informa o resultado real;
- atualiza `docs/PROJECT_CONTEXT.md` e `docs/CHANGELOG.md`;
- documenta mudanças técnicas relevantes quando necessário.

## Contribuindo

Consulte o guia de contribuição para preparar o ambiente, executar os testes e propor alterações.

---

**Yomirai — Every story deserves to be understood.**
