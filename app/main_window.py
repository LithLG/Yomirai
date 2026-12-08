from __future__ import annotations

import hashlib
import copy
import subprocess
import sys
import time
from pathlib import Path
from PIL import Image
from PySide6.QtCore import QEvent, QTimer, QPoint, QRect, QSize, QThreadPool, Qt, Slot, QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QInputDialog,
    QTableWidget,
    QTableWidgetItem,
    QKeySequenceEdit,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QToolButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from mss import MSS

from capture.region_selector import RegionSelector
from capture.global_hotkey import GlobalHotkeyRegistry, windows_hotkey
from capture.window_z_order import ensure_native_topmost
from core.argos_setup_task import ArgosModelSetupTask
from core.config import (
    AppConfig,
    CaptionBoxConfig,
    GameProfileConfig,
    GlossaryEntry,
    MAX_GAME_PROFILES,
    MAX_GLOSSARY_ENTRIES,
    DEFAULT_SHORTCUTS,
)
from core.credentials import (
    clear_legacy_deepl_key,
    load_azure_translator_key,
    load_deepl_key,
    save_azure_translator_key,
    save_deepl_key,
)
from core.pipeline import ProcessingTask, TranslationPipeline
from core.update_manager import (
    RELEASES_PAGE_URL,
    UpdateCheckResult,
    UpdateInfo,
    UpdateManager,
    UpdateWorker,
)
from core.version import APP_VERSION
from overlay.translation_overlay import TranslationOverlay
from overlay.floating_popup import FloatingPopup
from ui_icons import arrow_asset_paths, icon

CAPTION_OVERLAY_THEME = "dark"
SHORTCUT_SETTINGS = (
    (
        "select_region",
        "region_selection_shortcut",
        "Selecionar região do diálogo",
        "Abre a ferramenta para selecionar a área da tela onde os diálogos serão reconhecidos.",
    ),
    (
        "toggle_capture",
        "capture_toggle_shortcut",
        "Iniciar ou pausar captura",
        "Inicia ou pausa a leitura automática das regiões configuradas.",
    ),
    (
        "toggle_overlays",
        "overlay_toggle_shortcut",
        "Mostrar ou ocultar legendas",
        "Exibe ou oculta todas as caixas de legenda sem interromper a captura.",
    ),
    (
        "reprocess_dialogue",
        "reprocess_dialogue_shortcut",
        "Reprocessar diálogo",
        "Realiza uma nova leitura da região configurada e solicita uma nova tradução.",
    ),
    (
        "toggle_overlay_mode",
        "overlay_mode_toggle_shortcut",
        "Alternar modo das legendas",
        "Alterna entre a exibição do texto original com tradução ou somente a tradução.",
    ),
    (
        "toggle_popup",
        "popup_toggle_shortcut",
        "Abrir ou fechar popup",
        "Exibe ou oculta o painel flutuante de controles do Yomirai.",
    ),
)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Yomirai")
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 800)
        initial_width = min(1160, max(720, available.width() - 48))
        initial_height = min(900, max(560, available.height() - 48))
        self.resize(initial_width, initial_height)
        self.setMinimumSize(min(960, max(720, initial_width)), min(700, max(560, initial_height)))
        self._identity_dir = Path(__file__).resolve().parent.parent / "Yomirai_Identity"
        app_icon_path = self._identity_dir / "Yomirai.ico"
        if app_icon_path.exists():
            self.setWindowIcon(QIcon(str(app_icon_path)))
            if QApplication.instance() is not None:
                QApplication.instance().setWindowIcon(QIcon(str(app_icon_path)))

        self.config = AppConfig.load()
        if self.config.game_profiles:
            active_profile = next(
                (item for item in self.config.game_profiles
                 if item.profile_id == self.config.active_game_profile_id),
                self.config.game_profiles[0],
            )
            self.config.active_game_profile_id = active_profile.profile_id
            self._apply_profile_to_config(active_profile)
        else:
            initial_profile = self._profile_snapshot("Padrão")
            self.config.game_profiles = [initial_profile]
            self.config.active_game_profile_id = initial_profile.profile_id
        self._ui_icon_color = "#718cff" if self.config.theme == "dark" else "#4668dc"
        self.box_configs = self.config.overlays
        self.region: dict[str, int] | None = (
            self.box_configs[0].capture_region if self.box_configs else self.config.region
        )
        self.pipeline = TranslationPipeline(
            source_language=self.config.source_language,
            translation_provider=self.config.translation_provider,
            azure_translator_region=self.config.azure_translator_region,
        )
        self._glossary_revision = 0
        self.pipeline.set_glossary_entries(self.config.glossary_entries)
        self._saved_deepl_key: str | None = None
        self._saved_azure_translator_key: str | None = None
        self._credential_error = ""
        self._argos_setup_task: ArgosModelSetupTask | None = None
        self._argos_setup_source_language = ""
        self._argos_ready_languages: set[str] = set()
        self._resume_capture_after_argos_setup = False
        try:
            self._saved_deepl_key = load_deepl_key()
            if self._saved_deepl_key is not None:
                self.pipeline.deepl_translator.set_api_key(self._saved_deepl_key)
        except (OSError, UnicodeDecodeError) as exc:
            self._credential_error = str(exc)
        try:
            self._saved_azure_translator_key = load_azure_translator_key()
            if self._saved_azure_translator_key is not None:
                self.pipeline.azure_translator.set_api_key(self._saved_azure_translator_key)
        except (OSError, UnicodeDecodeError) as exc:
            self._credential_error = str(exc)
        self.thread_pool = QThreadPool.globalInstance()
        self.capture = MSS()
        self.box_overlays: dict[str, TranslationOverlay] = {}
        self.box_states: dict[str, dict[str, object]] = {}
        self._selecting_box_id: str | None = None
        self._active_box_id = ""
        self._active_candidate_digest = ""
        self._active_task_kind = "process"
        self._legacy_state = self._new_box_state()
        self._candidate_text = ""
        self._candidate_confirmations = 0
        self._next_candidate_due = 0.0
        self._last_submitted_digest = ""
        self._last_text = ""
        self.overlay = TranslationOverlay(
            "default",
            theme=CAPTION_OVERLAY_THEME,
            exclude_from_capture=not self.config.include_captions_in_external_capture,
        )
        for index, box in enumerate(self.box_configs):
            overlay = self.overlay if index == 0 else TranslationOverlay(
                box.box_id,
                font_family=box.font_family,
                font_size=box.font_size,
                background_opacity=box.background_opacity,
                locked=box.locked,
                theme=CAPTION_OVERLAY_THEME,
                exclude_from_capture=not self.config.include_captions_in_external_capture,
            )
            self._configure_overlay(box, overlay)
            self.box_overlays[box.box_id] = overlay
            self.box_states[box.box_id] = self._new_box_state()
        if self.box_configs:
            self.overlay = self.box_overlays[self.box_configs[0].box_id]

        self._timer = QTimer(self)
        self._timer.setInterval(self.config.poll_interval_ms)
        self._timer.timeout.connect(self._capture_tick)
        self._job_running = False
        self._ocr_running = False
        self._translation_running = False
        self._capture_generation = 0
        self._active_manual_generation: int | None = None
        self._active_ocr_generation: int | None = None
        self._active_automatic_generation: int | None = None
        self._active_automatic_translation: tuple[str | None, str, str] | None = None
        self._pending_translations: dict[str | None, tuple[str, str, int]] = {}
        self._selector: RegionSelector | None = None
        self._popup: FloatingPopup | None = None
        self._popup_closed_by_user = False
        self._global_hotkeys: GlobalHotkeyRegistry | None = None
        self._local_shortcuts: dict[str, QShortcut] = {}
        self._active_shortcut_bindings: dict[str, tuple[str, object]] = {}
        self._shortcut_editing = False
        self._update_worker: UpdateWorker | None = None
        self._update_operation = ""
        self._update_progress_dialog: QProgressDialog | None = None
        self._last_update_progress = -1
        self._last_update_progress_mb = -1

        self._build_ui()
        self._bind_shortcuts()
        self._update_region_label()
        self._update_mode()
        self.apply_theme(self.config.theme, persist=False)
        if self.config.popup_enabled:
            QTimer.singleShot(0, self._open_popup)
        if self._credential_error:
            self.api_key_status.setText("Não foi possível acessar as credenciais salvas no Windows.")
            self.azure_api_key_status.setText(
                "Não foi possível acessar as credenciais salvas no Windows."
            )

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(238)
        side = QVBoxLayout(self.sidebar)
        self._sidebar_layout = side
        side.setContentsMargins(22, 25, 18, 22)
        side.setSpacing(16)
        self.brand_logo = QLabel()
        self.brand_logo.setObjectName("brandLogo")
        self.brand_logo.setFixedSize(194, 56)
        self.brand_logo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        side.addWidget(self.brand_logo)
        self.side_description = QLabel("TRADUÇÃO DE VISUAL NOVELS")
        self.side_description.setObjectName("eyebrow")
        side.addWidget(self.side_description)

        self.sidebar_divider = QFrame()
        self.sidebar_divider.setFrameShape(QFrame.Shape.HLine)
        self.sidebar_divider.setObjectName("divider")
        side.addWidget(self.sidebar_divider)
        self.nav_label = QLabel("ESPAÇO DE TRABALHO")
        self.nav_label.setObjectName("sectionTitle")
        side.addWidget(self.nav_label)

        def nav_button(label: str, icon_name: str, object_name: str) -> QPushButton:
            button = QPushButton(label)
            button.setObjectName(object_name)
            button.setAccessibleName(label.strip())
            button.setToolTip(label.strip())
            button.setIcon(icon(icon_name))
            button.setIconSize(QSize(18, 18))
            button.setMinimumHeight(42)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setCheckable(True)
            side.addWidget(button)
            return button

        self.nav_capture_button = nav_button("  Captura", "capture", "navButton")
        self.nav_boxes_button = nav_button("  Caixas de legenda", "add", "navButton")
        self.nav_translation_button = nav_button("  Tradução e chave", "translate", "navButton")
        self.nav_shortcuts_button = nav_button("  Atalhos", "keyboard", "navButton")
        self.nav_items = [
            self.nav_capture_button,
            self.nav_boxes_button,
            self.nav_translation_button,
            self.nav_shortcuts_button,
        ]
        self._sidebar_compact = False
        side.addStretch(1)
        side_status = QFrame()
        side_status.setObjectName("sideStatus")
        side_status_layout = QVBoxLayout(side_status)
        side_status_layout.setContentsMargins(13, 12, 13, 12)
        side_status_layout.setSpacing(5)
        self.side_status_title = QLabel("PRONTO PARA COMEÇAR")
        self.side_status_title.setObjectName("sideStatusTitle")
        self.side_status_copy = QLabel("Selecione a área de diálogo no jogo para criar sua primeira legenda.")
        self.side_status_copy.setObjectName("muted")
        self.side_status_copy.setWordWrap(True)
        side_status_layout.addWidget(self.side_status_title)
        side_status_layout.addWidget(self.side_status_copy)
        self.side_status_card = side_status
        side.addWidget(side_status)
        self.side_footer = QLabel("OCR local  ·  Tradução PT-BR")
        self.side_footer.setObjectName("muted")
        side.addWidget(self.side_footer)
        shell.addWidget(self.sidebar)

        workspace = QWidget()
        workspace.setObjectName("workspace")
        workspace.setMinimumWidth(0)
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(25, 19, 25, 20)
        workspace_layout.setSpacing(12)
        topbar = QHBoxLayout()
        page_kicker = QLabel("PAINEL DE CONTROLE")
        page_kicker.setObjectName("pageKicker")
        topbar.addWidget(page_kicker, 1)
        self.theme_button = QPushButton("Tema claro" if self.config.theme == "dark" else "Tema escuro")
        self.theme_button.setObjectName("themeButton")
        self.theme_button.setMinimumWidth(0)
        self.theme_button.setIcon(icon("theme", self._ui_icon_color))
        self.theme_button.setIconSize(QSize(18, 18))
        self.theme_button.setAccessibleName("Alternar tema claro ou escuro")
        self.theme_button.setToolTip("Alternar entre o tema claro e o tema escuro")
        self.theme_button.clicked.connect(self._toggle_theme)
        topbar.addWidget(self.theme_button)
        self.update_button = QPushButton("Verificar atualização")
        self.update_button.setObjectName("updateButton")
        self.update_button.setIcon(icon("refresh", self._ui_icon_color))
        self.update_button.setIconSize(QSize(18, 18))
        self.update_button.setAccessibleName("Verificar atualizações do Yomirai")
        self.update_button.setToolTip("Consultar e instalar uma versão mais recente do Yomirai")
        self.update_button.clicked.connect(self._check_for_updates)
        topbar.addWidget(self.update_button)
        workspace_layout.addLayout(topbar)

        self.main_scroll = QScrollArea()
        self.main_scroll.setObjectName("mainScroll")
        self.main_scroll.setWidgetResizable(True)
        self.main_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.main_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.main_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        page = QWidget()
        page.setObjectName("mainPage")
        page.setMinimumWidth(0)
        page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 7, 7, 12)
        page_layout.setSpacing(17)

        capture_card = QFrame()
        capture_card.setObjectName("heroCard")
        capture_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        capture_layout = QVBoxLayout(capture_card)
        capture_layout.setContentsMargins(24, 22, 24, 22)
        capture_layout.setSpacing(15)
        hero_heading = QHBoxLayout()
        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(5)
        hero_title = QLabel("Cada história,\nmais perto de você.")
        hero_title.setObjectName("heroTitle")
        hero_subtitle = QLabel("Traduza diálogos enquanto joga, sem alterar os arquivos do jogo.")
        hero_subtitle.setObjectName("muted")
        hero_subtitle.setWordWrap(True)
        hero_copy.addWidget(hero_title)
        hero_copy.addWidget(hero_subtitle)
        hero_heading.addLayout(hero_copy, 1)

        self.popup_button = QPushButton("Abrir popup")
        self.popup_button.setIcon(icon("popup", self._ui_icon_color))
        self.popup_button.setIconSize(QSize(18, 18))
        self.popup_button.setMinimumHeight(40)
        self.popup_button.setMinimumWidth(0)
        self.popup_button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.popup_button.setAccessibleName("Abrir controle flutuante do Yomirai")
        self.popup_button.setToolTip("Mostrar o controle flutuante do Yomirai.")
        self.popup_button.clicked.connect(self._toggle_popup)

        hero_controls = QVBoxLayout()
        hero_controls.setContentsMargins(0, 0, 0, 0)
        hero_controls.setSpacing(8)
        hero_controls.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        hero_controls.addWidget(self.popup_button, 0, Qt.AlignmentFlag.AlignRight)
        hero_heading.addLayout(hero_controls, 0)
        capture_layout.addLayout(hero_heading)

        self.region_label = QLabel("Adicione uma caixa e selecione a região do diálogo na tela.")
        self.region_label.setObjectName("regionSummary")
        self.region_label.setWordWrap(True)
        capture_layout.addWidget(self.region_label)

        actions = QVBoxLayout()
        actions.setSpacing(8)
        primary_actions = QHBoxLayout()
        primary_actions.setSpacing(9)
        self.select_button = QPushButton(
            f"Selecionar região  ·  {self.config.region_selection_shortcut}"
        )
        self.select_button.setIcon(icon("pointer", "#ffffff"))
        self.select_button.setIconSize(QSize(18, 18))
        self.select_button.setObjectName("primaryButton")
        self.select_button.setMinimumHeight(44)
        self.select_button.setAccessibleName("Selecionar região de diálogo")
        self.select_button.setToolTip(
            "Selecione a área do jogo que contém o diálogo. "
            f"Atalho global: {self.config.region_selection_shortcut}."
        )
        self.select_button.clicked.connect(lambda: self._select_region())
        self.start_button = QPushButton("Iniciar captura")
        self.start_button.setIcon(icon("play", self._ui_icon_color))
        self.start_button.setIconSize(QSize(18, 18))
        self.start_button.setMinimumHeight(44)
        self.start_button.setEnabled(False)
        self.start_button.setAccessibleName("Iniciar captura automática")
        self.start_button.setToolTip("Selecione uma região de diálogo para começar")
        self.start_button.clicked.connect(self._toggle_capture)
        self.select_button.setMinimumWidth(0)
        self.start_button.setMinimumWidth(0)
        for button in (self.select_button, self.start_button):
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        primary_actions.addWidget(self.select_button, 1)
        primary_actions.addWidget(self.start_button, 1)
        actions.addLayout(primary_actions)
        capture_layout.addLayout(actions)

        self.status_label = QLabel("Pronto. Selecione uma região para configurar sua primeira legenda.")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAccessibleName("Estado do Yomirai")
        self.status_label.setAccessibleDescription("Estado atual da captura e tradução")
        self.status_label.setWordWrap(True)
        capture_layout.addWidget(self.status_label)

        profile_row = QHBoxLayout()
        profile_row.addWidget(QLabel("Perfil do jogo"))
        self.game_profile_combo = QComboBox()
        self.game_profile_combo.setObjectName("gameProfile")
        self.game_profile_combo.setAccessibleName("Selecionar perfil do jogo")
        self.game_profile_combo.setToolTip(
            "Selecione manualmente um perfil salvo para este jogo."
        )
        self.game_profile_combo.setMinimumWidth(0)
        self.game_profile_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.game_profile_combo.currentIndexChanged.connect(self._activate_game_profile)
        profile_row.addWidget(self.game_profile_combo, 1)
        self.profile_save_as_button = QPushButton("Criar perfil")
        self.profile_save_as_button.setAccessibleName("Criar perfil para outro jogo")
        self.profile_save_as_button.setToolTip("Criar um perfil com as configurações atuais")
        self.profile_save_as_button.clicked.connect(self._save_profile_as)
        profile_row.addWidget(self.profile_save_as_button)
        self.profile_update_button = QPushButton("Salvar perfil")
        self.profile_update_button.setAccessibleName("Salvar as configurações neste perfil")
        self.profile_update_button.setToolTip("Atualizar o perfil selecionado com as configurações atuais")
        self.profile_update_button.clicked.connect(self._save_active_profile)
        profile_row.addWidget(self.profile_update_button)
        self.profile_delete_button = QPushButton("Apagar perfil")
        self.profile_delete_button.setAccessibleName("Apagar perfil do jogo")
        self.profile_delete_button.setToolTip("Apagar o perfil selecionado")
        self.profile_delete_button.clicked.connect(self._delete_active_profile)
        profile_row.addWidget(self.profile_delete_button)
        capture_layout.addLayout(profile_row)
        page_layout.addWidget(capture_card)

        preferences_card = QFrame()
        preferences_card.setObjectName("card")
        preferences_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        pref_layout = QVBoxLayout(preferences_card)
        pref_layout.setContentsMargins(19, 15, 19, 17)
        pref_layout.setSpacing(11)
        pref_title = QLabel("Preferências de captura")
        pref_title.setObjectName("sectionHeading")
        pref_layout.addWidget(pref_title)
        preferences = QHBoxLayout()
        preferences.setSpacing(10)
        mode_column = QVBoxLayout()
        mode_column.addWidget(QLabel("Modo da legenda"))
        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumWidth(0)
        self.mode_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.mode_combo.addItem("Original + tradução", "both")
        self.mode_combo.addItem("Tradução", "replace")
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(self.config.overlay_mode)))
        self.mode_combo.currentIndexChanged.connect(self._update_mode)
        mode_column.addWidget(self.mode_combo)
        preferences.addLayout(mode_column, 2)
        language_column = QVBoxLayout()
        language_column.addWidget(QLabel("Idioma do texto"))
        self.source_language_combo = QComboBox()
        self.source_language_combo.setObjectName("sourceLanguage")
        self.source_language_combo.setMinimumWidth(0)
        self.source_language_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.source_language_combo.addItem("Japonês", "JA")
        self.source_language_combo.addItem("Inglês", "EN")
        self.source_language_combo.setCurrentIndex(
            max(0, self.source_language_combo.findData(self.config.source_language))
        )
        self.source_language_combo.currentIndexChanged.connect(self._update_source_language)
        language_column.addWidget(self.source_language_combo)
        preferences.addLayout(language_column, 1)
        pref_layout.addLayout(preferences)
        self.external_capture_checkbox = QCheckBox(
            "Incluir legendas do Yomirai em capturas de tela"
        )
        self.external_capture_checkbox.setObjectName("externalCaptureOption")
        self.external_capture_checkbox.setAccessibleName(
            "Incluir as legendas do Yomirai em capturas de tela"
        )
        self.external_capture_checkbox.setToolTip(
            "Permite que OBS e NVIDIA capturem as janelas flutuantes do Yomirai. "
            "Durante o OCR, o Yomirai as exclui temporariamente apenas da imagem lida, mantendo-as visíveis na tela."
        )
        self.external_capture_checkbox.setChecked(
            self.config.include_captions_in_external_capture
        )
        self.external_capture_checkbox.toggled.connect(
            self._set_captions_in_external_capture
        )
        pref_layout.addWidget(self.external_capture_checkbox)
        self.external_capture_help = QLabel(
            "Com a opção ativa, cliques ao mover ou ajustar as legendas podem chegar ao jogo e avançar diálogos."
        )
        self.external_capture_help.setObjectName("muted")
        self.external_capture_help.setWordWrap(True)
        pref_layout.addWidget(self.external_capture_help)
        page_layout.addWidget(preferences_card)

        box_section = QFrame()
        box_section.setObjectName("sectionPanel")
        box_section.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        box_section_layout = QVBoxLayout(box_section)
        box_section_layout.setContentsMargins(0, 0, 0, 0)
        box_section_layout.setSpacing(10)
        box_heading = QHBoxLayout()
        box_titles = QVBoxLayout()
        box_titles.setSpacing(3)
        box_title = QLabel("Caixas de legenda")
        box_title.setObjectName("sectionHeading")
        box_titles.addWidget(box_title)
        box_heading.addLayout(box_titles, 1)
        self.add_box_button = QPushButton("Adicionar caixa")
        self.add_box_button.setMinimumWidth(0)
        self.add_box_button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.add_box_button.setIcon(icon("add", self._ui_icon_color))
        self.add_box_button.setIconSize(QSize(18, 18))
        self.add_box_button.setObjectName("secondaryButton")
        self.add_box_button.setAccessibleName("Adicionar caixa de legenda")
        self.add_box_button.setToolTip("Selecionar uma região do jogo e criar outra caixa de legenda.")
        self.add_box_button.clicked.connect(lambda: self._select_region())
        box_heading.addWidget(self.add_box_button)
        box_section_layout.addLayout(box_heading)

        self.box_scroll = QScrollArea()
        self.box_scroll.setObjectName("boxScroll")
        self.box_scroll.setWidgetResizable(True)
        self.box_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.box_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.box_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.box_scroll.setMinimumHeight(112)
        self.box_scroll.setMaximumHeight(222)
        self.box_list_widget = QWidget()
        self.box_list_widget.setObjectName("boxListWidget")
        self.box_list_layout = QVBoxLayout(self.box_list_widget)
        self.box_list_layout.setContentsMargins(0, 0, 5, 0)
        self.box_list_layout.setSpacing(9)
        self.box_scroll.setWidget(self.box_list_widget)
        box_section_layout.addWidget(self.box_scroll)
        page_layout.addWidget(box_section)

        key_card = QFrame()
        key_card.setObjectName("card")
        key_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        key_layout = QVBoxLayout(key_card)
        key_layout.setContentsMargins(19, 16, 19, 17)
        key_layout.setSpacing(10)
        key_head = QHBoxLayout()
        key_heading = QLabel("Provedor de tradução")
        key_heading.setObjectName("sectionHeading")
        key_head.addWidget(key_heading, 1)
        self.key_security_badge = QLabel("ARGOS LOCAL")
        self.key_security_badge.setObjectName("securityBadge")
        key_head.addWidget(self.key_security_badge)
        key_layout.addLayout(key_head)

        provider_row = QHBoxLayout()
        provider_row.addWidget(QLabel("Traduzir com"))
        self.translation_provider_combo = QComboBox()
        self.translation_provider_combo.setObjectName("translationProvider")
        self.translation_provider_combo.addItem("Argos Translate · local", "argos")
        self.translation_provider_combo.addItem("DeepL · API", "deepl")
        self.translation_provider_combo.addItem("Azure Translator · nuvem", "azure")
        self.translation_provider_combo.setCurrentIndex(
            max(0, self.translation_provider_combo.findData(self.config.translation_provider))
        )
        self.translation_provider_combo.currentIndexChanged.connect(
            self._update_translation_provider
        )
        provider_row.addWidget(self.translation_provider_combo, 1)
        key_layout.addLayout(provider_row)

        self.japanese_translation_note = QLabel(
            "Para japonês, a tradução costuma funcionar melhor com DeepL ou Azure, que traduzem "
            "diretamente para português. O Argos é local, mas pode perder sentido ao passar pelo inglês."
        )
        self.japanese_translation_note.setObjectName("muted")
        self.japanese_translation_note.setWordWrap(True)
        self.japanese_translation_note.setVisible(self.config.source_language == "JA")
        key_layout.addWidget(self.japanese_translation_note)

        self.argos_panel = QFrame(key_card)
        argos_panel_layout = QVBoxLayout(self.argos_panel)
        argos_panel_layout.setContentsMargins(0, 2, 0, 0)
        argos_panel_layout.setSpacing(8)
        argos_description = QLabel(
            "A fala é traduzida no seu computador. Baixe os modelos uma vez; "
            "depois da instalação, a tradução não envia texto para um serviço externo."
        )
        argos_description.setObjectName("muted")
        argos_description.setWordWrap(True)
        argos_panel_layout.addWidget(argos_description)
        argos_action_row = QHBoxLayout()
        self.argos_status_label = QLabel(
            "Prepare os modelos Argos para o idioma selecionado."
        )
        self.argos_status_label.setObjectName("muted")
        self.argos_status_label.setWordWrap(True)
        argos_action_row.addWidget(self.argos_status_label, 1)
        self.argos_setup_button = QPushButton("Preparar modelos")
        self.argos_setup_button.setObjectName("secondaryButton")
        self.argos_setup_button.setAccessibleName("Baixar e instalar modelos locais Argos")
        self.argos_setup_button.setToolTip(
            "Baixa apenas os modelos necessários para o idioma selecionado. Requer internet na primeira instalação."
        )
        self.argos_setup_button.clicked.connect(self._prepare_argos_models)
        argos_action_row.addWidget(self.argos_setup_button)
        argos_panel_layout.addLayout(argos_action_row)
        key_layout.addWidget(self.argos_panel)

        self.deepl_panel = QFrame(key_card)
        deepl_layout = QVBoxLayout(self.deepl_panel)
        deepl_layout.setContentsMargins(0, 2, 0, 0)
        deepl_layout.setSpacing(8)
        self.deepl_guide_toggle = QToolButton()
        self.deepl_guide_toggle.setObjectName("deeplGuideToggle")
        self.deepl_guide_toggle.setText("Como obter e conectar o DeepL")
        self.deepl_guide_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.deepl_guide_toggle.setCheckable(True)
        self.deepl_guide_toggle.setChecked(
            self._saved_deepl_key is None and not self.pipeline.deepl_translator.api_key
        )
        self.deepl_guide_toggle.toggled.connect(self._toggle_deepl_guide)
        deepl_layout.addWidget(self.deepl_guide_toggle)
        self.deepl_guide_panel = QFrame()
        self.deepl_guide_panel.setObjectName("deeplGuidePanel")
        guide_layout = QVBoxLayout(self.deepl_guide_panel)
        guide_layout.setContentsMargins(13, 12, 13, 12)
        guide_layout.setSpacing(8)
        guide_steps = (
            "Entre na sua conta DeepL e escolha um plano DeepL API com acesso à API.",
            "Abra “Chaves de API e Limites” na conta e selecione “Criar chave”.",
            "Copie a chave, cole no campo abaixo e selecione “Salvar chave”.",
            "Selecione uma região, inicie a captura e confira o resultado reconhecido e traduzido.",
        )
        for number, step_text in enumerate(guide_steps, start=1):
            step_row = QHBoxLayout()
            step_row.setSpacing(10)
            step_number = QLabel(str(number))
            step_number.setObjectName("guideStepNumber")
            step_number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            step_number.setFixedSize(22, 22)
            step_copy = QLabel(step_text)
            step_copy.setObjectName("guideStepCopy")
            step_copy.setWordWrap(True)
            step_row.addWidget(step_number, 0, Qt.AlignmentFlag.AlignTop)
            step_row.addWidget(step_copy, 1)
            guide_layout.addLayout(step_row)
        guide_links = QLabel(
            '<a href="https://support.deepl.com/hc/pt-br/articles/360020695820-Chave-de-API-para-a-API-do-DeepL">'
            "Ajuda oficial: chaves de API</a>"
            ' &nbsp;·&nbsp; '
            '<a href="https://support.deepl.com/hc/pt-br/articles/360021200939-Planos-da-API-do-DeepL">'
            "Planos DeepL API</a>"
        )
        guide_links.setObjectName("guideLinks")
        guide_links.setOpenExternalLinks(True)
        guide_layout.addWidget(guide_links)
        self.deepl_guide_panel.setVisible(self.deepl_guide_toggle.isChecked())
        deepl_layout.addWidget(self.deepl_guide_panel)
        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setObjectName("deeplApiKey")
        self.api_key_edit.setMinimumWidth(0)
        self.api_key_edit.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.api_key_edit.setPlaceholderText("Chave de autenticação do DeepL")
        self.api_key_edit.setAccessibleName("Chave de autenticação DeepL, oculta por padrão")
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setText(
            self._saved_deepl_key
            if self._saved_deepl_key is not None
            else self.pipeline.deepl_translator.api_key
        )
        self.api_key_toggle_button = QPushButton("Mostrar")
        self.api_key_toggle_button.setMinimumWidth(0)
        self.api_key_toggle_button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.api_key_toggle_button.setObjectName("toggleDeeplApiKeyVisibility")
        self.api_key_toggle_button.setAccessibleName("Mostrar chave DeepL")
        self.api_key_toggle_button.clicked.connect(self._toggle_api_key_visibility)
        self.api_key_save_button = QPushButton("Salvar chave")
        self.api_key_save_button.setMinimumWidth(0)
        self.api_key_save_button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.api_key_save_button.setObjectName("saveDeeplApiKey")
        self.api_key_save_button.setAccessibleName("Salvar chave DeepL no Windows")
        self.api_key_save_button.clicked.connect(self._save_api_key)
        self.api_key_edit.returnPressed.connect(self._save_api_key)
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(self.api_key_toggle_button)
        key_row.addWidget(self.api_key_save_button)
        deepl_layout.addLayout(key_row)
        self.api_key_status = QLabel()
        self.api_key_status.setWordWrap(True)
        self.api_key_status.setObjectName("muted")
        if self._saved_deepl_key is not None:
            self.api_key_status.setText("Chave protegida no Gerenciador de Credenciais do Windows.")
        elif self.pipeline.deepl_translator.api_key:
            self.api_key_status.setText("Chave carregada da configuração .env. Salve para protegê-la no Windows.")
        else:
            self.api_key_status.setText("A chave será protegida pelo Windows ao salvar.")
        deepl_layout.addWidget(self.api_key_status)
        key_layout.addWidget(self.deepl_panel)

        self.azure_panel = QFrame(key_card)
        azure_layout = QVBoxLayout(self.azure_panel)
        azure_layout.setContentsMargins(0, 2, 0, 0)
        azure_layout.setSpacing(8)
        azure_description = QLabel(
            "O texto reconhecido será enviado à Microsoft para tradução. "
            "Recursos pagos podem gerar cobrança. O Yomirai não acompanha o consumo; "
            "confira o nível de preço e a cota no Azure."
        )
        azure_description.setObjectName("muted")
        azure_description.setWordWrap(True)
        azure_layout.addWidget(azure_description)

        self.azure_guide_toggle = QToolButton()
        self.azure_guide_toggle.setObjectName("azureGuideToggle")
        self.azure_guide_toggle.setText("Como criar e conectar o Azure Translator")
        self.azure_guide_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.azure_guide_toggle.setCheckable(True)
        self.azure_guide_toggle.setChecked(self._saved_azure_translator_key is None)
        self.azure_guide_toggle.toggled.connect(self._toggle_azure_guide)
        azure_layout.addWidget(self.azure_guide_toggle)

        self.azure_guide_panel = QFrame()
        self.azure_guide_panel.setObjectName("azureGuidePanel")
        azure_guide_layout = QVBoxLayout(self.azure_guide_panel)
        azure_guide_layout.setContentsMargins(13, 12, 13, 12)
        azure_guide_layout.setSpacing(8)
        azure_guide_steps = (
            "No portal do Azure, crie um recurso Translator. O nível F0 lista atualmente até 2 milhões de caracteres por mês.",
            "Abra “Chaves e Ponto de Extremidade” e copie uma chave. Para recurso regional ou multisserviço, anote também a região.",
            "Cole a chave no campo abaixo. Ela será salva no Gerenciador de Credenciais do Windows.",
            "Recursos globais de serviço único podem deixar a região vazia; informe a região nos outros tipos de recurso.",
        )
        for number, step_text in enumerate(azure_guide_steps, start=1):
            step_row = QHBoxLayout()
            step_row.setSpacing(10)
            step_number = QLabel(str(number))
            step_number.setObjectName("guideStepNumber")
            step_number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            step_number.setFixedSize(22, 22)
            step_copy = QLabel(step_text)
            step_copy.setObjectName("guideStepCopy")
            step_copy.setWordWrap(True)
            step_row.addWidget(step_number, 0, Qt.AlignmentFlag.AlignTop)
            step_row.addWidget(step_copy, 1)
            azure_guide_layout.addLayout(step_row)
        azure_guide_links = QLabel(
            '<a href="https://learn.microsoft.com/azure/ai-services/translator/how-to/create-translator-resource?tabs=translator">'
            "Criar recurso e localizar a chave</a>"
            ' &nbsp;·&nbsp; '
            '<a href="https://azure.microsoft.com/en-us/pricing/details/translator/">'
            "Preços e cota F0</a>"
        )
        azure_guide_links.setObjectName("guideLinks")
        azure_guide_links.setOpenExternalLinks(True)
        azure_guide_layout.addWidget(azure_guide_links)
        self.azure_guide_panel.setVisible(self.azure_guide_toggle.isChecked())
        azure_layout.addWidget(self.azure_guide_panel)

        azure_key_row = QHBoxLayout()
        self.azure_api_key_edit = QLineEdit()
        self.azure_api_key_edit.setObjectName("azureTranslatorApiKey")
        self.azure_api_key_edit.setMinimumWidth(0)
        self.azure_api_key_edit.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.azure_api_key_edit.setPlaceholderText("Chave do Azure Translator")
        self.azure_api_key_edit.setAccessibleName(
            "Chave do Azure Translator, oculta por padrão"
        )
        self.azure_api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.azure_api_key_edit.setText(self._saved_azure_translator_key or "")
        self.azure_api_key_toggle_button = QPushButton("Mostrar")
        self.azure_api_key_toggle_button.setObjectName("toggleAzureKeyVisibility")
        self.azure_api_key_toggle_button.setAccessibleName("Mostrar chave Azure Translator")
        self.azure_api_key_toggle_button.clicked.connect(self._toggle_azure_api_key_visibility)
        self.azure_api_key_save_button = QPushButton("Salvar chave")
        self.azure_api_key_save_button.setObjectName("saveAzureTranslatorKey")
        self.azure_api_key_save_button.setAccessibleName(
            "Salvar chave Azure Translator no Windows"
        )
        self.azure_api_key_save_button.clicked.connect(self._save_azure_translator_key)
        self.azure_api_key_edit.returnPressed.connect(self._save_azure_translator_key)
        azure_key_row.addWidget(self.azure_api_key_edit, 1)
        azure_key_row.addWidget(self.azure_api_key_toggle_button)
        azure_key_row.addWidget(self.azure_api_key_save_button)
        azure_layout.addLayout(azure_key_row)

        azure_region_row = QHBoxLayout()
        azure_region_label = QLabel("Região do recurso")
        self.azure_region_edit = QLineEdit(self.config.azure_translator_region)
        self.azure_region_edit.setObjectName("azureTranslatorRegion")
        self.azure_region_edit.setMinimumWidth(0)
        self.azure_region_edit.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.azure_region_edit.setPlaceholderText("Opcional para recurso global")
        self.azure_region_edit.setAccessibleName("Região do recurso Azure Translator")
        self.azure_region_edit.setToolTip(
            "Informe a região de recursos regionais ou multisserviço; deixe vazio para recurso global."
        )
        self.azure_region_edit.editingFinished.connect(self._save_azure_translator_region)
        azure_region_row.addWidget(azure_region_label)
        azure_region_row.addWidget(self.azure_region_edit, 1)
        azure_layout.addLayout(azure_region_row)

        self.azure_api_key_status = QLabel()
        self.azure_api_key_status.setWordWrap(True)
        self.azure_api_key_status.setObjectName("muted")
        if self._credential_error:
            self.azure_api_key_status.setText(
                "Não foi possível acessar as credenciais salvas no Windows."
            )
        elif self._saved_azure_translator_key is not None:
            self.azure_api_key_status.setText(
                "Chave protegida no Gerenciador de Credenciais do Windows."
            )
        else:
            self.azure_api_key_status.setText(
                "A chave será protegida pelo Windows ao salvar."
            )
        azure_layout.addWidget(self.azure_api_key_status)
        key_layout.addWidget(self.azure_panel)
        history_row = QHBoxLayout()
        history_copy = QLabel(
            "O texto reconhecido e as traduções ficam no histórico local deste computador."
        )
        history_copy.setObjectName("muted")
        history_copy.setWordWrap(True)
        history_row.addWidget(history_copy, 1)
        self.clear_history_button = QPushButton("Limpar histórico")
        self.clear_history_button.setObjectName("secondaryButton")
        self.clear_history_button.setToolTip("Apagar o cache local de falas e traduções")
        self.clear_history_button.clicked.connect(self._clear_translation_history)
        history_row.addWidget(self.clear_history_button)
        self.glossary_button = QPushButton("Glossário personalizado")
        self.glossary_button.setAccessibleName("Editar glossário personalizado")
        self.glossary_button.setToolTip(
            "Substituir expressões do resultado traduzido por uma forma que você escolher."
        )
        self.glossary_button.clicked.connect(self._open_glossary_editor)
        history_row.addWidget(self.glossary_button)
        key_layout.addLayout(history_row)
        self._refresh_translation_provider_ui()
        self._refresh_game_profile_combo()
        page_layout.addWidget(key_card)

        result_row = QHBoxLayout()
        original_card = QFrame()
        original_card.setObjectName("card")
        original_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        original_layout = QVBoxLayout(original_card)
        original_layout.setContentsMargins(17, 15, 17, 16)
        original_layout.setSpacing(9)
        original_title = QLabel("TEXTO RECONHECIDO")
        original_title.setObjectName("sectionTitle")
        original_layout.addWidget(original_title)
        self.original_label = QLabel("O texto reconhecido aparecerá aqui.")
        self.original_label.setObjectName("previewOriginal")
        self.original_label.setAccessibleName("Último texto reconhecido")
        self.original_label.setWordWrap(True)
        self.original_label.setMinimumHeight(62)
        original_layout.addWidget(self.original_label)
        translated_card = QFrame()
        translated_card.setObjectName("translationCard")
        translated_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        translated_layout = QVBoxLayout(translated_card)
        translated_layout.setContentsMargins(17, 15, 17, 16)
        translated_layout.setSpacing(9)
        translated_title = QLabel("TRADUÇÃO EM PORTUGUÊS")
        translated_title.setObjectName("sectionTitle")
        translated_layout.addWidget(translated_title)
        self.translation_label = QLabel("A tradução para português aparecerá aqui.")
        self.translation_label.setObjectName("previewTranslation")
        self.translation_label.setAccessibleName("Última tradução em português")
        self.translation_label.setWordWrap(True)
        self.translation_label.setMinimumHeight(62)
        translated_layout.addWidget(self.translation_label)
        result_row.addWidget(original_card, 1)
        result_row.addWidget(translated_card, 1)
        page_layout.addLayout(result_row)

        shortcut_card = QFrame()
        shortcut_card.setObjectName("card")
        shortcut_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        shortcut_layout = QVBoxLayout(shortcut_card)
        shortcut_layout.setContentsMargins(18, 17, 18, 17)
        shortcut_layout.setSpacing(11)
        shortcut_title = QLabel("Atalhos de teclado")
        shortcut_title.setObjectName("sectionHeading")
        shortcut_layout.addWidget(shortcut_title)
        shortcut_description = QLabel(
            "Personalize os comandos do Yomirai.\n"
            "Use Ctrl/Shift/Alt, e uma tecla final."
        )
        shortcut_description.setObjectName("muted")
        shortcut_description.setWordWrap(True)
        shortcut_layout.addWidget(shortcut_description)
        self.shortcut_editors: dict[str, QKeySequenceEdit] = {}
        for action_id, config_field, label_text, description_text in SHORTCUT_SETTINGS:
            row = QFrame(shortcut_card)
            row.setObjectName("shortcutRow")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(13, 10, 13, 10)
            row_layout.setSpacing(14)
            copy_layout = QVBoxLayout()
            copy_layout.setSpacing(3)
            action_label = QLabel(label_text, row)
            action_label.setObjectName("shortcutTitle")
            description = QLabel(description_text, row)
            description.setObjectName("muted")
            description.setWordWrap(True)
            copy_layout.addWidget(action_label)
            copy_layout.addWidget(description)
            row_layout.addLayout(copy_layout, 1)
            editor = QKeySequenceEdit(row)
            editor.setObjectName("shortcutEditor")
            editor.setMaximumSequenceLength(1)
            editor.setKeySequence(QKeySequence(getattr(self.config, config_field)))
            editor.setAccessibleName(f"Atalho para {label_text.lower()}")
            editor.setToolTip("Clique e pressione uma combinação com Ctrl")
            editor.setMinimumWidth(190)
            self.shortcut_editors[action_id] = editor
            row_layout.addWidget(editor, 0, Qt.AlignmentFlag.AlignVCenter)
            shortcut_layout.addWidget(row)

        self.shortcut_status_label = QLabel()
        self.shortcut_status_label.setObjectName("shortcutStatus")
        self.shortcut_status_label.setWordWrap(True)
        shortcut_layout.addWidget(self.shortcut_status_label)
        shortcut_actions = QHBoxLayout()
        shortcut_actions.addStretch(1)
        self.shortcut_reset_button = QPushButton("Restaurar padrões")
        self.shortcut_reset_button.setObjectName("secondaryButton")
        self.shortcut_reset_button.setAccessibleName("Restaurar atalhos padrão")
        self.shortcut_reset_button.setToolTip("Voltar aos atalhos originais do Yomirai")
        self.shortcut_reset_button.clicked.connect(self._restore_shortcut_defaults)
        shortcut_actions.addWidget(self.shortcut_reset_button)
        self.shortcut_save_button = QPushButton("Salvar atalhos")
        self.shortcut_save_button.setObjectName("primaryButton")
        self.shortcut_save_button.setAccessibleName("Salvar atalhos personalizados")
        self.shortcut_save_button.clicked.connect(self._save_shortcut_settings)
        shortcut_actions.addWidget(self.shortcut_save_button)
        shortcut_layout.addLayout(shortcut_actions)
        page_layout.addWidget(shortcut_card)
        self.shortcut_card = shortcut_card
        page_layout.addStretch(1)
        self.main_scroll.setWidget(page)
        self._install_scroll_wheel_routing(page)
        self.main_scroll.installEventFilter(self)
        self.main_scroll.viewport().installEventFilter(self)
        workspace_layout.addWidget(self.main_scroll, 1)
        shell.addWidget(workspace, 1)

        self.nav_capture_button.clicked.connect(
            lambda: self._navigate_to(capture_card, self.nav_capture_button)
        )
        self.nav_boxes_button.clicked.connect(
            lambda: self._navigate_to(box_section, self.nav_boxes_button)
        )
        self.nav_translation_button.clicked.connect(
            lambda: self._navigate_to(key_card, self.nav_translation_button)
        )
        self.nav_shortcuts_button.clicked.connect(
            lambda: self._navigate_to(shortcut_card, self.nav_shortcuts_button)
        )
        self._navigation_sections = [
            (self.nav_capture_button, capture_card),
            (self.nav_boxes_button, box_section),
            (self.nav_translation_button, key_card),
            (self.nav_shortcuts_button, shortcut_card),
        ]
        self.main_scroll.verticalScrollBar().valueChanged.connect(
            self._sync_navigation_to_scroll
        )
        self.nav_capture_button.setChecked(True)
        self._update_responsive_navigation()
        self._update_navigation_icons()
        self._refresh_box_list()

    def _install_scroll_wheel_routing(self, root: QWidget) -> None:
        """Route wheel input from page controls to the main page scrollbar."""
        widgets = [root, *root.findChildren(QWidget)]
        for widget in widgets:
            widget.installEventFilter(self)
        for combo in root.findChildren(QComboBox):
            view = combo.view()
            view.installEventFilter(self)
            view.viewport().installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        if self._is_shortcut_editor_widget(watched):
            if event.type() == QEvent.Type.FocusIn:
                self._pause_shortcuts_for_editing()
            elif event.type() == QEvent.Type.FocusOut:
                QTimer.singleShot(0, self._resume_shortcuts_after_editing)
        if event.type() == QEvent.Type.Wheel and hasattr(self, "main_scroll"):
            delta = event.pixelDelta().y()
            if not delta:
                delta = event.angleDelta().y() // 2
            if delta:
                scrollbar = self.main_scroll.verticalScrollBar()
                scrollbar.setValue(scrollbar.value() - delta)
            event.accept()
            return True
        return super().eventFilter(watched, event)

    def _is_shortcut_editor_widget(self, watched) -> bool:
        return isinstance(watched, QWidget) and any(
            editor is watched or editor.isAncestorOf(watched)
            for editor in getattr(self, "shortcut_editors", {}).values()
        )

    def _pause_shortcuts_for_editing(self) -> None:
        if self._shortcut_editing:
            return
        self._shortcut_editing = True
        if self._global_hotkeys is not None:
            self._global_hotkeys.close()
        for shortcut in self._local_shortcuts.values():
            shortcut.setEnabled(False)

    def _resume_shortcuts_after_editing(self) -> None:
        if not self._shortcut_editing:
            return
        focused = QApplication.focusWidget()
        if focused is not None and self._is_shortcut_editor_widget(focused):
            return
        self._shortcut_editing = False
        self._bind_shortcuts()

    def _navigate_to(self, section: QWidget, button: QPushButton) -> None:
        page = self.main_scroll.widget()
        section_top = section.mapTo(page, QPoint(0, 0)).y()
        self.main_scroll.verticalScrollBar().setValue(max(0, section_top - 18))
        self._sync_navigation_to_scroll(preferred_button=button)

    def _sync_navigation_to_scroll(
        self, _value: int | None = None, *, preferred_button: QPushButton | None = None
    ) -> None:
        if preferred_button is None and hasattr(self, "_navigation_sections"):
            page = self.main_scroll.widget()
            scrollbar = self.main_scroll.verticalScrollBar()
            scroll_top = scrollbar.value()
            visible_anchor = scroll_top + self.main_scroll.viewport().height() // 2
            preferred_button = self.nav_capture_button
            for button, section in self._navigation_sections:
                section_top = section.mapTo(page, QPoint(0, 0)).y()
                if section_top <= visible_anchor:
                    preferred_button = button
                else:
                    break
        if preferred_button is None:
            return
        changed = False
        for item in self.nav_items:
            checked = item is preferred_button
            changed |= item.isChecked() != checked
            item.setChecked(checked)
        if changed:
            self._update_navigation_icons()

    def _update_navigation_icons(self) -> None:
        if not hasattr(self, "nav_items"):
            return
        muted = "#9aa5b1" if self.config.theme == "dark" else "#687581"
        active = self._ui_icon_color
        for button, name in zip(
            self.nav_items, ("capture", "add", "translate", "keyboard")
        ):
            button.setIcon(icon(name, active if button.isChecked() else muted))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_responsive_navigation()

    def _update_responsive_navigation(self) -> None:
        if not hasattr(self, "sidebar"):
            return
        compact = self.width() < 1120
        if compact == self._sidebar_compact:
            return
        self._sidebar_compact = compact
        self.sidebar.setFixedWidth(72 if compact else 238)
        self._sidebar_layout.setContentsMargins(
            (10 if compact else 22), 20 if compact else 25,
            (10 if compact else 18), 16 if compact else 22,
        )
        self._sidebar_layout.setSpacing(12 if compact else 16)
        if compact:
            self.brand_logo.setFixedSize(46, 42)
        else:
            self.brand_logo.setFixedSize(194, 56)
        self.side_description.setVisible(not compact)
        self.sidebar_divider.setVisible(not compact)
        self.nav_label.setVisible(not compact)
        self.side_status_card.setVisible(not compact)
        self.side_footer.setVisible(not compact)
        self.brand_logo.setToolTip("Yomirai")
        if compact:
            self.brand_logo.setPixmap(
                QPixmap(str(self._identity_dir / "Yomirai_Icon_512.png")).scaled(
                    QSize(42, 42), Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            self._update_brand_logo()
        for button, label in zip(
            self.nav_items,
            ("Captura", "Caixas de legenda", "Tradução e chave", "Atalhos"),
        ):
            button.setText("" if compact else f"  {label}")
            button.setToolTip(label if compact else "Ir para " + label.lower())
            button.setStyleSheet(
                "text-align:center; padding:8px;" if compact
                else "text-align:left; padding:10px 11px;"
            )

    @staticmethod
    def _new_box_state() -> dict[str, object]:
        return {
            "next_due": 0.0,
            "candidate_text": "",
            "confirmations": 0,
            "active_digest": "",
            "last_digest": "",
            "last_text": "",
            "failed_text": "",
            "failure_count": 0,
            "retry_after": 0.0,
        }

    def _configure_overlay(self, box: CaptionBoxConfig, overlay: TranslationOverlay) -> None:
        overlay.box_id = box.box_id
        overlay.set_capture_excluded(
            not self.config.include_captions_in_external_capture
        )
        overlay.set_display_name(self._box_display_name(box.box_id))
        overlay.set_box_font(box.font_family, box.font_size)
        overlay.set_colors(box.background_color, box.font_color)
        overlay.set_background_opacity(box.background_opacity)
        overlay.set_theme(CAPTION_OVERLAY_THEME)
        overlay.set_mode(self.config.overlay_mode)
        if box.geometry:
            overlay.setGeometry(
                QRect(box.geometry["left"], box.geometry["top"], box.geometry["width"], box.geometry["height"])
            )
        overlay.capture_requested.connect(self._select_region)
        overlay.options_requested.connect(self._edit_box_options)
        overlay.delete_requested.connect(self._delete_box)
        overlay.lock_changed.connect(self._on_overlay_lock_changed)
        overlay.geometry_changed.connect(self._on_overlay_geometry_changed)
        overlay.style_changed.connect(self._on_overlay_style_changed)
        overlay.colors_changed.connect(self._on_overlay_colors_changed)

    def _on_overlay_style_changed(self, box_id: str, family: str, size: int, opacity: int) -> None:
        box = next((item for item in self.box_configs if item.box_id == box_id), None)
        if box is None:
            return
        box.font_family = family
        box.font_size = size
        box.background_opacity = opacity
        self._persist_boxes()

    def _on_overlay_colors_changed(self, box_id: str, background_color: str, font_color: str) -> None:
        box = next((item for item in self.box_configs if item.box_id == box_id), None)
        if box is None:
            return
        box.background_color = background_color
        box.font_color = font_color
        self._persist_boxes()

    def _refresh_box_list(self) -> None:
        if not hasattr(self, "box_list_layout"):
            return
        while self.box_list_layout.count():
            item = self.box_list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not self.box_configs:
            empty = QLabel("Nenhuma legenda ainda.\nSelecione uma região para criar sua primeira caixa.")
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            self._install_scroll_wheel_routing(empty)
            self.box_list_layout.addWidget(empty)
            self.box_list_layout.addStretch(1)
            return
        for index, box in enumerate(self.box_configs, start=1):
            box_name = f"Legenda {index}"
            overlay = self.box_overlays.get(box.box_id)
            if overlay is not None:
                overlay.set_display_name(box_name)
            card = QFrame()
            card.setObjectName("boxCard")
            card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 9, 12, 9)
            card_layout.setSpacing(6)
            heading = QHBoxLayout()
            name = QLabel(box_name)
            name.setObjectName("boxTitle")
            heading.addWidget(name, 1)
            card_layout.addLayout(heading)
            region = box.capture_region or {}
            detail = QLabel(
                f"Região: {region.get('width', 0)}×{region.get('height', 0)} px "
                f"em {region.get('left', 0)}, {region.get('top', 0)}  ·  "
                f"Fonte: {box.font_family} {box.font_size} pt"
            )
            detail.setObjectName("muted")
            detail.setWordWrap(True)
            card_layout.addWidget(detail)
            actions = QHBoxLayout()
            unlock = QPushButton("Destravar" if box.locked else "Travar")
            unlock.setIcon(icon("unlock" if box.locked else "lock", self._ui_icon_color))
            lock_action = "Destravar" if box.locked else "Travar"
            unlock.setAccessibleName(f"{lock_action} {box_name}")
            unlock.setToolTip(f"{lock_action} {box_name}")
            unlock.clicked.connect(lambda _checked=False, box_id=box.box_id: self._toggle_box_lock(box_id))
            capture = QPushButton("Região")
            capture.setIcon(icon("pointer", self._ui_icon_color))
            capture.setToolTip("Selecionar a região de captura desta caixa")
            capture.setAccessibleName(f"Selecionar região de captura de {box_name}")
            capture.clicked.connect(lambda _checked=False, box_id=box.box_id: self._select_region(box_id))
            options = QPushButton("Opções")
            options.setIcon(icon("settings", self._ui_icon_color))
            options.setToolTip("Alterar fonte, tamanho e cores desta caixa")
            options.setAccessibleName(f"Alterar opções de {box_name}")
            options.clicked.connect(lambda _checked=False, box_id=box.box_id: self._edit_box_options(box_id))
            delete = QPushButton("Apagar")
            delete.setIcon(icon("delete", "#ff7676" if self.config.theme == "dark" else "#b42318"))
            delete.setObjectName("dangerButton")
            delete.setToolTip("Remover esta caixa de legenda")
            delete.setAccessibleName(f"Apagar {box_name}")
            delete.clicked.connect(lambda _checked=False, box_id=box.box_id: self._delete_box(box_id))
            for button in (unlock, capture, options, delete):
                button.setMinimumWidth(0)
                button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                actions.addWidget(button)
            card_layout.addLayout(actions)
            self._install_scroll_wheel_routing(card)
            self.box_list_layout.addWidget(card)
        self.box_list_layout.addStretch(1)

    def _persist_boxes(self) -> None:
        self.config.overlays = self.box_configs
        self.config.region = self.box_configs[0].capture_region if self.box_configs else None
        self.region = self.config.region
        self._persist_config()

    def _set_captions_in_external_capture(self, include: bool) -> None:
        include = bool(include)
        self.config.include_captions_in_external_capture = include
        overlays = set(self.box_overlays.values()) | {self.overlay}
        windows = list(overlays)
        if self._popup is not None:
            windows.append(self._popup)
        failed = [
            window
            for window in windows
            if not window.set_capture_excluded(not include)
        ]
        try:
            self.config.save()
        except OSError as exc:
            previous = not include
            self.config.include_captions_in_external_capture = previous
            self.external_capture_checkbox.blockSignals(True)
            self.external_capture_checkbox.setChecked(previous)
            self.external_capture_checkbox.blockSignals(False)
            for window in windows:
                window.set_capture_excluded(not previous)
            self.status_label.setText(
                f"Não foi possível salvar a preferência de gravação: {exc}"
            )
            return
        if failed:
            self.status_label.setText(
                "O Windows não conseguiu alterar a visibilidade de todas as legendas nas gravações."
            )
        elif include:
            self.status_label.setText(
                "Legendas liberadas para gravação externa. O OCR do Yomirai continuará evitando autocaptura."
            )
        else:
            self.status_label.setText("Legendas ocultas das gravações externas.")

    def _toggle_box_lock(self, box_id: str) -> None:
        box = next((item for item in self.box_configs if item.box_id == box_id), None)
        if box is None:
            return
        overlay = self.box_overlays.get(box_id)
        if overlay is None:
            box.locked = not box.locked
            self._persist_boxes()
            self._refresh_box_list()
        else:
            overlay.set_locked(not box.locked)

    def _on_overlay_lock_changed(self, box_id: str, locked: bool) -> None:
        box = next((item for item in self.box_configs if item.box_id == box_id), None)
        if box is not None:
            box.locked = locked
            self._persist_boxes()
            self._refresh_box_list()

    def _on_overlay_geometry_changed(self, box_id: str, geometry: QRect) -> None:
        box = next((item for item in self.box_configs if item.box_id == box_id), None)
        if box is None:
            return
        box.geometry = {
            "left": geometry.x(),
            "top": geometry.y(),
            "width": geometry.width(),
            "height": geometry.height(),
        }
        self._persist_boxes()

    def _edit_box_options(self, box_id: str) -> None:
        box = next((item for item in self.box_configs if item.box_id == box_id), None)
        if box is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Opções de {self._box_display_name(box_id)}")
        form = QFormLayout(dialog)
        family = QFontComboBox(dialog)
        family.setCurrentFont(QFont(box.font_family))
        size = QSpinBox(dialog)
        size.setRange(8, 48)
        size.setValue(box.font_size)
        form.addRow("Fonte", family)
        form.addRow("Tamanho", size)
        overlay = self.box_overlays.get(box_id)
        theme_defaults = ("#0E121A", "#F5F7FA") if self.config.theme == "dark" else ("#FAFCFF", "#18202B")
        preview_colors = {
            "background": box.background_color or (
                overlay._resolved_background_color() if overlay is not None else theme_defaults[0]
            ),
            "font": box.font_color or (
                overlay._resolved_font_color() if overlay is not None else theme_defaults[1]
            ),
        }
        chosen_colors = {"background": "", "font": ""}

        def update_color_button(button: QPushButton, color_value: str, *, text_color: bool) -> None:
            color = QColor(color_value)
            foreground = color.name() if text_color else (
                "#18202B" if color.lightness() > 145 else "#F5F7FA"
            )
            background = ("#252D39" if self.config.theme == "dark" else "#E7EDF5") if text_color else color_value
            button.setText("Aa" if text_color else "Fundo")
            button.setStyleSheet(
                f"QPushButton {{ color:{foreground};background:{background};border:1px solid #8995a4;"
                "border-radius:6px;padding:5px 10px;font-weight:650;}"
            )

        background_button = QPushButton(dialog)
        background_button.setAccessibleName("Alterar cor do fundo da legenda")
        background_button.setToolTip("Escolher a cor de fundo desta caixa")
        font_color_button = QPushButton(dialog)
        font_color_button.setAccessibleName("Alterar cor da fonte da legenda")
        font_color_button.setToolTip("Escolher a cor da fonte desta caixa")
        update_color_button(background_button, preview_colors["background"], text_color=False)
        update_color_button(font_color_button, preview_colors["font"], text_color=True)

        def choose_color(key: str, button: QPushButton, title: str, *, text_color: bool) -> None:
            selected = QColorDialog.getColor(QColor(preview_colors[key]), dialog, title)
            if not selected.isValid():
                return
            preview_colors[key] = selected.name(QColor.NameFormat.HexRgb).upper()
            chosen_colors[key] = preview_colors[key]
            update_color_button(button, preview_colors[key], text_color=text_color)

        background_button.clicked.connect(
            lambda: choose_color("background", background_button, "Cor do fundo da legenda", text_color=False)
        )
        font_color_button.clicked.connect(
            lambda: choose_color("font", font_color_button, "Cor da fonte da legenda", text_color=True)
        )
        form.addRow("Cor do fundo", background_button)
        form.addRow("Cor da fonte", font_color_button)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        self._style_dialog(dialog)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        box.font_family = family.currentFont().family()
        box.font_size = size.value()
        if chosen_colors["background"]:
            box.background_color = chosen_colors["background"]
        if chosen_colors["font"]:
            box.font_color = chosen_colors["font"]
        if overlay is not None:
            overlay.set_box_font(box.font_family, box.font_size)
            overlay.set_colors(box.background_color, box.font_color)
        self._persist_boxes()
        self._refresh_box_list()

    def _box_display_name(self, box_id: str) -> str:
        for index, box in enumerate(self.box_configs, start=1):
            if box.box_id == box_id:
                return f"Legenda {index}"
        return "Legenda"

    def _confirm_yes_no(self, title: str, text: str) -> bool:
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Question)
        dialog.setWindowTitle(title)
        dialog.setText(text)
        dialog.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        yes_button = dialog.button(QMessageBox.StandardButton.Yes)
        no_button = dialog.button(QMessageBox.StandardButton.No)
        if yes_button is not None:
            yes_button.setText("Sim")
        if no_button is not None:
            no_button.setText("Não")
            dialog.setDefaultButton(no_button)
            dialog.setEscapeButton(no_button)
        return dialog.exec() == QMessageBox.StandardButton.Yes

    def _delete_box(self, box_id: str) -> None:
        if not any(box.box_id == box_id for box in self.box_configs):
            return
        box_name = self._box_display_name(box_id)
        confirmed = self._confirm_yes_no(
            f"Apagar {box_name}?",
            f"As configurações de {box_name} também serão apagadas. Deseja apagar esta caixa?",
        )
        if not confirmed:
            return
        self.box_configs = [box for box in self.box_configs if box.box_id != box_id]
        self.box_states.pop(box_id, None)
        self._pending_translations.pop(box_id, None)
        self.pipeline.clear_context(box_id)
        overlay = self.box_overlays.pop(box_id, None)
        removed_current_overlay = overlay is self.overlay
        if overlay is not None:
            overlay.close()
            overlay.deleteLater()
        if self.box_configs:
            self.overlay = self.box_overlays[self.box_configs[0].box_id]
        elif removed_current_overlay:
            # Keep a live fallback for capture helpers when no caption boxes remain.
            self.overlay = TranslationOverlay("default", theme=CAPTION_OVERLAY_THEME)
        self._persist_boxes()
        self._refresh_box_list()
        self._update_region_label()
        self.status_label.setText("Caixa de legenda removida.")

    def _toggle_theme(self) -> None:
        self.apply_theme("light" if self.config.theme == "dark" else "dark")

    def _check_for_updates(self) -> None:
        if self._update_worker is not None:
            return
        self._update_operation = "check"
        self.update_button.setEnabled(False)
        self.update_button.setText("Verificando…")
        worker = UpdateWorker(
            lambda _progress, _cancel: UpdateManager().check_for_update_details(APP_VERSION)
        )
        self._connect_update_worker(worker)
        self._update_worker = worker
        self.thread_pool.start(worker)

    def _connect_update_worker(self, worker: UpdateWorker) -> None:
        worker.signals.finished.connect(self._on_update_worker_finished)
        worker.signals.failed.connect(self._on_update_worker_failed)
        worker.signals.cancelled.connect(self._on_update_worker_cancelled)
        worker.signals.progress.connect(self._on_update_download_progress)

    def _on_update_worker_finished(self, result: object) -> None:
        operation = self._update_operation
        self._reset_update_controls()
        if operation == "check":
            self._on_update_check_finished(result)
        elif operation == "download" and isinstance(result, Path):
            self._confirm_verified_installer_and_launch(result)

    def _on_update_worker_failed(self, message: str) -> None:
        self._reset_update_controls()
        QMessageBox.warning(self, "Atualização", message)

    def _on_update_worker_cancelled(self) -> None:
        self._reset_update_controls()

    def _reset_update_controls(self) -> None:
        self._update_worker = None
        self._update_operation = ""
        if self._update_progress_dialog is not None:
            self._update_progress_dialog.close()
            self._update_progress_dialog.deleteLater()
            self._update_progress_dialog = None
        self.update_button.setEnabled(True)
        self.update_button.setText("Verificar atualização")

    def _on_update_check_finished(self, result: object) -> None:
        installed_version = APP_VERSION
        if isinstance(result, UpdateCheckResult):
            installed_version = result.installed_version
            update = result.available_update
            if update is None:
                if result.installed_is_newer:
                    message = (
                        f"Versão instalada: {result.installed_version}.\n"
                        f"Versão mais recente publicada: {result.latest_version}.\n\n"
                        "Esta instalação está à frente da versão publicada. "
                        "Por isso, o Yomirai não vai substituí-la."
                    )
                else:
                    message = (
                        f"O Yomirai está atualizado.\n"
                        f"Versão instalada: {result.installed_version}.\n"
                        f"Versão mais recente publicada: {result.latest_version}."
                    )
                QMessageBox.information(self, "Atualização", message)
                return
        elif result is None:
            # Compatibility with callers still returning the older result shape.
            QMessageBox.information(
                self,
                "Atualização",
                f"O Yomirai está na versão {APP_VERSION}; não foi encontrada uma versão mais recente.",
            )
            return
        elif isinstance(result, UpdateInfo):
            update = result
        else:
            QMessageBox.warning(self, "Atualização", "O GitHub retornou uma resposta inválida.")
            return
        if not getattr(sys, "frozen", False):
            if self._confirm_yes_no(
                "Atualização disponível",
                f"Versão instalada: {installed_version}.\nVersão disponível: {update.version}.\n\n"
                "Esta cópia de desenvolvimento não pode ser substituída pelo atualizador. "
                "Deseja abrir a página oficial para baixar a versão publicada?",
            ):
                QDesktopServices.openUrl(QUrl(update.release_url or RELEASES_PAGE_URL))
            return
        size_mb = max(1, round(update.asset_size / (1024 * 1024)))
        if not self._confirm_yes_no(
            "Atualização disponível",
            f"Versão instalada: {installed_version}.\nVersão disponível: {update.version} ({size_mb} MB).\n\n"
            "O Yomirai vai baixar o instalador, conferir o arquivo e abri-lo. "
            "Depois, siga as etapas do instalador para concluir. Deseja continuar?",
        ):
            return
        self._start_update_download(update)

    def _confirm_verified_installer_and_launch(self, installer: Path) -> None:
        if not installer.is_file():
            self._launch_update_installer(installer)
            return
        QMessageBox.information(
            self,
            "Download concluído",
            "O instalador foi baixado e a conferência de integridade passou. "
            "O instalador será aberto agora; siga as instruções na tela para terminar a atualização.",
        )
        self._launch_update_installer(installer)

    def _start_update_download(self, update: UpdateInfo) -> None:
        self._update_operation = "download"
        self.update_button.setEnabled(False)
        self.update_button.setText("Baixando atualização…")
        self._last_update_progress = -1
        self._last_update_progress_mb = -1
        progress = QProgressDialog(
            f"Baixando o instalador da versão {update.version}…",
            "Cancelar",
            0,
            100,
            self,
        )
        progress.setWindowTitle("Atualização do Yomirai")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.canceled.connect(self._cancel_update_download)
        self._update_progress_dialog = progress
        progress.show()

        worker = UpdateWorker(
            lambda callback, cancel_event: UpdateManager().download_installer(
                update,
                progress_callback=callback,
                cancel_event=cancel_event,
            )
        )
        self._connect_update_worker(worker)
        self._update_worker = worker
        self.thread_pool.start(worker)

    def _cancel_update_download(self) -> None:
        if self._update_worker is not None:
            self._update_worker.cancel()

    def _on_update_download_progress(self, downloaded: int, total: int) -> None:
        if total <= 0 or self._update_progress_dialog is None:
            return
        percentage = min(100, int(downloaded * 100 / total))
        if percentage != self._last_update_progress:
            self._update_progress_dialog.setValue(percentage)
            self._last_update_progress = percentage
        downloaded_mb = downloaded // (1024 * 1024)
        if downloaded_mb != self._last_update_progress_mb:
            total_mb = max(1, round(total / (1024 * 1024)))
            self._update_progress_dialog.setLabelText(
                f"Baixando instalador: {downloaded_mb} MB de {total_mb} MB…"
            )
            self._last_update_progress_mb = downloaded_mb

    def _launch_update_installer(self, installer: Path) -> None:
        if not installer.is_file():
            QMessageBox.warning(self, "Atualização", "O instalador baixado não foi encontrado.")
            return
        if sys.platform != "win32":
            QMessageBox.information(
                self,
                "Atualização baixada",
                "O instalador foi baixado e verificado, mas só pode ser executado no Windows.",
            )
            return
        install_directory = Path(sys.executable).resolve().parent
        try:
            command_line = (
                f"{subprocess.list2cmdline([str(installer)])} "
                f'/DIR="{install_directory}"'
            )
            subprocess.Popen(
                command_line,
                executable=str(installer),
                cwd=str(install_directory),
                close_fds=True,
            )
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Atualização",
                f"Não foi possível iniciar o instalador. O arquivo verificado continua disponível em:\n{installer}\n\nDetalhes: {exc}",
            )
            return
        self.close()

    def _update_brand_logo(self) -> None:
        if not hasattr(self, "brand_logo"):
            return
        filename = (
            "Yomirai_Icon_512.png" if self._sidebar_compact else
            "Yomirai_Logo_White.png" if self.config.theme == "dark" else "Yomirai_Logo_Black.png"
        )
        pixmap = QPixmap(str(self._identity_dir / filename))
        if not pixmap.isNull():
            self.brand_logo.setPixmap(
                pixmap.scaled(
                    QSize(42, 42) if self._sidebar_compact else self.brand_logo.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def apply_theme(self, theme: str, *, persist: bool = True) -> None:
        self.config.theme = theme if theme in ("dark", "light") else "dark"
        if persist:
            self.config.save()
        dark = self.config.theme == "dark"
        bg = "#141a22" if dark else "#f3f5f7"
        sidebar = "#10151c" if dark else "#ffffff"
        panel = "#171e27" if dark else "#ffffff"
        field = "#10161e" if dark else "#f7f9fb"
        fg = "#f3f5f7" if dark else "#18212b"
        muted = "#9aa5b1" if dark else "#687581"
        border = "#29323d" if dark else "#e0e5e9"
        accent = "#718cff" if dark else "#4668dc"
        scroll_track = "#10161f" if dark else "#e8edf5"
        scroll_handle = "#536176" if dark else "#aab8ca"
        scroll_hover = "#91a6ff" if dark else "#3859ca"
        scroll_pressed = "#5c79ed" if dark else "#2f4fb7"
        arrow_down, arrow_up = arrow_asset_paths()
        hover = "#202a37" if dark else "#edf1f7"
        hero = "#151e2a" if dark else "#ffffff"
        soft_accent = "#202b40" if dark else "#edf2ff"
        good = "#50c994" if dark else "#18865c"
        self._ui_icon_color = accent
        self.setStyleSheet(
            f"QMainWindow,#root,#workspace {{ background:{bg}; color:{fg}; }}"
            f"QWidget {{ color:{fg}; font-size:13px; }}"
            f"QFrame#sidebar {{ background:{sidebar}; border-right:1px solid {border}; }}"
            f"QLabel#eyebrow,QLabel#pageKicker {{ color:{muted}; font-size:10px; font-weight:750; letter-spacing:1.2px; }}"
            f"QLabel#sectionTitle {{ color:{muted}; font-size:10px; font-weight:750; letter-spacing:1px; }}"
            f"QLabel#sectionHeading {{ font-size:17px; font-weight:700; }}"
            f"QLabel#heroTitle {{ font-size:29px; font-weight:750; }}"
            f"QLabel#muted {{ color:{muted}; }}"
            f"QLabel#boxTitle {{ font-size:14px; font-weight:700; }}"
            f"QLabel#shortcutTitle {{ font-size:13px; font-weight:650; }}"
            f"QLabel#shortcutStatus {{ background:{soft_accent}; color:{muted}; border-radius:8px; padding:8px 10px; }}"
            f"QFrame#card,QFrame#boxCard {{ background:{panel}; border:1px solid {border}; border-radius:13px; }}"
            f"QFrame#shortcutRow {{ background:{field}; border:1px solid {border}; border-radius:10px; }}"
            f"QFrame#heroCard {{ background:{hero}; border:1px solid {border}; border-radius:16px; }}"
            f"QFrame#translationCard {{ background:{soft_accent}; border:1px solid {border}; border-radius:13px; }}"
            f"QFrame#sideStatus {{ background:{panel}; border:1px solid {border}; border-radius:11px; }}"
            f"QLabel#sideStatusTitle {{ color:{good}; font-size:10px; font-weight:750; letter-spacing:0.7px; }}"
            f"QLabel#securityBadge {{ background:{soft_accent}; color:{accent}; border:1px solid {border}; border-radius:9px; padding:7px 10px; font-size:10px; font-weight:750; }}"
            f"QLabel#guideStepNumber {{ background:{soft_accent}; color:{accent}; border:1px solid {border}; border-radius:11px; font-size:11px; font-weight:700; }}"
            f"QLabel#guideLinks {{ color:{accent}; }}"
            f"QLabel#guideLinks a {{ color:{accent}; text-decoration:none; font-weight:600; }}"
            f"QLabel#guideLinks a:hover {{ text-decoration:underline; }}"
            f"QFrame#deeplGuidePanel,QFrame#azureGuidePanel {{ background:{field}; border:1px solid {border}; border-radius:10px; }}"
            f"QToolButton#deeplGuideToggle,QToolButton#azureGuideToggle {{ border:0; background:transparent; text-align:left; color:{fg}; font-weight:650; padding:5px 2px; }}"
            f"QToolButton#deeplGuideToggle:hover,QToolButton#azureGuideToggle:hover {{ color:{accent}; }}"
            f"QToolButton#deeplGuideToggle:focus,QToolButton#azureGuideToggle:focus {{ border:1px solid {accent}; border-radius:6px; }}"
            f"QLabel#guideStepCopy {{ color:{fg}; }}"
            f"QLabel#regionSummary {{ background:{field}; border:1px solid {border}; border-radius:9px; padding:10px 12px; color:{muted}; }}"
            f"QLabel#statusLabel {{ background:{soft_accent}; color:{accent}; border-radius:8px; padding:9px 11px; font-weight:600; }}"
            f"QLabel#previewOriginal {{ color:{muted}; font-size:14px; }}"
            f"QLabel#previewTranslation {{ color:{fg}; font-size:16px; font-weight:650; }}"
            f"QCheckBox#externalCaptureOption {{ color:{fg}; spacing:9px; font-weight:650; }}"
            f"QCheckBox#externalCaptureOption::indicator {{ width:17px; height:17px; border:1px solid {border}; border-radius:5px; background:{field}; }}"
            f"QCheckBox#externalCaptureOption::indicator:checked {{ background:{accent}; border-color:{accent}; }}"
            f"QLabel#emptyState {{ background:{panel}; color:{muted}; border:1px dashed {border}; border-radius:12px; padding:24px; }}"
            f"QFrame#divider {{ color:{border}; max-height:1px; }}"
            f"QLineEdit,QComboBox,QSpinBox {{ background:{field}; border:1px solid {border}; border-radius:8px; padding:8px 10px; min-height:22px; selection-background-color:{accent}; }}"
            f"QKeySequenceEdit {{ background:{field}; border:1px solid {border}; border-radius:8px; padding:4px 8px; min-height:30px; }}"
            f"QComboBox::drop-down {{ border:0; width:28px; }}"
            f'QComboBox::down-arrow {{ image:url("{arrow_down}"); width:10px; height:8px; }}'
            f"QSpinBox::up-button,QSpinBox::down-button {{ width:22px; border:0; background:transparent; }}"
            f'QSpinBox::up-arrow {{ image:url("{arrow_up}"); width:9px; height:6px; }}'
            f'QSpinBox::down-arrow {{ image:url("{arrow_down}"); width:9px; height:6px; }}'
            f"QLineEdit:focus,QComboBox:focus,QSpinBox:focus {{ border:1px solid {accent}; }}"
            f"QKeySequenceEdit:focus {{ border:1px solid {accent}; }}"
            f"QPushButton {{ background:{field}; border:1px solid {border}; border-radius:8px; padding:9px 12px; font-weight:600; }}"
            f"QPushButton:hover {{ background:{hover}; }}"
            f"QPushButton#navButton {{ background:transparent; border:0; border-radius:8px; color:{muted}; text-align:left; padding:10px 11px; }}"
            f"QPushButton#navButton:hover {{ background:{hover}; color:{fg}; }}"
            f"QPushButton#navButton:checked {{ background:{soft_accent}; color:{accent}; font-weight:700; }}"
            f"QPushButton#navButton:focus {{ border:1px solid {accent}; }}"
            f"QPushButton#themeButton {{ background:transparent; }}"
            f"QPushButton#updateButton {{ background:{soft_accent}; color:{accent}; border-color:{border}; }}"
            f"QPushButton#primaryButton {{ background:{accent}; color:white; border:0; }}"
            f"QPushButton#primaryButton:hover {{ background:{'#849aff' if dark else '#3859ca'}; }}"
            f"QPushButton#secondaryButton {{ background:{soft_accent}; color:{accent}; border-color:{border}; }}"
            f"QPushButton#dangerButton {{ color:{'#ff9b9b' if dark else '#b42318'}; }}"
            f"QPushButton:disabled {{ color:{muted}; background:{field}; border-color:{border}; }}"
            f"QPushButton:focus,QLineEdit:focus,QComboBox:focus,QSpinBox:focus {{ border:1px solid {accent}; }}"
            f"QScrollArea#mainScroll,QScrollArea#boxScroll {{ background:{bg}; border:0; }}"
            f"QWidget#mainPage,QWidget#boxListWidget,QScrollArea#mainScroll QWidget#qt_scrollarea_viewport,QScrollArea#boxScroll QWidget#qt_scrollarea_viewport {{ background:{bg}; border:0; }}"
            f"QScrollBar:vertical {{ background:{scroll_track}; width:13px; margin:4px 3px; border-radius:6px; }}"
            f"QScrollBar::handle:vertical {{ background:{scroll_handle}; border:1px solid {border}; border-radius:5px; min-height:44px; margin:0 1px; }}"
            f"QScrollBar::handle:vertical:hover {{ background:{scroll_hover}; border-color:{scroll_hover}; }}"
            f"QScrollBar::handle:vertical:pressed {{ background:{scroll_pressed}; border-color:{scroll_pressed}; }}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical { background:transparent; }"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0; border:0; background:transparent; }"
        )
        self.theme_button.setText("Tema claro" if dark else "Tema escuro")
        theme_action = "claro" if dark else "escuro"
        self.theme_button.setAccessibleName(f"Alterar para tema {theme_action}")
        self.theme_button.setToolTip(f"Mudar a aparência para o tema {theme_action}")
        self.theme_button.setIcon(icon("theme", accent))
        self.update_button.setIcon(icon("refresh", accent))
        self.select_button.setIcon(icon("pointer", "#ffffff"))
        self._sync_capture_control()
        self.popup_button.setIcon(icon("popup", accent))
        self.add_box_button.setIcon(icon("add", accent))
        self._update_brand_logo()
        self._update_navigation_icons()
        self._toggle_deepl_guide(self.deepl_guide_toggle.isChecked())
        self._toggle_azure_guide(self.azure_guide_toggle.isChecked())
        self._refresh_translation_provider_ui()
        if self._popup is not None:
            self._popup.set_theme(self.config.theme)

    def _style_dialog(self, dialog: QDialog) -> None:
        dialog.setStyleSheet(self.styleSheet())

    def _toggle_deepl_guide(self, expanded: bool) -> None:
        self.deepl_guide_panel.setVisible(expanded)
        direction = "down" if expanded else "right"
        self.deepl_guide_toggle.setIcon(icon(f"chevron-{direction}", self._ui_icon_color))
        self.deepl_guide_toggle.setAccessibleName(
            "Recolher instruções do DeepL" if expanded else "Ver instruções do DeepL"
        )
        self.deepl_guide_toggle.setToolTip(
            "Recolher instruções" if expanded else "Ver instruções"
        )

    def _toggle_azure_guide(self, expanded: bool) -> None:
        self.azure_guide_panel.setVisible(expanded)
        direction = "down" if expanded else "right"
        self.azure_guide_toggle.setIcon(icon(f"chevron-{direction}", self._ui_icon_color))
        self.azure_guide_toggle.setAccessibleName(
            "Recolher instruções do Azure Translator"
            if expanded else "Ver instruções do Azure Translator"
        )
        self.azure_guide_toggle.setToolTip(
            "Recolher instruções" if expanded else "Ver instruções"
        )

    def _toggle_popup(self) -> None:
        if self._popup is not None and self._popup.isVisible():
            self._popup_closed_by_user = True
            self._popup.hide()
            self.config.popup_enabled = False
            self.config.save()
            self._sync_popup_control(is_open=False)
        else:
            self._popup_closed_by_user = False
            self._open_popup()

    def _open_popup(self) -> None:
        self._popup_closed_by_user = False
        if self._popup is None:
            self._popup = FloatingPopup(
                self.config.theme,
                self._timer.isActive(),
                source_language=self.pipeline.source_language,
                exclude_from_capture=not self.config.include_captions_in_external_capture,
            )
            self._popup.setWindowIcon(self.windowIcon())
            icon_path = self._identity_dir / "Yomirai_Icon_512.png"
            if icon_path.exists():
                pixmap = QPixmap(str(icon_path))
                self._popup.brand_icon.setPixmap(
                    pixmap.scaled(
                        QSize(24, 24),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                self._popup.compact_button.setText("")
                self._popup.compact_button.setIcon(QIcon(str(icon_path)))
                self._popup.compact_button.setIconSize(QSize(34, 34))
                self._popup.compact_button.setAccessibleName("Expandir controles do Yomirai")
                self._popup.compact_button.setToolTip("Yomirai — passe o mouse para expandir")
            self._popup.show_main.connect(self._show_main_window)
            self._popup.toggle_capture.connect(self._toggle_capture)
            self._popup.select_region.connect(self._select_region)
            self._popup.source_language_changed.connect(self._set_source_language_from_popup)
            self._popup.closed.connect(self._on_popup_closed)
        self._popup.refresh_capture_state()
        self._popup.set_source_language(self.pipeline.source_language)
        self._sync_region_selection_shortcut_ui()
        self._popup.show()
        self._popup.raise_()
        QTimer.singleShot(0, lambda: ensure_native_topmost(self._popup) if self._popup else None)
        self.config.popup_enabled = True
        self.config.save()
        self._sync_popup_control(is_open=True)

    def _on_popup_closed(self) -> None:
        self._popup_closed_by_user = True
        self.config.popup_enabled = False
        self.config.save()
        self._sync_popup_control(is_open=False)

    def _sync_popup_control(self, *, is_open: bool) -> None:
        label = "Fechar popup" if is_open else "Abrir popup"
        action = "Fechar" if is_open else "Abrir"
        self.popup_button.setText(label)
        self.popup_button.setAccessibleName(f"{action} controle flutuante do Yomirai")
        self.popup_button.setToolTip(
            "Ocultar o controle flutuante do Yomirai."
            if is_open else "Mostrar o controle flutuante do Yomirai."
        )

    def _show_main_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            QTimer.singleShot(0, self._show_popup_for_minimized_window)

    def _show_popup_for_minimized_window(self) -> None:
        if self._popup_closed_by_user:
            return
        if self._selector is not None and self._selector.isVisible():
            return
        self._open_popup()
        if self._popup is not None:
            self._popup.collapse()

    def _bind_shortcuts(self) -> None:
        self._install_shortcut_bindings(
            self._configured_shortcut_bindings(), strict=False, persist=False
        )

    def _shortcut_callbacks(self) -> dict[str, object]:
        return {
            "select_region": self._select_region,
            "toggle_capture": self._toggle_capture,
            "toggle_overlays": self._toggle_overlay_visibility,
            "reprocess_dialogue": self._reprocess_dialogue,
            "toggle_overlay_mode": self._toggle_overlay_mode,
            "toggle_popup": self._toggle_popup,
        }

    def _configured_shortcut_bindings(self) -> dict[str, tuple[str, object]]:
        callbacks = self._shortcut_callbacks()
        return {
            action_id: (getattr(self.config, config_field), callbacks[action_id])
            for action_id, config_field, _label, _description in SHORTCUT_SETTINGS
        }

    def _install_shortcut_bindings(
        self,
        bindings: dict[str, tuple[str, object]],
        *,
        strict: bool,
        persist: bool,
    ) -> bool:
        previous = dict(self._active_shortcut_bindings)
        if self._global_hotkeys is not None:
            self._global_hotkeys.close()
        for shortcut in self._local_shortcuts.values():
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._local_shortcuts.clear()

        app = QApplication.instance()
        registry = None
        if app is not None:
            registry = GlobalHotkeyRegistry(
                app,
                bindings,
                enabled=QApplication.platformName() != "offscreen",
            )
        if strict and registry is not None and registry.available and registry.errors:
            failed_actions = set(registry.errors)
            registry.close()
            self._global_hotkeys = None
            self._active_shortcut_bindings = {}
            if previous:
                self._install_shortcut_bindings(
                    previous, strict=False, persist=False
                )
            for action_id, (sequence, _callback) in previous.items():
                if action_id in self.shortcut_editors:
                    self.shortcut_editors[action_id].setKeySequence(QKeySequence(sequence))
            failed_labels = [
                label
                for action_id, _field, label, _description in SHORTCUT_SETTINGS
                if action_id in failed_actions
            ]
            self.shortcut_status_label.setText(
                "Não foi possível registrar globalmente: "
                + ", ".join(failed_labels)
                + ". As configurações anteriores foram mantidas; escolha outra combinação."
            )
            return False

        self._global_hotkeys = registry
        self._active_shortcut_bindings = dict(bindings)
        registered = registry.registered_actions if registry is not None else set()
        local_shortcuts_available = QApplication.platformName() != "offscreen"
        for action_id, (sequence, callback) in bindings.items():
            if registry is not None and registry.available and action_id in registered:
                continue
            if not local_shortcuts_available or not QKeySequence(sequence).count():
                continue
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(callback)
            self._local_shortcuts[action_id] = shortcut

        if persist:
            previous_config = {
                config_field: getattr(self.config, config_field)
                for _action_id, config_field, _label, _description in SHORTCUT_SETTINGS
            }
            for action_id, config_field, _label, _description in SHORTCUT_SETTINGS:
                setattr(self.config, config_field, bindings[action_id][0])
            try:
                self.config.save()
            except OSError as exc:
                for config_field, value in previous_config.items():
                    setattr(self.config, config_field, value)
                if previous:
                    self._install_shortcut_bindings(
                        previous, strict=False, persist=False
                    )
                for action_id, (sequence, _callback) in previous.items():
                    self.shortcut_editors[action_id].setKeySequence(QKeySequence(sequence))
                self.shortcut_status_label.setText(
                    f"Não foi possível salvar os atalhos. As configurações anteriores foram mantidas: {exc}"
                )
                return False

        if registry is None or not registry.available:
            self.shortcut_status_label.setText(
                "Atalhos salvos. Fora do Windows, eles respondem quando uma janela do Yomirai está ativa."
            )
        elif registry.errors:
            failed_labels = [
                label
                for action_id, _field, label, _description in SHORTCUT_SETTINGS
                if action_id in registry.errors
            ]
            self.shortcut_status_label.setText(
                "Alguns atalhos não foram registrados globalmente: "
                + ", ".join(failed_labels)
                + ". Personalize as combinações; outro programa pode estar usando essas teclas."
            )
        else:
            self.shortcut_status_label.setText(
                "Todos os atalhos estão ativos globalmente no Windows."
            )
        self._sync_region_selection_shortcut_ui()
        return True

    def _sync_region_selection_shortcut_ui(self) -> None:
        sequence = self.config.region_selection_shortcut
        registered = (
            self._global_hotkeys is not None
            and self._global_hotkeys.available
            and "select_region" in self._global_hotkeys.registered_actions
        )
        if self._global_hotkeys is None or not self._global_hotkeys.available:
            detail = "Atalho disponível enquanto o Yomirai estiver ativo."
        elif registered:
            detail = "Atalho global, também funciona com o Yomirai minimizado."
        else:
            detail = "Atalho global indisponível; o botão continua funcionando."
        if hasattr(self, "select_button"):
            self.select_button.setText(f"Selecionar região  ·  {sequence}")
            self.select_button.setToolTip(
                f"Selecione a área do jogo que contém o diálogo. {detail}"
            )
        if self._popup is not None:
            self._popup.select_region_button.setToolTip(
                f"Selecionar a região do diálogo. Atalho: {sequence}. {detail}"
            )

    def _shortcut_values_from_editors(self) -> tuple[dict[str, str] | None, str]:
        values: dict[str, str] = {}
        seen: set[str] = set()
        for action_id, _field, label, _description in SHORTCUT_SETTINGS:
            sequence = self.shortcut_editors[action_id].keySequence()
            text = sequence.toString(QKeySequence.SequenceFormat.PortableText)
            if sequence.count() != 1 or windows_hotkey(text) is None:
                return None, (
                    f"Defina um atalho com Ctrl para {label}. "
                    "Use uma única combinação, por exemplo Ctrl+Shift+F."
                )
            normalized = text.casefold()
            if normalized in seen:
                return None, f"O atalho {text} está repetido. Cada ação precisa de uma combinação própria."
            seen.add(normalized)
            values[action_id] = text
        return values, ""

    def _save_shortcut_settings(self) -> None:
        values, error = self._shortcut_values_from_editors()
        if values is None:
            self.shortcut_status_label.setText(error)
            return
        bindings = {
            action_id: (values[action_id], callback)
            for action_id, (_old_sequence, callback) in self._active_shortcut_bindings.items()
        }
        self._shortcut_editing = False
        if self._install_shortcut_bindings(bindings, strict=True, persist=True):
            self.shortcut_status_label.setText("Atalhos personalizados salvos.")

    def _restore_shortcut_defaults(self) -> None:
        values = {
            action_id: DEFAULT_SHORTCUTS[config_field]
            for action_id, config_field, _label, _description in SHORTCUT_SETTINGS
        }
        for action_id, sequence in values.items():
            self.shortcut_editors[action_id].setKeySequence(QKeySequence(sequence))
        bindings = {
            action_id: (values[action_id], callback)
            for action_id, (_old_sequence, callback) in self._active_shortcut_bindings.items()
        }
        self._shortcut_editing = False
        if self._install_shortcut_bindings(bindings, strict=True, persist=True):
            self.shortcut_status_label.setText("Atalhos padrão restaurados.")

    def _state(self, box_id: str | None = None) -> dict[str, object]:
        return self.box_states.get(box_id, self._legacy_state) if box_id else self._legacy_state

    def _profile_snapshot(self, name: str) -> GameProfileConfig:
        profile = GameProfileConfig(name=name)
        self._copy_current_settings_to_profile(profile)
        return profile

    def _copy_current_settings_to_profile(self, profile: GameProfileConfig) -> None:
        profile.source_language = self.config.source_language
        profile.translation_provider = self.config.translation_provider
        profile.overlay_mode = self.config.overlay_mode
        profile.azure_translator_region = self.config.azure_translator_region
        profile.overlays = copy.deepcopy(getattr(self, "box_configs", self.config.overlays))

    def _persist_config(self) -> None:
        profile = next(
            (item for item in self.config.game_profiles
             if item.profile_id == self.config.active_game_profile_id),
            None,
        )
        if profile is not None:
            self._copy_current_settings_to_profile(profile)
        self.config.save()

    def _apply_profile_to_config(self, profile: GameProfileConfig) -> None:
        self.config.source_language = profile.source_language
        self.config.translation_provider = profile.translation_provider
        self.config.overlay_mode = profile.overlay_mode
        self.config.azure_translator_region = profile.azure_translator_region
        self.config.overlays = copy.deepcopy(profile.overlays)
        self.config.region = (
            copy.deepcopy(profile.overlays[0].capture_region)
            if profile.overlays else None
        )

    def _refresh_game_profile_combo(self) -> None:
        if not hasattr(self, "game_profile_combo"):
            return
        busy = (
            self._timer.isActive()
            or self._job_running
            or self._ocr_running
            or self._translation_running
            or self._argos_setup_task is not None
            or (self._selector is not None and self._selector.isVisible())
        )
        self.game_profile_combo.blockSignals(True)
        self.game_profile_combo.clear()
        for profile in self.config.game_profiles:
            self.game_profile_combo.addItem(profile.name, profile.profile_id)
        index = self.game_profile_combo.findData(self.config.active_game_profile_id)
        self.game_profile_combo.setCurrentIndex(max(0, index))
        self.game_profile_combo.setEnabled(not busy)
        self.profile_delete_button.setEnabled(
            len(self.config.game_profiles) > 1 and not busy
        )
        self.game_profile_combo.blockSignals(False)

    def _activate_game_profile(self, index: int) -> None:
        if index < 0:
            return
        profile_id = self.game_profile_combo.itemData(index)
        if profile_id == self.config.active_game_profile_id:
            return
        if (
            self._timer.isActive()
            or self._job_running
            or self._ocr_running
            or self._translation_running
            or self._argos_setup_task is not None
            or (self._selector is not None and self._selector.isVisible())
        ):
            self._refresh_game_profile_combo()
            self.status_label.setText("Pause a captura antes de trocar o perfil do jogo.")
            return
        self._persist_config()
        profile = next((item for item in self.config.game_profiles if item.profile_id == profile_id), None)
        if profile is None:
            self._refresh_game_profile_combo()
            return
        self.config.active_game_profile_id = profile.profile_id
        self._apply_profile_to_config(profile)
        self.pipeline.set_source_language(self.config.source_language)
        self.pipeline.set_translation_provider(self.config.translation_provider)
        self.pipeline.azure_translator.set_resource_region(self.config.azure_translator_region)
        for overlay in set(self.box_overlays.values()) | {self.overlay}:
            overlay.close()
            overlay.deleteLater()
        self.box_configs = self.config.overlays
        self.box_overlays = {}
        self.box_states = {}
        self._legacy_state = self._new_box_state()
        self._pending_translations.clear()
        self._last_text = ""
        self.overlay = TranslationOverlay(
            "default", theme=CAPTION_OVERLAY_THEME,
            exclude_from_capture=not self.config.include_captions_in_external_capture,
        )
        for index, box in enumerate(self.box_configs):
            overlay = self.overlay if index == 0 else TranslationOverlay(
                box.box_id, font_family=box.font_family, font_size=box.font_size,
                background_opacity=box.background_opacity, locked=box.locked,
                theme=CAPTION_OVERLAY_THEME,
                exclude_from_capture=not self.config.include_captions_in_external_capture,
            )
            self._configure_overlay(box, overlay)
            self.box_overlays[box.box_id] = overlay
            self.box_states[box.box_id] = self._new_box_state()
        if self.box_configs:
            self.overlay = self.box_overlays[self.box_configs[0].box_id]
        self.region = self.box_configs[0].capture_region if self.box_configs else None
        for combo, value in (
            (self.source_language_combo, self.config.source_language),
            (self.translation_provider_combo, self.config.translation_provider),
            (self.mode_combo, self.config.overlay_mode),
        ):
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(value)))
            combo.blockSignals(False)
        self.azure_region_edit.setText(self.config.azure_translator_region)
        self.japanese_translation_note.setVisible(self.config.source_language == "JA")
        self._sync_popup_source_language(self.config.source_language)
        self._refresh_translation_provider_ui()
        self._refresh_box_list()
        self._update_region_label()
        self.original_label.setText("—")
        self.translation_label.setText("A tradução aparecerá aqui.")
        self._refresh_game_profile_combo()
        self.config.save()
        self.status_label.setText(f"Perfil carregado: {profile.name}.")

    def _save_profile_as(self) -> None:
        name, accepted = QInputDialog.getText(self, "Novo perfil", "Nome do jogo:")
        name = " ".join(name.split())
        if not accepted or not name:
            return
        if len(name) > 80:
            QMessageBox.information(self, "Perfil do jogo", "O nome pode ter até 80 caracteres.")
            return
        if any(item.name.casefold() == name.casefold() for item in self.config.game_profiles):
            QMessageBox.information(self, "Perfil do jogo", "Já existe um perfil com esse nome.")
            return
        if len(self.config.game_profiles) >= MAX_GAME_PROFILES:
            QMessageBox.information(self, "Perfil do jogo", "O limite de 50 perfis foi atingido.")
            return
        profile = GameProfileConfig(name=name)
        self._copy_current_settings_to_profile(profile)
        self.config.game_profiles.append(profile)
        self.config.active_game_profile_id = profile.profile_id
        self.config.save()
        self._refresh_game_profile_combo()
        self.status_label.setText(f"Perfil criado: {profile.name}.")

    def _save_active_profile(self) -> None:
        profile = next(
            (item for item in self.config.game_profiles
             if item.profile_id == self.config.active_game_profile_id), None
        )
        if profile is None:
            return
        self._copy_current_settings_to_profile(profile)
        self.config.save()
        self.status_label.setText(f"Perfil salvo: {profile.name}.")

    def _delete_active_profile(self) -> None:
        if len(self.config.game_profiles) <= 1:
            return
        if (
            self._timer.isActive()
            or self._job_running
            or self._ocr_running
            or self._translation_running
            or self._argos_setup_task is not None
            or (self._selector is not None and self._selector.isVisible())
        ):
            self.status_label.setText("Pause a captura e aguarde o processamento antes de apagar um perfil.")
            return
        if not self._confirm_yes_no(
            "Apagar perfil?", "As configurações salvas deste jogo serão removidas. Deseja continuar?"
        ):
            return
        self.config.game_profiles = [
            profile for profile in self.config.game_profiles
            if profile.profile_id != self.config.active_game_profile_id
        ]
        # Keep the deleted ID until activation starts so it knows the new profile differs.
        self._refresh_game_profile_combo()
        self._activate_game_profile(0)

    def _update_glossary(self, entries: list[GlossaryEntry]) -> None:
        self.config.glossary_entries = entries
        self.pipeline.set_glossary_entries(entries)
        self._glossary_revision += 1
        self._reset_state()
        self._last_text = ""
        self._last_submitted_digest = ""
        self._candidate_text = ""
        self._candidate_confirmations = 0
        self._next_candidate_due = 0.0
        for box_id in self.box_states:
            self._reset_state(box_id)
        try:
            self.config.save()
        except OSError:
            self.status_label.setText(
                "Glossário atualizado nesta sessão, mas não foi possível salvar as preferências."
            )
        else:
            self.status_label.setText(
                f"Glossário salvo: {len(entries)} termos. As regras novas valem na próxima leitura."
            )

    def _open_glossary_editor(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Glossário personalizado")
        dialog.resize(620, 420)
        layout = QVBoxLayout(dialog)
        help_text = QLabel(
            "As regras procuram palavras ou expressões no resultado traduzido e as trocam pela "
            "forma escolhida. A substituição acontece no seu computador, após a tradução."
        )
        help_text.setWordWrap(True)
        help_text.setObjectName("muted")
        layout.addWidget(help_text)
        table = QTableWidget(dialog)
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels(["Expressão na tradução", "Substituir por"])
        table.horizontalHeader().setStretchLastSection(True)
        table.setRowCount(len(self.config.glossary_entries))
        for row, entry in enumerate(self.config.glossary_entries):
            table.setItem(row, 0, QTableWidgetItem(entry.match_text))
            table.setItem(row, 1, QTableWidgetItem(entry.preferred_text))
        layout.addWidget(table, 1)
        actions = QHBoxLayout()
        add_row = QPushButton("Adicionar termo")
        def add_glossary_row() -> None:
            if table.rowCount() >= MAX_GLOSSARY_ENTRIES:
                QMessageBox.information(
                    dialog, "Glossário", f"O glossário aceita até {MAX_GLOSSARY_ENTRIES} termos."
                )
                return
            table.insertRow(table.rowCount())

        add_row.clicked.connect(add_glossary_row)
        remove_row = QPushButton("Remover selecionado")
        remove_row.clicked.connect(lambda: table.removeRow(table.currentRow()) if table.currentRow() >= 0 else None)
        actions.addWidget(add_row)
        actions.addWidget(remove_row)
        actions.addStretch(1)
        layout.addLayout(actions)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save,
            parent=dialog,
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Salvar glossário")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        entries = []
        seen_terms: set[str] = set()
        for row in range(table.rowCount()):
            match_item = table.item(row, 0)
            preferred_item = table.item(row, 1)
            if match_item is None and preferred_item is None:
                continue
            match_text = match_item.text() if match_item else ""
            preferred_text = preferred_item.text() if preferred_item else ""
            if len(match_text) > 200 or len(preferred_text) > 200:
                QMessageBox.warning(
                    self, "Glossário", f"Cada campo aceita até 200 caracteres (linha {row + 1})."
                )
                return
            entry = GlossaryEntry.from_dict({
                "match_text": match_text,
                "preferred_text": preferred_text,
            })
            if entry is None:
                QMessageBox.warning(
                    self, "Glossário", f"Confira o termo da linha {row + 1}. Preencha os dois campos com textos diferentes."
                )
                return
            if entry.match_text.casefold() in seen_terms:
                QMessageBox.warning(
                    self, "Glossário", f'O termo "{entry.match_text}" aparece mais de uma vez.'
                )
                return
            seen_terms.add(entry.match_text.casefold())
            entries.append(entry)
        if len(entries) > MAX_GLOSSARY_ENTRIES:
            QMessageBox.warning(
                self, "Glossário", f"O glossário aceita até {MAX_GLOSSARY_ENTRIES} termos."
            )
            return
        self._update_glossary(entries)

    def _update_source_language(self) -> None:
        source_language = self.source_language_combo.currentData()
        if source_language == self.pipeline.source_language:
            self._sync_popup_source_language(source_language)
            return
        if (
            self._job_running
            or self._ocr_running
            or self._translation_running
            or self._argos_setup_task is not None
        ):
            old_index = self.source_language_combo.findData(self.pipeline.source_language)
            self.source_language_combo.blockSignals(True)
            self.source_language_combo.setCurrentIndex(old_index)
            self.source_language_combo.blockSignals(False)
            self._sync_popup_source_language(self.pipeline.source_language)
            self.status_label.setText("Aguarde a tradução em andamento antes de trocar o idioma.")
            return
        self.pipeline.set_source_language(source_language)
        self.config.source_language = source_language
        self._persist_config()
        self.japanese_translation_note.setVisible(source_language == "JA")
        if self.config.translation_provider == "argos":
            language_name = "japonês" if source_language == "JA" else "inglês"
            if source_language in self._argos_ready_languages:
                self.argos_status_label.setText("Os modelos Argos já estão instalados.")
            else:
                self.argos_status_label.setText(
                    f"Prepare os modelos Argos para {language_name}."
                )
            self._refresh_translation_provider_ui()
        self._sync_popup_source_language(source_language)
        for state in [self._legacy_state, *self.box_states.values()]:
            state.update(
                candidate_text="", confirmations=0, next_due=0.0,
                last_digest="", last_text="", failed_text="",
                failure_count=0, retry_after=0.0,
            )
        self.original_label.setText("O texto reconhecido aparecerá aqui.")
        self.translation_label.setText("A tradução para português aparecerá aqui.")
        for overlay in self.box_overlays.values():
            overlay.set_text("", "")
        self.overlay.set_text("", "")
        language_name = "japonês" if source_language == "JA" else "inglês"
        self.status_label.setText(f"Idioma do jogo definido para {language_name}.")

    def _refresh_translation_provider_ui(self) -> None:
        provider = self.config.translation_provider
        is_argos = provider == "argos"
        is_deepl = provider == "deepl"
        self.argos_panel.setVisible(is_argos)
        self.deepl_panel.setVisible(is_deepl)
        self.azure_panel.setVisible(provider == "azure")
        if is_argos:
            self.key_security_badge.setText(
                "MODELOS PRONTOS"
                if self.config.source_language in self._argos_ready_languages
                else "ARGOS LOCAL"
            )
        elif is_deepl and self._saved_deepl_key is not None:
            self.key_security_badge.setText("PROTEGIDA PELO WINDOWS")
        elif is_deepl and self.pipeline.deepl_translator.api_key:
            self.key_security_badge.setText("CARREGADA DO .ENV")
        elif provider == "azure" and self._saved_azure_translator_key is not None:
            self.key_security_badge.setText("PROTEGIDA PELO WINDOWS")
        else:
            self.key_security_badge.setText("CHAVE NÃO CONFIGURADA")

    def _clear_translation_history(self) -> None:
        confirmed = self._confirm_yes_no(
            "Limpar histórico de traduções?",
            "As falas reconhecidas e traduções guardadas no cache local serão apagadas. Deseja continuar?",
        )
        if not confirmed:
            return
        self.pipeline.cache.clear()
        self.status_label.setText("Histórico local de traduções removido.")

    def _update_translation_provider(self) -> None:
        provider = self.translation_provider_combo.currentData()
        if provider == self.config.translation_provider:
            self._refresh_translation_provider_ui()
            return
        if self._job_running or self._ocr_running or self._translation_running or self._argos_setup_task:
            old_index = self.translation_provider_combo.findData(self.config.translation_provider)
            self.translation_provider_combo.blockSignals(True)
            self.translation_provider_combo.setCurrentIndex(old_index)
            self.translation_provider_combo.blockSignals(False)
            self.status_label.setText("Aguarde o processamento atual antes de trocar o provedor.")
            return
        self.pipeline.set_translation_provider(provider)
        self.config.translation_provider = provider
        self._persist_config()
        for state in [self._legacy_state, *self.box_states.values()]:
            state.update(failed_text="", failure_count=0, retry_after=0.0)
        self._refresh_translation_provider_ui()
        provider_name = {
            "argos": "Argos local",
            "deepl": "DeepL",
            "azure": "Azure Translator",
        }.get(provider, "tradução")
        self.status_label.setText(f"Provedor de tradução definido: {provider_name}.")

    def _prepare_argos_models(self) -> None:
        if self._argos_setup_task is not None:
            return
        if self._job_running or self._ocr_running or self._translation_running:
            self.argos_status_label.setText(
                "Aguarde o processamento atual terminar antes de preparar os modelos."
            )
            return

        self._resume_capture_after_argos_setup = self._timer.isActive()
        if self._resume_capture_after_argos_setup:
            self._timer.stop()
            self._capture_generation += 1
            self._pending_translations.clear()
            self._sync_capture_control()

        self._argos_setup_source_language = self.pipeline.source_language
        self._argos_setup_task = ArgosModelSetupTask(self._argos_setup_source_language)
        self._argos_setup_task.signals.progress.connect(self._on_argos_setup_progress)
        self._argos_setup_task.signals.finished.connect(self._on_argos_setup_finished)
        self.argos_setup_button.setEnabled(False)
        self.translation_provider_combo.setEnabled(False)
        self.source_language_combo.setEnabled(False)
        self._refresh_game_profile_combo()
        self.argos_status_label.setText("Preparando o catálogo Argos…")
        self.thread_pool.start(self._argos_setup_task)

    @Slot(str)
    def _on_argos_setup_progress(self, message: str) -> None:
        self.argos_status_label.setText(message)

    @Slot(bool, str)
    def _on_argos_setup_finished(self, success: bool, message: str) -> None:
        self._argos_setup_task = None
        self.argos_setup_button.setEnabled(True)
        self.translation_provider_combo.setEnabled(True)
        self.source_language_combo.setEnabled(True)
        self._refresh_game_profile_combo()
        self.argos_status_label.setText(message)
        if success:
            self._argos_ready_languages.add(self._argos_setup_source_language)
            self.argos_setup_button.setText("Verificar modelos")
        self._refresh_translation_provider_ui()
        self.status_label.setText(message if success else f"Falha ao preparar Argos: {message}")

        should_resume = self._resume_capture_after_argos_setup
        self._resume_capture_after_argos_setup = False
        if should_resume:
            self._timer.start()
            self._sync_capture_control()

    def _sync_popup_source_language(self, language: str) -> None:
        if self._popup is not None:
            self._popup.set_source_language(language)

    def _set_source_language_from_popup(self, language: str) -> None:
        index = self.source_language_combo.findData(language)
        if index >= 0:
            self.source_language_combo.setCurrentIndex(index)

    def _toggle_api_key_visibility(self) -> None:
        visible = self.api_key_edit.echoMode() == QLineEdit.EchoMode.Password
        self._set_api_key_visibility(visible)

    def _toggle_azure_api_key_visibility(self) -> None:
        visible = self.azure_api_key_edit.echoMode() == QLineEdit.EchoMode.Password
        self._set_azure_api_key_visibility(visible)

    def _set_api_key_visibility(self, visible: bool) -> None:
        self.api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )
        self.api_key_toggle_button.setText("Ocultar" if visible else "Mostrar")
        name = "Ocultar chave DeepL" if visible else "Mostrar chave DeepL"
        self.api_key_toggle_button.setAccessibleName(name)
        self.api_key_toggle_button.setToolTip(name)

    def _set_azure_api_key_visibility(self, visible: bool) -> None:
        self.azure_api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )
        self.azure_api_key_toggle_button.setText("Ocultar" if visible else "Mostrar")
        name = "Ocultar chave Azure Translator" if visible else "Mostrar chave Azure Translator"
        self.azure_api_key_toggle_button.setAccessibleName(name)
        self.azure_api_key_toggle_button.setToolTip(name)

    def _save_azure_translator_region(self) -> None:
        region = self.azure_region_edit.text().strip()
        self.azure_region_edit.setText(region)
        self.config.azure_translator_region = region
        self.pipeline.azure_translator.set_resource_region(region)
        try:
            self._persist_config()
        except OSError:
            self.azure_api_key_status.setText(
                "A região será usada nesta sessão, mas não foi possível salvar as preferências."
            )
            return
        self.azure_api_key_status.setText(
            "Região salva nas preferências."
            if region else "Região removida; usando o endpoint global."
        )

    def _save_azure_translator_key(self) -> None:
        self._set_azure_api_key_visibility(False)
        key = self.azure_api_key_edit.text().strip()
        if not key:
            self.azure_api_key_status.setText("Digite a chave do Azure Translator antes de salvar.")
            return
        try:
            save_azure_translator_key(key)
        except (OSError, ValueError):
            self.azure_api_key_status.setText(
                "Não foi possível proteger a chave no Gerenciador de Credenciais do Windows."
            )
            self.key_security_badge.setText("FALHA AO SALVAR")
            return

        self._saved_azure_translator_key = key
        self.pipeline.azure_translator.set_api_key(key)
        self.azure_api_key_edit.setText(key)
        self.key_security_badge.setText("PROTEGIDA PELO WINDOWS")
        self.azure_api_key_status.setText(
            "Chave protegida e salva no Gerenciador de Credenciais do Windows."
        )

    def _save_api_key(self) -> None:
        self._set_api_key_visibility(False)
        key = self.api_key_edit.text().strip()
        if not key:
            self.api_key_status.setText("Digite a chave DeepL antes de salvar.")
            return
        try:
            save_deepl_key(key)
        except (OSError, ValueError) as exc:
            self.api_key_status.setText(f"Não foi possível salvar a chave: {exc}")
            self.key_security_badge.setText("FALHA AO SALVAR")
            return

        self.pipeline.deepl_translator.set_api_key(key)
        self.api_key_edit.setText(key)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_toggle_button.setText("Mostrar")
        try:
            legacy_key_removed = clear_legacy_deepl_key()
        except (OSError, UnicodeError, ValueError):
            self.api_key_status.setText(
                "Chave salva no Gerenciador do Windows, mas não foi possível remover a cópia antiga do .env."
            )
        else:
            message = "Chave protegida e salva no Gerenciador de Credenciais do Windows."
            self.key_security_badge.setText("PROTEGIDA PELO WINDOWS")
            if legacy_key_removed:
                message += " A cópia antiga em .env foi removida."
            self.api_key_status.setText(message)

    def _select_region(self, box_id: str | None = None) -> None:
        if self._selector is not None and self._selector.isVisible():
            return
        self._selection_main_was_minimized = self.isMinimized()
        self._selection_main_was_visible = self.isVisible() and not self._selection_main_was_minimized
        self._selection_main_state_saved = True
        self._resume_capture_after_selection = self._timer.isActive()
        if self._timer.isActive():
            self._timer.stop()
            self._capture_generation += 1
            self._pending_translations.clear()
            self._sync_capture_control()
            self.side_status_title.setText("SELEÇÃO EM ANDAMENTO")
            self.side_status_copy.setText("A captura será retomada ao concluir a seleção da região.")
        self._selecting_box_id = box_id
        self._selection_overlay_visibility = {
            key: overlay.isVisible() for key, overlay in self.box_overlays.items()
        }
        self._selection_legacy_overlay_visible = self.overlay.isVisible()
        self._selection_popup_visible = bool(self._popup and self._popup.isVisible())
        for overlay in set(self.box_overlays.values()) | {self.overlay}:
            overlay.hide()
        if self._popup is not None:
            self._popup.hide()
        self.status_label.setText("Arraste para selecionar a área do diálogo. Esc cancela.")
        self.hide()
        self._selector = RegionSelector()
        self._selector.region_selected.connect(self._on_region_selected)
        self._selector.cancelled.connect(self._on_region_selection_cancelled)
        self._selector.show()

    def _on_region_selection_cancelled(self) -> None:
        self._selecting_box_id = None
        self._restore_main_window_after_selection()
        self._restore_selection_windows()
        self.status_label.setText("Seleção cancelada.")

    def _restore_main_window_after_selection(self) -> None:
        if not getattr(self, "_selection_main_state_saved", False):
            self.show()
            self.raise_()
            return
        was_minimized = self._selection_main_was_minimized
        was_visible = self._selection_main_was_visible
        self._selection_main_state_saved = False
        if was_minimized:
            self.showMinimized()
        elif was_visible:
            self.show()
            self.raise_()
        else:
            self.hide()

    def _restore_selection_windows(self) -> None:
        for box_id, was_visible in getattr(self, "_selection_overlay_visibility", {}).items():
            overlay = self.box_overlays.get(box_id)
            if overlay is not None and was_visible:
                overlay.show()
        if getattr(self, "_selection_legacy_overlay_visible", False):
            self.overlay.show()
        if getattr(self, "_selection_popup_visible", False) and self._popup is not None:
            self._popup.show()
            QTimer.singleShot(0, lambda: ensure_native_topmost(self._popup) if self._popup else None)
        if getattr(self, "_resume_capture_after_selection", False):
            self._resume_capture_after_selection = False
            self._timer.start()
            self._sync_capture_control()
            self.side_status_title.setText("CAPTURA EM ANDAMENTO")
            self.side_status_copy.setText("O Yomirai está acompanhando as regiões configuradas.")
            if self._popup is not None:
                self._popup.refresh_capture_state(True)

    def _on_region_selected(self, rect: QRect) -> None:
        self._restore_main_window_after_selection()
        self._restore_selection_windows()
        if rect.width() < 40 or rect.height() < 20:
            self._selecting_box_id = None
            self.status_label.setText("Região muito pequena. Selecione novamente.")
            return
        region = {"left": rect.x(), "top": rect.y(), "width": rect.width(), "height": rect.height()}
        box = next((item for item in self.box_configs if item.box_id == self._selecting_box_id), None)
        if box is None:
            box = CaptionBoxConfig(
                capture_region=region.copy(),
                geometry=region.copy(),
            )
            self.box_configs.append(box)
            self.box_states[box.box_id] = self._new_box_state()
            overlay = TranslationOverlay(
                box.box_id, locked=box.locked, theme=CAPTION_OVERLAY_THEME
            )
            self._configure_overlay(box, overlay)
            self.box_overlays[box.box_id] = overlay
        else:
            box.capture_region = region.copy()
            overlay = self.box_overlays.get(box.box_id)
        self._selecting_box_id = None
        self.region = self.box_configs[0].capture_region
        self._persist_boxes()
        self._reset_state(box.box_id)
        if overlay is not None:
            overlay.setGeometry(QRect(**{"x": box.geometry["left"], "y": box.geometry["top"], "width": box.geometry["width"], "height": box.geometry["height"]}))
        self._refresh_box_list(); self._update_region_label()
        self.start_button.setEnabled(True)
        self.status_label.setText("Região salva. Inicie a captura para acompanhar o diálogo.")

    def _reset_state(self, box_id: str | None = None) -> None:
        state = self._state(box_id)
        state.update(
            next_due=0.0, candidate_text="", confirmations=0,
            active_digest="", last_digest="", last_text="",
            failed_text="", failure_count=0, retry_after=0.0,
        )

    def _update_region_label(self) -> None:
        configured_boxes = sum(bool(box.capture_region) for box in self.box_configs)
        legacy_region = not self.box_configs and bool(self.region)
        has_region = configured_boxes > 0 or legacy_region
        if not self.box_configs:
            self.region_label.setText(
                "Nenhuma caixa de legenda configurada. Selecione uma região para começar."
            )
        else:
            total = len(self.box_configs)
            noun = "caixa" if total == 1 else "caixas"
            self.region_label.setText(
                f"{configured_boxes} de {total} {noun} com região de captura configurada."
            )
        self.start_button.setEnabled(has_region)
        self._sync_capture_control(has_region=has_region)
        if self._timer.isActive():
            self.side_status_title.setText("CAPTURA EM ANDAMENTO")
            self.side_status_copy.setText("O Yomirai está acompanhando as regiões configuradas.")
        elif has_region:
            self.side_status_title.setText("ÁREA PRONTA")
            self.side_status_copy.setText("Inicie a captura para acompanhar o próximo diálogo.")
        else:
            self.side_status_title.setText("PRONTO PARA COMEÇAR")
            self.side_status_copy.setText("Selecione a área de diálogo no jogo para criar sua primeira legenda.")
        for box in self.box_configs:
            overlay = self.box_overlays.get(box.box_id)
            if overlay and box.geometry:
                overlay.setGeometry(QRect(box.geometry["left"], box.geometry["top"], box.geometry["width"], box.geometry["height"]))

    def _capture_boxes(self) -> list[tuple[str | None, dict[str, int]]]:
        if self.box_configs:
            return [(box.box_id, box.capture_region) for box in self.box_configs if box.capture_region]
        return [(None, self.region)] if self.region else []

    def _sync_capture_control(self, *, has_region: bool | None = None) -> None:
        active = self._timer.isActive()
        if has_region is None:
            has_region = bool(self._capture_boxes())
        self.start_button.setText("Pausar captura" if active else "Iniciar captura")
        self.start_button.setIcon(
            icon("pause" if active else "play", self._ui_icon_color)
        )
        action = "Pausar" if active else "Iniciar"
        self.start_button.setAccessibleName(f"{action} captura automática")
        if active:
            tooltip = "Pausa a captura automática das regiões configuradas."
        elif has_region:
            tooltip = "Inicia a captura automática nas regiões configuradas."
        else:
            tooltip = "Selecione uma região de diálogo para começar."
        self.start_button.setToolTip(tooltip)

    def _toggle_capture(self) -> None:
        if self._argos_setup_task is not None:
            self.status_label.setText("Aguarde a preparação dos modelos Argos terminar.")
            return
        if self._timer.isActive():
            self._timer.stop()
            self._capture_generation += 1
            self._pending_translations.clear()
            self._sync_capture_control()
            self.side_status_title.setText("CAPTURA PAUSADA")
            self.side_status_copy.setText("Retome quando quiser acompanhar novas falas.")
            self.status_label.setText("Captura pausada.")
            self._hide_caption_overlays(clear_text=True)
            if self._popup: self._popup.refresh_capture_state(False)
            self._refresh_game_profile_combo()
            return
        if not self._capture_boxes():
            self.status_label.setText("Selecione uma região de diálogo antes de iniciar a captura.")
            self.side_status_title.setText("FALTA CONFIGURAR UMA REGIÃO")
            self.side_status_copy.setText("Use Selecionar região para marcar a caixa de diálogo no jogo.")
            return
        for box_id, _ in self._capture_boxes(): self._reset_state(box_id)
        self._timer.start()
        self._refresh_game_profile_combo()
        self._sync_capture_control()
        self.side_status_title.setText("CAPTURA EM ANDAMENTO")
        self.side_status_copy.setText("O Yomirai está acompanhando as regiões configuradas.")
        for overlay in self.box_overlays.values(): overlay.show()
        if not self.box_configs and self.region: self.overlay.show()
        self.status_label.setText("Capturando todas as caixas configuradas.")
        if self._popup: self._popup.refresh_capture_state(True)

    def _hide_caption_overlays(self, *, clear_text: bool) -> None:
        overlays = set(getattr(self, "box_overlays", {}).values()) | {self.overlay}
        for overlay in overlays:
            if clear_text:
                overlay.set_text("", "")
            overlay.hide()

    def _capture_tick(self, *, force: bool = False) -> None:
        if self._job_running or self._ocr_running: return
        try:
            now = time.monotonic()
            for box_id, region in self._capture_boxes():
                state = self._state(box_id)
                if box_id is None and not state["next_due"] and self._next_candidate_due:
                    state["next_due"] = self._next_candidate_due
                if not force and now < float(state["next_due"]): continue
                image = self._grab_region(region, box_id)
                if not self._timer.isActive():
                    return
                digest = hashlib.sha1(image.convert("L").resize((64, 32)).tobytes()).hexdigest()
                if (
                    not force
                    and not state["candidate_text"]
                    and digest == state["last_digest"]
                ):
                    state["next_due"] = now + self.config.stable_time_ms / 1000
                    continue
                state["next_due"] = now + self.config.stable_time_ms / 1000
                if box_id is None: self._next_candidate_due = float(state["next_due"])
                try:
                    self._start_candidate_recognition(image, digest, box_id)
                except TypeError:
                    self._start_candidate_recognition(image, digest)
                return
        except Exception as exc:
            self._pause_after_capture_error(exc)

    def _grab_region(self, region: dict[str, int] | None = None, box_id: str | None = None) -> Image.Image:
        region = region or (next((r for bid, r in self._capture_boxes() if bid == box_id), None)) or self.region
        if not region: raise RuntimeError("Nenhuma região de captura configurada.")
        caption_overlays = set(self.box_overlays.values()) | {self.overlay}
        capture_generation = self._capture_generation
        popup = getattr(self, "_popup", None)
        capture_windows = list(caption_overlays)
        if popup is not None:
            capture_windows.append(popup)
        visible_windows = [window for window in capture_windows if window.isVisible()]
        windows_to_hide = set()
        temporary_exclusions = []
        if self.config.include_captions_in_external_capture:
            for window in visible_windows:
                if getattr(window, "capture_excluded", False):
                    continue
                set_exclusion = getattr(window, "set_capture_excluded", None)
                try:
                    excluded_for_ocr = bool(set_exclusion(True)) if set_exclusion else False
                except Exception:
                    excluded_for_ocr = False
                if set_exclusion:
                    temporary_exclusions.append(window)
                if excluded_for_ocr:
                    continue
                else:
                    windows_to_hide.add(window)
        else:
            windows_to_hide = {
                window
                for window in visible_windows
                if not getattr(window, "capture_excluded", False)
            }
        for window in windows_to_hide:
            window.hide()
        if windows_to_hide:
            QApplication.processEvents()
        try:
            screenshot = self.capture.grab(region)
            return Image.frombytes("RGB", screenshot.size, screenshot.rgb)
        finally:
            for window in temporary_exclusions:
                try:
                    window.set_capture_excluded(False)
                except Exception:
                    pass
            for window in windows_to_hide:
                if window in caption_overlays:
                    if capture_generation == self._capture_generation and not (
                        self._selector is not None and self._selector.isVisible()
                    ):
                        window.show()
                elif not self._popup_closed_by_user and not (
                    self._selector is not None and self._selector.isVisible()
                ):
                    window.show()

    def _pause_after_capture_error(self, error: Exception) -> None:
        self._timer.stop()
        self._capture_generation += 1
        self._pending_translations.clear()
        self._sync_capture_control()
        self.side_status_title.setText("CAPTURA PAUSADA")
        self.side_status_copy.setText("A captura parou após um erro. Confira a mensagem e tente iniciar novamente.")
        self._hide_caption_overlays(clear_text=True)
        if getattr(self, "_popup", None): self._popup.refresh_capture_state(False)
        self._refresh_game_profile_combo()
        self.status_label.setText(f"Captura pausada após uma falha: {error}. Tente iniciar novamente.")

    def _submit_image(self, image: Image.Image, digest: str, box_id: str | None = None) -> None:
        if self._job_running: return
        self._job_running = True; self._active_task_kind = "process"; self._active_box_id = box_id or ""
        self._active_manual_generation = self._capture_generation
        self._state(box_id)["last_digest"] = digest
        self.status_label.setText("Reconhecendo e traduzindo…")
        task = ProcessingTask(self.pipeline, image); task.signals.finished.connect(self._on_processing_finished); self.thread_pool.start(task)

    def _start_candidate_recognition(self, image: Image.Image, digest: str, box_id: str | None = None) -> None:
        if self._job_running or self._ocr_running: return
        self._ocr_running = True
        self._active_ocr_generation = self._capture_generation
        task = ProcessingTask(self.pipeline, image, action="recognize", box_id=box_id or "", digest=digest)
        task.signals.completed.connect(self._on_background_task_completed)
        self.thread_pool.start(task)

    def _start_confirmed_translation(
        self, text: str, digest: str, box_id: str | None = None, *, generation: int | None = None,
    ) -> None:
        generation = self._capture_generation if generation is None else generation
        if self._translation_running:
            self._pending_translations[box_id] = (text, digest, generation)
            return
        self._translation_running = True
        self._state(box_id)["glossary_revision"] = self._glossary_revision
        self._active_automatic_translation = (box_id, text, digest)
        self._active_automatic_generation = generation
        self._state(box_id)["last_digest"] = digest
        self.status_label.setText("Traduzindo fala…")
        task = ProcessingTask(
            self.pipeline, Image.new("RGB", (1, 1)), action="translate_text",
            text=text, box_id=box_id or "", digest=digest,
        )
        task.signals.completed.connect(self._on_background_task_completed)
        self.thread_pool.start(task)

    @Slot(str, str, str, str, str, str, str)
    def _on_background_task_completed(
        self, action: str, box_id: str, digest: str, source: str,
        original: str, translated: str, error: str,
    ) -> None:
        """QObject-bound slot: Qt queues worker results to the GUI thread."""
        target_box = box_id or None
        if action == "recognize":
            self._on_automatic_ocr_finished(target_box, digest, original, error)
        elif action == "translate_text":
            self._on_automatic_translation_finished(
                target_box, source, digest, original, translated, error
            )

    def _on_automatic_ocr_finished(self, box_id: str | None, digest: str, original: str, error: str) -> None:
        self._ocr_running = False
        self._refresh_game_profile_combo()
        generation = self._active_ocr_generation
        self._active_ocr_generation = None
        if generation is not None and generation != self._capture_generation:
            return
        if box_id is not None and box_id not in self.box_states:
            return
        state = self._state(box_id)
        state["next_due"] = time.monotonic() + self.config.stable_time_ms / 1000
        if error or not original:
            self.status_label.setText(error or "Aguardando diálogo…")
            return
        if original == state["last_text"]:
            state["last_digest"] = digest
            return
        now = time.monotonic()
        if original != state["failed_text"]:
            state.update(failed_text="", failure_count=0, retry_after=0.0)
        elif now < float(state["retry_after"]):
            return
        pending = self._pending_translations.get(box_id)
        if pending and pending[0] == original:
            return
        state["candidate_text"] = original
        self._start_confirmed_translation(original, digest, box_id)

    def _on_automatic_translation_finished(
        self, box_id: str | None, source: str, digest: str,
        original: str, translated: str, error: str,
    ) -> None:
        self._translation_running = False
        self._refresh_game_profile_combo()
        self._active_automatic_translation = None
        generation = self._active_automatic_generation
        self._active_automatic_generation = None
        if box_id is not None and box_id not in self.box_states:
            self._pending_translations.pop(box_id, None)
            self._start_next_pending_translation()
            return
        state = self._state(box_id)
        if int(state.get("glossary_revision", self._glossary_revision)) != self._glossary_revision:
            state.update(
                last_text="", last_digest="", candidate_text="", confirmations=0,
                failed_text="", failure_count=0, retry_after=0.0, next_due=0.0,
            )
            self._start_next_pending_translation()
            return
        is_current = generation is None or generation == self._capture_generation
        if is_current and original and translated:
            state["last_text"] = source
            state.update(failed_text="", failure_count=0, retry_after=0.0)
            self.original_label.setText(source)
            self.translation_label.setText(translated)
            overlay = self.box_overlays.get(box_id) if box_id else self.overlay
            if overlay is not None:
                overlay.set_text(source, translated)
                overlay.show()
            self.status_label.setText("Tradução atualizada.")
        elif is_current and error:
            failed_text = source or original
            now = time.monotonic()
            if state["failed_text"] != failed_text:
                state.update(failed_text=failed_text, failure_count=0)
            failure_count = int(state["failure_count"])
            retry_delay = min(30.0, 2.0 ** min(failure_count, 4))
            state.update(failure_count=failure_count + 1, retry_after=now + retry_delay)
            if failed_text:
                self.original_label.setText(failed_text)
            self.status_label.setText(error)
        pending = self._pending_translations.pop(box_id, None)
        now = time.monotonic()
        if (
            pending
            and pending[0] != state["last_text"]
            and not (pending[0] == state["failed_text"] and now < float(state["retry_after"]))
        ):
            self._start_confirmed_translation(pending[0], pending[1], box_id, generation=pending[2])
            return
        self._start_next_pending_translation()

    def _start_next_pending_translation(self) -> None:
        if self._translation_running:
            return
        now = time.monotonic()
        for box_id, (text, digest, generation) in tuple(self._pending_translations.items()):
            self._pending_translations.pop(box_id, None)
            if box_id is not None and box_id not in self.box_states:
                continue
            state = self._state(box_id)
            if text == state["last_text"]:
                continue
            if text == state["failed_text"] and now < float(state["retry_after"]):
                continue
            self._start_confirmed_translation(text, digest, box_id, generation=generation)
            return
        if self._pending_translations:
            next_box_id, (next_text, next_digest, next_generation) = next(iter(self._pending_translations.items()))
            self._pending_translations.pop(next_box_id, None)
            if next_text != self._state(next_box_id)["last_text"]:
                self._start_confirmed_translation(
                    next_text, next_digest, next_box_id, generation=next_generation
                )

    def _on_processing_finished(self, original: str, translated: str, error: str) -> None:
        self._job_running = False
        self._refresh_game_profile_combo()
        generation = self._active_manual_generation
        self._active_manual_generation = None
        if generation is not None and generation != self._capture_generation:
            return
        kind = self._active_task_kind
        box_id = self._active_box_id or None
        state = self._state(box_id)
        if box_id is None:
            state.update(
                candidate_text=getattr(self, "_candidate_text", ""),
                confirmations=getattr(self, "_candidate_confirmations", 0),
                next_due=getattr(self, "_next_candidate_due", 0.0),
                last_digest=getattr(self, "_last_submitted_digest", ""),
                last_text=getattr(self, "_last_text", ""),
                active_digest=getattr(self, "_active_candidate_digest", ""),
            )
        digest = str(state["active_digest"])
        # Preserve single-region aliases for legacy callers and tests.
        self._candidate_text = str(state["candidate_text"]); self._candidate_confirmations = int(state["confirmations"])
        self._next_candidate_due = float(state["next_due"]); self._last_submitted_digest = str(state["last_digest"]); self._last_text = str(state["last_text"])
        now = time.monotonic(); next_due = now + self.config.stable_time_ms / 1000
        if kind == "recognize":
            if error or not original:
                state.update(candidate_text="", confirmations=0, next_due=next_due)
                self.status_label.setText(error or "Aguardando o texto terminar de aparecer…"); return
            if original == state["last_text"]:
                state.update(candidate_text="", confirmations=0, last_digest=digest, next_due=next_due)
                self._last_submitted_digest = digest
                self._next_candidate_due = next_due; self.status_label.setText("Diálogo já reconhecido. Aguardando a próxima fala."); return
            # Translate new OCR text at once, including partial dialogue fragments.
            state.update(candidate_text=original, confirmations=0, last_digest=digest)
            self._candidate_text = original
            self._candidate_confirmations = 0
            try:
                self._start_confirmed_translation(original, digest, box_id)
            except TypeError:
                self._start_confirmed_translation(original, digest)
            return
        if original:
            state.update(last_text=original, candidate_text="", confirmations=0, next_due=next_due)
            self.original_label.setText(original); self.translation_label.setText(translated or "Tradução não disponível")
            overlay = self.box_overlays.get(box_id) if box_id else self.overlay
            if overlay:
                overlay.set_text(original, translated)
                overlay.show()
        if self._popup: self._popup.refresh_capture_state(self._timer.isActive())
        if error: self.status_label.setText(error)
        elif original: self.status_label.setText("Diálogo reconhecido e traduzido.")
        else: self.status_label.setText("Nenhum texto reconhecido. Ajuste a região ou a imagem do jogo.")
        self._last_text = str(state["last_text"]); self._candidate_text = ""; self._candidate_confirmations = 0; self._next_candidate_due = next_due

    def _update_mode(self) -> None:
        mode = self.mode_combo.currentData()
        self.config.overlay_mode = mode; self._persist_config()
        for overlay in set(self.box_overlays.values()) | {self.overlay}: overlay.set_mode(mode)

    def _toggle_overlay_mode(self) -> None:
        target_mode = "replace" if self.mode_combo.currentData() == "both" else "both"
        self.mode_combo.setCurrentIndex(self.mode_combo.findData(target_mode))

    def _reprocess_dialogue(self) -> None:
        if not self._timer.isActive():
            self.status_label.setText("Inicie a captura para reprocessar o diálogo atual.")
            return
        if self._job_running or self._ocr_running or self._translation_running:
            self.status_label.setText("Aguarde o processamento atual antes de reprocessar.")
            return
        boxes = self._capture_boxes()
        if not boxes:
            self.status_label.setText("Selecione uma região antes de reprocessar o diálogo.")
            return
        for box_id, _region in boxes:
            self._reset_state(box_id)
        self.status_label.setText("Reprocessando o diálogo visível…")
        self._capture_tick(force=True)

    def _toggle_overlay_visibility(self) -> None:
        overlays = list(set(self.box_overlays.values()) | {self.overlay})
        should_show = any(not overlay.isVisible() for overlay in overlays)
        for overlay in overlays:
            if should_show and (self._timer.isActive() or not self.box_configs): overlay.show()
            else: overlay.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        if self._update_worker is not None:
            self._update_worker.cancel()
        if self._update_progress_dialog is not None:
            self._update_progress_dialog.close()
        for box in self.box_configs:
            overlay = self.box_overlays.get(box.box_id)
            if overlay is None:
                continue
            geometry = overlay.geometry()
            if (
                overlay._style_panel_open
                and overlay._style_restore_size is not None
                and not overlay._style_user_resized
            ):
                geometry.setSize(overlay._style_restore_size)
            box.geometry = {
                "left": geometry.x(),
                "top": geometry.y(),
                "width": geometry.width(),
                "height": geometry.height(),
            }
            box.font_family = overlay.font_family
            box.font_size = overlay.font_size
            box.background_opacity = overlay.background_opacity
            box.background_color = overlay.background_color
            box.font_color = overlay.font_color
            box.locked = overlay.locked
        self._persist_boxes()
        for overlay in set(self.box_overlays.values()) | {self.overlay}: overlay.close()
        if self._popup: self._popup.close()
        if self._global_hotkeys is not None:
            self._global_hotkeys.close()
        for shortcut in self._local_shortcuts.values():
            shortcut.setEnabled(False)
            shortcut.activated.disconnect()
            shortcut.deleteLater()
        self._local_shortcuts.clear()
        try: self.capture.close()
        except Exception: pass
        super().closeEvent(event)
