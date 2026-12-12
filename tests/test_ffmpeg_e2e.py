"""Tes end-to-end ffmpeg sungguhan untuk mesin LoopStudio (marker ffmpeg).

Sumber sintetis testsrc2 (pola bergerak) 8 detik 640x360:
a. export target 30 detik crossfade 2 tanpa audio: durasi akurat,
   tidak ada frame hitam, tidak ada freeze di sambungan unit.
b. audio single 5 detik di-loop ke target 20 detik.
c. playlist 2 file, target ikut total audio; varian acak + repeat.
d. batal di tengah render unit: CancelledExport cepat, output
   parsial tidak ada, tidak ada proses ffmpeg anak yang yatim.
e. probe + thumbnail + pesan error Indonesia.
"""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from app.engine import (
    CancelledExport,
    ExportSettings,
    extract_thumbnail,
    probe_audio,
    probe_video,
    resolve_target_seconds,
    run_export,
)
from app.ffmpeg_utils import find_ffmpeg

pytestmark = pytest.mark.ffmpeg

try:
    # find_ffmpeg juga menemukan bundel ffmpeg/bin di repo (CI),
    # bukan cuma PATH — guard pakai which membuat e2e ter-skip di CI.
    FFMPEG = find_ffmpeg()
except FileNotFoundError:
    FFMPEG = None
skip_tanpa_ffmpeg = pytest.mark.skipif(
    FFMPEG is None, reason="ffmpeg tidak tersedia"
)


def _run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True,
                   encoding="utf-8")


def _buat_video(path, durasi=8, size="640x360", rate=30):
    _run([
        FFMPEG, "-y", "-nostats",
        "-f", "lavfi",
        "-i", f"testsrc2=size={size}:rate={rate}:duration={durasi}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
        "-pix_fmt", "yuv420p", str(path),
    ])
    return path


def _buat_audio(path, durasi, freq=440):
    _run([
        FFMPEG, "-y", "-nostats",
        "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={durasi}",
        "-c:a", "pcm_s16le", str(path),
    ])
    return path


@pytest.fixture(scope="module")
def video_sumber(tmp_path_factory):
    folder = tmp_path_factory.mktemp("loopstudio_e2e")
    return _buat_video(folder / "sumber.mp4", durasi=8)


@skip_tanpa_ffmpeg
def test_probe_dan_thumbnail(video_sumber, tmp_path):
    info = probe_video(str(video_sumber))
    assert info["duration"] == pytest.approx(8.0, abs=0.5)
    assert (info["width"], info["height"]) == (640, 360)
    assert info["fps"] == pytest.approx(30.0, abs=0.1)
    assert info["codec"] == "h264"
    assert info["has_audio"] is False

    thumb = tmp_path / "thumb.jpg"
    assert extract_thumbnail(str(video_sumber), str(thumb)) is True
    assert thumb.stat().st_size > 0
    # Gagal thumbnail tidak raise, cukup False.
    assert extract_thumbnail(str(tmp_path / "tidak-ada.mp4"),
                             str(tmp_path / "x.jpg")) is False

    with pytest.raises(RuntimeError, match="tidak ditemukan"):
        probe_video(str(tmp_path / "tidak-ada.mp4"))


@skip_tanpa_ffmpeg
def test_export_loop_30_detik_tanpa_audio(video_sumber, tmp_path):
    output = tmp_path / "hasil-loop.mp4"
    persen = []
    mulai = time.monotonic()
    hasil = run_export(
        ExportSettings(
            source=str(video_sumber), output=str(output),
            crossfade=2.0, target_seconds=30.0, resolution="source",
        ),
        progress_cb=lambda pct, msg: persen.append(pct),
    )
    elapsed = time.monotonic() - mulai
    assert hasil == str(output)
    info = probe_video(str(output))
    ukuran = output.stat().st_size
    print(
        f"\n[e2e loop 30dtk] waktu={elapsed:.2f}dtk ukuran={ukuran} byte "
        f"durasi={info['duration']:.3f}dtk persen={persen}"
    )
    assert info["duration"] == pytest.approx(30.0, abs=0.5)
    assert (info["width"], info["height"]) == (640, 360)
    assert info["has_audio"] is False
    # Progress monoton dan berakhir 100, tidak loncat 0 -> 100 saja.
    assert persen == sorted(persen)
    assert persen[-1] == 100
    assert any(0 < pct < 100 for pct in persen)

    # Sambungan unit tiap 6 detik: tidak boleh ada frame hitam dan
    # tidak boleh freeze (gambar diam) >= 0,5 detik di mana pun.
    deteksi = subprocess.run(
        [
            FFMPEG, "-nostats", "-i", str(output),
            "-vf", "blackdetect=d=0.1:pix_th=0.10,"
                   "freezedetect=n=0.003:d=0.5",
            "-an", "-f", "null", "-",
        ],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert "black_start" not in deteksi.stderr, deteksi.stderr[-2000:]
    assert "freeze_start" not in deteksi.stderr, deteksi.stderr[-2000:]

    # Kontinuitas sambungan: PSNR frame terakhir unit (5,967 dtk)
    # vs frame pertama unit berikut (6,000 dtk) harus sebanding
    # dengan PSNR dua frame normal berurutan — kalau sambungan
    # melompat, PSNR sambungan jauh lebih rendah.
    def ambil_frame(t, nama):
        path = tmp_path / nama
        _run([FFMPEG, "-y", "-nostats", "-ss", str(t), "-i", str(output),
              "-frames:v", "1", str(path)])
        return path

    def psnr(a, b):
        hasil_psnr = subprocess.run(
            [FFMPEG, "-nostats", "-i", str(a), "-i", str(b),
             "-filter_complex", "psnr", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8",
        )
        cocok = re.search(r"average:([\d.]+|inf)", hasil_psnr.stderr)
        assert cocok, hasil_psnr.stderr[-1000:]
        return float("inf") if cocok.group(1) == "inf" else float(cocok.group(1))

    psnr_sambungan = psnr(ambil_frame(5.94, "seam_a.png"),
                          ambil_frame(6.0, "seam_b.png"))
    psnr_normal = psnr(ambil_frame(2.94, "norm_a.png"),
                       ambil_frame(3.0, "norm_b.png"))
    print(f"[e2e PSNR] sambungan={psnr_sambungan:.2f} normal={psnr_normal:.2f}")
    assert psnr_sambungan >= psnr_normal - 3.0


@skip_tanpa_ffmpeg
def test_export_audio_single_diloop(video_sumber, tmp_path):
    audio = _buat_audio(tmp_path / "nada.wav", durasi=5)
    assert probe_audio(str(audio))["duration"] == pytest.approx(5.0, abs=0.5)
    output = tmp_path / "hasil-audio.mp4"
    mulai = time.monotonic()
    run_export(ExportSettings(
        source=str(video_sumber), output=str(output),
        crossfade=2.0, target_seconds=20.0,
        audio_mode="single", audio_files=[str(audio)],
    ))
    elapsed = time.monotonic() - mulai
    info = probe_video(str(output))
    print(
        f"\n[e2e single audio 20dtk] waktu={elapsed:.2f}dtk "
        f"ukuran={output.stat().st_size} byte durasi={info['duration']:.3f}dtk"
    )
    assert info["duration"] == pytest.approx(20.0, abs=0.5)
    assert info["has_audio"] is True
    assert probe_audio(str(output))["codec"] == "aac"


@skip_tanpa_ffmpeg
def test_export_playlist_ikut_durasi_audio_dan_acak(video_sumber, tmp_path):
    a = _buat_audio(tmp_path / "a.wav", durasi=3, freq=330)
    b = _buat_audio(tmp_path / "b.wav", durasi=4, freq=550)
    total = probe_audio(str(a))["duration"] + probe_audio(str(b))["duration"]
    target = resolve_target_seconds(None, "playlist", total)

    output = tmp_path / "hasil-playlist.mp4"
    mulai = time.monotonic()
    run_export(ExportSettings(
        source=str(video_sumber), output=str(output),
        crossfade=2.0, target_seconds=target,
        audio_mode="playlist", audio_files=[str(a), str(b)],
        audio_order="urut",
    ))
    elapsed = time.monotonic() - mulai
    info = probe_video(str(output))
    print(
        f"\n[e2e playlist ikut audio] target={target:.2f}dtk "
        f"waktu={elapsed:.2f}dtk ukuran={output.stat().st_size} byte "
        f"durasi={info['duration']:.3f}dtk"
    )
    assert info["duration"] == pytest.approx(target, abs=0.5)
    assert info["has_audio"] is True

    # Varian acak + playlist diulang karena target > total audio.
    output2 = tmp_path / "hasil-playlist-acak.mp4"
    run_export(ExportSettings(
        source=str(video_sumber), output=str(output2),
        crossfade=2.0, target_seconds=16.0,
        audio_mode="playlist", audio_files=[str(a), str(b)],
        audio_order="acak",
    ))
    info2 = probe_video(str(output2))
    assert info2["duration"] == pytest.approx(16.0, abs=0.5)
    assert info2["has_audio"] is True


@skip_tanpa_ffmpeg
def test_export_kecil_h265_selesai(video_sumber, tmp_path):
    output = tmp_path / "hasil-h265.mp4"
    mulai = time.monotonic()
    run_export(ExportSettings(
        source=str(video_sumber), output=str(output),
        crossfade=2.0, target_seconds=12.0, quality="kecil",
    ))
    elapsed = time.monotonic() - mulai
    info = probe_video(str(output))
    print(
        f"\n[e2e kecil H.265 12dtk] waktu={elapsed:.2f}dtk "
        f"ukuran={output.stat().st_size} byte durasi={info['duration']:.3f}dtk "
        f"codec={info['codec']}"
    )
    assert info["codec"] == "hevc"
    assert info["duration"] == pytest.approx(12.0, abs=0.5)


def _ffmpeg_anak_kita():
    """PID proses ffmpeg yang parent-nya proses tes ini (via /proc)."""
    hasil = []
    proc_dir = Path("/proc")
    if not proc_dir.exists():
        return hasil
    for entry in proc_dir.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8")
            comm = (entry / "comm").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        # stat: pid (comm) state ppid ... — comm bisa berisi spasi,
        # jadi ambil ppid dari field sesudah kurung tutup terakhir.
        try:
            sisa = stat.rsplit(")", 1)[1].split()
            ppid = int(sisa[1])
        except (IndexError, ValueError):
            continue
        if ppid == os.getpid() and comm.startswith("ffmpeg"):
            hasil.append(int(entry.name))
    return hasil


@skip_tanpa_ffmpeg
def test_batal_cepat_tanpa_proses_yatim(tmp_path):
    # Sumber 720p + kualitas kecil (x265 medium) membuat render unit
    # cukup lama untuk dibatalkan di tengah jalan.
    sumber = _buat_video(tmp_path / "besar.mp4", durasi=12, size="1280x720")
    output = tmp_path / "batal.mp4"
    mulai = time.monotonic()
    with pytest.raises(CancelledExport):
        run_export(
            ExportSettings(
                source=str(sumber), output=str(output),
                crossfade=3.0, target_seconds=600.0, quality="kecil",
            ),
            stop_check=lambda: time.monotonic() - mulai > 0.5,
        )
    elapsed = time.monotonic() - mulai
    print(f"\n[e2e batal] berhenti dalam {elapsed:.2f}dtk")
    assert elapsed < 10
    assert not output.exists(), "output parsial harus terhapus/tidak ada"
    # Beri jeda singkat lalu pastikan tidak ada ffmpeg anak tersisa.
    time.sleep(0.3)
    assert _ffmpeg_anak_kita() == []


@skip_tanpa_ffmpeg
def test_export_upscale_ke_full_hd(video_sumber, tmp_path):
    """QA user 2026-12-12: pilih Full HD harus menghasilkan Full HD,
    walau sumbernya lebih kecil (640x360 -> 1920x1080)."""
    output = tmp_path / "hasil-fhd.mp4"
    run_export(ExportSettings(
        source=str(video_sumber), output=str(output),
        crossfade=2.0, target_seconds=12.0, resolution="1080p",
    ))
    info = probe_video(str(output))
    assert (info["width"], info["height"]) == (1920, 1080)
    assert info["duration"] == pytest.approx(12.0, abs=0.5)
