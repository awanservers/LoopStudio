"""GUI LoopStudio - wizard 5 halaman, PySide6.

Tema dark SATSET pilihan user: latar hampir hitam, aksen cyan-teal,
tombol utama gradasi teal ke ungu sebagai identitas brand, log cyan
monospace, font bersih. Gradasi hanya untuk tombol utama dan langkah
aktif, bukan latar halaman.

Halaman:
  1. Pilih Video     - file video, info, thumbnail frame pertama
  2. Pengaturan Loop - crossfade, durasi target, resolusi, kualitas
  3. Audio           - tanpa audio / satu file di-loop / playlist
  4. Lokasi Simpan   - folder (default kosong), nama file, ringkasan
  5. Proses          - progress, persen, tahap, log, batal

Pengaturan angka tidak memakai QSpinBox (pelajaran AudioSplitter:
nilai spinbox tidak tampil di build Windows). Semua angka dan pilihan
memakai QComboBox preset.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.engine import (
    CROSSFADE_PRESETS,
    QUALITY_PRESETS,
    RESOLUTION_PRESETS,
    TARGET_PRESETS,
    ExportSettings,
    default_output_name,
    estimate_output_bytes,
    extract_thumbnail,
    loop_count,
    probe_audio,
    probe_video,
    resolve_target_seconds,
    unit_duration,
    validate_crossfade,
)
from app.ffmpeg_utils import format_bytes_id, format_time
from app.worker import ExportWorker

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}
VIDEO_FILTER = "Video (*.mp4 *.mkv *.mov *.webm *.avi)"
AUDIO_FILTER = "Audio (*.mp3 *.wav *.flac *.m4a *.ogg *.aac)"

STYLE = """
QWidget { font-family: "Segoe UI", sans-serif; font-size: 10pt; color: #e6e9ef; }
QMainWindow { background: #0e1015; }
QGroupBox {
    background: #171a21; border: 1px solid #262b36; border-radius: 16px;
    margin-top: 12px; padding: 18px; font-weight: 600; color: #f1f5f9;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #f8fafc; }
QLabel { color: #e6e9ef; }
QLabel#muted { color: #8b93a5; }
QLabel#errorLabel { color: #f87171; font-weight: 600; }
QLabel#title { font-size: 18pt; font-weight: 700; color: #ffffff; }
QLabel#subtitle { color: #8b93a5; font-size: 9pt; }
QLabel#bigPercent { font-size: 32pt; font-weight: 700; color: #22d3ee; }
QLabel#spinnerIcon { font-size: 28pt; font-weight: 700; color: #22d3ee; }
QLabel#statusBig { font-size: 13pt; font-weight: 700; color: #f8fafc; }
QLabel#stepActive {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #6366f1);
    color: white; font-weight: 700; border-radius: 8px; padding: 8px 10px;
}
QLabel#stepDone {
    background: #0f2a33; color: #2dd4bf; font-weight: 700;
    border: 1px solid #2dd4bf; border-radius: 8px; padding: 8px 10px;
}
QLabel#stepTodo {
    background: #1c2029; color: #8b93a5;
    border: 1px solid #262b36; border-radius: 8px; padding: 8px 10px;
}
QFrame#dropZone { background: #171a21; border: 2px dashed #22d3ee; border-radius: 12px; }
QFrame#appHeader { background: #171a21; border: none; border-bottom: 1px solid #2e3442; border-radius: 0; }
QFrame#stepperBar { background: #0e1015; border: none; border-bottom: 1px solid #262b36; border-radius: 0; }
QFrame#appFooter { background: #12161f; border: none; border-top: 1px solid #2e3442; border-radius: 0; }
QLabel#thumbnail {
    background: #0a0d12; border: 1px solid #262b36; border-radius: 12px;
    color: #8b93a5; padding: 12px;
}
QPushButton {
    background: #1c2029; border: 1px solid #2e3442; border-radius: 8px;
    padding: 8px 16px; min-height: 34px; color: #67e8f9;
}
QPushButton:hover { background: #232833; border-color: #22d3ee; }
QPushButton:focus { border: 1px solid #22d3ee; }
QPushButton:disabled { background: #171a21; border-color: #262b36; color: #5b6474; }
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #6366f1);
    border: 1px solid #0d9488; color: white;
    font-weight: 700; min-height: 40px;
}
QPushButton#primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14b8a6, stop:1 #818cf8);
    border-color: #14b8a6;
}
QPushButton#primary:disabled {
    background: #2a2f3a; border: 1px solid #262b36; color: #5b6474;
}
QComboBox, QLineEdit {
    background: #0a0d12; border: 1px solid #2e3442; border-radius: 8px;
    padding: 6px 10px; min-height: 36px; color: #f1f5f9;
    selection-background-color: #0e7490; selection-color: white;
}
QComboBox:focus, QLineEdit:focus { border: 1px solid #22d3ee; }
QComboBox QAbstractItemView {
    background: #171a21; color: #e6e9ef; border: 1px solid #2e3442;
    selection-background-color: #0e7490;
}
QRadioButton { color: #e6e9ef; spacing: 8px; padding: 6px 4px; }
QRadioButton:focus { color: #67e8f9; }
QRadioButton::indicator {
    width: 16px; height: 16px; border-radius: 9px;
    border: 2px solid #2e3442; background: #0a0d12;
}
QRadioButton::indicator:checked {
    border: 2px solid #22d3ee; background: #22d3ee;
}
QTableWidget {
    background: #171a21; border: 1px solid #262b36; border-radius: 12px;
    gridline-color: #262b36; alternate-background-color: #1c2029; color: #e6e9ef;
}
QTableWidget::item:selected { background: #0e7490; color: white; }
QHeaderView::section {
    background: #0a0d12; color: #aab2c0; font-weight: 600;
    border: none; border-bottom: 1px solid #262b36; padding: 8px;
}
QProgressBar {
    border: 1px solid #2e3442; border-radius: 10px; background: #0a0d12;
    text-align: center; min-height: 22px; color: #e6e9ef;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14b8a6, stop:1 #6366f1);
    border-radius: 9px;
}
QTextEdit#logBox {
    background: #05070a; color: #22d3ee; border: 1px solid #262b36;
    font-family: "Consolas", monospace; font-size: 9pt; border-radius: 10px;
}
QScrollBar:vertical { background: #0a0d12; width: 12px; border: none; }
QScrollBar::handle:vertical { background: #2e3442; border-radius: 6px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #22d3ee; }
"""

SPIN_FRAMES = ("◐", "◑", "◒", "◓")


class ModernDialog(QDialog):
    """Dialog notifikasi modern (pengganti QMessageBox), tema sama."""

    KINDS = {
        "success": ("✓", "#2dd4bf"),
        "warning": ("!", "#f59e0b"),
        "error": ("✕", "#ef4444"),
        "info": ("i", "#22d3ee"),
    }

    def __init__(self, parent, kind, title, message, secondary_text=None,
                 primary_text="OK"):
        super().__init__(parent)
        self.secondary_clicked = False
        symbol, color = self.KINDS.get(kind, self.KINDS["info"])
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedWidth(440)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: #171a21; border: 1px solid #2e3442; border-radius: 16px; }"
            "QLabel#dialogTitle { font-size: 14pt; font-weight: 700; color: #ffffff; }"
            "QLabel#dialogMsg { color: #aab2c0; font-size: 10pt; }"
            "QPushButton { background: #1c2029; border: 1px solid #2e3442;"
            " border-radius: 8px; padding: 8px 16px; min-height: 34px; color: #67e8f9; }"
            "QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            " stop:0 #0d9488, stop:1 #6366f1); border: 1px solid #0d9488;"
            " color: white; font-weight: 700; min-height: 40px; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(12)
        icon = QLabel(symbol)
        icon.setAlignment(Qt.AlignCenter)
        icon.setFixedSize(64, 64)
        icon.setStyleSheet(
            f"background: {color}; color: #0e1015; font-size: 28pt; font-weight: 700;"
            " border-radius: 32px;"
        )
        icon_wrap = QHBoxLayout()
        icon_wrap.addStretch()
        icon_wrap.addWidget(icon)
        icon_wrap.addStretch()
        layout.addLayout(icon_wrap)
        title_label = QLabel(title)
        title_label.setObjectName("dialogTitle")
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)
        msg_label = QLabel(message)
        msg_label.setObjectName("dialogMsg")
        msg_label.setAlignment(Qt.AlignCenter)
        msg_label.setWordWrap(True)
        layout.addWidget(msg_label)
        btn_row = QHBoxLayout()
        if secondary_text:
            btn_secondary = QPushButton(secondary_text)
            btn_secondary.clicked.connect(self._on_secondary)
            btn_row.addWidget(btn_secondary, stretch=1)
        btn_ok = QPushButton(primary_text)
        btn_ok.setObjectName("primary")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok, stretch=1)
        layout.addLayout(btn_row)
        outer.addWidget(card)

    def _on_secondary(self):
        self.secondary_clicked = True
        self.accept()


def show_dialog(parent, kind, title, message, secondary_text=None,
                primary_text="OK"):
    """Tampilkan ModernDialog. Return True kalau tombol secondary ditekan."""
    dialog = ModernDialog(parent, kind, title, message, secondary_text,
                          primary_text=primary_text)
    dialog.exec()
    return dialog.secondary_clicked


def _combo(items, current=None, width=None):
    box = QComboBox()
    for label, value in items:
        box.addItem(str(label), value)
    if current is not None:
        for i in range(box.count()):
            if box.itemData(i) == current:
                box.setCurrentIndex(i)
                break
    if width:
        box.setFixedWidth(width)
    return box


def _crossfade_label(value) -> str:
    return f"{float(value):g}".replace(".", ",") + " detik"


class MainWindow(QMainWindow):
    STEPS = ["1. Pilih Video", "2. Pengaturan Loop", "3. Audio",
             "4. Lokasi Simpan", "5. Proses"]

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"LoopStudio v{__version__}")
        self.resize(1080, 720)
        self.setMinimumSize(960, 560)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)

        self.video_path: Path | None = None
        self.video_info: dict = {}
        self.single_audio_path: Path | None = None
        self.single_audio_info: dict = {}
        # Playlist: list dict {"path": str, "duration": float, "name": str}
        self.playlist: list[dict] = []
        self.worker: ExportWorker | None = None
        self.result_path: str = ""
        self.current_page = 0
        self._thumbnail_path: Path | None = None
        self._output_name_edited = False
        self._export_start = 0.0
        self._spin_timer = QTimer(self)
        self._spin_timer.timeout.connect(self._tick_spinner)
        self._spin_frame = 0
        self._spin_dots = 0

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("appHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 12, 16, 12)
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        title = QLabel("LoopStudio")
        title.setObjectName("title")
        title_box.addWidget(title)
        subtitle = QLabel(
            "Video pendek jadi loop panjang dengan crossfade halus"
            f"  •  v{__version__}"
        )
        subtitle.setObjectName("subtitle")
        title_box.addWidget(subtitle)
        header_layout.addLayout(title_box, stretch=1)
        layout.addWidget(header)

        stepper_bar = QFrame()
        stepper_bar.setObjectName("stepperBar")
        stepper_layout = QHBoxLayout(stepper_bar)
        stepper_layout.setContentsMargins(16, 10, 16, 10)
        stepper_layout.setSpacing(6)
        self.step_labels: list[QLabel] = []
        for i, name in enumerate(self.STEPS):
            lab = QLabel(name)
            lab.setObjectName("stepTodo")
            lab.setAlignment(Qt.AlignCenter)
            self.step_labels.append(lab)
            stepper_layout.addWidget(lab, stretch=1)
            if i < len(self.STEPS) - 1:
                arrow = QLabel("›")
                arrow.setObjectName("muted")
                stepper_layout.addWidget(arrow)
        layout.addWidget(stepper_bar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 14)
        body_layout.setSpacing(12)
        self.stack = QStackedWidget()
        self.stack.setObjectName("wizardStack")
        self.stack.addWidget(self._build_page1())
        self.stack.addWidget(self._build_page2())
        self.stack.addWidget(self._build_page3())
        self.stack.addWidget(self._build_page4())
        self.stack.addWidget(self._build_page5())
        body_layout.addWidget(self.stack, stretch=1)
        layout.addWidget(body, stretch=1)

        footer = QFrame()
        footer.setObjectName("appFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 12, 16, 12)
        self.btn_back = QPushButton("‹  Kembali")
        self.btn_back.clicked.connect(self._go_back)
        self.btn_next = QPushButton("Lanjut  ›")
        self.btn_next.setObjectName("primary")
        self.btn_next.clicked.connect(self._go_next)
        footer_layout.addWidget(self.btn_back)
        footer_layout.addStretch()
        footer_layout.addWidget(self.btn_next)
        layout.addWidget(footer)

        self._connect_refresh_signals()
        self._refresh_all()
        self._go_to_page(0)

    # ---------- Halaman 1: Pilih Video ----------
    def _build_page1(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        drop = QFrame()
        drop.setObjectName("dropZone")
        drop.setMinimumHeight(140)
        drop_layout = QVBoxLayout(drop)
        drop_layout.setContentsMargins(20, 18, 20, 18)
        drop_layout.setSpacing(8)
        drop_hint = QLabel("Seret file video ke sini")
        drop_hint.setStyleSheet(
            "font-size: 14pt; font-weight: 700; color: #f8fafc;")
        drop_hint.setAlignment(Qt.AlignCenter)
        drop_sub = QLabel(
            "MP4, MKV, MOV, WEBM, AVI  •  video pendek ini yang akan "
            "di-loop jadi video panjang")
        drop_sub.setObjectName("muted")
        drop_sub.setAlignment(Qt.AlignCenter)
        drop_sub.setWordWrap(True)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_pick_video = QPushButton("Pilih Video...")
        self.btn_pick_video.setObjectName("primary")
        self.btn_pick_video.setFixedWidth(220)
        self.btn_pick_video.clicked.connect(self.pick_video)
        btn_row.addWidget(self.btn_pick_video)
        btn_row.addStretch()
        drop_layout.addWidget(drop_hint)
        drop_layout.addWidget(drop_sub)
        drop_layout.addLayout(btn_row)
        layout.addWidget(drop)

        # Dua kolom seimbang: kiri info video, kanan thumbnail.
        self.page1_columns = QWidget()
        columns = QHBoxLayout(self.page1_columns)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(16)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(12)
        left_layout.addStretch()
        self.meta_box = QGroupBox("Info video")
        # Satu QFormLayout supaya semua nilai sejajar dalam satu kolom.
        meta_layout = QFormLayout(self.meta_box)
        meta_layout.setContentsMargins(12, 8, 12, 12)
        meta_layout.setHorizontalSpacing(10)
        meta_layout.setVerticalSpacing(6)
        self.meta_box.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.meta_values: dict[str, QLabel] = {}
        fields = [
            ("Nama file", "name"), ("Durasi", "duration"),
            ("Resolusi", "resolution"), ("FPS", "fps"),
            ("Codec", "codec"), ("Audio bawaan", "audio"),
        ]
        for label, key in fields:
            val = QLabel("-")
            val.setStyleSheet("font-weight: 600; color: #f8fafc;")
            val.setWordWrap(True)
            meta_layout.addRow(f"{label}:", val)
            self.meta_values[key] = val
        left_layout.addWidget(self.meta_box)
        hint = QLabel(
            "Video yang cocok: suasana hujan, api, alam, atau gerakan "
            "pelan. Gerakan cepat akan terlihat berbayang saat crossfade.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        left_layout.addWidget(hint)
        left_layout.addStretch()
        columns.addWidget(left, stretch=1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)
        thumb_title = QLabel("Frame pertama")
        thumb_title.setStyleSheet("font-weight: 600; color: #f8fafc;")
        right_layout.addWidget(thumb_title)
        self.thumbnail_label = QLabel(
            "Belum ada video dipilih.\nThumbnail frame pertama akan "
            "tampil di sini.")
        self.thumbnail_label.setObjectName("thumbnail")
        self.thumbnail_label.setAlignment(Qt.AlignCenter)
        self.thumbnail_label.setWordWrap(True)
        self.thumbnail_label.setMinimumSize(420, 240)
        right_layout.addWidget(self.thumbnail_label, stretch=1)
        columns.addWidget(right, stretch=1)

        layout.addWidget(self.page1_columns, stretch=1)
        return page

    def pick_video(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Pilih video", "", VIDEO_FILTER)
        if path:
            self.set_video_file(Path(path))

    def set_video_file(self, path, info=None):
        """Pilih video sumber. info bisa diisi tes supaya tanpa ffprobe."""
        path = Path(path)
        if info is None:
            if not path.exists():
                self._show_dialog("warning", "File tidak ada", str(path))
                return False
            try:
                info = probe_video(str(path)) or {}
            except Exception as exc:  # noqa: BLE001 - tampilkan ke user
                self._show_dialog(
                    "error", "Video tidak bisa dibaca",
                    f"File ini tidak bisa dibaca sebagai video:\n{path}\n\n{exc}")
                return False
        self.video_path = path
        self.video_info = dict(info)
        self._update_meta()
        self._update_thumbnail()
        if not self._output_name_edited:
            self.output_name_edit.setText(self._default_output_name(path))
        self._refresh_all()
        self._log(f"Dibuka video: {path}")
        return True

    def _default_output_name(self, path: Path) -> str:
        try:
            name = str(default_output_name(str(path)))
        except Exception:  # noqa: BLE001 - fallback nama sederhana
            name = f"{path.stem}_loop.mp4"
        return Path(name).name

    def _update_meta(self):
        info = self.video_info or {}
        width = info.get("width")
        height = info.get("height")
        fps = info.get("fps")
        values = {
            "name": self.video_path.name if self.video_path else "-",
            "duration": (format_time(info["duration"])
                         if info.get("duration") else "-"),
            "resolution": (f"{width}x{height}" if width and height else "-"),
            "fps": (f"{float(fps):g}".replace(".", ",") if fps else "-"),
            "codec": str(info.get("codec") or "-"),
            "audio": "Ada" if info.get("has_audio") else "Tidak ada",
        }
        for key, text in values.items():
            self.meta_values[key].setText(text)

    def _update_thumbnail(self):
        if not self.video_path:
            self.thumbnail_label.setPixmap(QPixmap())
            self.thumbnail_label.setText(
                "Belum ada video dipilih.\nThumbnail frame pertama akan "
                "tampil di sini.")
            return
        pixmap = QPixmap()
        try:
            handle = tempfile.NamedTemporaryFile(
                prefix="loopstudio_thumb_", suffix=".jpg", delete=False)
            handle.close()
            dest = Path(handle.name)
            if extract_thumbnail(str(self.video_path), str(dest)):
                pixmap = QPixmap(str(dest))
                self._thumbnail_path = dest
            else:
                dest.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001 - thumbnail gagal, placeholder saja
            pixmap = QPixmap()
        if pixmap.isNull():
            self.thumbnail_label.setPixmap(QPixmap())
            self.thumbnail_label.setText(
                "Thumbnail tidak bisa dibuat dari video ini.\n"
                "Video tetap bisa di-loop, lanjut saja ke langkah berikutnya.")
            return
        scaled = pixmap.scaled(
            520, 320, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.thumbnail_label.setText("")
        self.thumbnail_label.setPixmap(scaled)

    # ---------- Halaman 2: Pengaturan Loop ----------
    def _build_page2(self):
        page = QWidget()
        columns = QHBoxLayout(page)
        columns.setSpacing(16)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(12)
        left_layout.addStretch()
        box = QGroupBox("Pengaturan loop")
        form = QFormLayout(box)
        form.setContentsMargins(12, 8, 12, 12)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(12)
        self.crossfade_combo = _combo(
            [(_crossfade_label(v), float(v)) for v in CROSSFADE_PRESETS],
            current=1.0)
        self.crossfade_combo.setObjectName("crossfadeCombo")
        form.addRow("Crossfade sambungan:", self.crossfade_combo)
        self.target_combo = _combo(
            [(label, seconds) for label, seconds in TARGET_PRESETS],
            current=3600)
        self.target_combo.setObjectName("targetCombo")
        form.addRow("Durasi target:", self.target_combo)
        # Default Full HD: sumber user selalu 720p, output maunya FHD.
        self.resolution_combo = _combo(
            [(label, value) for label, value in RESOLUTION_PRESETS],
            current="1080p")
        self.resolution_combo.setObjectName("resolutionCombo")
        form.addRow("Resolusi output:", self.resolution_combo)
        self.quality_combo = _combo(
            [(label, value) for label, value in QUALITY_PRESETS],
            current="cepat")
        self.quality_combo.setObjectName("qualityCombo")
        form.addRow("Kualitas export:", self.quality_combo)
        left_layout.addWidget(box)
        self.crossfade_error_label = QLabel("")
        self.crossfade_error_label.setObjectName("errorLabel")
        self.crossfade_error_label.setWordWrap(True)
        self.crossfade_error_label.setVisible(False)
        left_layout.addWidget(self.crossfade_error_label)
        left_layout.addStretch()
        columns.addWidget(left, stretch=1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        right_layout.addStretch()
        info_box = QGroupBox("Hasil hitungan loop")
        info_layout = QVBoxLayout(info_box)
        info_layout.setContentsMargins(12, 8, 12, 12)
        self.loop_info_label = QLabel("-")
        self.loop_info_label.setWordWrap(True)
        info_layout.addWidget(self.loop_info_label)
        right_layout.addWidget(info_box)
        note = QLabel(
            "Crossfade membuat akhir video menyatu halus ke awalnya. "
            "Selama crossfade, gambar awal dan akhir terlihat bersamaan "
            "(berbayang). Itu normal untuk video suasana, tapi kurang "
            "cocok untuk gerakan cepat.\n\n"
            "Unit loop dibuat sekali, lalu diduplikat tanpa render ulang. "
            "Export video berjam-jam tetap cepat dan ringan.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        right_layout.addWidget(note)
        right_layout.addStretch()
        columns.addWidget(right, stretch=1)
        return page

    # ---------- Halaman 3: Audio ----------
    def _build_page3(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)

        box = QGroupBox("Audio hasil")
        box_layout = QVBoxLayout(box)
        box_layout.setSpacing(8)
        self.audio_none_radio = QRadioButton("Tanpa audio")
        self.audio_single_radio = QRadioButton("Satu file di-loop")
        self.audio_playlist_radio = QRadioButton("Playlist")
        self.audio_none_radio.setChecked(True)
        self.audio_group = QButtonGroup(self)
        for radio in (self.audio_none_radio, self.audio_single_radio,
                      self.audio_playlist_radio):
            self.audio_group.addButton(radio)
            box_layout.addWidget(radio)
        layout.addWidget(box)

        self.audio_stack = QStackedWidget()
        self.audio_stack.addWidget(self._build_audio_none_panel())
        self.audio_stack.addWidget(self._build_audio_single_panel())
        self.audio_stack.addWidget(self._build_audio_playlist_panel())
        layout.addWidget(self.audio_stack, stretch=1)

        self.audio_error_label = QLabel("")
        self.audio_error_label.setObjectName("errorLabel")
        self.audio_error_label.setWordWrap(True)
        self.audio_error_label.setVisible(False)
        layout.addWidget(self.audio_error_label)
        return page

    def _build_audio_none_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel(
            "Video hasil tidak bersuara. Cocok kalau musik akan "
            "ditambahkan sendiri nanti, atau video memang untuk latar "
            "tanpa suara.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        return panel

    def _build_audio_single_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        row = QHBoxLayout()
        self.btn_pick_single_audio = QPushButton("Pilih File Audio...")
        self.btn_pick_single_audio.setObjectName("primary")
        self.btn_pick_single_audio.setFixedWidth(220)
        self.btn_pick_single_audio.clicked.connect(self.pick_single_audio)
        row.addWidget(self.btn_pick_single_audio)
        row.addStretch()
        layout.addLayout(row)
        self.single_audio_label = QLabel("Belum ada file audio dipilih.")
        self.single_audio_label.setObjectName("muted")
        self.single_audio_label.setWordWrap(True)
        layout.addWidget(self.single_audio_label)
        note = QLabel(
            "File ini diulang terus sampai durasi target tercapai. "
            "Kalau durasi target mengikuti audio, hasil sepanjang "
            "file ini satu putaran.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        return panel

    def _build_audio_playlist_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        top = QHBoxLayout()
        self.btn_add_playlist = QPushButton("Tambah Audio...")
        self.btn_add_playlist.setObjectName("primary")
        self.btn_add_playlist.setFixedWidth(200)
        self.btn_add_playlist.clicked.connect(lambda: self.add_playlist_files())
        top.addWidget(self.btn_add_playlist)
        top.addSpacing(12)
        top.addWidget(QLabel("Urutan putar:"))
        self.order_combo = _combo(
            [("Urut, sesuai daftar", "urut"), ("Acak", "acak")],
            current="urut", width=220)
        self.order_combo.setObjectName("orderCombo")
        top.addWidget(self.order_combo)
        top.addStretch()
        layout.addLayout(top)

        self.playlist_table = QTableWidget(0, 3)
        self.playlist_table.setHorizontalHeaderLabels(
            ["No", "Nama File", "Durasi"])
        self.playlist_table.setAlternatingRowColors(True)
        self.playlist_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.playlist_table.verticalHeader().setVisible(False)
        self.playlist_table.verticalHeader().setDefaultSectionSize(36)
        header = self.playlist_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        self.playlist_table.setColumnWidth(0, 56)
        self.playlist_table.setColumnWidth(2, 120)
        layout.addWidget(self.playlist_table, stretch=1)

        btns = QHBoxLayout()
        self.btn_playlist_up = QPushButton("Naik")
        self.btn_playlist_up.clicked.connect(lambda: self._move_playlist(-1))
        self.btn_playlist_down = QPushButton("Turun")
        self.btn_playlist_down.clicked.connect(lambda: self._move_playlist(1))
        self.btn_playlist_delete = QPushButton("Hapus")
        self.btn_playlist_delete.clicked.connect(self._delete_playlist)
        for btn in (self.btn_playlist_up, self.btn_playlist_down,
                    self.btn_playlist_delete):
            btns.addWidget(btn)
        btns.addStretch()
        self.playlist_total_label = QLabel(
            "Belum ada file. Klik \"Tambah Audio...\"")
        self.playlist_total_label.setObjectName("muted")
        btns.addWidget(self.playlist_total_label)
        layout.addLayout(btns)
        return panel

    def pick_single_audio(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Pilih file audio", "", AUDIO_FILTER)
        if path:
            self.set_single_audio(Path(path))

    def set_single_audio(self, path, info=None):
        path = Path(path)
        if info is None:
            try:
                info = probe_audio(str(path)) or {}
            except Exception as exc:  # noqa: BLE001 - tampilkan ke user
                self._show_dialog(
                    "error", "Audio tidak bisa dibaca",
                    f"File ini tidak bisa dibaca sebagai audio:\n{path}\n\n{exc}")
                return False
        if not info.get("duration"):
            self._show_dialog(
                "error", "Audio tidak bisa dibaca",
                f"Durasi file ini tidak terbaca:\n{path}")
            return False
        self.single_audio_path = path
        self.single_audio_info = dict(info)
        self.single_audio_label.setText(
            f"{path.name}  •  durasi {format_time(info['duration'])}")
        self._refresh_all()
        return True

    def add_playlist_files(self, paths=None):
        if paths is None:
            files, _ = QFileDialog.getOpenFileNames(
                self, "Pilih file audio", "", AUDIO_FILTER)
            paths = [Path(f) for f in files]
        added = 0
        for path in paths:
            path = Path(path)
            try:
                info = probe_audio(str(path)) or {}
            except Exception as exc:  # noqa: BLE001 - file rusak, lewati
                self._show_dialog(
                    "warning", "Gagal membaca audio",
                    f"File ini dilewati karena tidak bisa dibaca:\n{path}\n\n{exc}")
                continue
            if not info.get("duration"):
                self._show_dialog(
                    "warning", "Gagal membaca audio",
                    f"File ini dilewati karena durasinya tidak terbaca:\n{path}")
                continue
            self.playlist.append({
                "path": str(path),
                "duration": float(info["duration"]),
                "name": path.name,
            })
            added += 1
        if added:
            self._fill_playlist_table()
            self._refresh_all()
            self._log(f"Ditambah {added} file audio (total {len(self.playlist)}).")
        return added

    def _fill_playlist_table(self):
        self.playlist_table.blockSignals(True)
        self.playlist_table.setRowCount(len(self.playlist))
        for i, track in enumerate(self.playlist):
            self.playlist_table.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            self.playlist_table.setItem(
                i, 1,
                QTableWidgetItem(track.get("name") or Path(track["path"]).name))
            self.playlist_table.setItem(
                i, 2, QTableWidgetItem(format_time(track.get("duration", 0.0))))
        self.playlist_table.blockSignals(False)

    def _selected_playlist_row(self) -> int:
        row = self.playlist_table.currentRow()
        if row < 0:
            self._show_dialog(
                "warning", "Belum ada baris dipilih",
                "Klik dulu baris file audionya.")
        return row

    def _move_playlist(self, delta: int):
        row = self._selected_playlist_row()
        if row < 0:
            return
        target = row + delta
        if target < 0 or target >= len(self.playlist):
            return
        self.playlist[row], self.playlist[target] = (
            self.playlist[target], self.playlist[row])
        self._fill_playlist_table()
        self.playlist_table.selectRow(target)
        self._refresh_all()

    def _delete_playlist(self):
        row = self._selected_playlist_row()
        if row < 0:
            return
        del self.playlist[row]
        self._fill_playlist_table()
        self._refresh_all()

    # ---------- Halaman 4: Lokasi Simpan ----------
    def _build_page4(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)
        # Dua kolom: kiri lokasi simpan, kanan ringkasan. Ditumpuk
        # vertikal membuat ringkasan 8 baris tidak muat dan teksnya
        # bertumpuk di window 720p.
        columns = QHBoxLayout()
        columns.setSpacing(16)

        box = QGroupBox("Lokasi penyimpanan")
        box_layout = QVBoxLayout(box)
        box_layout.setSpacing(12)
        box_layout.addWidget(QLabel("Folder output:"))
        out_row = QHBoxLayout()
        # Default sengaja kosong: user yang pilih sendiri foldernya,
        # supaya tidak lupa hasil export tersimpan di mana.
        self.output_edit = QLineEdit()
        self.output_edit.setObjectName("outputFolderEdit")
        self.output_edit.setPlaceholderText(
            "Belum dipilih, klik Pilih... untuk memilih folder")
        self.output_edit.setMinimumHeight(44)
        out_row.addWidget(self.output_edit, stretch=1)
        btn_out = QPushButton("Pilih...")
        btn_out.setFixedWidth(90)
        btn_out.clicked.connect(self.pick_output_dir)
        out_row.addWidget(btn_out)
        box_layout.addLayout(out_row)
        box_layout.addWidget(QLabel("Nama file hasil:"))
        self.output_name_edit = QLineEdit()
        self.output_name_edit.setObjectName("outputNameEdit")
        self.output_name_edit.setPlaceholderText(
            "Nama file terisi otomatis setelah video dipilih")
        self.output_name_edit.setMinimumHeight(44)
        box_layout.addWidget(self.output_name_edit)
        name_hint = QLabel(
            "Nama file boleh diubah. Akhiran .mp4 ditambahkan "
            "otomatis kalau belum ada.")
        name_hint.setObjectName("muted")
        name_hint.setWordWrap(True)
        box_layout.addWidget(name_hint)
        box_layout.addStretch()
        columns.addWidget(box, stretch=1)

        self.summary_box = QGroupBox("Ringkasan")
        summary_layout = QFormLayout(self.summary_box)
        summary_layout.setContentsMargins(12, 8, 12, 12)
        summary_layout.setHorizontalSpacing(12)
        summary_layout.setVerticalSpacing(8)
        self.summary_values: dict[str, QLabel] = {}
        fields = [
            ("Video sumber", "source"), ("Crossfade", "crossfade"),
            ("Durasi target", "target"), ("Jumlah loop", "loops"),
            ("Resolusi", "resolution"), ("Kualitas", "quality"),
            ("Audio", "audio"), ("Perkiraan ukuran", "size"),
        ]
        for label, key in fields:
            val = QLabel("-")
            val.setStyleSheet("font-weight: 600; color: #f8fafc;")
            val.setWordWrap(True)
            val.setMinimumHeight(20)
            summary_layout.addRow(f"{label}:", val)
            self.summary_values[key] = val
        columns.addWidget(self.summary_box, stretch=1)
        layout.addLayout(columns, stretch=1)

        self.summary_error_label = QLabel("")
        self.summary_error_label.setObjectName("errorLabel")
        self.summary_error_label.setWordWrap(True)
        self.summary_error_label.setVisible(False)
        layout.addWidget(self.summary_error_label)

        self.btn_start_export = QPushButton("Mulai Export")
        self.btn_start_export.setObjectName("primary")
        self.btn_start_export.setMinimumHeight(48)
        self.btn_start_export.clicked.connect(self.start_export)
        layout.addWidget(self.btn_start_export)
        return page

    def pick_output_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Pilih folder output")
        if path:
            self.output_edit.setText(path)
            self._refresh_all()

    # ---------- Halaman 5: Proses ----------
    def _build_page5(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setSpacing(14)

        left_box = QGroupBox("Export")
        left_layout = QVBoxLayout(left_box)
        left_layout.setSpacing(12)
        self.status_big = QLabel("Siap export video loop")
        self.status_big.setObjectName("statusBig")
        self.status_big.setAlignment(Qt.AlignCenter)
        self.status_big.setWordWrap(True)
        left_layout.addWidget(self.status_big)
        self.stage_label = QLabel("")
        self.stage_label.setObjectName("muted")
        self.stage_label.setAlignment(Qt.AlignCenter)
        self.stage_label.setWordWrap(True)
        left_layout.addWidget(self.stage_label)

        percent_row = QHBoxLayout()
        percent_row.setSpacing(12)
        percent_row.addStretch()
        self.spinner_icon = QLabel("")
        self.spinner_icon.setObjectName("spinnerIcon")
        self.spinner_icon.setAlignment(Qt.AlignCenter)
        self.spinner_icon.setFixedSize(40, 56)
        self.spinner_icon.setVisible(False)
        percent_row.addWidget(self.spinner_icon)
        self.percent_label = QLabel("")
        self.percent_label.setObjectName("bigPercent")
        self.percent_label.setAlignment(Qt.AlignCenter)
        self.percent_label.setVisible(False)
        percent_row.addWidget(self.percent_label)
        percent_row.addStretch()
        left_layout.addLayout(percent_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("progressBar")
        self.progress_bar.setFixedHeight(22)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        left_layout.addWidget(self.progress_bar)

        self.result_label = QLabel("")
        self.result_label.setObjectName("muted")
        self.result_label.setAlignment(Qt.AlignCenter)
        self.result_label.setWordWrap(True)
        left_layout.addWidget(self.result_label)
        left_layout.addStretch()

        self.btn_cancel_export = QPushButton("Batalkan Export")
        self.btn_cancel_export.setMinimumHeight(40)
        self.btn_cancel_export.setEnabled(False)
        self.btn_cancel_export.clicked.connect(self._cancel_export)
        left_layout.addWidget(self.btn_cancel_export)

        self.btn_retry_export = QPushButton("Coba Lagi")
        self.btn_retry_export.setObjectName("primary")
        self.btn_retry_export.setVisible(False)
        self.btn_retry_export.clicked.connect(self.start_export)
        left_layout.addWidget(self.btn_retry_export)

        row = QHBoxLayout()
        self.btn_open_folder = QPushButton("Buka Folder Hasil")
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self._open_output_folder)
        self.btn_again = QPushButton("Buat Lagi")
        self.btn_again.clicked.connect(self._reset_wizard)
        row.addWidget(self.btn_open_folder, stretch=1)
        row.addWidget(self.btn_again, stretch=1)
        left_layout.addLayout(row)
        left_layout.addStretch()
        layout.addWidget(left_box, stretch=3)

        right_box = QGroupBox("Log")
        right_layout = QVBoxLayout(right_box)
        self.log_box = QTextEdit()
        self.log_box.setObjectName("logBox")
        self.log_box.setReadOnly(True)
        right_layout.addWidget(self.log_box, stretch=1)
        layout.addWidget(right_box, stretch=2)
        return page

    # ---------- State dan hitungan ----------
    def audio_mode(self) -> str:
        if self.audio_single_radio.isChecked():
            return "single"
        if self.audio_playlist_radio.isChecked():
            return "playlist"
        return "none"

    def audio_files(self) -> list[str]:
        mode = self.audio_mode()
        if mode == "single" and self.single_audio_path:
            return [str(self.single_audio_path)]
        if mode == "playlist":
            return [str(track["path"]) for track in self.playlist]
        return []

    def audio_total_seconds(self) -> float:
        mode = self.audio_mode()
        if mode == "single":
            return float(self.single_audio_info.get("duration") or 0.0)
        if mode == "playlist":
            return float(sum(t.get("duration", 0.0) for t in self.playlist))
        return 0.0

    def crossfade_seconds(self) -> float:
        return float(self.crossfade_combo.currentData())

    def target_preset_seconds(self):
        return self.target_combo.currentData()

    def target_seconds(self):
        """Durasi target final dalam detik, atau None bila belum bisa."""
        try:
            resolved = resolve_target_seconds(
                self.target_preset_seconds(), self.audio_mode(),
                self.audio_total_seconds())
        except Exception:  # noqa: BLE001 - tampilkan belum diketahui
            return None
        if resolved is None or float(resolved) <= 0:
            return None
        return float(resolved)

    def crossfade_error(self) -> str | None:
        duration = (self.video_info or {}).get("duration")
        if not self.video_path or not duration:
            return None
        try:
            return validate_crossfade(
                float(duration), self.crossfade_seconds())
        except Exception as exc:  # noqa: BLE001
            return str(exc)

    def audio_error(self) -> str | None:
        mode = self.audio_mode()
        if self.target_preset_seconds() is None and not self.audio_files():
            return (
                "Durasi target mengikuti audio, tapi audio belum dipilih. "
                "Pilih satu file atau playlist di halaman ini, atau ubah "
                "durasi target di halaman 2.")
        if mode == "single" and not self.single_audio_path:
            return "Pilih satu file audio dulu, atau ganti pilihan audio."
        if mode == "playlist" and not self.playlist:
            return "Tambah minimal satu file audio ke playlist dulu."
        return None

    def _unit_seconds(self):
        duration = (self.video_info or {}).get("duration")
        if not duration or self.crossfade_error():
            return None
        try:
            return float(unit_duration(float(duration),
                                       self.crossfade_seconds()))
        except Exception:  # noqa: BLE001
            return None

    def _loop_count(self):
        unit = self._unit_seconds()
        target = self.target_seconds()
        if not unit or not target:
            return None
        try:
            return int(loop_count(target, unit))
        except Exception:  # noqa: BLE001
            return None

    def _output_dimensions(self):
        resolution = self.resolution_combo.currentData()
        if resolution == "720p":
            return 1280, 720
        if resolution == "1080p":
            return 1920, 1080
        width = (self.video_info or {}).get("width")
        height = (self.video_info or {}).get("height")
        if width and height:
            return int(width), int(height)
        return None, None

    def _estimated_bytes(self):
        target = self.target_seconds()
        width, height = self._output_dimensions()
        if not target or not width or not height:
            return None
        try:
            return int(estimate_output_bytes(
                target, width, height,
                self.quality_combo.currentData(),
                bool(self.audio_files())))
        except Exception:  # noqa: BLE001
            return None

    # ---------- Refresh tampilan ----------
    def _connect_refresh_signals(self):
        for combo in (self.crossfade_combo, self.target_combo,
                      self.resolution_combo, self.quality_combo,
                      self.order_combo):
            combo.currentIndexChanged.connect(lambda _i: self._refresh_all())
        for radio in (self.audio_none_radio, self.audio_single_radio,
                      self.audio_playlist_radio):
            radio.toggled.connect(lambda _checked: self._refresh_all())
        self.output_edit.textChanged.connect(lambda _t: self._refresh_all())
        self.output_name_edit.textChanged.connect(
            lambda _t: self._refresh_all())
        self.output_name_edit.textEdited.connect(
            lambda _t: setattr(self, "_output_name_edited", True))

    def _refresh_all(self):
        self._refresh_loop_info()
        self._refresh_audio_panel()
        self._refresh_summary()
        self._refresh_nav()

    def _refresh_loop_info(self):
        error = self.crossfade_error()
        self.crossfade_error_label.setText(error or "")
        self.crossfade_error_label.setVisible(bool(error))
        duration = (self.video_info or {}).get("duration")
        if not self.video_path or not duration:
            self.loop_info_label.setText(
                "Pilih video di halaman 1 dulu. Durasi unit loop dan "
                "perkiraan jumlah loop akan tampil di sini.")
            return
        if error:
            self.loop_info_label.setText(
                f"Durasi video sumber: {format_time(duration)}.\n"
                "Perbaiki crossfade dulu supaya unit loop bisa dihitung.")
            return
        unit = self._unit_seconds()
        lines = [
            f"Durasi video sumber: {format_time(duration)}",
            f"Crossfade: {_crossfade_label(self.crossfade_seconds())}",
            f"Durasi satu unit loop: {format_time(unit)}" if unit else
            "Durasi satu unit loop: -",
        ]
        loops = self._loop_count()
        target = self.target_seconds()
        if loops is not None and target:
            lines.append(
                f"Perkiraan jumlah loop: {loops}x untuk hasil "
                f"{format_time(target)}")
        elif self.target_preset_seconds() is None:
            lines.append(
                "Jumlah loop mengikuti total durasi audio yang dipilih "
                "di halaman 3.")
        self.loop_info_label.setText("\n".join(lines))

    def _refresh_audio_panel(self):
        index = {"none": 0, "single": 1, "playlist": 2}[self.audio_mode()]
        self.audio_stack.setCurrentIndex(index)
        if self.playlist:
            self.playlist_total_label.setText(
                f"Total: {len(self.playlist)} file • "
                f"{format_time(self.audio_total_seconds())}")
        else:
            self.playlist_total_label.setText(
                "Belum ada file. Klik \"Tambah Audio...\"")
        error = self.audio_error()
        self.audio_error_label.setText(error or "")
        self.audio_error_label.setVisible(bool(error))

    def _refresh_summary(self):
        target = self.target_seconds()
        loops = self._loop_count()
        estimated = self._estimated_bytes()
        mode = self.audio_mode()
        if mode == "single" and self.single_audio_path:
            audio_text = (
                f"Satu file di-loop: {self.single_audio_path.name} "
                f"({format_time(self.audio_total_seconds())})")
        elif mode == "playlist" and self.playlist:
            order = self.order_combo.currentText()
            audio_text = (
                f"Playlist {len(self.playlist)} file, {order.lower()}, "
                f"total {format_time(self.audio_total_seconds())}")
        elif mode == "none":
            audio_text = "Tanpa audio"
        else:
            audio_text = "Belum dipilih"
        values = {
            "source": self.video_path.name if self.video_path else "-",
            "crossfade": _crossfade_label(self.crossfade_seconds()),
            "target": format_time(target) if target else "Mengikuti audio",
            "loops": f"{loops}x" if loops is not None else "-",
            "resolution": self.resolution_combo.currentText(),
            "quality": self.quality_combo.currentText(),
            "audio": audio_text,
            "size": (f"{format_bytes_id(estimated)} (perkiraan kasar)"
                     if estimated else "- (perkiraan kasar)"),
        }
        for key, text in values.items():
            self.summary_values[key].setText(text)
        error = self._start_error()
        # Pesan folder kosong tidak perlu merah sejak halaman dibuka,
        # cukup tombol Mulai Export yang nonaktif. Error lain tampil.
        show = bool(error) and "Folder output" not in error
        self.summary_error_label.setText(error if show else "")
        self.summary_error_label.setVisible(show)
        self.btn_start_export.setEnabled(error is None)

    def _start_error(self) -> str | None:
        if not self.video_path:
            return "Pilih video dulu di halaman 1."
        error = self.crossfade_error()
        if error:
            return error
        error = self.audio_error()
        if error:
            return error
        if not self.target_seconds():
            return "Durasi target belum bisa ditentukan."
        if not self.output_edit.text().strip():
            return "Folder output belum dipilih."
        if not self.output_name_edit.text().strip():
            return "Nama file hasil belum diisi."
        return None

    def _refresh_nav(self):
        page = self.current_page
        running = self.worker is not None and self.worker.isRunning()
        self.btn_back.setEnabled(page > 0 and not running)
        self.btn_next.setVisible(page < 3)
        if page == 0:
            self.btn_next.setEnabled(bool(self.video_path))
        elif page == 1:
            self.btn_next.setEnabled(
                bool(self.video_path) and not self.crossfade_error())
        elif page == 2:
            self.btn_next.setEnabled(not self.audio_error())
        else:
            self.btn_next.setEnabled(False)

    # ---------- Navigasi wizard ----------
    def _go_to_page(self, index):
        self.current_page = index
        self.stack.setCurrentIndex(index)
        for i, lab in enumerate(self.step_labels):
            if i < index:
                lab.setObjectName("stepDone")
                lab.setText(f"✓ {self.STEPS[i]}")
            elif i == index:
                lab.setObjectName("stepActive")
                lab.setText(self.STEPS[i])
            else:
                lab.setObjectName("stepTodo")
                lab.setText(self.STEPS[i])
            lab.setStyleSheet("")
        if index == 4 and not (
                self.worker is not None and self.worker.isRunning()):
            self._set_process_idle()
        self._refresh_all()

    def _go_back(self):
        if self.current_page > 0:
            self._go_to_page(self.current_page - 1)

    def _go_next(self):
        if self.current_page == 0 and not self.video_path:
            self._show_dialog(
                "warning", "Belum ada video", "Pilih video dulu di halaman 1.")
            return
        if self.current_page == 1 and self.crossfade_error():
            self._show_dialog(
                "warning", "Crossfade tidak valid", self.crossfade_error())
            return
        if self.current_page == 2 and self.audio_error():
            self._show_dialog(
                "warning", "Audio belum lengkap", self.audio_error())
            return
        if self.current_page < 4:
            self._go_to_page(self.current_page + 1)

    def _set_process_idle(self):
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self.percent_label.setText("")
        self.percent_label.setVisible(False)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        self.btn_cancel_export.setEnabled(False)

    def _reset_wizard(self):
        if self.worker is not None and self.worker.isRunning():
            return
        self.video_path = None
        self.video_info = {}
        self.single_audio_path = None
        self.single_audio_info = {}
        self.playlist = []
        self.playlist_table.setRowCount(0)
        self.single_audio_label.setText("Belum ada file audio dipilih.")
        self.audio_none_radio.setChecked(True)
        self.output_edit.clear()
        self._output_name_edited = False
        self.output_name_edit.clear()
        self.result_path = ""
        self.result_label.setText("")
        self.stage_label.setText("")
        self.status_big.setText("Siap export video loop")
        self.btn_open_folder.setEnabled(False)
        self.btn_retry_export.setVisible(False)
        self._spin_timer.stop()
        self._set_process_idle()
        self._update_meta()
        self._update_thumbnail()
        self._go_to_page(0)

    def reset_for_test(self):
        """Kosongkan state pemicu dialog modal sebelum window ditutup.

        Dipakai tes GUI supaya closeEvent lewat jalur kosong dan tidak
        menggantung menunggu klik dialog di CI. Perilaku dialog untuk
        user tidak diubah.
        """
        worker = getattr(self, "worker", None)
        if worker is not None and worker.isRunning():
            worker.stop()
            worker.wait(5000)
        self.worker = None
        self.video_path = None
        self.video_info = {}
        self.single_audio_path = None
        self.single_audio_info = {}
        self.playlist = []

    # ---------- Tutup window ----------
    def _confirm_close(self, title, message, stay_text, close_text):
        return self._show_dialog(
            "warning", title, message,
            secondary_text=close_text, primary_text=stay_text)

    def closeEvent(self, event):
        worker = getattr(self, "worker", None)
        exporting = worker is not None and worker.isRunning()
        if exporting:
            if not self._confirm_close(
                    "Export sedang berjalan",
                    "Menutup aplikasi akan membatalkan export dan "
                    "menghentikan ffmpeg. Yakin mau menutup?",
                    "Lanjutkan Export", "Tutup dan Batalkan Export"):
                event.ignore()
                return
        elif (getattr(self, "video_path", None) is not None
              or getattr(self, "playlist", None)
              or getattr(self, "single_audio_path", None) is not None):
            if not self._confirm_close(
                    "Tutup LoopStudio?",
                    "Pengaturan yang belum diexport akan hilang.",
                    "Tetap di Aplikasi", "Tutup Aplikasi"):
                event.ignore()
                return
        try:
            self._spin_timer.stop()
        except Exception:  # noqa: BLE001
            pass
        if exporting:
            worker.stop()
            worker.wait(5000)
        event.accept()

    # ---------- Drag and drop ----------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not urls:
            return
        video_paths = []
        audio_paths = []
        for url in urls:
            path = Path(url.toLocalFile())
            if path.suffix.lower() in VIDEO_EXTS:
                video_paths.append(path)
            elif path.suffix.lower() in AUDIO_EXTS:
                audio_paths.append(path)
        if video_paths:
            self.set_video_file(video_paths[0])
        if audio_paths:
            self.audio_playlist_radio.setChecked(True)
            self.add_playlist_files(audio_paths)

    # ---------- Export ----------
    def _output_path(self) -> Path:
        name = Path(self.output_name_edit.text().strip()).name
        if not name.lower().endswith(".mp4"):
            name = f"{name}.mp4"
        return Path(self.output_edit.text().strip()) / name

    def start_export(self):
        if self.worker is not None and self.worker.isRunning():
            return
        error = self._start_error()
        if error:
            self._show_dialog("warning", "Belum bisa export", error)
            return
        output_path = self._output_path()
        settings = ExportSettings(
            source=str(self.video_path),
            output=str(output_path),
            crossfade=self.crossfade_seconds(),
            target_seconds=self.target_seconds(),
            resolution=self.resolution_combo.currentData(),
            quality=self.quality_combo.currentData(),
            audio_mode=self.audio_mode(),
            audio_files=self.audio_files(),
            audio_order=(self.order_combo.currentData()
                         if self.audio_mode() == "playlist" else "urut"),
        )
        self._go_to_page(4)
        self.log_box.clear()
        self.result_path = ""
        self.result_label.setText("")
        self.status_big.setText("Mengexport...")
        self.stage_label.setText("Menyiapkan export")
        self._spin_frame = 0
        self._spin_dots = 0
        self.spinner_icon.setText(SPIN_FRAMES[0])
        self.spinner_icon.setVisible(True)
        self._spin_timer.start(150)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        self.percent_label.setText("0%")
        self.percent_label.setVisible(True)
        self.btn_cancel_export.setEnabled(True)
        self.btn_open_folder.setEnabled(False)
        self.btn_retry_export.setVisible(False)
        self.btn_again.setEnabled(False)
        self._export_start = time.monotonic()
        self._log(
            f"Mengexport {self.video_path.name}: crossfade "
            f"{_crossfade_label(settings.crossfade)}, target "
            f"{format_time(settings.target_seconds)}, "
            f"{self.resolution_combo.currentText()}, "
            f"{self.quality_combo.currentText()}.")
        self._log(f"Hasil disimpan ke {output_path}")
        self.worker = ExportWorker(settings)
        self.worker.progress.connect(self._on_export_progress)
        self.worker.log.connect(self._log)
        self.worker.selesai.connect(self._on_export_done)
        self.worker.gagal.connect(self._on_export_failed)
        self.worker.dibatalkan.connect(self._on_export_cancelled)
        self.worker.finished.connect(self._refresh_nav)
        self.worker.start()
        self._refresh_nav()

    def _cancel_export(self):
        worker = getattr(self, "worker", None)
        if worker is None or not worker.isRunning():
            return
        self.btn_cancel_export.setEnabled(False)
        self.status_big.setText("Membatalkan...")
        self.stage_label.setText("Menghentikan ffmpeg")
        worker.stop()

    def _finish_process_ui(self):
        self._spin_timer.stop()
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self.btn_cancel_export.setEnabled(False)
        self.btn_again.setEnabled(True)
        self._refresh_nav()

    def _on_export_progress(self, pct, message):
        pct = max(0, min(100, int(pct)))
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(pct)
        self.percent_label.setVisible(True)
        self.percent_label.setText(f"{pct}%")
        if message:
            self.stage_label.setText(str(message))

    def _on_export_done(self, result):
        self._finish_process_ui()
        self.progress_bar.setValue(100)
        self.percent_label.setText("100%")
        self.result_path = str(result)
        self.status_big.setText("Selesai, video loop berhasil dibuat.")
        self.stage_label.setText("Export selesai")
        self.result_label.setText(f"Disimpan di:\n{result}")
        self.btn_open_folder.setEnabled(True)
        self.btn_retry_export.setVisible(False)
        self._log(f"Selesai. File berhasil dibuat: {result}")

    def _on_export_failed(self, message):
        self._finish_process_ui()
        self.status_big.setText("Export gagal")
        self.stage_label.setText("Ada masalah saat export")
        self.result_label.setText(str(message))
        self.btn_retry_export.setVisible(True)
        self._log(f"Gagal: {message}")

    def _on_export_cancelled(self):
        self._finish_process_ui()
        self.status_big.setText("Export dibatalkan")
        self.stage_label.setText("Dibatalkan oleh pengguna")
        self.result_label.setText(
            "Export dibatalkan. File hasil tidak dibuat.")
        self.btn_retry_export.setVisible(True)
        self._log("Export dibatalkan oleh pengguna.")

    def _open_output_folder(self):
        folder = ""
        if self.result_path:
            folder = str(Path(self.result_path).parent)
        elif self.output_edit.text().strip():
            folder = self.output_edit.text().strip()
        if folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # ---------- Helpers ----------
    def _show_dialog(self, kind, title, message, secondary_text=None,
                     primary_text="OK"):
        return show_dialog(self, kind, title, message, secondary_text,
                           primary_text=primary_text)

    def _log(self, text: str):
        self.log_box.append(str(text))

    def _tick_spinner(self):
        self._spin_dots = (self._spin_dots + 1) % 4
        self._spin_frame = (self._spin_frame + 1) % len(SPIN_FRAMES)
        self.spinner_icon.setText(SPIN_FRAMES[self._spin_frame])


def main():
    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
