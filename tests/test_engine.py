"""Tes logika mesin LoopStudio (tanpa ffmpeg sungguhan).

Yang diverifikasi: preset persis kontrak, validasi crossfade,
hitungan unit/loop, nama default, resolve target, estimasi ukuran,
dimensi output, dan argumen kunci perintah unit/final (xfade +
offset benar, stream copy, AAC bila ada audio).
"""
import pytest

from app import __version__
from app.engine import (
    CROSSFADE_PRESETS,
    QUALITY_PRESETS,
    RESOLUTION_PRESETS,
    TARGET_PRESETS,
    ExportSettings,
    build_final_command,
    build_unit_command,
    default_output_name,
    estimate_output_bytes,
    loop_count,
    output_dimensions,
    resolve_target_seconds,
    unit_duration,
    validate_crossfade,
)
from app.ffmpeg_utils import format_bytes_id, format_time, no_window_kwargs

INFO = {
    "duration": 8.0, "width": 640, "height": 360,
    "fps": 30.0, "codec": "h264", "has_audio": False,
}


def _settings(**overrides):
    base = dict(
        source="hujan.mp4", output="hujan-loop.mp4",
        crossfade=2.0, target_seconds=30.0,
    )
    base.update(overrides)
    return ExportSettings(**base)


def test_version():
    assert __version__ == "0.1.1"


def test_presets_persis_kontrak():
    assert CROSSFADE_PRESETS == [0.5, 1.0, 1.5, 2.0, 3.0]
    assert TARGET_PRESETS == [
        ("5 menit", 300), ("10 menit", 600), ("15 menit", 900),
        ("30 menit", 1800), ("1 jam", 3600), ("2 jam", 7200),
        ("3 jam", 10800), ("6 jam", 21600), ("10 jam", 36000),
        ("Ikut durasi audio", None),
    ]
    assert RESOLUTION_PRESETS == [
        ("Ikut sumber", "source"), ("720p", "720p"), ("Full HD", "1080p"),
    ]
    assert QUALITY_PRESETS == [
        ("Cepat (H.264)", "cepat"), ("Kecil (H.265)", "kecil"),
    ]


def test_validate_crossfade():
    assert validate_crossfade(8.0, 2.0) is None
    assert validate_crossfade(8.0, 3.0) is None
    # Tepat D == 2X tidak valid (offset xfade = 0).
    pesan = validate_crossfade(4.0, 2.0)
    assert pesan and "terlalu pendek" in pesan
    assert validate_crossfade(3.0, 2.0) is not None
    assert validate_crossfade(0, 1.0) is not None
    assert validate_crossfade(8.0, 0) is not None


def test_unit_dan_loop_count():
    assert unit_duration(8.0, 2.0) == 6.0
    assert loop_count(30, 6) == 5
    assert loop_count(31, 6) == 6
    assert loop_count(6, 6) == 1
    assert loop_count(1, 6) == 1
    assert loop_count(0, 6) == 1
    assert loop_count(3600, 6) == 600


def test_default_output_name():
    assert default_output_name("hujan.mp4") == "hujan-loop.mp4"
    assert default_output_name("/video/api unggun.mkv") == "api unggun-loop.mp4"
    assert default_output_name("tanpa-ekstensi") == "tanpa-ekstensi-loop.mp4"


def test_resolve_target_seconds():
    assert resolve_target_seconds(300, "none", 0) == 300.0
    assert resolve_target_seconds(None, "single", 215.5) == 215.5
    assert resolve_target_seconds(None, "playlist", 3600) == 3600.0
    with pytest.raises(ValueError, match="butuh audio"):
        resolve_target_seconds(None, "none", 0)
    with pytest.raises(ValueError, match="butuh audio"):
        resolve_target_seconds(None, "playlist", 0)
    with pytest.raises(ValueError):
        resolve_target_seconds(0, "none", 0)


def test_estimate_output_bytes_kasar_tapi_wajar():
    satu_jam_720p = estimate_output_bytes(3600, 1280, 720, "cepat", True)
    # Model ~2,5 Mbps video + 128 kbps audio -> ~1,2 GB/jam.
    assert 800 * 1024 ** 2 < satu_jam_720p < 1600 * 1024 ** 2
    # H.265 lebih kecil dari H.264, resolusi lebih besar lebih besar,
    # tanpa audio lebih kecil, durasi 0 -> 0.
    assert estimate_output_bytes(3600, 1280, 720, "kecil", True) < satu_jam_720p
    assert estimate_output_bytes(3600, 1920, 1080, "cepat", True) > satu_jam_720p
    assert estimate_output_bytes(3600, 1280, 720, "cepat", False) < satu_jam_720p
    assert estimate_output_bytes(0, 1280, 720, "cepat", True) == 0


def test_output_dimensions():
    assert output_dimensions(640, 360, "source") == (640, 360)
    # Preset adalah tinggi output tepat: sumber kecil di-upscale
    # (QA user 2026-12-12, pilih Full HD harus jadi Full HD).
    assert output_dimensions(640, 360, "1080p") == (1920, 1080)
    assert output_dimensions(1280, 720, "1080p") == (1920, 1080)
    assert output_dimensions(640, 360, "720p") == (1280, 720)
    assert output_dimensions(1920, 1080, "720p") == (1280, 720)
    assert output_dimensions(3840, 2160, "1080p") == (1920, 1080)
    # Aspek portrait dijaga, dimensi digenapkan.
    assert output_dimensions(1080, 1920, "720p") == (404, 720)
    assert output_dimensions(641, 361, "source") == (640, 360)
    assert output_dimensions(0, 0, "720p") == (0, 0)


def test_format_indonesia():
    assert format_bytes_id(512) == "512 byte"
    assert format_bytes_id(1536) == "1,5 KB"
    assert format_bytes_id(5 * 1024 ** 2) == "5,0 MB"
    assert format_bytes_id(3 * 1024 ** 3 // 2) == "1,5 GB"
    assert format_time(330) == "05:30"
    assert format_time(3930) == "01:05:30"
    assert format_time(0) == "00:00"


def test_no_window_kwargs_di_linux_kosong():
    import sys
    if sys.platform != "win32":
        assert no_window_kwargs() == {}


def test_build_unit_command_xfade_dan_offset():
    cmd = build_unit_command(_settings(), INFO, "unit.mp4")
    joined = " ".join(cmd)
    # trim(X..D) dan trim(0..X), xfade offset D-2X = 8-4 = 4.
    assert "trim=start=2.000:end=8.000" in joined
    assert "trim=start=0:end=2.000" in joined
    assert "xfade=transition=fade:duration=2.000:offset=4.000" in joined
    # Normalisasi + tanpa audio + progress untuk runner.
    assert "format=yuv420p" in joined
    assert "setsar=1" in joined
    assert "-an" in cmd
    assert cmd[cmd.index("-progress") + 1] == "pipe:1"
    assert "-nostats" in cmd
    # Cepat = libx264 veryfast CRF 20, GOP = frame unit (6 dtk x 30).
    assert cmd[cmd.index("-c:v") + 1] == "libx264"
    assert cmd[cmd.index("-preset") + 1] == "veryfast"
    assert cmd[cmd.index("-crf") + 1] == "20"
    assert cmd[cmd.index("-g") + 1] == "180"
    assert cmd[cmd.index("-keyint_min") + 1] == "180"
    assert cmd[cmd.index("-sc_threshold") + 1] == "0"
    assert cmd[-1] == "unit.mp4"


def test_build_unit_command_kecil_h265_dan_resolusi():
    info = dict(INFO, width=1920, height=1080, fps=29.97)
    cmd = build_unit_command(
        _settings(quality="kecil", resolution="720p"), info, "unit.mp4"
    )
    joined = " ".join(cmd)
    assert cmd[cmd.index("-c:v") + 1] == "libx265"
    assert cmd[cmd.index("-preset") + 1] == "medium"
    assert cmd[cmd.index("-crf") + 1] == "24"
    assert "scale=1280:720" in joined
    assert "fps=29.97" in joined
    assert "scenecut=0" in joined
    assert cmd[cmd.index("-tag:v") + 1] == "hvc1"


def test_build_unit_command_crossfade_tidak_valid():
    with pytest.raises(ValueError, match="terlalu pendek"):
        build_unit_command(_settings(crossfade=4.0), INFO, "unit.mp4")


def test_build_final_command_tanpa_audio_stream_copy():
    cmd = build_final_command(_settings(), "unit.mp4", None, unit_seconds=6.0)
    joined = " ".join(cmd)
    # Target 30 / unit 6 = 5x -> stream_loop 4, video copy, potong 30.
    assert cmd[cmd.index("-stream_loop") + 1] == "4"
    assert cmd[cmd.index("-c:v") + 1] == "copy"
    assert "-an" in cmd
    assert "aac" not in joined
    assert cmd[cmd.index("-t") + 1] == "30.000"
    assert "+faststart" in joined
    assert cmd[-1] == "hujan-loop.mp4"


def test_build_final_command_single_audio_loop_aac_fade():
    settings = _settings(audio_mode="single", audio_files=["lagu.mp3"])
    cmd = build_final_command(settings, "unit.mp4", None, unit_seconds=6.0)
    joined = " ".join(cmd)
    assert cmd[cmd.index("-c:v") + 1] == "copy"
    assert cmd[cmd.index("-c:a") + 1] == "aac"
    assert cmd[cmd.index("-b:a") + 1] == "128k"
    # Audio di-loop tanpa batas di input, dipotong + fade out 2 dtk.
    assert "-stream_loop -1" in joined
    assert "lagu.mp3" in joined
    assert "atrim=0:30.000" in joined
    assert "afade=t=out:st=28.000:d=2.000" in joined


def test_build_final_command_playlist_concat():
    settings = _settings(audio_mode="playlist",
                         audio_files=["a.mp3", "b.mp3"])
    cmd = build_final_command(
        settings, "unit.mp4", "audio_list.txt", unit_seconds=6.0
    )
    joined = " ".join(cmd)
    assert "-f concat" in joined
    assert "audio_list.txt" in joined
    assert cmd[cmd.index("-c:v") + 1] == "copy"
    assert cmd[cmd.index("-c:a") + 1] == "aac"
    with pytest.raises(ValueError, match="playlist"):
        build_final_command(settings, "unit.mp4", None, unit_seconds=6.0)


def test_settings_default():
    settings = _settings()
    assert settings.resolution == "source"
    assert settings.quality == "cepat"
    assert settings.audio_mode == "none"
    assert settings.audio_files == []
    assert settings.audio_order == "urut"
    # Default list tidak berbagi antar-instance.
    settings.audio_files.append("x.mp3")
    assert _settings().audio_files == []
