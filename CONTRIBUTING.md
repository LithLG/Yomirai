# Contribuindo

Obrigado por ajudar a melhorar o Yomirai.

## Preparar o ambiente

O projeto tem como alvo inicial o Windows 10/11 e recomenda Python 3.12.

1. Crie um ambiente virtual com Python 3.12.
2. Instale as dependências com pip install -r requirements-ocr.txt.
3. Instale os testes com pip install -r requirements-dev.txt.

## Validar alterações

Defina QT_QPA_PLATFORM como offscreen e execute python -m pytest -q.

Use dublês para serviços externos e recursos do sistema nos testes. Não exija uma visual novel real ou uma chave de API para executar a suíte.

## Princípios de desenvolvimento

- Preserve os adaptadores de OCR e tradução.
- Mantenha OCR, rede e operações demoradas fora da thread principal do Qt.
- Não inclua chaves, tokens, dados pessoais ou arquivos locais em commits.
- Documente limitações observadas e não prometa compatibilidade universal.
- Evite alterar arquivos do jogo ou contornar DRM e mecanismos de proteção.
