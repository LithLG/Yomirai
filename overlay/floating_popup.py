from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from capture.window_exclusion import set_window_capture_excluded
from capture.window_z_order import ensure_native_topmost
from ui_icons import arrow_asset_paths, icon


class FloatingPopup(QWidget):
    """Movable compact control that expands on hover and fades after idle."""

    show_main = Signal()
    toggle_capture = Signal()
    select_region = Signal()
    source_language_changed = Signal(str)
    closed = Signal()

    COLLAPSED_SIZE = (62, 54)
    EXPANDED_SIZE = (328, 268)
    COLLAPSED_OPACITY = 0.62
    COLLAPSE_DELAY_MS = 1000

    def __init__(
        self,
        theme: str = "dark",
        capture_active: bool = False,
        source_language: str = "JA",
        exclude_from_capture: bool = True,
    ) -> None:
        super().__init__(None)
        self.theme = theme if theme in ("dark", "light") else "dark"
        self.capture_active = bool(capture_active)
        self.source_language = source_language if source_language in ("JA", "EN") else "JA"
        self._drag_offset: QPoint | None = None
        self._drag_start: QPoint | None = None
        self._drag_moved = False
        self._collapsed_geometry: QRect | None = None
        self.capture_excluded = False

        self.setWindowTitle("Yomirai — Controle flutuante")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(*self.COLLAPSED_SIZE)
        self.setMaximumSize(*self.EXPANDED_SIZE)
        self.resize(*self.COLLAPSED_SIZE)

        self.opacity_effect = QGraphicsOpacityEffect(self)
        self.opacity_effect.setOpacity(self.COLLAPSED_OPACITY)
        self.setGraphicsEffect(self.opacity_effect)
        self._geometry_animation = QPropertyAnimation(self, b"geometry", self)
        self._geometry_animation.setDuration(240)
        self._geometry_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._opacity_animation = QPropertyAnimation(self.opacity_effect, b"opacity", self)
        self._opacity_animation.setDuration(240)
        self._opacity_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(self.COLLAPSE_DELAY_MS)
        self._collapse_timer.timeout.connect(self._collapse_if_idle)

        self.body = QWidget(self)
        self.body.setObjectName("popupBody")
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(12, 10, 12, 12)
        body_layout.setSpacing(8)

        self.header = QWidget(self.body)
        self.header.setObjectName("popupHeader")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)
        self.brand_icon = QLabel(self.header)
        self.brand_icon.setObjectName("popupBrandIcon")
        self.brand_icon.setFixedSize(26, 26)
        header_layout.addWidget(self.brand_icon)
        self.brand = QLabel("Yomirai", self.header)
        self.brand.setObjectName("popupBrand")
        header_layout.addWidget(self.brand)
        header_layout.addStretch(1)
        self.status_badge = QLabel(self.header)
        self.status_badge.setObjectName("popupStatus")
        self.status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_badge.setToolTip("Estado da captura automática")
        header_layout.addWidget(self.status_badge)
        self.close_button = QPushButton(self.header)
        self.close_button.setObjectName("popupClose")
        self.close_button.setAccessibleName("Fechar popup")
        self.close_button.setToolTip("Fechar popup")
        self.close_button.setFixedSize(30, 30)
        self.close_button.clicked.connect(self._close_popup)
        header_layout.addWidget(self.close_button)
        body_layout.addWidget(self.header)

        self.main_button = QPushButton("Abrir janela principal", self.body)
        self.main_button.setObjectName("popupPrimary")
        self.main_button.setAccessibleName("Abrir janela principal do Yomirai")
        self.main_button.setToolTip("Abrir a janela principal do Yomirai")
        self.main_button.clicked.connect(self.show_main.emit)
        body_layout.addWidget(self.main_button)

        self.capture_button = QPushButton(self.body)
        self.capture_button.setObjectName("popupAction")
        self.capture_button.clicked.connect(self.toggle_capture.emit)
        body_layout.addWidget(self.capture_button)

        self.select_region_button = QPushButton("Selecionar área de diálogo", self.body)
        self.select_region_button.setObjectName("popupAction")
        self.select_region_button.setAccessibleName("Selecionar área de diálogo")
        self.select_region_button.setToolTip(
            "Selecionar a região do diálogo. Atalho global: Ctrl+Shift+R"
        )
        self.select_region_button.setIcon(icon("pointer", "#718cff"))
        self.select_region_button.clicked.connect(self.select_region.emit)
        body_layout.addWidget(self.select_region_button)

        language_row = QHBoxLayout()
        language_row.setSpacing(8)
        self.language_label = QLabel("Idioma do texto", self.body)
        self.language_label.setObjectName("popupLanguageLabel")
        language_row.addWidget(self.language_label, 1)
        self.source_language_combo = QComboBox(self.body)
        self.source_language_combo.setObjectName("popupLanguage")
        self.source_language_combo.addItem("Japonês", "JA")
        self.source_language_combo.addItem("Inglês", "EN")
        self.source_language_combo.setAccessibleName("Idioma do texto reconhecido")
        self.source_language_combo.setToolTip("Escolher o idioma que aparece no jogo")
        self.source_language_combo.setCurrentIndex(self.source_language_combo.findData(self.source_language))
        self.source_language_combo.currentIndexChanged.connect(self._emit_source_language)
        language_row.addWidget(self.source_language_combo, 1)
        body_layout.addLayout(language_row)

        self.compact_button = QPushButton("Y", self)
        self.compact_button.setObjectName("popupCompactButton")
        self.compact_button.setAccessibleName("Expandir controles do Yomirai")
        self.compact_button.setToolTip("Yomirai — passe o mouse para expandir")
        self.compact_button.setFixedSize(46, 40)
        self.compact_button.clicked.connect(self._expand)

        self._drag_targets = (
            self.header,
            self.brand,
            self.brand_icon,
            self.status_badge,
            self.compact_button,
        )
        for target in self._drag_targets:
            target.installEventFilter(self)
            target.setMouseTracking(True)

        self.set_theme(self.theme)
        self.capture_excluded = False
        self.set_capture_excluded(exclude_from_capture)
        self._apply_expanded(False, animate=False)

    def set_capture_excluded(self, excluded: bool) -> bool:
        """Toggle whether external desktop recorders can include the popup."""
        excluded = bool(excluded)
        was_excluded = self.capture_excluded
        applied = set_window_capture_excluded(int(self.winId()), excluded)
        if applied:
            self.capture_excluded = excluded
        elif excluded:
            self.capture_excluded = False
        return self.capture_excluded == excluded and (applied or was_excluded == excluded)

    @property
    def isExpanded(self) -> bool:  # noqa: N802
        return not self.body.isHidden()

    def _screen_for(self, rect: QRect):
        screen = QGuiApplication.screenAt(rect.center())
        if screen is None and self.isVisible():
            screen = self.screen()
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        return screen

    def _clamp_geometry(self, rect: QRect) -> QRect:
        result = QRect(rect)
        screen = self._screen_for(result)
        if screen is None:
            return result
        available = screen.availableGeometry()
        max_left = max(available.left(), available.right() - result.width() + 1)
        max_top = max(available.top(), available.bottom() - result.height() + 1)
        result.moveTopLeft(
            QPoint(
                min(max(result.left(), available.left()), max_left),
                min(max(result.top(), available.top()), max_top),
            )
        )
        return result

    def _default_collapsed_geometry(self) -> QRect:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QRect(24, 24, *self.COLLAPSED_SIZE)
        available = screen.availableGeometry()
        return self._clamp_geometry(
            QRect(
                available.right() - self.COLLAPSED_SIZE[0] - 23,
                available.bottom() - self.COLLAPSED_SIZE[1] - 31,
                *self.COLLAPSED_SIZE,
            )
        )

    def _remember_collapsed_position(self) -> None:
        if self.isExpanded:
            current = self.geometry()
            collapsed = QRect(
                current.right() - self.COLLAPSED_SIZE[0] + 1,
                current.bottom() - self.COLLAPSED_SIZE[1] + 1,
                *self.COLLAPSED_SIZE,
            )
        else:
            collapsed = QRect(self.geometry())
        self._collapsed_geometry = self._clamp_geometry(collapsed)

    def _move_popup_to(self, top_left: QPoint) -> None:
        self.setGeometry(self._clamp_geometry(QRect(top_left, self.size())))
        self._remember_collapsed_position()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._collapsed_geometry is None:
            self._collapsed_geometry = self._default_collapsed_geometry()
        if not self.isExpanded:
            self.setGeometry(self._clamp_geometry(self._collapsed_geometry))
        QTimer.singleShot(0, lambda: ensure_native_topmost(self))

    def set_theme(self, theme: str) -> None:
        self.theme = theme if theme in ("dark", "light") else "dark"
        if self.theme == "dark":
            bg, fg = "#171e28", "#f3f5f8"
            button, hover = "#222c39", "#2d394a"
            accent, accent_hover = "#718cff", "#8298ff"
            border, muted, good = "#344151", "#a1adbb", "#4dc99a"
        else:
            bg, fg = "#ffffff", "#18212b"
            button, hover = "#f0f3f8", "#e5ebf4"
            accent, accent_hover = "#4668dc", "#3859ca"
            border, muted, good = "#dce3eb", "#687581", "#18865c"
        self._colors = {
            "foreground": fg,
            "muted": muted,
            "good": good,
            "accent": accent,
            "accent_hover": accent_hover,
            "button": button,
        }
        self.setStyleSheet(
            f"#popupBody {{ background:{bg}; color:{fg}; border:1px solid {border}; border-radius:15px; }}"
            f"#popupHeader,#popupBrandIcon {{ background:transparent; }}"
            f"#popupBrand {{ color:{fg}; font-size:15px; font-weight:750; background:transparent; }}"
            f"#popupStatus {{ border-radius:8px; padding:5px 8px; font-size:9px; font-weight:750; }}"
            f"QPushButton#popupPrimary {{ color:white; background:{accent}; border:0; border-radius:9px; padding:9px 12px; min-height:22px; text-align:left; font-weight:650; }}"
            f"QPushButton#popupPrimary:hover {{ background:{accent_hover}; }}"
            f"QPushButton#popupAction {{ color:{fg}; background:{button}; border:1px solid {border}; border-radius:9px; padding:8px 11px; min-height:22px; text-align:left; font-weight:600; }}"
            f"QPushButton#popupAction:hover {{ background:{hover}; }}"
            f"QPushButton#popupClose {{ color:{muted}; background:transparent; border:0; border-radius:8px; padding:0; }}"
            f"QPushButton#popupClose:hover {{ color:{fg}; background:{hover}; }}"
            f"QPushButton#popupCompactButton {{ color:{fg}; background:{bg}; border:1px solid {border}; border-radius:14px; padding:2px; }}"
            f"QPushButton#popupCompactButton:hover {{ border-color:{accent}; background:{hover}; }}"
        )
        self.close_button.setIcon(icon("close", muted))
        self.close_button.setIconSize(QSize(16, 16))
        self.main_button.setIcon(icon("popup", "#ffffff"))
        self.capture_button.setIcon(icon("pause" if self.capture_active else "play", accent))
        self.language_label.setStyleSheet(f"color:{muted};font-size:12px;background:transparent;")
        arrow_down, _arrow_up = arrow_asset_paths()
        self.source_language_combo.setStyleSheet(
            f"QComboBox#popupLanguage {{ color:{fg};background:{button};border:1px solid {border};"
            f"border-radius:8px;padding:6px 9px;min-height:24px; }}"
            "QComboBox#popupLanguage::drop-down { border:0;width:22px; }"
            f'QComboBox#popupLanguage::down-arrow {{ image:url("{arrow_down}");width:9px;height:7px; }}'
        )
        self.select_region_button.setIcon(icon("pointer", self._colors["accent"]))
        for item in (self.main_button, self.capture_button, self.select_region_button):
            item.setIconSize(QSize(18, 18))
        self.refresh_capture_state()

    def _emit_source_language(self, _index: int) -> None:
        language = self.source_language_combo.currentData()
        if language in ("JA", "EN"):
            self.source_language = language
            self.source_language_changed.emit(language)

    def set_source_language(self, language: str) -> None:
        language = language if language in ("JA", "EN") else "JA"
        self.source_language = language
        self.source_language_combo.blockSignals(True)
        self.source_language_combo.setCurrentIndex(self.source_language_combo.findData(language))
        self.source_language_combo.blockSignals(False)

    def refresh_capture_state(self, active: bool | None = None) -> None:
        if active is not None:
            self.capture_active = bool(active)
        action = "Pausar captura" if self.capture_active else "Iniciar captura"
        self.capture_button.setText(action)
        self.capture_button.setAccessibleName(action)
        self.capture_button.setToolTip(f"{action} automática das regiões configuradas")
        if not hasattr(self, "status_badge"):
            return
        badge_text = "ATIVA" if self.capture_active else "PAUSADA"
        self.status_badge.setText(badge_text)
        self.status_badge.setAccessibleName(
            "Captura automática ativa" if self.capture_active else "Captura automática pausada"
        )
        foreground = self._colors["good"] if self.capture_active else self._colors["muted"]
        background = "#20352f" if self.capture_active and self.theme == "dark" else (
            "#e7f5ef" if self.capture_active else self._colors["button"]
        )
        self.status_badge.setStyleSheet(
            f"color:{foreground};background:{background};border:0;border-radius:8px;"
            "padding:5px 8px;font-size:9px;font-weight:750;"
        )
        self.capture_button.setIcon(icon("pause" if self.capture_active else "play", self._colors["accent"]))

    def _expand(self) -> None:
        self._collapse_timer.stop()
        self._apply_expanded(True, animate=True)

    def collapse(self) -> None:
        self._collapse_timer.stop()
        self._apply_expanded(False, animate=True)

    def _collapse_if_idle(self) -> None:
        if self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            return
        self._apply_expanded(False, animate=True)

    def _apply_expanded(self, expanded: bool, *, animate: bool) -> None:
        self._geometry_animation.stop()
        self._opacity_animation.stop()
        if expanded:
            self.body.show()
            self.compact_button.hide()
            current = self.geometry()
            target = QRect(
                current.right() - self.EXPANDED_SIZE[0] + 1,
                current.bottom() - self.EXPANDED_SIZE[1] + 1,
                *self.EXPANDED_SIZE,
            )
            target = self._clamp_geometry(target)
            opacity = 1.0
        else:
            self.body.hide()
            self.compact_button.show()
            if self._collapsed_geometry is None:
                self._collapsed_geometry = self._default_collapsed_geometry()
            self._collapsed_geometry = self._clamp_geometry(self._collapsed_geometry)
            target = QRect(self._collapsed_geometry)
            opacity = self.COLLAPSED_OPACITY
        if not animate or not self.isVisible():
            self.setGeometry(target)
            self.opacity_effect.setOpacity(opacity)
            return
        self._geometry_animation.setStartValue(self.geometry())
        self._geometry_animation.setEndValue(target)
        self._opacity_animation.setStartValue(self.opacity_effect.opacity())
        self._opacity_animation.setEndValue(opacity)
        self._geometry_animation.start()
        self._opacity_animation.start()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._collapse_timer.stop()
        if not self.isExpanded:
            self._apply_expanded(True, animate=True)

    def resizeEvent(self, event) -> None:  # noqa: N802
        if hasattr(self, "body"):
            self.body.setGeometry(self.rect().adjusted(9, 9, -9, -9))
        if hasattr(self, "compact_button"):
            self.compact_button.move(
                max(0, (self.width() - self.compact_button.width()) // 2),
                max(0, (self.height() - self.compact_button.height()) // 2),
            )
        super().resizeEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        if self.isExpanded:
            self._collapse_timer.start()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched not in self._drag_targets:
            return super().eventFilter(watched, event)
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_start = event.globalPosition().toPoint()
            self._drag_moved = False
            return False
        if event.type() == QEvent.Type.MouseMove and self._drag_offset is not None:
            position = event.globalPosition().toPoint()
            if not self._drag_moved and self._drag_start is not None:
                if (position - self._drag_start).manhattanLength() < QApplication.startDragDistance():
                    return False
            self._drag_moved = True
            self._move_popup_to(position - self._drag_offset)
            event.accept()
            return True
        if event.type() == QEvent.Type.MouseButtonRelease and self._drag_offset is not None:
            was_dragged = self._drag_moved
            self._drag_offset = None
            self._drag_start = None
            self._drag_moved = False
            if was_dragged:
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def _close_popup(self) -> None:
        self._collapse_timer.stop()
        self._geometry_animation.stop()
        self._opacity_animation.stop()
        self.hide()
        self.closed.emit()
