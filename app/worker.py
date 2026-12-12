"""ExportWorker LoopStudio: menjalankan run_export di QThread.

Worker hanya menerjemahkan callback mesin export menjadi sinyal Qt.
Pembatalan memakai threading.Event yang dicek mesin lewat stop_check,
jadi tombol Batal dan penutupan window tidak meninggalkan proses
ffmpeg yatim (mesin yang menghentikan proses anaknya sendiri).
Modul ini tidak mengimpor GUI.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal

from .engine import CancelledExport, ExportSettings, run_export


class ExportWorker(QThread):
    """Export video loop di thread sendiri supaya UI tidak beku."""

    progress = Signal(int, str)
    log = Signal(str)
    selesai = Signal(str)
    gagal = Signal(str)
    dibatalkan = Signal()

    def __init__(self, settings: ExportSettings):
        super().__init__()
        self.settings = settings
        self._stop_event = threading.Event()

    def stop(self):
        """Minta export berhenti. Aman dipanggil dari thread GUI."""
        self._stop_event.set()

    def is_stopped(self) -> bool:
        return self._stop_event.is_set()

    def run(self):
        try:
            result = run_export(
                self.settings,
                progress_cb=lambda pct, msg: self.progress.emit(int(pct), str(msg)),
                log_cb=lambda msg: self.log.emit(str(msg)),
                stop_check=self._stop_event.is_set,
            )
        except CancelledExport:
            self.dibatalkan.emit()
            return
        except Exception as exc:  # noqa: BLE001 - pesan ditampilkan ke user
            if self._stop_event.is_set():
                self.dibatalkan.emit()
            else:
                self.gagal.emit(str(exc))
            return
        if self._stop_event.is_set():
            self.dibatalkan.emit()
            return
        self.progress.emit(100, "Selesai")
        self.selesai.emit(str(result))
