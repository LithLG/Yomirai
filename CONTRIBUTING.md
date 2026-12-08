# Contribuindo

Obrigado por ajudar a melhorar o Yomirai.

## Preparar o ambiente

O projeto tem como alvo inicial o Windows 10/11 e recomenda Python 3.12.

1. Crie um ambiente virtual com Python 3.12.
2. Instale as dependências com pip install -r requirements-ocr.txt.
3. Instale os testes com pip install -r requirements-dev.txt.

O Argos está temporariamente fixado a um commit oficial do Git porque a versão publicada no PyPI instala Stanza 1.10.1, que consta em um alerta de segurança. O Git precisa estar instalado e disponível no PATH para instalar as dependências. Para gerar um pacote, use um ambiente Python 3.12 novo; ambientes antigos podem manter Stanza e PyTorch mesmo depois de atualizar os requisitos. O script de build recusa versões antigas do Argos e essas dependências opcionais residuais.

## Validar alterações

Defina QT_QPA_PLATFORM como offscreen e execute python -m pytest -q.

Use dublês para serviços externos e recursos do sistema nos testes. Não exija uma visual novel real ou uma chave de API para executar a suíte.

## Gerar os pacotes para Windows

Use um Windows de 64 bits e Python 3.12. Instale as dependências de execução e empacotamento em um ambiente virtual:

```powershell
py -3.12 -m venv .venv-build
.\.venv-build\Scripts\python.exe -m pip install -r requirements-build.txt
.\scripts\build_portable.ps1 -PythonExe .\.venv-build\Scripts\python.exe
.\scripts\test_portable_zip.ps1
winget install --id JRSoftware.InnoSetup -e --scope user
.\scripts\build_installer.ps1
.\scripts\test_installer.ps1
```

Os resultados são `dist/Yomirai-portable-windows-x64.zip` e `dist/Yomirai-Setup-windows-x64.exe`. Ambos usam o mesmo bundle PyInstaller e incluem o executável, runtimes, recursos visuais, a licença MIT do Yomirai e os avisos/licenças de terceiros em `THIRD_PARTY_NOTICES.md` e `THIRD_PARTY_LICENSES/`. O instalador é por usuário e não precisa de direitos de administrador; permite criar atalho na área de trabalho e adiciona atalho no menu Iniciar. A desinstalação remove os arquivos do aplicativo, mantendo as configurações e o cache locais. Os pacotes não levam testes, documentação de desenvolvimento, `.env`, configurações/cache do usuário ou modelos Argos. O app prepara os modelos Argos no primeiro uso.

Para uma nova versão, atualize `APP_VERSION` em `core/version.py`, gere o bundle, o ZIP e o instalador e publique o instalador numa release do GitHub. Depois que o asset estiver disponível para download, execute:

```powershell
python scripts/generate_update_manifest.py --version 0.2.1-beta
```

Use a versão que acabou de publicar. O comando calcula o tamanho e o SHA-256 do instalador em `dist/` e atualiza `updates/latest.json`; confira o arquivo e publique essa alteração no branch `main` depois que a release estiver disponível. Assim, o botão **Verificar atualização** encontra a versão publicada sem consultar a API de releases. Se usar outro caminho para o instalador, informe `--installer`; para gravar em outro lugar, informe `--output`.

O instalador mantém o mesmo `AppId`; o usuário instala a nova versão por cima da anterior e as configurações/cache permanecem na pasta do usuário. A versão incluída em `core/version.py` deve seguir a tag publicada, por exemplo `0.2.1-beta`.

## Princípios de desenvolvimento

- Preserve os adaptadores de OCR e tradução.
- Mantenha OCR, rede e operações demoradas fora da thread principal do Qt.
- Não inclua chaves, tokens, dados pessoais ou arquivos locais em commits.
- Documente limitações observadas e não prometa compatibilidade universal.
- Evite alterar arquivos do jogo ou contornar DRM e mecanismos de proteção.
