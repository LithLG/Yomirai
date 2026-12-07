# Changelog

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
