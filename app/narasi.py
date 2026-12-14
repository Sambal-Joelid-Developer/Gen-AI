"""POST /api/v1/narasi: angka prediksi -> narasi insight (Gemini, cadangan template)."""
from __future__ import annotations

import json, logging, os, re, urllib.request
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .schemas import ErrorResponse, HasilKomoditas

log = logging.getLogger("forecast.narasi")
router = APIRouter()
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"


class NarasiRequest(BaseModel):        # field lain diabaikan: respons /forecast bisa dikirim utuh
    cabang: str = Field(max_length=50)
    tanggal: date
    hasil: list[HasilKomoditas] = Field(min_length=1, max_length=100)

    model_config = {"json_schema_extra": {"example": {
        "cabang": "Cervino",
        "tanggal": "2026-11-01",
        "hasil": [
            {"komoditas": "ayam", "prediksi": 20, "saran_stok": 25, "sering_habis": True, "sumber": "model"},
            {"komoditas": "nasi", "prediksi": 42.5, "saran_stok": 48, "sumber": "model"},
        ],
    }}}


class Narasi(BaseModel):
    ringkasan: str = Field(min_length=1, max_length=800)
    rekomendasi: list[str] = Field(min_length=1, max_length=5)


class NarasiResponse(Narasi):
    cabang: str
    tanggal: date
    sumber: Literal["gemini", "template"]
    model: Optional[str] = None


def _fakta(req: NarasiRequest) -> dict:
    top = sorted(req.hasil, key=lambda h: h.saran_stok, reverse=True)[:5]
    habis = [h.komoditas for h in req.hasil if h.sering_habis]
    return {
        "cabang": req.cabang,
        "tanggal": req.tanggal.isoformat(),
        "jumlah_menu": len(req.hasil),
        "stok_terbanyak": [{"menu": h.komoditas, "perkiraan_pakai": round(h.prediksi),
                            "saran_stok": h.saran_stok} for h in top],
        "jumlah_stok_terbanyak": len(top),
        "sering_habis": habis,
        "jumlah_sering_habis": len(habis),
    }


def _template(f: dict) -> Narasi:
    daftar = ", ".join(f"{x['menu']} ({x['saran_stok']})" for x in f["stok_terbanyak"])
    rek = [f"Siapkan stok terbanyak untuk: {daftar}."]
    if f["sering_habis"]:
        rek.append(f"Pantau menu yang sering habis: {', '.join(f['sering_habis'])}.")
    return Narasi(ringkasan=f"Saran stok {f['tanggal']} untuk cabang {f['cabang']} mencakup "
                            f"{f['jumlah_menu']} menu.", rekomendasi=rek)


def _angka(teks: str) -> set[int]:
    return {int(x) for x in re.findall(r"\d+", teks)}


def _gemini(f: dict, key: str, model: str) -> Narasi:
    prompt = (
        "Anda membantu penanggung jawab warung pecel lele. Tulis insight stok dalam Bahasa Indonesia "
        "yang singkat dan sederhana. Pakai HANYA angka dan nama menu dari DATA; jangan menghitung "
        "angka baru dan jangan mengarang penyebab. Angka adalah perkiraan, bukan kepastian. "
        'Balas JSON: {"ringkasan": string, "rekomendasi": [maksimal 3 string]}.\n'
        "DATA: " + json.dumps(f, ensure_ascii=False))
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"}}
    req = urllib.request.Request(URL.format(model), data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=float(os.environ.get("GEMINI_TIMEOUT", 20))) as r:
        parts = json.load(r)["candidates"][0]["content"]["parts"]
    n = Narasi.model_validate_json("".join(p.get("text", "") for p in parts if not p.get("thought")))
    asing = _angka(" ".join([n.ringkasan, *n.rekomendasi])) - _angka(json.dumps(f))
    if asing:
        raise ValueError(f"angka di luar data: {sorted(asing)}")
    return n


@router.post(
    "/api/v1/narasi",
    response_model=NarasiResponse,
    summary="Buat narasi stok datar",
    description=(
        "Kirim cabang, tanggal, dan hasil[] (1–100 item); respons forecast utuh boleh diteruskan karena field ekstra diabaikan. "
        "Menghasilkan ringkasan dan rekomendasi dalam respons datar, bukan objek narasi bertingkat. "
        "Jika Gemini gagal atau jawabannya ditolak, sumber=template dan model=null; tetap HTTP 200. Wajib X-API-Key."
    ),
    responses={
        200: {"description": "Narasi stok datar dari Gemini atau template.", "content": {"application/json": {"example": {
            "ringkasan": "Saran stok Cervino: ayam 25 porsi dan nasi 48 porsi.",
            "rekomendasi": ["Siapkan ayam 25 porsi dan nasi 48 porsi."],
            "cabang": "Cervino", "tanggal": "2026-11-01", "sumber": "gemini", "model": "gemini-3.5-flash-lite",
        }}}},
        401: {"model": ErrorResponse, "description": "API key tidak valid atau tidak dikirim."},
        422: {"model": ErrorResponse, "description": "Format request tidak valid."},
        503: {"model": ErrorResponse, "description": "Autentikasi belum dikonfigurasi."},
        500: {"description": "Error internal tak tertangani; body tidak dijamin berformat JSON."},
    },
)
def narasi(req: NarasiRequest):
    f = _fakta(req)
    key = os.environ.get("GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    hasil, sumber = None, "template"
    if key:
        try:
            hasil, sumber = _gemini(f, key, model), "gemini"
        except Exception as e:
            log.warning("Gemini gagal, pakai template: %s: %s", type(e).__name__, e)
    hasil = hasil or _template(f)
    return NarasiResponse(**hasil.model_dump(), cabang=req.cabang, tanggal=req.tanggal,
                          sumber=sumber, model=model if sumber == "gemini" else None)
