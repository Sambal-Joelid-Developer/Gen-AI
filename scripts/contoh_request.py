"""Panggil endpoint forecast dengan data nyata dari master CSV.
Pakai:  python scripts/contoh_request.py --url http://localhost:7860 --tanggal 2026-11-01 [--target 0.9] [--api-key API_KEY] [--token HF_TOKEN]
Data  : tests/data/master_cervino_long.csv dan master_cervino_wide.csv (atau --data-dir).
"""
import argparse, json, sys, urllib.request, urllib.error
from pathlib import Path
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://localhost:7860")
ap.add_argument("--tanggal", default="2026-11-01")
ap.add_argument("--target", type=float, default=0.8)
ap.add_argument("--data-dir", default=str(Path(__file__).resolve().parents[1] / "tests" / "data"))
ap.add_argument("--api-key", default=None, help="API key untuk header X-API-Key")
ap.add_argument("--token", default=None, help="Token HF (hanya bila Space private)")
ap.add_argument("--simpan", default=None, help="Simpan payload ke file JSON")
a = ap.parse_args()

d = Path(a.data_dir)
long = pd.read_csv(d / "master_cervino_long.csv", parse_dates=["date"])
wide = pd.read_csv(d / "master_cervino_wide.csv", parse_dates=["date"])
if "outlier_cap" in long: long = long.rename(columns={"outlier_cap": "is_spike"})
if "n_pel_imputed" not in wide: wide["n_pel_imputed"] = wide["is_synthetic"]
H = pd.Timestamp(a.tanggal)
l, w = long[long["date"] < H], wide[wide["date"] < H]

body = {"cabang": "Cervino", "tanggal": a.tanggal, "target_layanan": a.target,
        "riwayat_komoditas": [{"tanggal": str(r.date.date()), "komoditas": r.item, "pemakaian": float(r.pemakaian),
                               "harga": float(r.harga), "is_synthetic": int(r.is_synthetic), "is_spike": int(r.is_spike)}
                              for r in l.itertuples()],
        "riwayat_harian": [{"tanggal": str(r.date.date()),
                            "pelanggan_online": None if (r.n_pel_imputed == 1 or pd.isna(r.n_pelanggan_online)) else float(r.n_pelanggan_online)}
                           for r in w.itertuples()]}
if a.simpan:
    Path(a.simpan).write_text(json.dumps(body), encoding="utf-8"); print("payload disimpan:", a.simpan)

headers = {"Content-Type": "application/json"}
if a.api_key: headers["X-API-Key"] = a.api_key
if a.token: headers["Authorization"] = f"Bearer {a.token}"
req = urllib.request.Request(a.url.rstrip("/") + "/api/v1/forecast", data=json.dumps(body).encode(), headers=headers, method="POST")
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        j = json.load(r)
except urllib.error.HTTPError as e:
    print("HTTP", e.code); print(e.read().decode()[:1500]); sys.exit(1)

print(f"tanggal={j['tanggal']} versi={j['versi_model']} target={j['target_layanan']} fallback={j['fallback']}")
print(pd.DataFrame(j["hasil"])[["komoditas", "prediksi", "saran_stok", "sumber"]].to_string(index=False))
