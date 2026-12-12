"""Smoke test GUI LoopStudio: bangun MainWindow beneran, mode offscreen.

Pelajaran AudioSplitter: crash layout pernah lolos ke rilis karena GUI
tidak pernah dibangun di CI. Tes ini membangun MainWindow lengkap
(kelima halaman wizard) dan berjalan antar halaman dengan data contoh
yang di-set langsung, tanpa dialog file.

Di mesin tanpa PySide6 atau tanpa libEGL (misal VM Linux), tes
di-skip, bukan gagal. Di GitHub Actions (windows-latest) tes ini
jalan beneran dengan QT_QPA_PLATFORM=offscreen. Skip bukan permanen:
begitu PySide6 dan plugin platform tersedia, tes wajib jalan.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


def _qapp():
    # Skip hanya tes GUI bila PySide6 tidak tersedia di mesin ini;
    # tes source di bawah tetap jalan di mana pun.
    pytest.importorskip("PySide6", reason="PySide6 tidak tersedia")
    try:
        from PySide6.QtWidgets import QApplication
    except (ImportError, OSError) as exc:
        pytest.skip(f"PySide6 tidak bisa diimpor: {exc}")
    app = QApplication.instance()
    if app is None:
        try:
            app = QApplication(sys.argv)
        except (ImportError, OSError) as exc:
            pytest.skip(
                f"QApplication tidak bisa dibuat (libEGL/plugin platform "
                f"tidak tersedia): {exc}")
    return app


def _tutup_tanpa_dialog(win):
    """Reset state pemicu dialog modal, lalu tutup window.

    closeEvent menampilkan dialog konfirmasi kalau ada video/audio
    yang belum diexport atau export sedang jalan. Di CI tidak ada
    user yang mengklik, jadi window harus dibersihkan dulu supaya
    tes tidak menggantung. Perilaku dialog untuk user tidak diubah.
    """
    win.reset_for_test()
    assert win.video_path is None
    assert win.playlist == []
    assert win.single_audio_path is None
    win.close()


def test_main_window_terbangun_dan_semua_halaman_bisa_dibuka():
    _qapp()
    from PySide6.QtWidgets import QPushButton, QSpinBox

    from app import __version__
    from app.engine import CROSSFADE_PRESETS
    from app.gui import MainWindow

    win = MainWindow()
    try:
        win.show()
        assert "LoopStudio v0.1.0" in win.windowTitle()
        assert f"LoopStudio v{__version__}" in win.windowTitle()
        # Wizard 5 halaman.
        assert win.stack.count() == 5
        assert len(MainWindow.STEPS) == 5
        # Combo crossfade berisi semua preset (5 pilihan).
        assert win.crossfade_combo.count() == len(CROSSFADE_PRESETS) == 5
        labels = [win.crossfade_combo.itemText(i)
                  for i in range(win.crossfade_combo.count())]
        assert "0,5 detik" in labels
        # Tidak ada QSpinBox di seluruh window (semua angka preset).
        assert win.findChildren(QSpinBox) == []
        # Folder output default kosong, user pilih sendiri.
        assert win.output_edit.text() == ""
        # Tombol utama ada.
        button_labels = {b.text() for b in win.findChildren(QPushButton)}
        assert "Pilih Video..." in button_labels
        assert "Mulai Export" in button_labels
        assert "Batalkan Export" in button_labels
        assert "Buka Folder Hasil" in button_labels
        assert "Buat Lagi" in button_labels

        # Data contoh di-set langsung, tanpa dialog file dan tanpa
        # ffprobe (info diisi manual). Thumbnail gagal dibuat dari
        # file contoh, placeholder harus tampil, bukan crash.
        ok = win.set_video_file(
            Path("hujan.mp4"),
            info={"duration": 8.0, "width": 1280, "height": 720,
                  "fps": 30.0, "codec": "h264", "has_audio": False})
        assert ok
        assert win.meta_values["name"].text() == "hujan.mp4"
        assert "1280x720" in win.meta_values["resolution"].text()
        assert win.output_name_edit.text() != ""
        # Folder output tetap kosong walau nama file sudah terisi.
        assert win.output_edit.text() == ""

        # Playlist contoh + durasi target ikut audio.
        win.playlist = [
            {"path": "lagu1.mp3", "duration": 180.0, "name": "lagu1.mp3"},
            {"path": "lagu2.mp3", "duration": 240.0, "name": "lagu2.mp3"},
        ]
        win._fill_playlist_table()
        win.audio_playlist_radio.setChecked(True)
        last = win.target_combo.count() - 1
        assert win.target_combo.itemData(last) is None
        win.target_combo.setCurrentIndex(last)
        win._refresh_all()
        assert win.audio_error() is None
        assert win.target_seconds() == 420.0
        assert win.summary_values["target"].text() != "-"
        assert win.summary_values["audio"].text() != "-"

        # Jalan antar kelima halaman, pastikan tidak crash.
        for i in range(5):
            win._go_to_page(i)
            assert win.stack.currentIndex() == i
    finally:
        _tutup_tanpa_dialog(win)


def test_validasi_crossfade_dan_audio_memblokir_lanjut():
    _qapp()
    from app.gui import MainWindow

    win = MainWindow()
    try:
        win.show()
        # Video 4 detik dengan crossfade 3 detik tidak valid
        # (durasi harus lebih dari dua kali crossfade).
        win.set_video_file(
            Path("pendek.mp4"),
            info={"duration": 4.0, "width": 640, "height": 360,
                  "fps": 30.0, "codec": "h264", "has_audio": False})
        idx = win.crossfade_combo.findData(3.0)
        assert idx >= 0
        win.crossfade_combo.setCurrentIndex(idx)
        win._go_to_page(1)
        assert win.crossfade_error()
        assert win.crossfade_error_label.isVisible()
        assert win.crossfade_error_label.text() != ""
        assert not win.btn_next.isEnabled()

        # Crossfade valid lagi, tombol Lanjut aktif kembali.
        win.crossfade_combo.setCurrentIndex(
            win.crossfade_combo.findData(1.0))
        win._refresh_all()
        assert win.crossfade_error() is None
        assert win.btn_next.isEnabled()

        # Target ikut durasi audio tapi audio kosong: lanjut diblokir
        # dengan pesan jelas di halaman audio.
        win.audio_none_radio.setChecked(True)
        win.target_combo.setCurrentIndex(win.target_combo.count() - 1)
        win._go_to_page(2)
        assert win.audio_error()
        assert win.audio_error_label.isVisible()
        assert "audio" in win.audio_error_label.text().lower()
        assert not win.btn_next.isEnabled()
        # Mulai export juga terblokir pada state yang sama.
        assert win._start_error()
        assert not win.btn_start_export.isEnabled()
    finally:
        _tutup_tanpa_dialog(win)


def test_source_close_event_worker_dan_tanpa_spinbox():
    """Tes source (tanpa QApplication): regresi dialog modal, worker
    yang tidak bisa dibatalkan, dan QSpinBox ketangkap walau tes GUI
    di-skip di VM tanpa libEGL."""
    root = Path(__file__).resolve().parent.parent
    gui_src = (root / "app" / "gui.py").read_text(encoding="utf-8")
    worker_src = (root / "app" / "worker.py").read_text(encoding="utf-8")
    assert "def closeEvent" in gui_src
    assert "worker.stop()" in gui_src
    assert "def reset_for_test" in gui_src
    assert "QSpinBox(" not in gui_src
    assert "def stop(self)" in worker_src
    assert "CancelledExport" in worker_src
    assert "dibatalkan" in worker_src
    # Teks UI memakai tanda hubung biasa, bukan em dash.
    assert "—" not in gui_src
