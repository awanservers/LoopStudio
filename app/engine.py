"""Mesin LoopStudio: video pendek -> unit loop mulus -> video panjang.

Teknik (seamless loop):
- Sumber durasi D, crossfade X. Unit loop = trim(X..D) di-xfade
  dengan trim(0..X), transition=fade, duration=X, offset=D-2X.
  Panjang unit = D-X. Di akhir unit gambar sudah beralih penuh ke
  frame sumber di t=X, dan awal unit adalah frame sumber di t=X
  juga — jadi sambungan antar-unit kontinu, tanpa lompatan.
  Syarat: D > 2X (offset xfade harus positif).
- Unit di-encode SEKALI (satu-satunya encode video), lalu
  diduplikat dengan stream copy (-stream_loop) sepanjang target
  dan dipotong tepat di target (-t). Export 10 jam sama cepatnya
  dengan export 5 menit, selain biaya menulis file.
- Audio di-mux terpisah sebagai AAC 128k: satu file di-loop
  (aloop lewat -stream_loop input + atrim + afade out 2 detik),
  playlist di-concat lalu diulang/dipotong ke target. Tanpa
  audio: video saja.
- Selama crossfade ada ghosting gambar dobel — wajar untuk
  ambience (hujan/api/alam), kurang cocok gerakan cepat.

Keputusan encode:
- Cepat: libx264 veryfast CRF 20. MBG memakai CRF 23 untuk gambar
  diam; video ambience bergerak lebih sensitif artefak, CRF 20
  lebih aman dan unit hanya sepanjang sumber jadi biayanya kecil.
- Kecil: libx265 medium CRF 24 (file jauh lebih kecil, encode
  unit lebih lambat — hanya sekali, sepanjang sumber).
- GOP: satu keyframe di awal unit saja (-g = jumlah frame unit,
  -keyint_min sama, -sc_threshold 0; x265: keyint/min-keyint sama,
  scenecut=0). Dengan begitu tiap duplikat stream-copy mulai tepat
  di keyframe dan tidak ada keyframe nyasar di tengah unit yang
  membuat pemotongan -t / sambungan tidak bersih.
"""
from __future__ import annotations

import json
import math
import random
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .ffmpeg_utils import find_ffmpeg, find_ffprobe, no_window_kwargs
from .progress import format_ffmpeg_error, run_ffmpeg_with_progress

CROSSFADE_PRESETS = [0.5, 1.0, 1.5, 2.0, 3.0]
TARGET_PRESETS = [
    ("5 menit", 300),
    ("10 menit", 600),
    ("15 menit", 900),
    ("30 menit", 1800),
    ("1 jam", 3600),
    ("2 jam", 7200),
    ("3 jam", 10800),
    ("6 jam", 21600),
    ("10 jam", 36000),
    ("Ikut durasi audio", None),
]
RESOLUTION_PRESETS = [
    ("Ikut sumber", "source"),
    ("720p", "720p"),
    ("Full HD", "1080p"),
]
QUALITY_PRESETS = [
    ("Cepat (H.264)", "cepat"),
    ("Kecil (H.265)", "kecil"),
]

AUDIO_MODES = ("none", "single", "playlist")
AUDIO_ORDERS = ("urut", "acak")

# Tinggi output tepat untuk preset resolusi (lebar mengikuti aspek).
_RESOLUTION_TARGET_HEIGHT = {"720p": 720, "1080p": 1080}

# Konfigurasi encoder per kualitas.
_ENCODERS = {
    "cepat": {"codec": "libx264", "preset": "veryfast", "crf": 20},
    "kecil": {"codec": "libx265", "preset": "medium", "crf": 24},
}

_AUDIO_BITRATE = "128k"
_AUDIO_FADE_OUT_SECONDS = 2.0

# Pembagian progress: render unit (satu-satunya encode) 0..70,
# tahap final (stream copy + mux audio) 70..100.
_UNIT_PCT_SPAN = 70


class CancelledExport(Exception):
    """Export dibatalkan user (tombol stop / tutup app saat export)."""


@dataclass
class ExportSettings:
    source: str
    output: str
    crossfade: float
    target_seconds: float
    # Default Full HD: sumber user selalu 720p, output maunya FHD.
    resolution: str = "1080p"    # "source" | "720p" | "1080p"
    quality: str = "cepat"       # "cepat" | "kecil"
    audio_mode: str = "none"     # "none" | "single" | "playlist"
    audio_files: list[str] = field(default_factory=list)
    audio_order: str = "urut"    # "urut" | "acak" (playlist saja)


# ------------------------------------------------------------------
# Probe (ffprobe)
# ------------------------------------------------------------------

def _probe_json(path: str) -> dict:
    if not Path(path).exists():
        raise RuntimeError(f"File tidak ditemukan: {path}")
    ffprobe = find_ffprobe()
    cmd = [
        ffprobe, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=60,
            **no_window_kwargs(),
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "ffprobe tidak ditemukan. Install ffmpeg dan pastikan "
            "ada di PATH, atau letakkan ffprobe.exe di folder yang "
            "sama dengan aplikasi."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ffprobe terlalu lama membaca file: {path}") from exc
    if result.returncode != 0:
        detail = (result.stderr or "").strip()
        raise RuntimeError(
            f"File tidak bisa dibaca sebagai media: {path}"
            + (f"\n{detail}" if detail else "")
        )
    try:
        return json.loads(result.stdout)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(f"Info media tidak terbaca dari file: {path}") from exc


def _parse_fps(stream: dict) -> float:
    raw = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
    try:
        num, den = str(raw).split("/")
        if float(den):
            return float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        pass
    return 0.0


def probe_video(path) -> dict:
    """Info video via ffprobe.

    Return {duration, width, height, fps, codec, has_audio}.
    Raise RuntimeError pesan Indonesia kalau file tidak ada /
    tidak terbaca / tidak punya stream video.
    """
    data = _probe_json(str(path))
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise RuntimeError(f"File ini tidak punya stream video: {path}")
    duration = float(fmt.get("duration", 0) or 0)
    if duration <= 0:
        duration = float(video.get("duration", 0) or 0)
    return {
        "duration": duration,
        "width": int(video.get("width", 0) or 0),
        "height": int(video.get("height", 0) or 0),
        "fps": _parse_fps(video),
        "codec": video.get("codec_name", "-"),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def probe_audio(path) -> dict:
    """Info audio via ffprobe: {duration, codec}. RuntimeError bila gagal."""
    data = _probe_json(str(path))
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if audio is None:
        raise RuntimeError(f"File ini tidak punya stream audio: {path}")
    duration = float(fmt.get("duration", 0) or 0)
    if duration <= 0:
        duration = float(audio.get("duration", 0) or 0)
    return {"duration": duration, "codec": audio.get("codec_name", "-")}


# ------------------------------------------------------------------
# Logika murni (preset, validasi, hitungan)
# ------------------------------------------------------------------

def validate_crossfade(duration: float, crossfade: float) -> str | None:
    """None bila valid; pesan Indonesia bila tidak.

    Valid bila duration > 2*crossfade (offset xfade D-2X harus
    positif, kalau tidak crossfade-nya tumpang tindih dengan awal).
    """
    if duration is None or float(duration) <= 0:
        return "Durasi video sumber tidak terbaca (0 detik)."
    if crossfade is None or float(crossfade) <= 0:
        return "Durasi crossfade harus lebih dari 0 detik."
    if float(duration) <= 2 * float(crossfade):
        return (
            f"Video terlalu pendek untuk crossfade {float(crossfade):g} detik: "
            f"durasi video ({float(duration):g} detik) harus lebih dari "
            f"{2 * float(crossfade):g} detik. Pilih crossfade yang lebih "
            "pendek atau video yang lebih panjang."
        )
    return None


def unit_duration(duration: float, crossfade: float) -> float:
    """Panjang satu unit loop: D - X."""
    return float(duration) - float(crossfade)


def loop_count(target_seconds: float, unit_seconds: float) -> int:
    """Berapa kali unit harus diulang menutup target (ceil, min. 1)."""
    if target_seconds is None or float(target_seconds) <= 0:
        return 1
    if unit_seconds is None or float(unit_seconds) <= 0:
        return 1
    return max(1, math.ceil(float(target_seconds) / float(unit_seconds)))


def default_output_name(source_path) -> str:
    """'hujan.mp4' -> 'hujan-loop.mp4'."""
    stem = Path(str(source_path)).stem or "video"
    return f"{stem}-loop.mp4"


def resolve_target_seconds(
    target_preset_seconds,
    audio_mode: str,
    audio_total_seconds: float,
) -> float:
    """Durasi target akhir dalam detik.

    Preset angka dipakai apa adanya. Preset None ("Ikut durasi
    audio") memakai total durasi audio; error (ValueError, pesan
    Indonesia) kalau tidak ada audio / totalnya kosong.
    """
    if target_preset_seconds is not None:
        if float(target_preset_seconds) <= 0:
            raise ValueError("Durasi target harus lebih dari 0 detik.")
        return float(target_preset_seconds)
    if audio_mode not in ("single", "playlist") or not audio_total_seconds \
            or float(audio_total_seconds) <= 0:
        raise ValueError(
            "Target 'Ikut durasi audio' butuh audio: pilih mode audio "
            "satu file atau playlist dulu."
        )
    return float(audio_total_seconds)


def estimate_output_bytes(
    target_seconds: float,
    width: int,
    height: int,
    quality: str,
    has_audio: bool,
) -> int:
    """Perkiraan KASAR ukuran hasil dari bitrate tipikal CRF.

    Model: ~0,09 bit/piksel/frame pada 30 fps untuk H.264 CRF 20
    (720p ≈ 2,5 Mbps, 1080p ≈ 5,6 Mbps), H.265 CRF 24 ≈ 55%-nya,
    + AAC 128 kbps bila ada audio. Konten ambience tenang bisa
    jauh lebih kecil, gerakan ramai bisa lebih besar — ini hanya
    untuk gambaran/cek ruang disk, bukan janji ukuran.
    """
    if target_seconds is None or float(target_seconds) <= 0:
        return 0
    pixels = max(0, int(width or 0)) * max(0, int(height or 0))
    video_kbps = pixels * 30 * 0.09 / 1000
    if quality == "kecil":
        video_kbps *= 0.55
    video_kbps = max(200.0, video_kbps)
    audio_kbps = 128.0 if has_audio else 0.0
    return int(float(target_seconds) * (video_kbps + audio_kbps) * 1000 / 8)


def output_dimensions(width: int, height: int, resolution: str) -> tuple[int, int]:
    """Dimensi output: jaga aspek, genap, tepat setinggi preset.

    Preset 720p/1080p adalah tinggi output yang dipilih user:
    sumber lebih kecil di-upscale, sumber lebih besar di-downscale.
    (QA user 2026-12-12: pilih Full HD harus menghasilkan Full HD,
    bukan mengikuti resolusi sumber.)
    """
    width = int(width or 0)
    height = int(height or 0)
    if width <= 0 or height <= 0:
        return (0, 0)
    target_height = _RESOLUTION_TARGET_HEIGHT.get(resolution)
    if target_height and height != target_height:
        scale = target_height / height
        width = int(round(width * scale))
        height = target_height
    # yuv420p butuh dimensi genap.
    width = max(2, width - (width % 2))
    height = max(2, height - (height % 2))
    return (width, height)


def _fps_value(fps: float) -> float:
    """FPS sumber yang wajar; 0 / tidak masuk akal -> 30."""
    try:
        value = float(fps)
    except (TypeError, ValueError):
        return 30.0
    if value <= 0 or value > 120:
        return 30.0
    return value


def _fps_text(fps: float) -> str:
    """29.970029... -> '29.970', 30.0 -> '30' (untuk filter/argumen)."""
    text = f"{_fps_value(fps):.3f}".rstrip("0").rstrip(".")
    return text or "30"


def extract_thumbnail(source, dest_jpg) -> bool:
    """Ambil 1 frame JPEG di ~10% durasi (min. 0,5 dtk) untuk pratinjau.

    Return True bila file thumbnail jadi; False bila gagal apa pun
    (tidak raise — thumbnail gagal bukan alasan export gagal).
    """
    try:
        try:
            duration = float(probe_video(source).get("duration", 0) or 0)
        except Exception:  # noqa: BLE001 - coba tetap di 0,5 detik
            duration = 0.0
        seek = max(0.5, duration * 0.10) if duration > 0 else 0.5
        if duration > 0:
            seek = min(seek, max(0.0, duration - 0.1))
        dest = Path(str(dest_jpg))
        dest.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            find_ffmpeg(), "-y", "-nostats",
            "-ss", f"{seek:.3f}", "-i", str(source),
            "-frames:v", "1", "-q:v", "3", str(dest),
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=60,
            **no_window_kwargs(),
        )
        return (
            result.returncode == 0
            and dest.exists()
            and dest.stat().st_size > 0
        )
    except Exception:  # noqa: BLE001 - kontrak: jangan raise
        return False


# ------------------------------------------------------------------
# Pembangunan perintah ffmpeg
# ------------------------------------------------------------------

def _check_settings_choices(settings: ExportSettings) -> None:
    if settings.resolution not in ("source", "720p", "1080p"):
        raise ValueError(
            f"Resolusi tidak dikenal: {settings.resolution!r} "
            "(pilih 'source' / '720p' / '1080p')"
        )
    if settings.quality not in _ENCODERS:
        raise ValueError(
            f"Kualitas tidak dikenal: {settings.quality!r} "
            "(pilih 'cepat' / 'kecil')"
        )
    if settings.audio_mode not in AUDIO_MODES:
        raise ValueError(
            f"Mode audio tidak dikenal: {settings.audio_mode!r} "
            "(pilih 'none' / 'single' / 'playlist')"
        )
    if settings.audio_order not in AUDIO_ORDERS:
        raise ValueError(
            f"Urutan audio tidak dikenal: {settings.audio_order!r} "
            "(pilih 'urut' / 'acak')"
        )


def build_unit_command(settings: ExportSettings, info: dict, unit_path) -> list[str]:
    """Perintah render unit loop (satu-satunya encode video).

    info = hasil probe_video(source). Unit tanpa audio, yuv420p,
    fps ikut sumber, scale sesuai resolusi, GOP = satu unit penuh.
    Sudah termasuk -progress pipe:1 + -nostats untuk runner.
    """
    _check_settings_choices(settings)
    duration = float(info.get("duration", 0) or 0)
    crossfade = float(settings.crossfade)
    problem = validate_crossfade(duration, crossfade)
    if problem:
        raise ValueError(problem)
    fps = _fps_value(info.get("fps", 0))
    fps_text = _fps_text(fps)
    out_w, out_h = output_dimensions(
        info.get("width", 0), info.get("height", 0), settings.resolution
    )
    unit_seconds = unit_duration(duration, crossfade)
    unit_frames = max(1, int(round(unit_seconds * fps)))
    offset = duration - 2 * crossfade

    # Normalisasi kedua cabang persis sama (xfade menuntut ukuran,
    # fps, format, SAR, dan timebase yang identik).
    scale_part = f"scale={out_w}:{out_h}:flags=lanczos," if out_w and out_h else ""
    # Upscale cenderung lembut; unsharp tipis mengembalikan ketegasan tepi.
    if out_h and int(info.get("height", 0) or 0) and out_h > int(info["height"]):
        scale_part += "unsharp=5:5:0.6:5:5:0.0,"
    normalize = (
        f"fps={fps_text},{scale_part}setsar=1,format=yuv420p,settb=AVTB"
    )
    filter_complex = (
        f"[0:v]trim=start={crossfade:.3f}:end={duration:.3f},"
        f"setpts=PTS-STARTPTS,{normalize}[main];"
        f"[0:v]trim=start=0:end={crossfade:.3f},"
        f"setpts=PTS-STARTPTS,{normalize}[head];"
        f"[main][head]xfade=transition=fade:duration={crossfade:.3f}"
        f":offset={offset:.3f},format=yuv420p,settb=AVTB[vout]"
    )

    encoder = _ENCODERS[settings.quality]
    cmd: list[str] = [
        find_ffmpeg(), "-y",
        "-i", str(settings.source),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-an",
        "-c:v", encoder["codec"],
        "-preset", encoder["preset"],
        "-crf", str(encoder["crf"]),
        "-pix_fmt", "yuv420p",
        "-r", fps_text,
        # Satu keyframe di awal unit: duplikat stream-copy bersih.
        "-g", str(unit_frames),
        "-keyint_min", str(unit_frames),
        "-sc_threshold", "0",
    ]
    if encoder["codec"] == "libx265":
        cmd += [
            "-x265-params",
            f"keyint={unit_frames}:min-keyint={unit_frames}:scenecut=0",
            # Tag hvc1 supaya pemutar Apple/Windows mau memutarnya.
            "-tag:v", "hvc1",
        ]
    cmd += [
        "-t", f"{unit_seconds:.3f}",
        "-progress", "pipe:1", "-stats_period", "0.25", "-nostats",
        str(unit_path),
    ]
    return cmd


def _escape_concat_path(path) -> str:
    return str(path).replace("'", "'\\''")


def write_concat_list(paths, list_path) -> Path:
    """Tulis file list concat demuxer (baris `file '<path>'`, utf-8)."""
    list_path = Path(list_path)
    lines = [f"file '{_escape_concat_path(p)}'" for p in paths]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return list_path


def build_final_command(
    settings: ExportSettings,
    unit_path,
    audio_list_path=None,
    *,
    unit_seconds: float | None = None,
    output_path=None,
) -> list[str]:
    """Perintah tahap final: duplikat unit stream-copy + mux audio.

    - Video: -stream_loop (N-1) + -c:v copy, dipotong -t target.
    - audio_mode "none": video saja.
    - "single": file audio pertama di-loop tanpa batas di input
      (-stream_loop -1), lalu atrim tepat target + afade out
      2 detik di akhir, encode AAC 128k.
    - "playlist": audio_list_path = file list concat demuxer yang
      SUDAH diulang pemanggil secukupnya untuk menutup target
      (lihat run_export); di sini tinggal atrim + afade + AAC.
      Concat demuxer tidak di-stream_loop karena perilaku loop-nya
      tidak konsisten antar format; mengulang baris list itu pasti.
    - +faststart supaya bisa diputar sambil diunduh/di-stream.

    unit_seconds boleh dikosongkan: dicoba probe dari unit_path,
    fallback = target (loop 1x).
    """
    _check_settings_choices(settings)
    target = float(settings.target_seconds)
    if target <= 0:
        raise ValueError("Durasi target harus lebih dari 0 detik.")
    if unit_seconds is None:
        try:
            unit_seconds = float(probe_video(unit_path).get("duration", 0) or 0)
        except Exception:  # noqa: BLE001 - fallback di bawah
            unit_seconds = 0.0
        if unit_seconds <= 0:
            unit_seconds = target
    repeats = loop_count(target, float(unit_seconds))
    output = str(output_path) if output_path is not None else str(settings.output)

    cmd: list[str] = [
        find_ffmpeg(), "-y",
        "-stream_loop", str(repeats - 1), "-i", str(unit_path),
    ]

    fade = min(_AUDIO_FADE_OUT_SECONDS, target / 2) if target > 0 else 0.0
    fade_start = max(0.0, target - fade)
    audio_filter = (
        f"[1:a]atrim=0:{target:.3f},asetpts=PTS-STARTPTS,"
        f"afade=t=out:st={fade_start:.3f}:d={fade:.3f}[aout]"
    )

    if settings.audio_mode == "single":
        if not settings.audio_files:
            raise ValueError("Mode audio satu file tapi tidak ada file audio dipilih.")
        cmd += ["-stream_loop", "-1", "-i", str(settings.audio_files[0])]
        cmd += [
            "-filter_complex", audio_filter,
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", _AUDIO_BITRATE,
            "-ar", "44100", "-ac", "2",
        ]
    elif settings.audio_mode == "playlist":
        if not audio_list_path:
            raise ValueError("Mode playlist butuh file list concat audio.")
        cmd += ["-f", "concat", "-safe", "0", "-i", str(audio_list_path)]
        cmd += [
            "-filter_complex", audio_filter,
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", _AUDIO_BITRATE,
            "-ar", "44100", "-ac", "2",
        ]
    else:  # none
        cmd += ["-map", "0:v:0", "-an", "-c:v", "copy"]

    cmd += [
        "-t", f"{target:.3f}",
        "-movflags", "+faststart",
        "-progress", "pipe:1", "-stats_period", "0.25", "-nostats",
        output,
    ]
    return cmd


# ------------------------------------------------------------------
# Orkestrasi export
# ------------------------------------------------------------------

def run_export(settings: ExportSettings, progress_cb=None, log_cb=None,
               stop_check=None) -> str:
    """Jalankan export penuh. Return path output (str).

    progress_cb(pct: int, message: str) — unit 0..70, final 70..100,
    100 hanya saat selesai. log_cb(text: str). stop_check() -> bool.
    Raise CancelledExport bila dibatalkan, RuntimeError pesan
    Indonesia bila gagal. Output parsial saat batal/gagal dihapus,
    folder temp selalu dibersihkan.
    """
    def _log(message: str) -> None:
        if log_cb is not None:
            log_cb(message)

    def _progress(pct: int, message: str) -> None:
        if progress_cb is not None:
            progress_cb(max(0, min(100, int(pct))), message)

    def _stopped() -> bool:
        try:
            return bool(stop_check and stop_check())
        except Exception:  # noqa: BLE001
            return False

    output_path = Path(str(settings.output))
    tempdir: str | None = None
    # Output hanya boleh dihapus saat batal/gagal kalau tahap final
    # sudah mulai menulisnya; kegagalan validasi awal tidak boleh
    # menghapus file lama user yang kebetulan bernama sama.
    output_started = False
    try:
        _check_settings_choices(settings)
        if _stopped():
            raise CancelledExport("Export dibatalkan sebelum mulai.")
        source_path = Path(str(settings.source))
        if not source_path.exists():
            raise RuntimeError(f"File video sumber tidak ditemukan: {settings.source}")
        if output_path.resolve() == source_path.resolve():
            raise RuntimeError(
                "File hasil tidak boleh sama dengan file sumber. "
                "Pilih nama/folder hasil yang lain."
            )

        info = probe_video(str(source_path))
        problem = validate_crossfade(info["duration"], settings.crossfade)
        if problem:
            raise RuntimeError(problem)
        if info["width"] <= 0 or info["height"] <= 0:
            raise RuntimeError(
                f"Ukuran video sumber tidak terbaca: {settings.source}"
            )

        # --- Audio: probe durasi, tentukan target akhir. ---
        audio_files = [str(p) for p in (settings.audio_files or [])]
        audio_total = 0.0
        if settings.audio_mode in ("single", "playlist"):
            if not audio_files:
                raise RuntimeError(
                    "Mode audio dipilih tapi belum ada file audio. "
                    "Pilih file audio dulu atau ubah mode audio jadi tanpa audio."
                )
            if settings.audio_mode == "single":
                audio_files = audio_files[:1]
            for audio_path in audio_files:
                if not Path(audio_path).exists():
                    raise RuntimeError(f"File audio tidak ditemukan: {audio_path}")
                audio_total += float(probe_audio(audio_path)["duration"] or 0)
            if audio_total <= 0:
                raise RuntimeError("Durasi audio tidak terbaca (0 detik).")
        try:
            target = resolve_target_seconds(
                settings.target_seconds, settings.audio_mode, audio_total
            )
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
        # Salinan settings dengan target final (preset None teratasi).
        effective = ExportSettings(
            source=str(source_path),
            output=str(output_path),
            crossfade=float(settings.crossfade),
            target_seconds=target,
            resolution=settings.resolution,
            quality=settings.quality,
            audio_mode=settings.audio_mode,
            audio_files=audio_files,
            audio_order=settings.audio_order,
        )
        unit_seconds = unit_duration(info["duration"], effective.crossfade)
        repeats = loop_count(target, unit_seconds)
        out_w, out_h = output_dimensions(info["width"], info["height"],
                                         effective.resolution)
        _log(
            f"LoopStudio: sumber {info['width']}x{info['height']} "
            f"{info['duration']:.1f} detik, crossfade "
            f"{effective.crossfade:g} detik, unit {unit_seconds:.1f} detik "
            f"x{repeats}, target {target:.0f} detik, output "
            f"{out_w}x{out_h}, kualitas {effective.quality}, "
            f"audio {effective.audio_mode}."
        )

        tempdir = tempfile.mkdtemp(prefix="loopstudio_")
        workdir = Path(tempdir)

        def _run_stage(cmd, stage_seconds, pct_base, pct_span, message):
            def _on_pct(pct, _done):
                _progress(pct_base + pct * pct_span / 100, message)
            returncode, stderr_tail = run_ffmpeg_with_progress(
                cmd, stage_seconds, _on_pct, stop_check,
            )
            if _stopped():
                raise CancelledExport(f"Export dibatalkan ({message}).")
            if returncode != 0:
                raise RuntimeError(
                    format_ffmpeg_error(returncode, stderr_tail)
                    + f"\n(Tahap: {message})"
                )

        # --- Tahap 1: render unit loop (encode sekali). ---
        _progress(0, "Membuat unit loop...")
        unit_path = workdir / "unit.mp4"
        unit_cmd = build_unit_command(effective, info, unit_path)
        _log("Render unit loop mulai...")
        _run_stage(unit_cmd, unit_seconds, 0, _UNIT_PCT_SPAN,
                   "Membuat unit loop...")
        _progress(_UNIT_PCT_SPAN, "Unit loop selesai, menyusun hasil...")
        _log("Render unit loop selesai.")

        # --- Siapkan list playlist (diulang menutup target). ---
        audio_list_path = None
        if effective.audio_mode == "playlist":
            ordered = list(audio_files)
            list_repeats = loop_count(target, audio_total)
            if effective.audio_order == "acak":
                # Acak ulang tiap pengulangan supaya urutan tidak
                # berulang persis sama berjam-jam.
                entries = []
                for _ in range(list_repeats):
                    shuffled = list(audio_files)
                    random.shuffle(shuffled)
                    entries.extend(shuffled)
            else:
                entries = ordered * list_repeats
            audio_list_path = write_concat_list(
                entries, workdir / "audio_list.txt"
            )
            _log(
                f"Playlist: {len(ordered)} file, urutan "
                f"{effective.audio_order}, diulang {list_repeats}x."
            )

        # --- Tahap 2: duplikat stream-copy + mux audio. ---
        if _stopped():
            raise CancelledExport("Export dibatalkan.")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        final_cmd = build_final_command(
            effective, unit_path, audio_list_path,
            unit_seconds=unit_seconds,
        )
        _log(f"Menyusun hasil akhir (loop x{repeats})...")
        output_started = True
        _run_stage(final_cmd, target, _UNIT_PCT_SPAN,
                   100 - _UNIT_PCT_SPAN, "Menyusun hasil akhir...")

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise RuntimeError(
                "Export selesai tanpa file hasil. Coba lagi, atau "
                "periksa ruang disk folder tujuan."
            )
        _progress(100, "Selesai.")
        _log(f"Selesai: {output_path}")
        return str(output_path)
    except CancelledExport:
        if output_started:
            _remove_partial(output_path)
        raise
    except RuntimeError:
        if output_started:
            _remove_partial(output_path)
        raise
    except ValueError as exc:
        if output_started:
            _remove_partial(output_path)
        raise RuntimeError(str(exc)) from exc
    finally:
        if tempdir:
            shutil.rmtree(tempdir, ignore_errors=True)


def _remove_partial(output_path: Path) -> None:
    """Hapus output parsial saat batal/gagal (best-effort)."""
    try:
        if output_path.exists():
            output_path.unlink()
    except OSError:
        pass
