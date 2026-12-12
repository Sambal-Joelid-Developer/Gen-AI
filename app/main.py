"""API ML Sambal Joelid (Cervino): POST /api/v1/forecast, GET /health."""
from __future__ import annotations
import logging, os
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from . import features as F
from .auth import AuthError, verify_api_key
from . import narasi
from .predictor import Predictor
from .schemas import (
    ChatRequest,
    ChatResponse,
    ErrorResponse,
    ForecastRequest,
    ForecastResponse,
    HasilKomoditas,
    IntentRequest,
    IntentResponse,
    NarrativeRequest,
    NarrativeResponse,
    RAGStatusResponse,
    RingkasanStatistik,
)
from .services.gemini_client import GeminiService
from .services.narrative_service import NarrativeService
from .services.rag_service import RAGService
from .services.intent_service import IntentService
from .services.chatbot_service import ChatbotService

# Load .env file jika ada (tidak override env yang sudah diset)
load_dotenv(override=False)

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("forecast")
MODEL_DIR = Path(os.environ.get("CERVINO_MODEL_DIR", Path(__file__).resolve().parents[1] / "models"))
KNOWLEDGE_DIR = os.environ.get("KNOWLEDGE_DIR")  # None = default ke knowledge/ di repo
SERING_HABIS_MIN_HARI = int(os.environ.get("SERING_HABIS_MIN_HARI", 3))   # ASUMSI: >= 3 dari 14 hari; konfirmasi ke tim

STATE: dict = {"predictor": None, "error": None, "gemini": None, "narrative": None, "rag": None, "intent": None, "chatbot": None}

ERROR_RESPONSES = {
    401: {"model": ErrorResponse, "description": "API key tidak valid atau tidak dikirim."},
    422: {"model": ErrorResponse, "description": "Format request tidak valid atau data riwayat kurang."},
    503: {"model": ErrorResponse, "description": "Autentikasi belum dikonfigurasi atau layanan belum tersedia."},
}


@asynccontextmanager
async def lifespan(_):
    STATE["predictor"], STATE["error"], STATE["gemini"], STATE["narrative"] = None, None, None, None
    STATE["rag"], STATE["intent"], STATE["chatbot"] = None, None, None
    
    # Load model ML
    try:
        STATE["predictor"] = Predictor(MODEL_DIR)
        log.info("model dimuat: %s", STATE["predictor"].versi)
    except Exception as e:                       # layanan tetap hidup; /forecast memakai cadangan
        STATE["error"] = f"{type(e).__name__}: {e}"
        log.exception("gagal memuat model")
    
    # Initialize Gemini service (tidak gagal jika key belum diset)
    try:
        STATE["gemini"] = GeminiService()
        STATE["narrative"] = NarrativeService(STATE["gemini"])
    except Exception as e:
        log.warning(f"Gemini/Narrative service tidak dapat diinisialisasi: {e}")
    
    # Initialize RAG, Intent, Chatbot (Fase 3)
    try:
        STATE["rag"] = RAGService(KNOWLEDGE_DIR)
        STATE["intent"] = IntentService(STATE["gemini"])
        STATE["chatbot"] = ChatbotService(STATE["gemini"], STATE["intent"], STATE["rag"])
        log.info("RAG/Intent/Chatbot service initialized")
    except Exception as e:
        log.warning(f"RAG/Intent/Chatbot service tidak dapat diinisialisasi: {e}")
    
    yield


app = FastAPI(
    title="Sambal Joelid AI Service",
    version="2.0.0",
    description="""
# Layanan AI Terintegrasi untuk Sambal Joelid

Layanan ini menyediakan tiga komponen AI untuk mendukung operasional Sambal Joelid:

## 🎯 Fitur Utama

### 1. Prediksi Stok ML (Tersedia)
- Prediksi pemakaian komoditas per cabang menggunakan ensemble model (LightGBM + RF + ET)
- Rekomendasi stok pengaman dengan target service level 80% atau 90%
- Deteksi komoditas yang sering habis stok
- Fallback otomatis ke baseline jika model gagal

### 2. Narasi Bisnis Gemini (Tersedia - Fase 2)
- Generate narasi bisnis dari hasil prediksi dengan Gemini AI
- Statistik deterministik dan prioritas restock otomatis
- Anti-halusinasi: validasi ketat nama komoditas dan angka
- Fallback template jika Gemini tidak tersedia atau error
- Tiga gaya bahasa: ringkas, operasional, eksekutif

### 3. Intent & RAG Chatbot (Tersedia - Fase 3)
- Deteksi intent (sapaan, tanya menu, pemesanan, stok, outlet, komplain)
- RAG lightweight dengan TF-IDF hybrid (word + char n-grams)
- Knowledge base: 30 menu, FAQ outlet, SOP operasional
- Stateless chatbot dengan konteks live dari Express
- Jawaban berbasis konteks RAG; keluaran bebas Gemini belum memiliki validator fakta menyeluruh
- Fallback deterministik tanpa Gemini

## 🔐 Autentikasi

Endpoint `/api/v1/*` memerlukan API key; `/`, `/health`, `/docs`, `/redoc`, dan `/openapi.json` bersifat publik:

```
X-API-Key: your-api-key-here
```

Gunakan tombol **Authorize** 🔓 di bawah ini untuk memasukkan API key Anda.

## 📋 Format Error Standar

Semua error dikembalikan dalam format JSON:
```json
{
  "error": {
    "kode": "KODE_ERROR",
    "pesan": "Deskripsi error",
    "field_tambahan": "jika ada"
  }
}
```

Kode error yang mungkin:
- `TIDAK_BERWENANG` (401): API key tidak valid
- `REQUEST_TIDAK_VALID` (422): Format request salah
- `DATA_KURANG` (422): Data riwayat tidak lengkap
- `AUTH_BELUM_DIKONFIGURASI` (503): Server belum setup API key

## 📚 Dokumentasi
- Swagger UI: `/docs` (halaman ini)
- ReDoc: `/redoc`
- OpenAPI Schema: `/openapi.json`
- Status layanan: `/health`
    """,
    lifespan=lifespan,
    swagger_ui_parameters={
        "persistAuthorization": True,
        "displayRequestDuration": True,
        "docExpansion": "list",
        "defaultModelsExpandDepth": 1,
    },
    openapi_tags=[
        {"name": "Health", "description": "Health check dan status sistem"},
        {"name": "Forecast", "description": "Prediksi stok ML dengan ensemble model"},
        {"name": "Narrative", "description": "Narasi bisnis dari Gemini dengan anti-halusinasi (Fase 2)"},
        {"name": "Chatbot", "description": "Intent detection, RAG, dan chatbot stateless (Fase 3)"},
    ]
)

# CORS middleware
origins_str = os.environ.get("ALLOWED_ORIGINS", "*").strip()
allowed_origins = [o.strip() for o in origins_str.split(",") if o.strip()] if origins_str != "*" else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key", "Authorization"],
)


# Exception handlers
@app.exception_handler(AuthError)
async def handle_auth_error(_, e: AuthError):
    return JSONResponse(
        status_code=e.status_code,
        content={"error": {"kode": e.kode, "pesan": e.pesan}}
    )


@app.exception_handler(F.DataKurang)
async def handle_data_kurang(_, e: F.DataKurang):
    d = dict(e.detail)
    kode = d.pop("kode")
    pesan = d.pop("pesan")
    return JSONResponse(
        status_code=422,
        content={"error": {"kode": kode, "pesan": pesan, **d}}
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_, e: RequestValidationError):
    rinci = [
        {"lokasi": ".".join(str(x) for x in er["loc"] if x != "body"), "pesan": er["msg"]}
        for er in e.errors()[:20]
    ]
    return JSONResponse(
        status_code=422,
        content={"error": {"kode": "REQUEST_TIDAK_VALID", "pesan": "Format request tidak valid.", "rincian": rinci}}
    )


# Root endpoint - redirect ke docs
@app.get("/", include_in_schema=False)
def root():
    """Redirect ke dokumentasi Swagger."""
    return RedirectResponse(url="/docs")


@app.get(
    "/health",
    tags=["Health"],
    summary="Health check",
    description="""
Endpoint publik untuk memeriksa status layanan (tidak memerlukan API key).

**Response 200 (OK):**
- `status`: "ok" jika model berhasil dimuat
- `versi_model`: Versi model ML yang aktif (misal: "v2")
- `komponen`: Daftar nama file komponen model
- `jumlah_fitur`: Jumlah fitur yang digunakan model
- `layanan_ai`: Status layanan AI tambahan (Gemini, dll)

**Response 503 (Service Unavailable):**
- `status`: "model_tidak_dimuat"
- `error`: Deskripsi error saat memuat model
- Catatan: Layanan tetap dapat melayani `/forecast` dengan fallback baseline
    """,
    responses={
        200: {
            "description": "Layanan sehat, model dimuat",
            "content": {
                "application/json": {
                    "example": {
                        "status": "ok",
                        "versi_model": "v2",
                        "komponen": ["forecast_model_v2_1_lgb.joblib", "forecast_model_v2_2_rf.joblib", "forecast_model_v2_3_et.joblib"],
                        "jumlah_fitur": 41,
                        "layanan_ai": {"gemini": True}
                    }
                }
            }
        },
        503: {
            "description": "Model gagal dimuat (fallback tetap tersedia)",
            "content": {
                "application/json": {
                    "example": {
                        "status": "model_tidak_dimuat",
                        "error": "FileNotFoundError: meta.json tidak ditemukan",
                        "versi_model": "",
                        "komponen": [],
                        "jumlah_fitur": 0,
                        "layanan_ai": {"gemini": False}
                    }
                }
            }
        }
    }
)
def health():
    p = STATE["predictor"]
    gemini = STATE.get("gemini")
    rag = STATE.get("rag")
    
    layanan_ai = {
        "gemini": gemini.is_configured if gemini else False,
        "rag": {
            "ready": rag.ready if rag else False,
            "jumlah_dokumen": len(rag.documents) if rag else 0,
        }
    }
    
    if p is None:
        return JSONResponse(
            status_code=503,
            content={
                "status": "model_tidak_dimuat",
                "error": STATE["error"],
                "versi_model": "",
                "komponen": [],
                "jumlah_fitur": 0,
                "layanan_ai": layanan_ai
            }
        )
    
    return {
        "status": "ok",
        "versi_model": p.versi,
        "komponen": p.komponen_nama,
        "jumlah_fitur": len(p.fitur),
        "layanan_ai": layanan_ai
    }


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


@app.post(
    "/api/v1/forecast",
    response_model=ForecastResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Forecast"],
    summary="Prediksi stok komoditas",
    description="""
Prediksi pemakaian dan saran stok untuk 30 komoditas pada tanggal tertentu.

## 📊 Input
- **Riwayat komoditas**: Data pemakaian dan harga historis (minimal 28 hari)
- **Riwayat harian**: Jumlah pelanggan online (opsional)
- **Target service level**: 0.8 (80%) atau 0.9 (90%)
- **Harga target**: Harga komoditas pada tanggal prediksi (default: harga terakhir)
- **Hari habis**: Jumlah hari habis dalam 14 hari terakhir per komoditas (opsional)

## 🎯 Output
- **Prediksi**: Estimasi pemakaian per komoditas
- **Saran stok**: Rekomendasi jumlah stok dengan safety stock
- **Sering habis**: Flag komoditas yang sering habis (jika data hari_habis_14 dikirim)
- **Sumber**: "model" (prediksi ML) atau "baseline" (fallback)
- **Fallback**: True jika model error, menggunakan baseline rata-rata 28 hari

## 🔑 Autentikasi
Memerlukan header `X-API-Key` dengan API key yang valid.

## ⚠️ Error yang Mungkin
- **401 TIDAK_BERWENANG**: API key tidak valid
- **422 REQUEST_TIDAK_VALID**: Format request salah (validasi Pydantic)
- **422 DATA_KURANG**: Riwayat tidak lengkap (menu kurang, tanggal berlubang, < 28 hari)
- **503 AUTH_BELUM_DIKONFIGURASI**: Server belum setup API key
    """,
    responses={
        **ERROR_RESPONSES,
        200: {
            "description": "Prediksi berhasil",
            "content": {
                "application/json": {
                    "example": {
                        "cabang": "Cervino",
                        "tanggal": "2026-11-01",
                        "versi_model": "v2",
                        "target_layanan": 0.8,
                        "fallback": False,
                        "alasan_fallback": None,
                        "hasil": [
                            {
                                "komoditas": "nasi",
                                "prediksi": 42.5,
                                "saran_stok": 48,
                                "sering_habis": False,
                                "sumber": "model",
                                "catatan": None
                            },
                            {
                                "komoditas": "ayam",
                                "prediksi": 15.2,
                                "saran_stok": 18,
                                "sering_habis": True,
                                "sumber": "model",
                                "catatan": None
                            }
                        ]
                    }
                }
            }
        },
        401: {
            "model": ErrorResponse,
            "description": "API key tidak valid",
            "content": {
                "application/json": {
                    "example": {
                        "error": {
                            "kode": "TIDAK_BERWENANG",
                            "pesan": "API key tidak valid."
                        }
                    }
                }
            }
        },
        422: {
            "model": ErrorResponse,
            "description": "Data tidak valid",
            "content": {
                "application/json": {
                    "examples": {
                        "validation": {
                            "summary": "Format request tidak valid",
                            "value": {
                                "error": {
                                    "kode": "REQUEST_TIDAK_VALID",
                                    "pesan": "Format request tidak valid.",
                                    "rincian": [
                                        {"lokasi": "tanggal", "pesan": "Input should be a valid date"}
                                    ]
                                }
                            }
                        },
                        "data_kurang": {
                            "summary": "Data riwayat tidak lengkap",
                            "value": {
                                "error": {
                                    "kode": "DATA_KURANG",
                                    "pesan": "Riwayat minimal 28 hari sebelum tanggal prediksi.",
                                    "hari_tersedia": 20
                                }
                            }
                        }
                    }
                }
            }
        },
        503: {
            "description": "API key belum dikonfigurasi",
            "model": ErrorResponse,
            "content": {
                "application/json": {
                    "example": {
                        "error": {
                            "kode": "AUTH_BELUM_DIKONFIGURASI",
                            "pesan": "API_KEY belum dikonfigurasi pada server."
                        }
                    }
                }
            }
        }
    }
)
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
    
    # Generate narasi jika diminta (Fase 2)
    narasi = None
    if req.sertakan_narasi:
        narrative_service: NarrativeService | None = STATE.get("narrative")
        if narrative_service:
            try:
                narasi = narrative_service.generate_narasi(
                    hasil=out,
                    tanggal=str(req.tanggal),
                    target_layanan=req.target_layanan,
                    fallback_model=fallback,
                    gaya_bahasa=req.gaya_bahasa,
                    catatan_tambahan=req.catatan_tambahan,
                )
                log.info("narasi generated: source=%s", narasi.sumber_narasi)
            except Exception as e:
                log.exception("gagal generate narasi, skip")
    
    log.info("forecast cabang=%s tanggal=%s target=%s fallback=%s narasi=%s", 
             req.cabang, req.tanggal, req.target_layanan, fallback, narasi is not None)
    return ForecastResponse(
        cabang="Cervino",
        tanggal=req.tanggal,
        versi_model=p.versi if p else "tidak_dimuat",
        target_layanan=req.target_layanan,
        fallback=fallback,
        alasan_fallback=alasan,
        hasil=out,
        narasi=narasi,
    )


def _baseline_tanpa_model(Fx, target):
    import numpy as np
    z = {0.8: 0.84, 0.9: 1.28}[target]
    b = Fx["roll_mean_28"].to_numpy(float)
    s = np.ceil(b + z * Fx["roll_std_14"].fillna(0).to_numpy(float)).astype(int)
    return pd.DataFrame({"item": Fx["item"], "prediksi": b.round(2), "saran_stok": s,
                         "sumber": "baseline", "catatan": "cadangan: rata-rata 28 hari"})


@app.post(
    "/api/v1/forecast/narrative",
    response_model=NarrativeResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Narrative"],
    summary="Generate narasi AI dari hasil prediksi",
    description="""
Generate narasi bisnis berbahasa Indonesia dari hasil prediksi stok menggunakan Gemini AI.

## 📝 Fitur
- **Statistik deterministik**: Dihitung 100% akurat di Python (bukan dari LLM)
- **Anti-halusinasi**: Validasi ketat nama komoditas dan angka terhadap input
- **Fallback template**: Jika Gemini tidak tersedia atau error, gunakan template deterministik
- **Tiga gaya bahasa**: ringkas (singkat padat), operasional (detail aksi), eksekutif (high-level)

## 📊 Input
Kirim hasil prediksi dari endpoint `/api/v1/forecast` beserta konteks tambahan.

## 🎯 Output
- **Ringkasan**: 2-3 kalimat eksekutif untuk manajer outlet
- **Prioritas restock**: Daftar komoditas prioritas dengan alasan
- **Peringatan stok**: Item sering habis, baseline, atau buffer tinggi
- **Rekomendasi operasional**: 3-5 poin aksi konkret untuk tim
- **Statistik**: Total prediksi, jumlah sering habis, top komoditas

## 🔑 Autentikasi
Memerlukan header `X-API-Key` dengan API key yang valid.

## ⚠️ Catatan
- Jika `GEMINI_API_KEY` tidak diset, otomatis menggunakan template fallback
- Narasi tetap akurat karena statistik dihitung di Python, bukan dari LLM
    """,
    responses={
        **ERROR_RESPONSES,
        200: {
            "description": "Narasi berhasil di-generate",
            "content": {
                "application/json": {
                    "example": {
                        "cabang": "Cervino",
                        "tanggal": "2026-11-01",
                        "target_layanan": 0.8,
                        "gaya_bahasa": "operasional",
                        "statistik": {
                            "total_komoditas": 30,
                            "total_prediksi": 450.5,
                            "total_saran_stok": 520,
                            "jumlah_sering_habis": 3,
                            "jumlah_pakai_baseline": 2,
                            "top_komoditas": ["nasi", "ayam", "cumi", "tahu", "tempe"]
                        },
                        "narasi": {
                            "ringkasan": "Total kebutuhan stok 520 unit untuk 30 komoditas. Perhatikan 3 item sering habis stok.",
                            "prioritas_restock": [
                                {
                                    "komoditas": "nasi",
                                    "prediksi": 42.5,
                                    "saran_stok": 48,
                                    "alasan": "Kebutuhan tertinggi (48 unit)"
                                },
                                {
                                    "komoditas": "ayam",
                                    "prediksi": 15.2,
                                    "saran_stok": 18,
                                    "alasan": "Sering habis stok"
                                }
                            ],
                            "peringatan_stok": [
                                "Komoditas sering habis: ayam, cumi, tahu"
                            ],
                            "rekomendasi_operasional": [
                                "Prioritaskan belanja nasi (kebutuhan tertinggi)",
                                "Cek stok komoditas sering habis sebelum jam operasional",
                                "Koordinasi dengan supplier untuk komoditas prioritas tinggi"
                            ],
                            "sumber_narasi": "gemini",
                            "model_ai": "gemini-3.5-flash-lite",
                            "catatan_fallback": None
                        }
                    }
                }
            }
        },
        401: {
            "description": "API key tidak valid",
            "model": ErrorResponse,
            "content": {
                "application/json": {
                    "example": {
                        "error": {
                            "kode": "TIDAK_BERWENANG",
                            "pesan": "API key tidak valid."
                        }
                    }
                }
            }
        },
        422: {
            "description": "Data tidak valid",
            "model": ErrorResponse,
            "content": {
                "application/json": {
                    "example": {
                        "error": {
                            "kode": "REQUEST_TIDAK_VALID",
                            "pesan": "Format request tidak valid.",
                            "rincian": [
                                {"lokasi": "hasil", "pesan": "List should have at least 1 item"}
                            ]
                        }
                    }
                }
            }
        }
    }
)
def generate_narrative(req: NarrativeRequest):
    """Generate narasi AI dari hasil prediksi stok."""
    narrative_service: NarrativeService | None = STATE.get("narrative")
    
    if not narrative_service:
        # Fallback jika service tidak tersedia
        from .services.narrative_service import NarrativeService
        from .services.gemini_client import GeminiService
        narrative_service = NarrativeService(GeminiService())
    
    # Hitung statistik deterministik
    statistik = narrative_service.hitung_statistik(req.hasil)
    
    # Generate narasi
    narasi = narrative_service.generate_narasi(
        hasil=req.hasil,
        tanggal=str(req.tanggal),
        target_layanan=req.target_layanan,
        fallback_model=req.fallback,
        gaya_bahasa=req.gaya_bahasa,
        catatan_tambahan=req.catatan_tambahan,
    )
    
    log.info("narrative generated: cabang=%s tanggal=%s source=%s", 
             req.cabang, req.tanggal, narasi.sumber_narasi)
    
    return NarrativeResponse(
        cabang=req.cabang,
        tanggal=req.tanggal,
        target_layanan=req.target_layanan,
        gaya_bahasa=req.gaya_bahasa,
        statistik=statistik,
        narasi=narasi,
    )


# ===== CHATBOT ENDPOINTS (FASE 3) =====

@app.post(
    "/api/v1/intent",
    response_model=IntentResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Chatbot"],
    summary="Klasifikasi intent pesan user",
    description="""
Klasifikasi intent dari pesan user dengan ekstraksi entitas.

## Intent yang Didukung
1. **sapaan** - Salam, pembuka, terima kasih
2. **tanya_menu** - Tanya daftar menu, harga, rekomendasi
3. **pemesanan** - Niat pesan/beli, menyebut jumlah item
4. **tanya_stok_prediksi** - Tanya prediksi stok, saran restock
5. **tanya_info_outlet** - Lokasi, jam buka, cara pesan, pembayaran
6. **keluhan_atau_handoff** - Komplain, pesanan salah, minta admin
7. **di_luar_cakupan** - Topik di luar Sambal Joelid

## Ekstraksi Entitas
- Komoditas yang disebutkan (fuzzy matching dengan 30 menu)
- Jumlah pesanan (misal: "2 ayam", "nasi 3")
- Cabang dan tanggal (jika disebutkan)

## Klasifikasi Hybrid
- Rule-based dengan fuzzy matching untuk performa cepat
- Gemini AI untuk klasifikasi kompleks (jika tersedia)
- Fallback deterministik jika Gemini tidak tersedia

## Autentikasi
Memerlukan header `X-API-Key` dengan API key yang valid.
    """,
    responses={
        **ERROR_RESPONSES,
        200: {
            "description": "Intent berhasil diklasifikasi",
            "content": {
                "application/json": {
                    "example": {
                        "intent": "pemesanan",
                        "confidence": 0.85,
                        "entitas": {
                            "komoditas": ["ayam", "nasi"],
                            "pesanan": [
                                {"komoditas": "ayam", "jumlah": 2},
                                {"komoditas": "nasi", "jumlah": 1}
                            ],
                            "cabang": None,
                            "tanggal": None
                        },
                        "butuh_handoff_admin": False,
                        "alasan_handoff": None,
                        "sumber_klasifikasi": "gemini",
                        "model_ai": "gemini-3.5-flash-lite"
                    }
                }
            }
        }
    }
)
def classify_intent(req: IntentRequest):
    """Klasifikasi intent dan ekstrak entitas dari pesan user."""
    intent_service: IntentService | None = STATE.get("intent")
    
    if not intent_service:
        return JSONResponse(
            status_code=503,
            content={"error": {"kode": "SERVICE_UNAVAILABLE", "pesan": "Intent service belum tersedia"}}
        )
    
    result = intent_service.classify(req.pesan, [msg.model_dump() for msg in req.riwayat_chat])
    
    log.info("intent classified: %s (confidence=%.2f, source=%s)",
             result["intent"], result["confidence"], result["sumber_klasifikasi"])
    
    return IntentResponse(**result)


@app.get(
    "/api/v1/rag/status",
    response_model=RAGStatusResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Chatbot"],
    summary="Status RAG knowledge base",
    responses=ERROR_RESPONSES,
    description="""
Cek status RAG service dan knowledge base yang dimuat.

Menampilkan informasi tentang:
- Kesiapan RAG service
- Jumlah dokumen yang dimuat
- Daftar file sumber (JSON)
- Kategori dokumen yang tersedia

Gunakan endpoint ini untuk memastikan knowledge base sudah dimuat dengan benar.
    """
)
def rag_status():
    """Return status RAG service."""
    rag_service: RAGService | None = STATE.get("rag")
    
    if not rag_service:
        return RAGStatusResponse(
            ready=False,
            jumlah_dokumen=0,
            sumber_file=[],
            kategori=[]
        )
    
    status = rag_service.status()
    return RAGStatusResponse(**status)


@app.post(
    "/api/v1/chat",
    response_model=ChatResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Chatbot"],
    summary="Chatbot dengan RAG dan intent detection",
    description="""
Chatbot stateless dengan RAG untuk menjawab pertanyaan tentang Sambal Joelid.

## Fitur
- **Intent detection** otomatis untuk routing percakapan
- **RAG retrieval** dari knowledge base (menu, FAQ outlet, SOP operasional)
- **Konteks live** dari Express (harga, stok, promo hari ini)
- **Grounding** dari konteks RAG; keluaran bebas Gemini belum memiliki validator fakta menyeluruh
- **Stateless** - riwayat chat dikirim oleh client

## Knowledge Base
- 30 menu dengan alias dan kategori
- FAQ outlet (lokasi, jam buka, cara pesan, pembayaran)
- SOP stok operasional (cara kerja model, interpretasi hasil)

## Mode
- **pelanggan**: Jawaban ramah, customer-facing
- **operasional**: Jawaban detail untuk staf/manajer

## Autentikasi
Memerlukan header `X-API-Key` dengan API key yang valid.

## Catatan
- Jika `butuh_handoff_admin=true`, Express harus route ke CS manusia
- Prediksi stok bukan stok aktual
- Harga dari `konteks_katalog` prioritas tertinggi
- Mode operasional bukan otorisasi; Express wajib memvalidasi akses staf.
    """,
    responses={
        **ERROR_RESPONSES,
        200: {
            "description": "Chatbot berhasil menjawab",
            "content": {
                "application/json": {
                    "example": {
                        "jawaban": "Menu yang tersedia: Ayam goreng Rp 25.000, Nasi putih Rp 5.000, Cumi goreng Rp 30.000. Untuk pemesanan, silakan langsung ke kasir atau hubungi outlet kami.",
                        "intent": "tanya_menu",
                        "confidence": 0.92,
                        "entitas": {
                            "komoditas": ["ayam", "nasi", "cumi"],
                            "pesanan": [],
                            "cabang": "Cervino",
                            "tanggal": None
                        },
                        "butuh_handoff_admin": False,
                        "alasan_handoff": None,
                        "sumber_rag": [
                            {
                                "id": "menu_ayam",
                                "judul": "Ayam Goreng / Ayam Sambal",
                                "kategori": "lauk",
                                "sumber_file": "menu_katalog.json",
                                "skor": 0.85,
                                "cuplikan": "Ayam goreng atau ayam dengan sambal pedas khas..."
                            }
                        ],
                        "sumber_jawaban": "gemini_rag",
                        "model_ai": "gemini-3.5-flash-lite",
                        "catatan_fallback": None
                    }
                }
            }
        }
    }
)
def chat(req: ChatRequest):
    """Chatbot endpoint - orchestrator utama."""
    chatbot_service: ChatbotService | None = STATE.get("chatbot")
    
    if not chatbot_service:
        return JSONResponse(
            status_code=503,
            content={"error": {"kode": "SERVICE_UNAVAILABLE", "pesan": "Chatbot service belum tersedia"}}
        )
    
    # Convert request ke dict untuk chatbot service
    req_dict = req.model_dump()
    result = chatbot_service.chat(req_dict)
    
    log.info("chat: intent=%s confidence=%.2f source=%s handoff=%s",
             result["intent"], result["confidence"], result["sumber_jawaban"], result["butuh_handoff_admin"])
    
    return ChatResponse(**result)


app.include_router(narasi.router, tags=["Narrative"], dependencies=[Depends(verify_api_key)])
