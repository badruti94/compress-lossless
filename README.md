# compress-lossless

Kompres gambar **tanpa menurunkan kualitas**: gambar dikodekan ulang ke format lossless (default
WebP lossless), lalu hasilnya diverifikasi piksel-per-piksel terhadap asli. File hanya diganti kalau
verifikasi lolos dan ukurannya benar-benar lebih kecil.

## Cara kerja

1. Gambar dibaca, dikodekan ulang ke format lossless (default `webp` method 6).
2. Hasilnya didekode lagi dan dibandingkan byte-per-byte dengan gambar asli.
3. File lama baru diganti kalau identik **dan** lebih kecil (kecuali `--force`).

Untuk PNG, penghematan biasanya tipis; untuk WebP lossless penurunannya jauh lebih besar.

## Pemakaian

```bash
# uji coba: tulis .webp di sebelah file asli, file asli tidak disentuh
python3 compress_lossless.py ./gambar

# ganti file asli setelah lolos verifikasi
python3 compress_lossless.py ./gambar --replace

# paralel + laporan JSON
python3 compress_lossless.py ./gambar --jobs 4 --report laporan.json

# optimasi ulang sebagai PNG
python3 compress_lossless.py ./gambar --format png
```

## Opsi

| Opsi | Keterangan |
|---|---|
| `--replace` | ganti file asli kalau hasil verifikasi lolos |
| `--jobs N` | jumlah proses paralel |
| `--report FILE` | tulis ringkasan hasil ke JSON |
| `--format webp\|png` | format keluaran (default `webp`) |
| `--force` | tetap tulis walau ukuran tidak lebih kecil |

Dependensi: Python 3.9+ dan Pillow.

MIT License — lihat [LICENSE](LICENSE).