"""API ML Sambal Joelid (Cervino): POST /api/v1/forecast, GET /health."""
from __future__ import annotations
import logging, os, secrets
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from . import features as F
from .predictor import Predictor
from .schemas import ForecastRequest, ForecastResponse, HasilKomoditas

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("forecast")
MODEL_DIR = Path(os.environ.get("CERVINO_MODEL_DIR", Path(__file__).resolve().parents[1] / "models"))
SERING_HABIS_MIN_HARI = int(os.environ.get("SERING_HABIS_MIN_HARI", 3))   # ASUMSI: >= 3 dari 14 hari; konfirmasi ke tim

STATE: dict = {"predictor": None, "error": None}


@asynccontextmanager
async def lifespan(_):
    STATE["predictor"], STATE["error"] = None, None
    try:
        STATE["predictor"] = Predictor(MODEL_DIR)
        log.info("model dimuat: %s", STATE["predictor"].versi)
    except Exception as e:                       # layanan tetap hidup; /forecast memakai cadangan
        STATE["error"] = f"{type(e).__name__}: {e}"
        log.exception("gagal memuat model")
    yield


app = FastAPI(title="Sambal Joelid - API Prediksi Stok", version="1.0.0", lifespan=lifespan)
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class _AuthError(Exception):
    def __init__(self, status: int, kode: str, pesan: str):
        self.status, self.kode, self.pesan = status, kode, pesan


def _err(status, kode, pesan, **rinci):
    return JSONResponse(status_code=status, content={"error": {"kode": kode, "pesan": pesan, **rinci}})


@app.exception_handler(_AuthError)
async def _h_auth(_, e: _AuthError):
    return _err(e.status, e.kode, e.pesan)


def _verifikasi_api_key(x_api_key: str | None = Security(_api_key_header)) -> None:
    kunci = os.environ.get("API_KEY") or ""
    if not kunci:
        if os.environ.get("ALLOW_NO_AUTH") == "1":
            return
        raise _AuthError(503, "AUTH_BELUM_DIKONFIGURASI", "API_KEY belum dikonfigurasi pada server.")
    if not x_api_key or not secrets.compare_digest(x_api_key.encode("utf-8"), kunci.encode("utf-8")):
        raise _AuthError(401, "TIDAK_BERWENANG", "API key tidak valid.")


@app.exception_handler(F.DataKurang)
async def _h_data_kurang(_, e: F.DataKurang):
    d = dict(e.detail); kode = d.pop("kode"); pesan = d.pop("pesan")
    return _err(422, kode, pesan, **d)


@app.exception_handler(RequestValidationError)
async def _h_validasi(_, e: RequestValidationError):
    rinci = [{"lokasi": ".".join(str(x) for x in er["loc"] if x != "body"), "pesan": er["msg"]} for er in e.errors()[:20]]
    return _err(422, "REQUEST_TIDAK_VALID", "Format request tidak valid.", rincian=rinci)


@app.get("/health")
def health():
    p = STATE["predictor"]
    if p is None:
        return JSONResponse(status_code=503, content={"status": "model_tidak_dimuat", "error": STATE["error"]})
    return {"status": "ok", "versi_model": p.versi, "komponen": p.komponen_nama, "jumlah_fitur": len(p.fitur)}


def _frames(req: ForecastRequest):
    L = pd.DataFrame([r.model_dump() for r in req.riwayat_komoditas]).rename(columns={"tanggal": "date", "komoditas": "item"})
    L["item"] = L["item"].str.strip().str.lower()
    L["date"] = pd.to_datetime(L["date"])
    W = pd.DataFrame([r.model_dump() for r in req.riwayat_harian] or [], columns=["tanggal", "pelanggan_online"])
    W = W.rename(columns={"tanggal": "date", "pelanggan_online": "n_pelanggan_online"})
    W["date"] = pd.to_datetime(W["date"])
    W["n_pelanggan_online"] = pd.to_numeric(W["n_pelanggan_online"], errors="coerce")
    W["n_pel_imputed"] = W["n_pelanggan_online"].isna().astype(int)
    harga = {k.strip().lower(): float(v) for k, v in (req.harga or {}).items()} or None
    return L, W, harga


@app.post("/api/v1/forecast", response_model=ForecastResponse, dependencies=[Depends(_verifikasi_api_key)])
def forecast(req: ForecastRequest):
    p: Predictor | None = STATE["predictor"]
    cabang_ok = [c.lower() for c in p.cabang] if p else ["cervino"]
    if req.cabang.strip().lower() not in cabang_ok:
        raise F.DataKurang(f"Cabang '{req.cabang}' belum didukung.", cabang_didukung=["Cervino"])
    L, W, harga = _frames(req)
    H = pd.Timestamp(req.tanggal)

    fallback, alasan, Fx = False, None, None
    Fx = F.make_features(L, W, H, harga_target=harga)            # DataKurang -> 422 (handler di atas)
    try:
        if p is None:
            raise RuntimeError(f"model tidak dimuat ({STATE['error']})")
        hasil = p.predict(Fx, req.target_layanan)
    except Exception as e:
        log.exception("prediksi model gagal; memakai cadangan")
        fallback, alasan = True, f"{type(e).__name__}: {e}"[:200]
        pb = p or Predictor.__new__(Predictor)
        try:
            hasil = pb.baseline_dari_fitur(Fx, req.target_layanan) if p else _baseline_tanpa_model(Fx, req.target_layanan)
        except Exception:
            hasil = _baseline_tanpa_model(Fx, req.target_layanan)

    habis = {k.strip().lower(): int(v) for k, v in (req.hari_habis_14 or {}).items()}
    out = []
    for r in hasil.itertuples(index=False):
        out.append(HasilKomoditas(
            komoditas=r.item, prediksi=float(r.prediksi), saran_stok=int(r.saran_stok),
            sering_habis=(habis[r.item] >= SERING_HABIS_MIN_HARI) if r.item in habis else None,
            sumber=r.sumber, catatan=r.catatan))
    log.info("forecast cabang=%s tanggal=%s target=%s fallback=%s", req.cabang, req.tanggal, req.target_layanan, fallback)
    return ForecastResponse(cabang="Cervino", tanggal=req.tanggal, versi_model=p.versi if p else "tidak_dimuat",
                            target_layanan=req.target_layanan, fallback=fallback, alasan_fallback=alasan, hasil=out)


def _baseline_tanpa_model(Fx, target):
    import numpy as np
    z = {0.8: 0.84, 0.9: 1.28}[target]
    b = Fx["roll_mean_28"].to_numpy(float)
    s = np.ceil(b + z * Fx["roll_std_14"].fillna(0).to_numpy(float)).astype(int)
    return pd.DataFrame({"item": Fx["item"], "prediksi": b.round(2), "saran_stok": s,
                         "sumber": "baseline", "catatan": "cadangan: rata-rata 28 hari"})
