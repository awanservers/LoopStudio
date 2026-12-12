"""LoopStudio — video pendek jadi loop mulus berjam-jam.

Teknik: satu unit loop dibuat dengan crossfade (xfade) antara ekor
dan kepala video sumber, lalu unit itu diduplikat dengan stream copy
sepanjang target. Audio di-mux terpisah (tidak ikut loop video).
"""

__version__ = "0.1.1"
APP_NAME = "LoopStudio"
