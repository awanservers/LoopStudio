"""Runner ffmpeg dengan progress yang mengalir + batal yang bersih.

Pola MBGStudio/QuadVid, diperkuat untuk LoopStudio:

1. Progress dibaca dari `-progress pipe:1` dengan `readline()`
   (bufsize=1) di thread pemanggil. Iterasi `for line in stdout`
   bisa menahan baris sampai proses selesai (persen beku di 0).
2. `out_time_us` adalah sumber utama (mikrodetik, tidak ambigu).
   `out_time_ms` di ffmpeg 8/9 terbukti berisi mikrodetik juga
   (nilainya sama persis dengan out_time_us), jadi diperlakukan
   sebagai mikrodetik — rumus lama yang menganggapnya milidetik
   membuat persen melonjak ke 99 dalam hitungan detik.
3. stderr dikuras di thread terpisah dalam potongan biner
   (read1), hanya ekor maks. 64 KB yang disimpan. Pipe stderr
   yang tidak dibaca akan penuh pada export panjang dan ffmpeg
   berhenti menulis = deadlock selamanya (bug nyata v0.3.9
   AudioSplitter). Baca biner per potongan juga aman untuk
   banjir stderr tanpa newline.
4. stdin = DEVNULL, pemanggil menambahkan `-nostats`.
5. stop_check dipantau thread monitor: terminate(), tunggu
   maks. 1,5 detik, lalu kill(). Tidak ada proses yatim.

Modul ini murni stdlib (tanpa Qt) supaya bisa dites tanpa GUI.
"""
from __future__ import annotations

import re
import subprocess
import threading
import time

from .ffmpeg_utils import no_window_kwargs as _default_no_window_kwargs

_OUT_TIME_RE = re.compile(r"^(\d+):(\d+):(\d+(?:\.\d+)?)$")

STDERR_TAIL_BYTES = 64 * 1024
_STOP_POLL_SECONDS = 0.1
_TERMINATE_WAIT_SECONDS = 1.5


def parse_out_time_seconds(block: dict) -> float | None:
    """Detik output dari satu blok progress ffmpeg.

    Urutan: out_time_us (mikrodetik) -> out_time (HH:MM:SS.xx) ->
    out_time_ms (diperlakukan sebagai mikrodetik, terbukti dari
    data mentah ffmpeg 8/9). None kalau blok belum punya waktu.
    """
    raw_us = block.get("out_time_us")
    if raw_us not in (None, "", "N/A"):
        try:
            return int(raw_us) / 1_000_000
        except (ValueError, TypeError):
            pass
    raw_time = block.get("out_time")
    if raw_time not in (None, "", "N/A"):
        match = _OUT_TIME_RE.match(str(raw_time).strip())
        if match:
            hours, minutes, seconds = match.groups()
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    raw_ms = block.get("out_time_ms")
    if raw_ms not in (None, "", "N/A"):
        try:
            # Terbukti: nilai ini mikrodetik, bukan milidetik.
            return int(raw_ms) / 1_000_000
        except (ValueError, TypeError):
            pass
    return None


def parse_speed_value(raw: str | None) -> float | None:
    """'1.23x' -> 1.23, 'N/A'/kosong -> None."""
    if raw is None:
        return None
    text = str(raw).strip().rstrip("x")
    if not text or text == "N/A":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def pct_from_seconds(done_seconds: float | None, total_seconds: float) -> int:
    """Persen 0..99 dari detik output vs total (100 hanya saat selesai)."""
    if done_seconds is None or total_seconds is None or total_seconds <= 0:
        return 0
    if done_seconds < 0:
        return 0
    return min(99, int(done_seconds / total_seconds * 100))


# Kata kunci baris error ffmpeg: penyebab ASLI biasanya bukan baris
# terakhir stderr (itu cuma ringkasan encoder / "Conversion failed!").
_ERROR_KEYWORDS = (
    "error", "failed", "invalid", "no space", "permission denied",
    "out of memory", "cannot", "unable", "not found", "no such",
    "unsupported", "killed", "device", "initialization",
)


def extract_error_lines(stderr_text: str | None, max_lines: int = 8) -> list[str]:
    """Ambil baris-baris error spesifik dari stderr (maks. max_lines).

    Baris stats progress dan ringkasan [info] encoder dilewati,
    begitu juga "Conversion failed!" generik. Dedupe, urutan tetap.
    """
    if not stderr_text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for raw in stderr_text.splitlines():
        line = raw.strip()
        if not line or line in seen:
            continue
        low = line.lower()
        if "time=" in low and "bitrate=" in low:
            continue
        if "[info]" in low:
            continue
        if low.startswith("conversion failed"):
            continue
        if not any(word in low for word in _ERROR_KEYWORDS):
            continue
        seen.add(line)
        found.append(line)
        if len(found) >= max_lines:
            break
    return found


def format_ffmpeg_error(returncode: int | None, stderr_text: str | None) -> str:
    """Pesan gagal informatif: baris error spesifik, fallback ekor stderr."""
    lines = extract_error_lines(stderr_text)
    if lines:
        detail = "\n".join(lines)
    else:
        tail = (stderr_text or "").strip()[-500:]
        detail = tail if tail else "(tidak ada pesan error dari ffmpeg)"
    return f"ffmpeg gagal (kode {returncode}):\n{detail}"[:1500]


def run_ffmpeg_with_progress(
    cmd: list[str],
    total_seconds: float,
    progress_cb=None,
    stop_check=None,
    *,
    on_progress=None,
    on_speed=None,
    on_proc=None,
    no_window_kwargs: dict | None = None,
) -> tuple[int, str]:
    """Jalankan satu perintah (ffmpeg) sampai selesai / dibatalkan.

    - cmd HARUS sudah berisi `-progress pipe:1` dan `-nostats`
      (builder di engine.py yang menambahkannya); runner ini tidak
      menyisipkan argumen, jadi bisa dipakai child apa pun di tes.
    - progress_cb(pct: int, done_seconds: float) dipanggil tiap
      persen berubah (0..99). Alias lama on_progress= juga diterima.
    - stop_check() -> bool dipantau thread monitor tiap 0,1 detik:
      terminate(), tunggu maks. 1,5 detik, lalu kill()
      (ffmpeg/x265 kadang lambat berhenti sopan; file parsial
      memang dibuang pemanggil, jadi kill aman).
    - on_speed(value) tiap ada speed numerik; on_proc(proc) tepat
      setelah Popen (untuk pemanggil yang mau memegang prosesnya).
    - Return (returncode, stderr_tail) dengan ekor stderr maks.
      64 KB. Pembatalan TIDAK raise di sini: returncode akan
      negatif/non-nol dan pemanggil mengecek stop_check-nya untuk
      membedakan batal vs gagal.
    """
    callback = progress_cb if progress_cb is not None else on_progress
    window_kwargs = (
        no_window_kwargs if no_window_kwargs is not None
        else _default_no_window_kwargs()
    )
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        **window_kwargs,
    )
    if on_proc is not None:
        on_proc(proc)

    # --- Kuras stderr di thread terpisah, simpan ekor 64 KB saja.
    # proc.stderr dalam mode teks; baca lewat buffer binernya supaya
    # banjir tanpa newline tidak menahan readline() dan tidak ada
    # error decode di tengah jalan.
    stderr_tail = bytearray()

    def _drain_stderr() -> None:
        try:
            raw = proc.stderr.buffer if proc.stderr is not None else None
            if raw is None:
                return
            while True:
                chunk = raw.read1(8192)
                if not chunk:
                    break
                stderr_tail.extend(chunk)
                overflow = len(stderr_tail) - STDERR_TAIL_BYTES
                if overflow > 0:
                    del stderr_tail[:overflow]
        except Exception:  # noqa: BLE001 - drain tidak boleh menjatuhkan runner
            pass

    drain_thread = threading.Thread(target=_drain_stderr, daemon=True)
    drain_thread.start()

    # --- Monitor pembatalan: terminate -> tunggu 1,5 dtk -> kill.
    monitor_done = threading.Event()

    def _monitor_stop() -> None:
        while not monitor_done.wait(_STOP_POLL_SECONDS):
            if proc.poll() is not None:
                return
            try:
                stopped = bool(stop_check and stop_check())
            except Exception:  # noqa: BLE001 - stop_check rusak = anggap tidak batal
                stopped = False
            if not stopped:
                continue
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
            deadline = time.monotonic() + _TERMINATE_WAIT_SECONDS
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    return
                time.sleep(0.05)
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
            return

    monitor_thread = None
    if stop_check is not None:
        monitor_thread = threading.Thread(target=_monitor_stop, daemon=True)
        monitor_thread.start()

    last_pct = -1

    def _emit(block: dict) -> None:
        nonlocal last_pct
        done = parse_out_time_seconds(block)
        if done is not None:
            pct = pct_from_seconds(done, total_seconds)
            if pct != last_pct:
                last_pct = pct
                if callback is not None:
                    callback(pct, done)
        speed = parse_speed_value(block.get("speed"))
        if speed is not None and on_speed is not None:
            on_speed(speed)

    try:
        assert proc.stdout is not None
        block: dict[str, str] = {}
        while True:
            line = proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                block[key.strip()] = value.strip()
            if line.startswith("progress="):
                _emit(block)
                block = {}
        if block:
            _emit(block)
        proc.wait()
    finally:
        monitor_done.set()
        if monitor_thread is not None:
            monitor_thread.join(timeout=1)
        drain_thread.join(timeout=5)
    return proc.returncode, bytes(stderr_tail).decode("utf-8", errors="replace")
