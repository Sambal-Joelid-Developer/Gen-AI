from __future__ import annotations
from datetime import date
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class RiwayatKomoditas(BaseModel):
    tanggal: date
    komoditas: str
    pemakaian: float = Field(ge=0)
    harga: float = Field(ge=0)
    is_synthetic: int = Field(0, ge=0, le=1)
    is_spike: int = Field(0, ge=0, le=1)


class RiwayatHarian(BaseModel):
    tanggal: date
    pelanggan_online: Optional[float] = Field(None, ge=0)       # null = tidak tercatat / imputasi


class ForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cabang: str
    tanggal: date                                               # hari yang diprediksi (H); riwayat sampai H-1
    riwayat_komoditas: list[RiwayatKomoditas] = Field(min_length=1)   # 30 komoditas, tanggal berurutan sejak 2026-05-01
    riwayat_harian: list[RiwayatHarian] = Field(default_factory=list)
    harga: Optional[dict[str, float]] = None                    # harga komoditas pada H; default = harga terakhir
    target_layanan: Literal[0.8, 0.9] = 0.8
    hari_habis_14: Optional[dict[str, int]] = None              # jumlah hari habis dalam 14 hari terakhir per komoditas
    # Narasi (Fase 2 - backward compatible)
    sertakan_narasi: bool = Field(
        default=False,
        description="Jika True, generate narasi AI dari hasil prediksi menggunakan Gemini"
    )
    gaya_bahasa: Literal["ringkas", "operasional", "eksekutif"] = Field(
        default="operasional",
        description="Gaya penulisan narasi: ringkas (singkat padat), operasional (detail aksi), eksekutif (high-level)"
    )
    catatan_tambahan: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Konteks tambahan dari manajer (misal: 'Ada pesanan katering 50 porsi', 'Hari gajian')"
    )


class HasilKomoditas(BaseModel):
    komoditas: str
    prediksi: float
    saran_stok: int
    sering_habis: Optional[bool] = None                         # null bila hari_habis_14 tidak dikirim
    sumber: Literal["model", "baseline"]
    catatan: Optional[str] = None


# ===== SCHEMA NARASI (FASE 2) =====

class PrioritasRestock(BaseModel):
    """Komoditas prioritas restock dengan alasan."""
    komoditas: str = Field(description="Nama komoditas")
    prediksi: float = Field(description="Prediksi pemakaian")
    saran_stok: int = Field(description="Saran stok yang direkomendasikan")
    alasan: str = Field(description="Alasan prioritas (misal: sering habis, pemakaian tinggi)")


class RingkasanStatistik(BaseModel):
    """Statistik ringkasan hasil prediksi (dihitung deterministik di Python)."""
    total_komoditas: int = Field(description="Jumlah komoditas yang diprediksi")
    total_prediksi: float = Field(description="Total prediksi pemakaian semua komoditas")
    total_saran_stok: int = Field(description="Total saran stok semua komoditas")
    jumlah_sering_habis: int = Field(description="Jumlah komoditas yang sering habis stok")
    jumlah_pakai_baseline: int = Field(description="Jumlah komoditas yang menggunakan baseline (bukan model)")
    top_komoditas: list[str] = Field(description="Maksimal 5 komoditas dengan saran stok tertinggi")


class NarasiStok(BaseModel):
    """Narasi AI hasil prediksi stok."""
    ringkasan: str = Field(description="Ringkasan eksekutif 2-3 kalimat untuk operasional outlet")
    prioritas_restock: list[PrioritasRestock] = Field(description="Daftar komoditas prioritas restock")
    peringatan_stok: list[str] = Field(
        description="Peringatan untuk komoditas sering habis, baseline/fallback, atau buffer tinggi"
    )
    rekomendasi_operasional: list[str] = Field(description="3-5 poin aksi konkret untuk belanja/persiapan")
    sumber_narasi: Literal["gemini", "template_fallback"] = Field(description="Sumber narasi")
    model_ai: Optional[str] = Field(default=None, description="Nama model AI yang digunakan")
    catatan_fallback: Optional[str] = Field(default=None, description="Alasan fallback jika bukan dari Gemini")


class NarrativeRequest(BaseModel):
    """Request untuk generate narasi dari hasil prediksi."""
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "cabang": "Cervino",
                "tanggal": "2026-11-01",
                "target_layanan": 0.8,
                "fallback": False,
                "gaya_bahasa": "operasional",
                "catatan_tambahan": "Hari gajian, perkiraan ramai",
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
    )
    cabang: str = Field(default="Cervino", description="Nama cabang")
    tanggal: date = Field(description="Tanggal prediksi")
    target_layanan: Literal[0.8, 0.9] = Field(default=0.8, description="Target service level")
    fallback: bool = Field(default=False, description="Apakah prediksi menggunakan fallback baseline")
    hasil: list[HasilKomoditas] = Field(min_length=1, description="Hasil prediksi stok dari endpoint forecast")
    gaya_bahasa: Literal["ringkas", "operasional", "eksekutif"] = Field(
        default="operasional",
        description="Gaya penulisan narasi"
    )
    catatan_tambahan: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Konteks tambahan dari manajer"
    )


class NarrativeResponse(BaseModel):
    """Response narasi AI untuk hasil prediksi."""
    cabang: str
    tanggal: date
    target_layanan: float
    gaya_bahasa: str
    statistik: RingkasanStatistik
    narasi: NarasiStok


class ForecastResponse(BaseModel):
    cabang: str
    tanggal: date
    versi_model: str
    target_layanan: float
    fallback: bool
    alasan_fallback: Optional[str] = None
    hasil: list[HasilKomoditas]
    # Narasi (Fase 2 - backward compatible)
    narasi: Optional[NarasiStok] = Field(
        default=None,
        description="Narasi AI jika sertakan_narasi=True pada request"
    )
