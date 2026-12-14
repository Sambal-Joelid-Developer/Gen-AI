from __future__ import annotations
from datetime import date, timedelta
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    """Detail error; field tambahan DATA_KURANG tetap dipertahankan."""
    model_config = ConfigDict(extra="allow")
    kode: str
    pesan: str
    rincian: Optional[list[dict]] = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class RiwayatKomoditas(BaseModel):
    tanggal: date
    komoditas: str
    pemakaian: float = Field(ge=0, description="Pemakaian harian dalam satuan komoditas; bukan stok tersisa.")
    harga: float = Field(ge=0, description="Harga per satuan komoditas dalam rupiah.")
    is_synthetic: int = Field(0, ge=0, le=1)
    is_spike: int = Field(0, ge=0, le=1)


class RiwayatHarian(BaseModel):
    tanggal: date
    pelanggan_online: Optional[float] = Field(None, ge=0)       # null = tidak tercatat / imputasi


class ForecastRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "cabang": "Cervino",
                "tanggal": "2026-05-29",
                "target_layanan": 0.8,
                "sertakan_narasi": False,
                "hari_habis_14": {"ayam": 3, "nasi": 1},
                # Data ilustratif lengkap, bukan catatan penjualan produksi.
                "riwayat_komoditas": [
                    {
                        "tanggal": (date(2026, 5, 1) + timedelta(days=day)).isoformat(),
                        "komoditas": item,
                        "pemakaian": (40 if item == "nasi" else 20 if item == "ayam" else 5) + day % 3,
                        "harga": 25000 if item == "ayam" else 5000,
                    }
                    for day in range(28)
                    for item in (
                        "aqua", "ati", "ayam", "badak", "bandeng", "belah", "ceker", "cumi", "jambal", "jengkol",
                        "jeruk", "jukut", "kangkung", "kol", "kulit", "lele", "n_jeruk", "nasi", "nila", "peda",
                        "pete", "sepat", "tahu", "telor", "tempe", "terong", "the_manis", "the_tawar", "toge", "usus",
                    )
                ],
                "riwayat_harian": [],
            }
        },
    )
    cabang: str = Field(description="Cabang yang didukung: Cervino.")
    tanggal: date = Field(description="Tanggal prediksi H; riwayat berakhir pada H-1.")
    riwayat_komoditas: list[RiwayatKomoditas] = Field(min_length=1, description="30 menu per tanggal tanpa celah, minimal 28 hari. Produksi: kirim sejak 2026-05-01 sampai H-1.")
    riwayat_harian: list[RiwayatHarian] = Field(default_factory=list)
    harga: Optional[dict[str, float]] = None                    # harga komoditas pada H; default = harga terakhir
    target_layanan: Literal[0.8, 0.9] = 0.8
    hari_habis_14: Optional[dict[str, int]] = None              # jumlah hari habis dalam 14 hari terakhir per komoditas
    # Narasi (Fase 2 - backward compatible)
    sertakan_narasi: bool = Field(
        default=False,
        description="Minta narasi stok; memakai template jika Gemini gagal, atau null jika layanan narasi gagal."
    )
    gaya_bahasa: Literal["ringkas", "operasional", "eksekutif"] = Field(
        default="operasional",
        description="Gaya narasi: ringkas, langkah operasional, atau ringkasan eksekutif."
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
    model_ai: Optional[str] = Field(default=None, description="Model Gemini, misalnya gemini-3.5-flash-lite; null pada fallback.")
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
                "catatan_tambahan": "Cervino menerima pesanan katering 50 porsi ayam untuk makan siang.",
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


# ===== SCHEMA CHATBOT (FASE 3) =====

class PesanChat(BaseModel):
    """Pesan dalam riwayat chat."""
    role: Literal["user", "assistant"] = Field(description="Role pengirim pesan")
    content: str = Field(min_length=1, max_length=2000, description="Isi pesan")


class ItemEntitas(BaseModel):
    """Item pesanan dengan jumlah."""
    komoditas: str = Field(description="Nama komoditas")
    jumlah: Optional[int] = Field(default=None, ge=1, description="Jumlah yang dipesan")


class EntitasTerdeteksi(BaseModel):
    """Entitas yang diekstrak dari pesan user."""
    komoditas: list[str] = Field(default_factory=list, description="Daftar komoditas yang disebutkan")
    pesanan: list[ItemEntitas] = Field(default_factory=list, description="Item dengan jumlah pesanan")
    cabang: Optional[str] = Field(default=None, description="Nama cabang jika disebutkan")
    tanggal: Optional[str] = Field(default=None, description="Tanggal jika disebutkan (YYYY-MM-DD)")


class IntentRequest(BaseModel):
    """Request untuk klasifikasi intent."""
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "example": {"pesan": "Mau pesan 2 ayam dan 1 nasi di Cervino", "riwayat_chat": []}
    })
    pesan: str = Field(min_length=1, max_length=1500, description="Pesan user yang akan diklasifikasi")
    riwayat_chat: list[PesanChat] = Field(default_factory=list, description="Riwayat chat untuk konteks")


class IntentResponse(BaseModel):
    """Response klasifikasi intent."""
    intent: str = Field(description="Intent terdeteksi")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score")
    entitas: EntitasTerdeteksi = Field(description="Entitas yang diekstrak")
    butuh_handoff_admin: bool = Field(description="Apakah perlu eskalasi ke admin")
    alasan_handoff: Optional[str] = Field(default=None, description="Alasan handoff jika ada")
    sumber_klasifikasi: Literal["gemini", "rule_based"] = Field(description="Sumber klasifikasi")
    model_ai: Optional[str] = Field(default=None, description="Model AI yang digunakan")


class KonteksKatalogItem(BaseModel):
    """Item katalog menu live dari Express."""
    komoditas: str = Field(description="Nama komoditas")
    harga: Optional[float] = Field(default=None, ge=0, description="Harga saat ini (opsional)")
    tersedia: Optional[bool] = Field(default=True, description="Status ketersediaan")
    catatan: Optional[str] = Field(default=None, max_length=200, description="Catatan tambahan")


class DokumenRAG(BaseModel):
    """Dokumen hasil retrieval RAG."""
    id: str = Field(description="ID dokumen")
    judul: str = Field(description="Judul dokumen")
    kategori: str = Field(description="Kategori dokumen")
    sumber_file: str = Field(description="Nama file sumber")
    skor: float = Field(ge=0.0, le=1.0, description="Skor relevansi")
    cuplikan: str = Field(description="Cuplikan konten dokumen")


class ChatRequest(BaseModel):
    """Request untuk chatbot."""
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "pesan": "Halo, mau pesan 2 ayam goreng dan 1 nasi",
                "mode": "pelanggan",
                "cabang": "Cervino",
                "riwayat_chat": [
                    {"role": "user", "content": "Halo"},
                    {"role": "assistant", "content": "Halo! Ada yang bisa dibantu?"}
                ],
                "konteks_katalog": [
                    {"komoditas": "ayam", "harga": 25000, "tersedia": True},
                    {"komoditas": "nasi", "harga": 5000, "tersedia": True},
                    {"komoditas": "cumi", "harga": 30000, "tersedia": False}
                ],
                "top_k": 4
            }
        }
    )
    pesan: str = Field(min_length=1, max_length=1500, description="Pesan user")
    mode: Literal["pelanggan", "operasional"] = Field(
        default="pelanggan",
        description="Pelanggan atau operasional; bukan otorisasi. Express wajib memvalidasi akses staf."
    )
    cabang: str = Field(default="Cervino", description="Nama cabang")
    riwayat_chat: list[PesanChat] = Field(
        default_factory=list,
        max_length=20,
        description="Riwayat percakapan (maksimal 20 pesan)"
    )
    konteks_katalog: Optional[list[KonteksKatalogItem]] = Field(
        default=None,
        description="Katalog menu dan harga live dari Express (prioritas tinggi)"
    )
    konteks_stok: Optional[list[HasilKomoditas]] = Field(
        default=None,
        description="Array hasil forecast; prediksi pemakaian dan saran stok, bukan stok aktual."
    )
    konteks_tambahan: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Konteks tambahan dari Express (misal: promo hari ini, event khusus)"
    )
    top_k: int = Field(default=4, ge=1, le=8, description="Jumlah dokumen RAG yang di-retrieve")


class ChatResponse(BaseModel):
    """Response chatbot."""
    jawaban: str = Field(description="Jawaban chatbot")
    intent: str = Field(description="Intent terdeteksi")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence intent")
    entitas: EntitasTerdeteksi = Field(description="Entitas yang diekstrak")
    butuh_handoff_admin: bool = Field(description="Flag untuk eskalasi ke admin")
    alasan_handoff: Optional[str] = Field(default=None, description="Alasan handoff")
    sumber_rag: list[DokumenRAG] = Field(description="Dokumen yang digunakan untuk grounding")
    sumber_jawaban: Literal["gemini_rag", "rag_fallback", "rule_based"] = Field(description="Sumber jawaban")
    model_ai: Optional[str] = Field(default=None, description="Model AI yang digunakan")
    catatan_fallback: Optional[str] = Field(default=None, description="Alasan fallback jika bukan dari Gemini")


class RAGStatusResponse(BaseModel):
    """Response status RAG service."""
    ready: bool = Field(description="Status kesiapan RAG")
    jumlah_dokumen: int = Field(description="Jumlah dokumen yang dimuat")
    sumber_file: list[str] = Field(description="Daftar file sumber")
    kategori: list[str] = Field(description="Daftar kategori dokumen")

