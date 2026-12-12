"""Utilitas ffmpeg / ffprobe untuk LoopStudio.

Pola yang sama dengan MBGStudio (terbukti di Windows):
- semua subprocess ffmpeg/ffprobe pakai no_window_kwargs() supaya
  tidak muncul jendela console hitam di Windows.
- ffmpeg/ffprobe dicari dulu di folder bundel (PyInstaller
  sys._MEIPASS / folder exe / ffmpeg/bin di samping app), lalu PATH.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def no_window_kwargs() -> dict:
    """Kwargs supaya ffmpeg/ffprobe tidak membuka jendela console hitam
    di Windows. Di Linux/macOS tidak ada efek (dict kosong)."""
    if sys.platform != "win32":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "startupinfo": startupinfo,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }


def _bundled_candidates(name: str) -> list[Path]:
    """Lokasi bundel yang dicoba sebelum PATH, urut prioritas."""
    exe_name = f"{name}.exe" if sys.platform == "win32" else name
    roots: list[Path] = []
    # Bundel PyInstaller onefile: file data diekstrak ke sys._MEIPASS.
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    # Folder exe (PyInstaller onedir / portable): ffmpeg.exe di
    # samping exe atau di subfolder ffmpeg/bin.
    try:
        roots.append(Path(sys.executable).resolve().parent)
    except Exception:  # noqa: BLE001 - lokasi exe tidak selalu ada
        pass
    # Layout repo/dev: <proyek>/ffmpeg/bin, dan folder app/ sendiri.
    app_dir = Path(__file__).resolve().parent
    roots.append(app_dir.parent)
    roots.append(app_dir)
    candidates: list[Path] = []
    for root in roots:
        candidates.append(root / "ffmpeg" / "bin" / exe_name)
        candidates.append(root / exe_name)
    # Dedupe, urutan tetap.
    seen: set[str] = set()
    unique: list[Path] = []
    for cand in candidates:
        key = str(cand)
        if key not in seen:
            seen.add(key)
            unique.append(cand)
    return unique


def _find_tool(name: str) -> str | None:
    for cand in _bundled_candidates(name):
        if cand.exists():
            return str(cand)
    return shutil.which(name)


def find_ffmpeg() -> str:
    """Cari ffmpeg: bundel PyInstaller/folder exe dulu, lalu PATH.

    Raise FileNotFoundError (pesan Indonesia) kalau tidak ketemu,
    supaya GUI bisa menampilkan pesan yang jelas, bukan traceback.
    """
    found = _find_tool("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(
        "ffmpeg tidak ditemukan. Install ffmpeg dan pastikan ada di PATH, "
        "atau letakkan ffmpeg.exe di folder yang sama dengan aplikasi."
    )


def find_ffprobe() -> str:
    """Cari ffprobe: bundel PyInstaller/folder exe dulu, lalu PATH.

    Sama seperti MBG: kalau tidak ketemu, kembalikan "ffprobe" apa
    adanya — pemanggil (probe) akan gagal dengan pesan yang jelas
    saat menjalankannya.
    """
    found = _find_tool("ffprobe")
    if found:
        return found
    return "ffprobe"


def format_bytes_id(n: int) -> str:
    """Byte -> '12,3 GB' / '850,0 MB' / '12,0 KB' (Indonesia, koma desimal)."""
    n = int(n)
    if n < 0:
        return "-"
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB".replace(".", ",")
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.1f} MB".replace(".", ",")
    if n >= 1024:
        return f"{n / 1024:.1f} KB".replace(".", ",")
    return f"{n} byte"


def format_time(seconds: float) -> str:
    """Detik -> '05:30', atau '01:05:30' kalau >= 1 jam."""
    seconds = max(0.0, float(seconds or 0))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
