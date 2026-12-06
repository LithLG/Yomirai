from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal

from translation.argos_models import ArgosModelManager


class ArgosSetupSignals(QObject):
    progress = Signal(str)
    finished = Signal(bool, str)


class ArgosModelSetupTask(QRunnable):
    def __init__(self, source_language: str) -> None:
        super().__init__()
        self.source_language = source_language
        self.signals = ArgosSetupSignals()

    def run(self) -> None:
        try:
            ArgosModelManager().install_for_language(
                self.source_language, progress=self.signals.progress.emit
            )
            self.signals.finished.emit(True, "Os modelos Argos já estão instalados.")
        except Exception as exc:
            self.signals.finished.emit(False, str(exc))
