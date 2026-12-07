# Avisos de licenças de terceiros

O código original do Yomirai está sob a licença MIT do arquivo [LICENSE](LICENSE). Bibliotecas, modelos OCR e o código do instalador distribuídos junto com o aplicativo mantêm suas próprias licenças; a MIT do Yomirai não substitui esses termos.

## Componentes principais desta versão

- **Ícones Lucide v1.88.0** — SVGs usados pela interface e pelos overlays. A licença ISC e o aviso de copyright estão em `THIRD_PARTY_LICENSES/Lucide-ISC.txt`. Os ícones `chevron-down`, `chevron-right`, `chevron-up`, `plus`, `trash` e `x` são derivados do Feather e mantêm também o aviso MIT de Cole Bemis em `THIRD_PARTY_LICENSES/Feather-MIT.txt`. Os arquivos SVG distribuídos estão em `_internal/assets/icons/lucide/` no aplicativo empacotado; catálogo e licenças: [Lucide](https://lucide.dev/icons/) e [licença oficial](https://lucide.dev/license).
- **Qt for Python / PySide6 e Shiboken 6.12.1** — distribuídos sob LGPLv3/GPLv3 ou licença comercial. O Yomirai usa os módulos Qt Core, Gui, Widgets e Network da distribuição comunitária sob LGPLv3. As bibliotecas Qt são distribuídas como DLLs separadas na pasta `_internal`, sem impedir sua substituição. Uma cópia da LGPLv3 está em `THIRD_PARTY_LICENSES/Qt-LGPL-3.0.txt`; fontes oficiais: [Qt](https://code.qt.io/cgit/qt/) e [PySide](https://code.qt.io/cgit/pyside/pyside-setup.git/).
- **RapidOCR 3.10.0** — Apache-2.0. Os três modelos ONNX incluídos no pacote são `PP-OCRv6_det_small.onnx`, `PP-OCRv6_rec_small.onnx` e `ch_ppocr_mobile_v2.0_cls_mobile.onnx`. O aviso de proveniência, hashes, atribuição e conversão fornecido pelo RapidOCR está em `THIRD_PARTY_LICENSES/rapidocr-3.10.0.dist-info/licenses/MODEL_LICENSES.md`; a licença Apache-2.0 também está incluída entre os avisos coletados dos pacotes.
- **Argos Translate 1.11.0** — o projeto upstream declara licenciamento MIT ou CC0. Os pacotes de idiomas Argos não fazem parte do ZIP nem do instalador; o aplicativo os obtém separadamente quando o usuário prepara os modelos.
- **ONNX Runtime 1.32.0** — MIT.
- **PyTorch 2.15.0 e componentes associados** — Apache-2.0 e outras licenças de terceiros; os avisos fornecidos pela distribuição estão preservados na pasta de licenças.
- **Inno Setup 6.7.3** — a licença do código de instalação incorporado no instalador está em `THIRD_PARTY_LICENSES/Inno-Setup-License.txt`.

## Avisos completos

`THIRD_PARTY_LICENSES/` contém os arquivos de licença e avisos disponibilizados pelos pacotes Python instalados no ambiente usado para gerar esta release. `THIRD_PARTY_LICENSES/MANIFEST.txt` registra as versões e os metadados de licença encontrados nesse ambiente. Os avisos de modelos incluídos pelo RapidOCR são preservados junto com o pacote. Consulte o arquivo correspondente antes de redistribuir ou modificar um componente de terceiros.

Modelos Argos e modelos/dicionários RapidOCR obtidos pelo aplicativo depois da instalação não são distribuídos nesta release e podem ter avisos próprios da origem do download.
