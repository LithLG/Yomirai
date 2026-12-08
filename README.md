<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="Yomirai_Identity/Yomirai_Logo_White.png">
    <source media="(prefers-color-scheme: light)" srcset="Yomirai_Identity/Yomirai_Logo_Black.png">
    <img src="Yomirai_Identity/Yomirai_Logo_Black.png" alt="Logotipo do Yomirai" width="340">
  </picture>
</p>

<h1 align="center">Yomirai</h1>

<p align="center"><strong>Traduza visual novels enquanto joga.</strong><br>Every story deserves to be understood.</p>

<p align="center">Windows 10/11 x64 · Beta 0.3.0 · Licença MIT</p>

<p align="center">
  <a href="https://github.com/LithLG/Yomirai/releases/download/v0.3.0-beta/Yomirai-portable-windows-x64.zip"><strong>Baixar ZIP portátil</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/LithLG/Yomirai/releases/download/v0.3.0-beta/Yomirai-Setup-windows-x64.exe"><strong>Baixar instalador</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/LithLG/Yomirai/releases/tag/v0.3.0-beta">Ver release</a>
</p>

---

## O que é o Yomirai

Yomirai captura o texto visível de uma visual novel, reconhece as falas e mostra a tradução em uma legenda sobre o jogo. Você seleciona a região do diálogo e escolhe entre manter o original junto da tradução ou cobri-lo visualmente. O aplicativo não altera os arquivos do jogo.

### Recursos

- Captura automática de uma ou mais regiões da tela.
- OCR com RapidOCR para japonês e inglês.
- Argos Translate local como provedor padrão, sem chave de API.
- DeepL e Azure Translator como alternativas opcionais em nuvem.
- Caixas de legenda independentes, com posição, fonte, cores e opacidade ajustáveis.
- Popup compacto para controlar a captura com a janela principal minimizada.
- Atalhos globais configuráveis para as ações principais.
- Perfis de jogo para salvar e alternar entre configurações de captura e tradução.
- Glossário personalizado para padronizar termos na tradução exibida.
- Verificação de atualização com etapas e versões apresentadas com clareza.
- Instalação de atualizações pelo próprio aplicativo.
- Temas claro e escuro na interface principal.

## Baixar e começar

Escolha um dos pacotes na [release beta 0.3.0](https://github.com/LithLG/Yomirai/releases/tag/v0.3.0-beta):

| Pacote | Tamanho | Como usar |
|---|---:|---|
| [ZIP portátil](https://github.com/LithLG/Yomirai/releases/download/v0.3.0-beta/Yomirai-portable-windows-x64.zip) | 216,5 MiB | Extraia a pasta `Yomirai` e execute `Yomirai.exe`. |
| [Instalador](https://github.com/LithLG/Yomirai/releases/download/v0.3.0-beta/Yomirai-Setup-windows-x64.exe) | 139,4 MiB | Execute o arquivo e siga as etapas do instalador. |

O instalador não tem assinatura digital; o Windows pode exibir um aviso do SmartScreen.

O botão **Verificar atualização** consulta o manifesto público do projeto e permite baixar a nova versão pelo próprio aplicativo. A instalação pede confirmação e usa o instalador oficial do Yomirai. Se você estiver na 0.2.0 ou 0.2.1, instale a 0.2.2 manualmente uma vez: essas versões têm um erro ao abrir o instalador baixado. A partir da 0.2.2, o caminho do atualizador está corrigido.

1. Abra o Yomirai e escolha **Japonês** ou **Inglês** em *Idioma do texto*.
2. Com Argos selecionado, clique em **Preparar modelos**. O primeiro preparo baixa os modelos necessários; depois, a tradução Argos funciona localmente.
3. Clique em **Selecionar região**, marque a área do diálogo no jogo e inicie a captura.
4. Para testar a tradução, avance uma fala e veja o resultado na caixa de legenda.

Para incluir as legendas do Yomirai em capturas de tela, ative **Incluir legendas do Yomirai em capturas de tela** em *Preferências de captura*. Com a opção ativa, cliques ao mover ou ajustar as legendas podem chegar ao jogo e avançar diálogos. Durante o OCR, o Yomirai exclui temporariamente essas janelas apenas da imagem lida e mantém as janelas visíveis na tela.

O primeiro uso pode exigir internet para baixar os modelos de tradução do Argos e o modelo japonês do RapidOCR.

## Provedores e privacidade

| Provedor | Processamento | O que saber |
|---|---|---|
| **Argos Translate** | Local | Padrão, sem chave. Japonês usa inglês como intermediário e pode perder nuances. |
| **DeepL** | Nuvem | Exige chave API. O texto OCR é enviado ao serviço; recomendado para japonês. |
| **Azure Translator** | Nuvem | Exige chave e, em alguns recursos, região. O texto OCR é enviado à Microsoft; recomendado para japonês. |

A captura e o OCR são feitos no computador. Imagens não são enviadas aos provedores de tradução. DeepL e Azure recebem texto somente quando um deles está selecionado. As chaves configuradas no aplicativo ficam no Gerenciador de Credenciais do Windows.

## Compatibilidade

A beta é destinada ao Windows 10/11 de 64 bits. Como a leitura depende da captura visual, os resultados variam conforme resolução, fonte, animações e modo de exibição. Texto pequeno ou estilizado pode prejudicar o OCR, e fullscreen exclusivo ou conteúdo protegido pode impedir a captura. Compatibilidade com todas as visual novels não foi comprovada.

## Desenvolvimento

Para executar o código-fonte, use Python 3.12 e siga o [guia de contribuição](CONTRIBUTING.md). Ele descreve a instalação das dependências, os testes e o empacotamento para Windows.

## Licença e créditos

O código original do Yomirai é distribuído sob a [licença MIT](LICENSE). Dependências e modelos têm licenças próprias; consulte [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) e os avisos incluídos nos pacotes antes de redistribuí-los.

- [Changelog](docs/CHANGELOG.md)
- [Contexto técnico](docs/PROJECT_CONTEXT.md)
- [Contribuir com o projeto](CONTRIBUTING.md)
