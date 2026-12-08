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


class HasilKomoditas(BaseModel):
    komoditas: str
    prediksi: float
    saran_stok: int
    sering_habis: Optional[bool] = None                         # null bila hari_habis_14 tidak dikirim
    sumber: Literal["model", "baseline"]
    catatan: Optional[str] = None


class ForecastResponse(BaseModel):
    cabang: str
    tanggal: date
    versi_model: str
    target_layanan: float
    fallback: bool
    alasan_fallback: Optional[str] = None
    hasil: list[HasilKomoditas]
