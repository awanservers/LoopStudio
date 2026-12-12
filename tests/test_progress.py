"""Tes runner progress LoopStudio.

Regresi yang dijaga (pelajaran AudioSplitter/MBG):
- stderr banjir >= 3 MB tidak menggantungkan runner (pipe dikuras
  thread terpisah, ekor dibatasi 64 KB).
- Persen BENAR-BENAR bergerak sebelum proses selesai, bukan
  loncat 0 -> 100 di akhir.
- stop_check membunuh child dengan cepat (terminate -> kill).
- out_time_us mikrodetik adalah sumber utama.
"""
import sys
import threading
import time

import pytest

from app.progress import (
    STDERR_TAIL_BYTES,
    extract_error_lines,
    format_ffmpeg_error,
    parse_out_time_seconds,
    parse_speed_value,
    pct_from_seconds,
    run_ffmpeg_with_progress,
)


def test_parse_out_time_seconds():
    assert parse_out_time_seconds({"out_time_us": "5000000"}) == pytest.approx(5.0)
    assert parse_out_time_seconds({"out_time": "00:01:30.50"}) == pytest.approx(90.5)
    # out_time_ms di ffmpeg 8/9 berisi MIKROdetik (terbukti data mentah).
    assert parse_out_time_seconds({"out_time_ms": "5000000"}) == pytest.approx(5.0)
    assert parse_out_time_seconds({"out_time_us": "N/A"}) is None
    assert parse_out_time_seconds({}) is None


def test_pct_dan_speed():
    assert pct_from_seconds(5.0, 20.0) == 25
    assert pct_from_seconds(20.0, 20.0) == 99  # 100 hanya saat selesai
    assert pct_from_seconds(None, 20.0) == 0
    assert pct_from_seconds(5.0, 0) == 0
    assert parse_speed_value("1.23x") == pytest.approx(1.23)
    assert parse_speed_value("N/A") is None


def test_format_ffmpeg_error():
    stderr = (
        "frame= 100 fps=30 time=00:00:03 bitrate=1000kbits/s\n"
        "Error opening output file: Permission denied\n"
        "Conversion failed!\n"
    )
    lines = extract_error_lines(stderr)
    assert lines == ["Error opening output file: Permission denied"]
    assert "Permission denied" in format_ffmpeg_error(1, stderr)
    assert "kode 1" in format_ffmpeg_error(1, "")


def _run_with_timeout(cmd, total, timeout=20, **kwargs):
    """Jalankan runner di thread daemon; gagal jelas kalau menggantung."""
    hasil = {}

    def target():
        hasil["nilai"] = run_ffmpeg_with_progress(cmd, total, **kwargs)

    thread = threading.Thread(target=target, daemon=True)
    mulai = time.monotonic()
    thread.start()
    thread.join(timeout=timeout)
    assert not thread.is_alive(), (
        f"runner menggantung > {timeout} detik (deadlock pipe?)"
    )
    return hasil["nilai"], time.monotonic() - mulai


def test_stderr_banjir_3mb_tidak_menggantung():
    # Child menulis >= 3 MB ke stderr TANPA membaca apa pun; kalau
    # runner tidak menguras stderr, pipe penuh dan child macet.
    script = (
        "import sys\n"
        "baris = 'x' * 99 + '\\n'\n"
        "for _ in range(32000):\n"          # 3,2 MB
        "    sys.stderr.write(baris)\n"
        "sys.stderr.write('SELESAI-BANJIR\\n')\n"
        "sys.stderr.flush()\n"
        "print('out_time_us=10000000', flush=True)\n"
        "print('progress=end', flush=True)\n"
    )
    (returncode, tail), elapsed = _run_with_timeout(
        [sys.executable, "-c", script], total=10, timeout=20
    )
    assert returncode == 0
    assert elapsed < 20
    # Ekor dibatasi 64 KB dan berisi tulisan terakhir.
    assert len(tail.encode("utf-8")) <= STDERR_TAIL_BYTES
    assert "SELESAI-BANJIR" in tail


def test_progress_bergerak_sebelum_selesai():
    # Child mengeluarkan blok progress bertahap dengan jeda; persen
    # harus naik di tengah jalan, bukan baru muncul di akhir.
    script = (
        "import time\n"
        "for detik in range(0, 11):\n"
        "    print(f'out_time_us={detik * 1000000}', flush=True)\n"
        "    print('speed=2.0x', flush=True)\n"
        "    print('progress=continue', flush=True)\n"
        "    time.sleep(0.05)\n"
    )
    catatan = []  # (waktu, persen)
    mulai = time.monotonic()

    def progress_cb(pct, done):
        catatan.append((time.monotonic() - mulai, pct))

    (returncode, _tail), elapsed = _run_with_timeout(
        [sys.executable, "-c", script], total=10, timeout=20,
        progress_cb=progress_cb,
    )
    assert returncode == 0
    persen = [pct for _t, pct in catatan]
    assert persen == sorted(persen), f"persen tidak monoton: {persen}"
    tengah = [pct for pct in persen if 0 < pct < 99]
    assert len(tengah) >= 3, f"persen tidak bergerak bertahap: {persen}"
    # Nilai tengah tercatat SEBELUM proses selesai.
    waktu_tengah = [t for t, pct in catatan if 0 < pct < 99]
    assert min(waktu_tengah) < elapsed - 0.1


def test_stop_check_membunuh_child_cepat():
    script = "import time\ntime.sleep(60)\n"
    mulai = time.monotonic()
    (returncode, _tail), elapsed = _run_with_timeout(
        [sys.executable, "-c", script], total=60, timeout=15,
        stop_check=lambda: time.monotonic() - mulai > 0.3,
    )
    assert elapsed < 10, f"pembatalan lambat: {elapsed:.1f} detik"
    assert returncode != 0
