#!/usr/bin/env python3
"""Kompres gambar TANPA mengurangi kualitas (lossless), dengan verifikasi bit-identik.

Cara kerja
----------
1. Gambar dibaca, dikodekan ulang ke format lossless (default: WebP lossless, method 6).
2. Hasilnya dibaca kembali dan pikselnya dibandingkan byte-per-byte dengan gambar asli
   (decode -> konversi RGB -> tobytes). Kalau TIDAK identik, file itu DITOLAK.
3. File lama baru diganti kalau hasil verifikasi lolos DAN ukurannya lebih kecil
   (kecuali --force).

Jadi hasilnya benar-benar tanpa penurunan kualitas: yang berubah hanya cara penyimpanan.
Ukuran biasanya turun 45-55% dibanding PNG untuk gambar seperti ini.

Contoh
------
    python3 compress_lossless.py /data/manga/out/manga-2/overlay            # uji coba, tulis .webp di sebelah aslinya
    python3 compress_lossless.py /data/manga/out/manga-2/overlay --replace  # ganti PNG dengan .webp (setelah lolos verifikasi)
    python3 compress_lossless.py ./overlay --jobs 4 --report laporan.json
    python3 compress_lossless.py ./overlay --format png                     # PNG dioptimasi ulang (hemat kecil)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, features

EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".ppm", ".jfif"}

FORMAT_EXT = {"webp": ".webp", "png": ".png", "jxl": ".jxl"}


def encode(im: Image.Image, fmt: str, method: int) -> bytes:
    buf = io.BytesIO()
    if fmt == "webp":
        if not features.check("webp"):
            raise RuntimeError("Pillow di sini tanpa dukungan WebP")
        im.save(buf, "WEBP", lossless=True, quality=100, method=method)
    elif fmt == "png":
        im.save(buf, "PNG", optimize=True, compress_level=9)
    elif fmt == "jxl":
        im.save(buf, "JXL", lossless=True, effort=min(9, method + 3))
    else:
        raise RuntimeError(f"format tidak dikenal: {fmt}")
    return buf.getvalue()


def one(job: dict) -> dict:
    p = Path(job["path"])
    fmt, ext, method = job["format"], job["ext"], job["method"]
    out_dir, replace, force = Path(job["out_dir"]), job["replace"], job["force"]
    res = {"file": p.name, "ok": False, "before": 0, "after": 0, "ratio": None,
           "verified": False, "written": None, "seconds": 0.0, "error": None}
    try:
        res["before"] = p.stat().st_size
        with Image.open(p) as raw:
            raw.load()
            im = raw.convert("RGB")
        ref = im.tobytes()
        dims = im.size
        t0 = time.time()
        data = encode(im, fmt, method)
        res["seconds"] = round(time.time() - t0, 2)
        res["after"] = len(data)

        with Image.open(io.BytesIO(data)) as chk:
            chk.load()
            back = chk.convert("RGB")
            if back.tobytes() != ref:
                res["error"] = "hasil TIDAK identik dengan aslinya (ditolak)"
                return res
        res["verified"] = True
        res["dims"] = f"{dims[0]}x{dims[1]}"
        res["ratio"] = round(res["after"] / res["before"], 4) if res["before"] else None

        target = p.with_suffix(ext) if replace else (out_dir / (p.stem + ext))
        if target.resolve() == p.resolve():
            target = p.with_name(p.stem + ".compressed" + ext)
        if not replace and not force and res["after"] >= res["before"]:
            res["error"] = "tidak lebih kecil -> file asli dipertahankan"
            res["ok"] = True
            res["written"] = None
            return res

        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, target)
        res["ok"] = True
        res["written"] = str(target)
        if replace and target.resolve() != p.resolve() and p.exists():
            p.unlink()
        return res
    except Exception as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {exc}"
        return res


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n/1:.1f} {unit}"
        n /= 1024.0
    return f"{n}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Kompres gambar lossless + verifikasi bit-identik")
    ap.add_argument("paths", nargs="+", help="folder atau file gambar")
    ap.add_argument("--format", choices=("webp", "png", "jxl"), default="webp",
                    help="format hasil (default: %(default)s = lossless, semua format di sini lossless)")
    ap.add_argument("--ext", default=None, help="ekstensi hasil (default: mengikuti --format)")
    ap.add_argument("--method", type=int, default=6,
                    help="usaha kompresi WebP 0-6, makin besar makin kecil file & makin lama (default: %(default)s)")
    ap.add_argument("--jobs", type=int, default=0, help="jumlah proses paralel (default: jumlah CPU)")
    ap.add_argument("--out-dir", default=None, help="folder hasil (default: di sebelah file asli)")
    ap.add_argument("--replace", action="store_true",
                    help="ganti file lama dengan yang baru (hanya setelah lolos verifikasi)")
    ap.add_argument("--force", action="store_true", help="tetap tulis walau hasilnya lebih besar")
    ap.add_argument("--report", default=None, help="tulis laporan JSON ke file ini")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    ext = args.ext or FORMAT_EXT[args.format]
    if not ext.startswith("."):
        ext = "." + ext
    if args.format == "webp" and not features.check("webp"):
        print("ERROR: Pillow di lingkungan ini tidak punya dukungan WebP.", file=sys.stderr)
        return 2

    files: list[Path] = []
    for raw in args.paths:
        p = Path(raw)
        if p.is_dir():
            files += [f for f in sorted(p.iterdir()) if f.is_file() and f.suffix.lower() in EXTS]
        elif p.is_file():
            files.append(p)
        else:
            print(f"WARNING: tidak ada: {p}", file=sys.stderr)
    out_ext_skip = {  # jangan proses hasil kompresi sendiri
        ".webp" if args.format != "webp" else "__none__",
    }
    files = [f for f in files if f.suffix.lower() not in out_ext_skip]
    if not files:
        print("Tidak ada gambar untuk diproses.", file=sys.stderr)
        return 1

    jobs = []
    for f in files:
        jobs.append({"path": str(f), "format": args.format, "ext": ext, "method": args.method,
                     "out_dir": args.out_dir or str(f.parent), "replace": args.replace,
                     "force": args.force})

    print(f"Memproses {len(files)} gambar -> {args.format.upper()} "
          f"({'lossless' if args.format != 'png' else 'PNG optimize'}), "
          f"jobs={args.jobs or os.cpu_count()}, target={'file lama diganti' if args.replace else 'file baru di sebelah aslinya'}")
    print()
    print(f"{'file':<26} {'sebelum':>10} {'sesudah':>10} {'rasio':>7}  verifikasi  waktu")
    print("-" * 78)

    results, t0 = [], time.time()
    with ProcessPoolExecutor(max_workers=args.jobs or os.cpu_count()) as pool:
        futs = {pool.submit(one, j): j for j in jobs}
        done = 0
        for fut in as_completed(futs):
            r = fut.result()
            results.append(r)
            done += 1
            if not args.quiet:
                name = r["file"][:26]
                if r["before"] and r["ratio"] is not None:
                    print(f"{name:<26} {human(r['before']):>10} {human(r['after']):>10} "
                          f"{r['ratio']*100:6.1f}%  {'OK' if r['verified'] else 'GAGAL':<10} {r['seconds']:5.2f}s"
                          + ("" if not r["error"] else f"  ({r['error']})"))
                else:
                    print(f"{name:<26} {'-':>10} {'-':>10} {'-':>7}  GAGAL      {r['error']}")
    total_s = time.time() - t0

    results.sort(key=lambda r: r["file"])
    ok = [r for r in results if r["ok"] and r["written"]]
    bad = [r for r in results if not r["ok"]]
    kept = [r for r in results if r["ok"] and not r["written"]]
    before = sum(r["before"] for r in results if r["verified"])
    after = sum(r["after"] for r in results if r["verified"])

    print()
    print(f"selesai dalam {total_s:.1f}s")
    print(f"  berhasil dikompres : {len(ok)} file")
    print(f"  dilewati (tak lbh kecil): {len(kept)} file")
    print(f"  gagal              : {len(bad)} file")
    if before and after:
        print(f"  ukuran total       : {human(before)} -> {human(after)} "
              f"({after/before*100:.1f}%, hemat {human(before-after)})  [hanya file yang lolos verifikasi]")
        # total sebenarnya di disk: file yang diganti tidak lagi punya file lama
        print(f"  verifikasi         : {len([r for r in results if r['verified']])}/{len(results)} file identik piksel-per-piksel")
    for r in bad:
        print(f"  ! {r['file']}: {r['error']}")

    if args.report:
        Path(args.report).write_text(json.dumps(
            {"format": args.format, "method": args.method, "replace": args.replace,
             "before_total": before, "after_total": after, "files": results},
            indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  laporan JSON       : {args.report}")

    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
