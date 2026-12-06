# Yomirai — identidade minimalista

Arquivos:
- `Yomirai_Logo_Black.png`: logotipo preto com fundo transparente, indicado para interfaces claras.
- `Yomirai_Logo_White.png`: logotipo branco com fundo transparente, indicado para interfaces escuras.
- `Yomirai_Icon.png` / `Yomirai_Icon_512.png`: ícone quadrado em PNG com cantos arredondados e fundo externo transparente.
- `Yomirai.ico`: ícone Windows em múltiplas resoluções, pronto para configurar no executável.
- `Preview.png`: prévia sobre fundo claro.

Exemplo PyInstaller:
```powershell
pyinstaller --name Yomirai --windowed --icon Yomirai.ico main.py
```

Para PySide6, use `Yomirai_Logo_Black.png` ou `Yomirai_Logo_White.png` em um `QPixmap`, conforme o tema da interface.
