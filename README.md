# LoopStudio v0.1.1

Aplikasi Windows ringan untuk mengubah **video pendek menjadi video
loop panjang** yang sambungannya halus, pakai ffmpeg.

## Konsep

1. Pilih 1 video pendek (misal hujan, api, atau suasana alam 8 detik).
2. Awal dan akhir video disatukan dengan **crossfade**, jadi satu unit
   loop yang akhir dan awalnya menyatu tanpa lompatan gambar.
3. Unit loop itu diduplikat tanpa render ulang sampai durasi target
   tercapai, misalnya 1 jam atau 10 jam. Export tetap cepat karena
   yang di-render hanya satu unit pendek.
4. Audio bisa tanpa suara, satu file yang di-loop, atau playlist
   (urut atau acak). Durasi hasil juga bisa mengikuti total audio.

Catatan jujur: selama crossfade, gambar awal dan akhir terlihat
bersamaan (berbayang). Cocok untuk video suasana dan gerakan pelan,
kurang cocok untuk gerakan cepat. Video sumber harus lebih panjang
dari dua kali durasi crossfade.

## Cara pakai

1. **Pilih Video**: pilih file MP4, MKV, MOV, WEBM, atau AVI. Info
   durasi, resolusi, dan thumbnail frame pertama tampil untuk cek.
2. **Pengaturan Loop**: pilih crossfade (0,5 sampai 3 detik), durasi
   target (5 menit sampai 10 jam, atau ikut durasi audio), resolusi
   (ikut sumber, 720p, Full HD), dan kualitas (Cepat H.264 atau
   Kecil H.265).
3. **Audio**: tanpa audio, satu file di-loop, atau playlist.
4. **Lokasi Simpan**: pilih folder output (sengaja kosong, supaya
   hasil tidak lupa tersimpan di mana), cek nama file dan ringkasan,
   lalu klik **Mulai Export**.
5. **Proses**: pantau persen dan log. Export bisa dibatalkan, dan
   setelah selesai folder hasil bisa langsung dibuka.

## Cara build

Butuh Python 3.11 dan ffmpeg + ffprobe di PATH (atau di folder
`ffmpeg/bin/`).

```powershell
pip install -r requirements.txt
pip install pytest
python -m pytest tests/ -v
python main.py
```

Build exe Windows portable (satu file, tanpa install):

```powershell
pyinstaller --noconfirm --clean --windowed --onefile --name LoopStudio --add-binary "ffmpeg/bin/ffmpeg.exe;." --add-binary "ffmpeg/bin/ffprobe.exe;." main.py
```

Hasilnya di `dist/LoopStudio.exe`. Di GitHub, workflow
`.github/workflows/build-windows.yml` menjalankan semua tes lalu
membangun exe yang sama setiap tag `v*` di-push, dan mengunggahnya
ke GitHub Release dengan nama `LoopStudio-<tag>.exe`.

Exe tidak ditandatangani sertifikat code-signing, jadi peringatan
Windows SmartScreen "Unknown Publisher" itu normal. Klik
**More info**, lalu **Run anyway**.
