from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QPoint, QRect, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QColorDialog,
    QFontComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from capture.window_exclusion import exclude_window_from_capture, set_window_capture_excluded
from core.config import (
    DEFAULT_CAPTION_BACKGROUND_OPACITY,
    DEFAULT_CAPTION_FONT_FAMILY,
    DEFAULT_CAPTION_FONT_SIZE,
)
from ui_icons import arrow_asset_paths, icon


class TranslationOverlay(QWidget):
    """One independently positioned caption window with an optional click-through lock."""

    capture_requested = Signal(str)
    options_requested = Signal(str)
    delete_requested = Signal(str)
    lock_changed = Signal(str, bool)
    geometry_changed = Signal(str, QRect)
    style_changed = Signal(str, str, int, int)
    colors_changed = Signal(str, str, str)

    def __init__(
        self,
        box_id: str = "default",
        *,
        font_family: str = DEFAULT_CAPTION_FONT_FAMILY,
        font_size: int = DEFAULT_CAPTION_FONT_SIZE,
        locked: bool = True,
        background_opacity: int = DEFAULT_CAPTION_BACKGROUND_OPACITY,
        background_color: str = "",
        font_color: str = "",
        theme: str = "dark",
        exclude_from_capture: bool = True,
    ) -> None:
        super().__init__(None)
        self.box_id = box_id
        self.original_text = ""
        self.translated_text = ""
        self.mode = "both"
        self.font_family = font_family
        self.font_size = min(48, max(8, int(font_size)))
        self.locked = bool(locked)
        self.background_opacity = min(100, max(0, int(background_opacity)))
        self.background_color = self._normalize_color(background_color)
        self.font_color = self._normalize_color(font_color)
        self.theme = theme if theme in ("dark", "light") else "dark"
        self._drag_offset: QPoint | None = None
        self._resize_start: QPoint | None = None
        self._resize_geometry: QRect | None = None
        self._style_panel_open = False
        self._style_restore_size: QSize | None = None
        self._style_restore_minimum: QSize | None = None
        self._style_auto_resize = False
        self._style_user_resized = False

        self.setWindowTitle("Yomirai Overlay" if box_id == "default" else "Yomirai — Legenda")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(260, 100)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 7)
        layout.setSpacing(4)
        self.toolbar = QWidget(self)
        toolbar_layout = QHBoxLayout(self.toolbar)
        toolbar_layout.setContentsMargins(2, 0, 2, 0)
        toolbar_layout.setSpacing(4)
        self.title_label = QLabel("Yomirai Overlay" if box_id == "default" else "Legenda")
        self.title_label.setStyleSheet("font-size: 10px; font-weight: 700; background: transparent;")
        toolbar_layout.addWidget(self.title_label)
        toolbar_layout.addStretch(1)
        self.capture_button = self._button("pointer", "Selecionar a área de diálogo desta caixa")
        self.options_button = self._button("settings", "Abrir opções de fonte, tamanho e cores")
        self.lock_button = self._button("lock", "Travar ou liberar o movimento da legenda")
        self.lock_handle = QPushButton()
        self.lock_handle.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.lock_handle.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.lock_handle.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.lock_handle.setFixedSize(36, 34)
        self.lock_handle.setIcon(icon("lock"))
        self.lock_handle.setIconSize(QSize(20, 20))
        self.lock_handle.setToolTip("Destravar esta legenda")
        self.lock_handle.clicked.connect(self.toggle_lock)
        self.lock_handle.setStyleSheet("QPushButton { background:#172235;border:1px solid #8ea8d1;border-radius:8px; } QPushButton:hover { background:#30496c; }")
        self.lock_handle.capture_excluded = exclude_window_from_capture(int(self.lock_handle.winId()))
        self.delete_button = self._button("delete", "Apagar esta caixa")
        for button in (self.capture_button, self.options_button, self.lock_button, self.delete_button):
            toolbar_layout.addWidget(button)
        self.capture_button.clicked.connect(lambda: self.capture_requested.emit(self.box_id))
        self.options_button.clicked.connect(self._toggle_style_panel)
        self.lock_button.clicked.connect(self.toggle_lock)
        self.delete_button.clicked.connect(lambda: self.delete_requested.emit(self.box_id))
        layout.addWidget(self.toolbar)

        self.style_panel = QWidget(self)
        style_layout = QVBoxLayout(self.style_panel)
        style_layout.setContentsMargins(2, 1, 2, 1)
        style_layout.setSpacing(4)
        font_row = QHBoxLayout()
        font_row.setSpacing(5)
        self.font_combo = QFontComboBox(self.style_panel)
        self.font_combo.blockSignals(True)
        self.font_combo.setCurrentFont(QFont(self.font_family))
        self.font_combo.blockSignals(False)
        self.font_combo.setMaximumWidth(155)
        self.font_combo.setAccessibleName("Fonte da legenda")
        self.font_combo.setToolTip("Escolher a fonte usada nesta legenda")
        self.size_spin = QSpinBox(self.style_panel)
        self.size_spin.setRange(8, 48)
        self.size_spin.setValue(self.font_size)
        self.size_spin.setSuffix(" pt")
        self.size_spin.setAccessibleName("Tamanho da fonte da legenda")
        self.size_spin.setToolTip("Ajustar o tamanho da fonte desta legenda")
        font_row.addWidget(QLabel("Fonte"))
        font_row.addWidget(self.font_combo, 1)
        font_row.addWidget(self.size_spin)
        style_layout.addLayout(font_row)

        color_row = QHBoxLayout()
        color_row.setSpacing(5)
        self.background_color_button = QPushButton("Fundo", self.style_panel)
        self.background_color_button.setFixedSize(62, 27)
        self.background_color_button.setAccessibleName("Alterar cor do fundo da legenda")
        self.background_color_button.setToolTip("Escolher a cor de fundo desta legenda")
        self.background_color_button.clicked.connect(self._choose_background_color)
        self.font_color_button = QPushButton("Aa", self.style_panel)
        self.font_color_button.setFixedSize(43, 27)
        self.font_color_button.setAccessibleName("Alterar cor da fonte da legenda")
        self.font_color_button.setToolTip("Escolher a cor da fonte desta legenda")
        self.font_color_button.clicked.connect(self._choose_font_color)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal, self.style_panel)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(self.background_opacity)
        self.opacity_slider.setAccessibleName("Opacidade do fundo da legenda")
        self.opacity_slider.setToolTip("Ajustar a opacidade do fundo desta legenda")
        self.opacity_slider.setFixedHeight(24)
        self.opacity_label = QLabel(f"{self.background_opacity}%", self.style_panel)
        self.opacity_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.opacity_label.setMinimumWidth(42)
        self.opacity_label.setFixedHeight(23)
        self.opacity_label.setAccessibleName("Opacidade atual do fundo")
        self.opacity_label.setToolTip(f"Opacidade do fundo: {self.background_opacity}%")
        color_row.addWidget(self.background_color_button)
        color_row.addWidget(self.font_color_button)
        color_row.addWidget(self.opacity_label)
        color_row.addWidget(self.opacity_slider, 1)
        style_layout.addLayout(color_row)
        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        self.reset_style_button = QPushButton("Restaurar padrão", self.style_panel)
        self.reset_style_button.setAccessibleName("Restaurar estilo padrão da legenda")
        self.reset_style_button.setToolTip(
            "Restaurar fonte, tamanho, cores e opacidade padrão desta legenda"
        )
        self.reset_style_button.clicked.connect(self.reset_style)
        reset_row.addWidget(self.reset_style_button)
        style_layout.addLayout(reset_row)
        for widget in (
            self.font_combo,
            self.size_spin,
            self.background_color_button,
            self.font_color_button,
            self.opacity_slider,
            self.opacity_label,
            self.reset_style_button,
        ):
            widget.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.style_panel.hide()
        self.font_combo.currentFontChanged.connect(self._emit_style)
        self.size_spin.valueChanged.connect(self._emit_style)
        self.opacity_slider.valueChanged.connect(self._emit_style)
        layout.addWidget(self.style_panel)

        self.text_label = QLabel("")
        self.text_label.setWordWrap(True)
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.text_label.setContentsMargins(8, 4, 8, 4)
        self.text_label.setStyleSheet("background: transparent;")
        layout.addWidget(self.text_label, 1)
        self._apply_lock_state(initial=True)
        self.set_theme(self.theme)
        self.capture_excluded = False
        self.set_capture_excluded(exclude_from_capture)

    @staticmethod
    def _button(icon_name: str, tooltip: str) -> QPushButton:
        button = QPushButton()
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(18, 18))
        button.setAccessibleName(tooltip)
        button.setToolTip(tooltip)
        button.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setFixedSize(34, 32)
        return button

    def set_text(self, original: str, translated: str) -> None:
        self.original_text = original
        self.translated_text = translated
        if self.mode == "both" and original and translated:
            self.text_label.setText(f"{original}\n{translated}")
        else:
            self.text_label.setText(translated)
        self.update()

    def set_capture_excluded(self, excluded: bool) -> bool:
        """Set native display affinity so OCR and external capture can differ."""
        excluded = bool(excluded)
        windows = (self, self.lock_handle)
        applied_all = True
        for window in windows:
            was_excluded = bool(getattr(window, "capture_excluded", False))
            applied = set_window_capture_excluded(int(window.winId()), excluded)
            if applied:
                window.capture_excluded = excluded
            elif excluded:
                # If exclusion cannot be enabled, MainWindow hides the caption during OCR.
                window.capture_excluded = False
            if window.capture_excluded != excluded:
                applied_all = False
            elif not applied and was_excluded != excluded:
                applied_all = False
        self.capture_excluded = bool(getattr(self, "capture_excluded", False))
        return applied_all

    def set_display_name(self, display_name: str) -> None:
        name = display_name.strip() or "Legenda"
        self.title_label.setText("Yomirai Overlay" if self.box_id == "default" else name)
        self.setWindowTitle(
            "Yomirai Overlay" if self.box_id == "default" else f"Yomirai — {name}"
        )

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in ("both", "replace") else "both"
        self.set_text(self.original_text, self.translated_text)
        self.update()

    def set_box_font(self, family: str, size: int) -> None:
        self.font_family = family or "Segoe UI"
        self.font_size = min(48, max(8, int(size)))
        font = QFont(self.font_family, self.font_size)
        self.text_label.setFont(font)
        self.font_combo.blockSignals(True)
        self.font_combo.setCurrentFont(QFont(self.font_family))
        self.font_combo.blockSignals(False)
        self.size_spin.blockSignals(True)
        self.size_spin.setValue(self.font_size)
        self.size_spin.blockSignals(False)

    def set_background_opacity(self, opacity: int) -> None:
        self.background_opacity = min(100, max(0, int(opacity)))
        self.opacity_slider.setValue(self.background_opacity)
        self.opacity_label.setText(f"{self.background_opacity}%")
        self.opacity_label.setToolTip(f"Opacidade do fundo: {self.background_opacity}%")
        self.set_theme(self.theme)

    @staticmethod
    def _normalize_color(value: str) -> str:
        color = QColor(value)
        return color.name(QColor.NameFormat.HexRgb).upper() if color.isValid() else ""

    def _default_background_color(self) -> str:
        return "#0E121A" if self.theme == "dark" else "#FAFCFF"

    def _default_font_color(self) -> str:
        return "#F5F7FA" if self.theme == "dark" else "#18202B"

    def _resolved_background_color(self) -> str:
        return self.background_color or self._default_background_color()

    def _resolved_font_color(self) -> str:
        return self.font_color or self._default_font_color()

    def set_colors(self, background_color: str, font_color: str) -> None:
        self.background_color = self._normalize_color(background_color)
        self.font_color = self._normalize_color(font_color)
        self.set_theme(self.theme)

    def reset_style(self) -> None:
        self._updating_style = True
        self.font_combo.blockSignals(True)
        self.size_spin.blockSignals(True)
        self.opacity_slider.blockSignals(True)
        self.font_family = DEFAULT_CAPTION_FONT_FAMILY
        self.font_size = DEFAULT_CAPTION_FONT_SIZE
        self.background_opacity = DEFAULT_CAPTION_BACKGROUND_OPACITY
        self.background_color = ""
        self.font_color = ""
        self.font_combo.setCurrentFont(QFont(self.font_family))
        self.size_spin.setValue(self.font_size)
        self.opacity_slider.setValue(self.background_opacity)
        self.font_combo.blockSignals(False)
        self.size_spin.blockSignals(False)
        self.opacity_slider.blockSignals(False)
        self._updating_style = False
        self.text_label.setFont(QFont(self.font_family, self.font_size))
        self.opacity_label.setText(f"{self.background_opacity}%")
        self.opacity_label.setToolTip(f"Opacidade do fundo: {self.background_opacity}%")
        self.set_theme(self.theme)
        self.style_changed.emit(
            self.box_id, self.font_family, self.font_size, self.background_opacity
        )
        self.colors_changed.emit(self.box_id, self.background_color, self.font_color)

    def _choose_background_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self._resolved_background_color()), self, "Cor do fundo da legenda"
        )
        if not color.isValid():
            return
        self.background_color = color.name(QColor.NameFormat.HexRgb).upper()
        self.set_theme(self.theme)
        self.colors_changed.emit(self.box_id, self.background_color, self.font_color)

    def _choose_font_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self._resolved_font_color()), self, "Cor da fonte da legenda"
        )
        if not color.isValid():
            return
        self.font_color = color.name(QColor.NameFormat.HexRgb).upper()
        self.set_theme(self.theme)
        self.colors_changed.emit(self.box_id, self.background_color, self.font_color)

    def _toggle_style_panel(self) -> None:
        opening = not self._style_panel_open
        self._style_panel_open = opening
        self.style_panel.setVisible(opening and not self.locked)
        if opening and not self.locked:
            self._style_restore_size = self.size()
            self._style_restore_minimum = self.minimumSize()
            self._style_user_resized = False
            self.layout().activate()
            required = self.minimumSizeHint()
            minimum = QSize(
                max(self._style_restore_minimum.width(), required.width()),
                max(self._style_restore_minimum.height(), required.height()),
            )
            self._style_auto_resize = True
            self.setMinimumSize(minimum)
            self.resize(max(self.width(), minimum.width()), max(self.height(), minimum.height()))
            self._style_auto_resize = False
        elif not opening and self._style_restore_size is not None:
            restore_size = self._style_restore_size
            restore_minimum = self._style_restore_minimum or QSize(260, 100)
            self._style_auto_resize = True
            self.setMinimumSize(restore_minimum)
            if not self._style_user_resized:
                self.resize(restore_size)
            self._style_auto_resize = False
            self._style_restore_size = None
            self._style_restore_minimum = None
            if not self._style_user_resized:
                self.geometry_changed.emit(self.box_id, self.geometry())
        self.options_button.setIcon(icon("settings" if not self._style_panel_open else "close"))
        label = "Fechar opções da legenda" if self._style_panel_open else "Abrir opções de fonte, tamanho e cores"
        self.options_button.setAccessibleName(label)
        self.options_button.setToolTip(label)

    def _emit_style(self, *_args) -> None:
        if getattr(self, "_updating_style", False):
            return
        self._updating_style = True
        self.opacity_label.setText(f"{self.opacity_slider.value()}%")
        self.opacity_label.setToolTip(f"Opacidade do fundo: {self.opacity_slider.value()}%")
        family = self.font_combo.currentFont().family()
        self.font_family = family
        self.font_size = self.size_spin.value()
        self.text_label.setFont(QFont(family, self.font_size))
        self.background_opacity = self.opacity_slider.value()
        self.set_theme(self.theme)
        self.style_changed.emit(self.box_id, family, self.font_size, self.background_opacity)
        self._updating_style = False

    def set_theme(self, theme: str) -> None:
        self.theme = theme if theme in ("dark", "light") else "dark"
        if self.theme == "dark":
            self._button_style = "QPushButton { color:#e9edf4;background:#252d39;border:0;border-radius:5px;padding:3px 6px } QPushButton:hover { background:#3c4b60 }"
        else:
            self._button_style = "QPushButton { color:#263446;background:#e7edf5;border:0;border-radius:5px;padding:3px 6px } QPushButton:hover { background:#d2deec }"
        panel_color = QColor(self._resolved_background_color())
        panel_color.setAlpha(round(255 * self.background_opacity / 100))
        self._panel = panel_color
        self._foreground = self._resolved_font_color()
        self.title_label.setStyleSheet(f"font-size:10px;font-weight:700;color:{self._foreground};background:transparent")
        self.text_label.setStyleSheet(f"color:{self._foreground};background:transparent")
        control_bg = "#252d39" if self.theme == "dark" else "#e7edf5"
        control_fg = self._foreground
        control_border = "#3b4655" if self.theme == "dark" else "#cbd5e1"
        slider_track = "#1b2430" if self.theme == "dark" else "#d9e1ee"
        slider_accent = "#7c9bff" if self.theme == "dark" else "#5578ed"
        slider_hover = "#9ab2ff" if self.theme == "dark" else "#3f64db"
        self.opacity_slider.setStyleSheet(
            "QSlider::groove:horizontal {"
            f"background:{slider_track};height:6px;border-radius:3px;"
            "}"
            "QSlider::sub-page:horizontal {"
            f"background:{slider_accent};border-radius:3px;"
            "}"
            "QSlider::add-page:horizontal {"
            f"background:{slider_track};border-radius:3px;"
            "}"
            "QSlider::handle:horizontal {"
            f"background:{control_bg};border:2px solid {slider_accent};"
            "width:14px;height:14px;margin:-5px 0;border-radius:8px;"
            "}"
            "QSlider::handle:horizontal:hover {"
            f"background:{slider_accent};border-color:{slider_hover};"
            "}"
            "QSlider::handle:horizontal:pressed {"
            f"background:{slider_hover};border-color:{slider_hover};"
            "}"
        )
        self.opacity_label.setStyleSheet(
            "QLabel {"
            f"background:{control_bg};color:{control_fg};border:1px solid {control_border};"
            "border-radius:6px;padding:0 5px;font-size:10px;font-weight:700;"
            "}"
        )
        arrow_down, arrow_up = arrow_asset_paths()
        control_style = (
            f"QComboBox,QSpinBox {{ color:{control_fg};background:{control_bg};"
            f"border:1px solid {control_border};border-radius:5px;padding:3px 5px; }}"
            "QComboBox::drop-down { border:0;width:20px; }"
            "QSpinBox::up-button,QSpinBox::down-button { width:16px;border:0;background:transparent; }"
            f'QComboBox::down-arrow {{ image:url("{arrow_down}"); width:9px; height:7px; }}'
            f'QSpinBox::up-arrow {{ image:url("{arrow_up}"); width:8px; height:5px; }}'
            f'QSpinBox::down-arrow {{ image:url("{arrow_down}"); width:8px; height:5px; }}'
        )
        self.font_combo.setStyleSheet(control_style)
        self.size_spin.setStyleSheet(control_style)
        border = "#3b4655" if self.theme == "dark" else "#cbd5e1"
        self.background_color_button.setStyleSheet(
            f"QPushButton {{ color:{self._foreground}; background:{self._resolved_background_color()};"
            f"border:1px solid {border}; border-radius:5px; font-weight:650; }}"
        )
        self.font_color_button.setStyleSheet(
            f"QPushButton {{ color:{self._resolved_font_color()}; background:{control_bg};"
            f"border:1px solid {border}; border-radius:5px; font-weight:750; }}"
        )
        for button in (
            self.capture_button,
            self.options_button,
            self.lock_button,
            self.delete_button,
            self.reset_style_button,
        ):
            button.setStyleSheet(self._button_style)
        self.update()

    def set_locked(self, locked: bool) -> None:
        locked = bool(locked)
        if self.locked == locked:
            return
        self.locked = locked
        self._apply_lock_state()
        self.lock_changed.emit(self.box_id, self.locked)

    def toggle_lock(self) -> None:
        self.set_locked(not self.locked)

    def _apply_lock_state(self, initial: bool = False) -> None:
        was_visible = self.isVisible()
        self.toolbar.setVisible(True)
        self.title_label.setVisible(not self.locked)
        for button in (self.capture_button, self.options_button, self.delete_button):
            button.setVisible(not self.locked)
        self.lock_button.setVisible(True)
        self.style_panel.setVisible(not self.locked and self._style_panel_open)
        self.lock_button.setIcon(icon("lock" if self.locked else "unlock"))
        lock_name = "Destravar a legenda" if self.locked else "Travar a legenda"
        self.lock_button.setAccessibleName(lock_name)
        self.lock_button.setToolTip(lock_name)
        flags = (
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if self.locked:
            flags |= Qt.WindowType.WindowTransparentForInput
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.locked)
        self.setWindowFlags(flags)
        self._sync_native_mouse_style()
        if sys.platform == "win32":
            QTimer.singleShot(0, self._sync_native_mouse_style)
        if self.locked and self.isVisible():
            self._position_lock_handle()
            self.lock_handle.show()
            self.lock_handle.raise_()
        else:
            self.lock_handle.hide()
        if not initial and was_visible:
            self.show()
            self.raise_()

    @staticmethod
    def clickthrough_exstyle(exstyle: int, locked: bool) -> int:
        ws_ex_transparent = 0x00000020
        return (exstyle | ws_ex_transparent) if locked else (exstyle & ~ws_ex_transparent)

    def _sync_native_mouse_style(self) -> None:
        if sys.platform != "win32" or not self.winId():
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        get_style = user32.GetWindowLongPtrW
        get_style.argtypes = (ctypes.c_void_p, ctypes.c_int)
        get_style.restype = ctypes.c_ssize_t
        set_style = user32.SetWindowLongPtrW
        set_style.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t)
        set_style.restype = ctypes.c_ssize_t
        set_position = user32.SetWindowPos
        set_position.argtypes = (
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint,
        )
        set_position.restype = ctypes.c_int
        hwnd = ctypes.c_void_p(int(self.winId()))
        exstyle = get_style(hwnd, -20)  # -20 is GWL_EXSTYLE on Windows.
        updated = self.clickthrough_exstyle(exstyle, self.locked)
        if updated != exstyle:
            set_style(hwnd, -20, updated)
            # Refresh the window style without moving or raising the overlay.
            set_position(hwnd, None, 0, 0, 0, 0, 0x27)

    def _position_lock_handle(self) -> None:
        top_left = self.frameGeometry().topRight() - QPoint(self.lock_handle.width(), 0)
        self.lock_handle.move(top_left + QPoint(-8, 6))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.locked:
            self._position_lock_handle()
            self.lock_handle.show()
            self.lock_handle.raise_()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.lock_handle.hide()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.lock_handle.close()
        super().closeEvent(event)

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if self.locked and self.isVisible():
            self._position_lock_handle()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._style_panel_open and not self._style_auto_resize:
            self._style_user_resized = True
        if self.locked and self.isVisible():
            self._position_lock_handle()

    def set_geometry_rect(self, rect: QRect) -> None:
        self.setGeometry(rect)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self.locked and event.button() == Qt.MouseButton.LeftButton:
            edge = 20
            if event.position().x() >= self.width() - edge or event.position().y() >= self.height() - edge:
                self._resize_start = event.globalPosition().toPoint()
                self._resize_geometry = self.geometry()
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self.locked and self._resize_start is not None and self._resize_geometry is not None:
            delta = event.globalPosition().toPoint() - self._resize_start
            self.resize(
                max(self.minimumWidth(), self._resize_geometry.width() + delta.x()),
                max(self.minimumHeight(), self._resize_geometry.height() + delta.y()),
            )
            event.accept()
            return
        if not self.locked and self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None or self._resize_start is not None:
            self._drag_offset = None
            self._resize_start = None
            self._resize_geometry = None
            self.geometry_changed.emit(self.box_id, self.geometry())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if not self.locked:
            # Windows routes clicks through transparent pixels. Keep a tiny alpha
            # across the unlocked window so even its rounded corners receive clicks.
            painter.fillRect(self.rect(), QColor(0, 0, 0, 1))
        painter.setBrush(self._panel)
        painter.drawRoundedRect(self.rect(), 11, 11)
        if not self.locked:
            painter.setPen(self._foreground)
            painter.drawText(self.width() - 17, self.height() - 5, "◢")
