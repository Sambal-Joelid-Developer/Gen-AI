"""Service untuk generate narasi AI dari hasil prediksi stok dengan anti-halusinasi."""
import logging
from typing import Literal, Optional

from ..schemas import (
    HasilKomoditas,
    NarasiStok,
    PrioritasRestock,
    RingkasanStatistik,
)
from .gemini_client import GeminiService, GeminiServiceError

log = logging.getLogger("forecast")


class NarrativeService:
    """Service untuk generate narasi berbasis Gemini dengan fallback deterministik."""
    
    def __init__(self, gemini_service: GeminiService):
        self.gemini = gemini_service
    
    def hitung_statistik(self, hasil: list[HasilKomoditas]) -> RingkasanStatistik:
        """Hitung statistik deterministik dari hasil prediksi (100% akurat, bukan dari LLM)."""
        total_prediksi = sum(h.prediksi for h in hasil)
        total_saran_stok = sum(h.saran_stok for h in hasil)
        jumlah_sering_habis = sum(1 for h in hasil if h.sering_habis is True)
        jumlah_pakai_baseline = sum(1 for h in hasil if h.sumber == "baseline")
        
        # Top 5 komoditas berdasarkan saran_stok (descending), tie-break by name (ascending)
        sorted_hasil = sorted(hasil, key=lambda h: (-h.saran_stok, h.komoditas))
        top_komoditas = [h.komoditas for h in sorted_hasil[:5]]
        
        return RingkasanStatistik(
            total_komoditas=len(hasil),
            total_prediksi=round(total_prediksi, 2),
            total_saran_stok=total_saran_stok,
            jumlah_sering_habis=jumlah_sering_habis,
            jumlah_pakai_baseline=jumlah_pakai_baseline,
            top_komoditas=top_komoditas,
        )
    
    def _urutkan_prioritas(self, hasil: list[HasilKomoditas]) -> list[HasilKomoditas]:
        """Urutkan prioritas: sering_habis=True dulu, lalu saran_stok DESC, tie-break by name ASC."""
        return sorted(
            hasil,
            key=lambda h: (
                h.sering_habis is not True,  # False/None di belakang, True di depan
                -h.saran_stok,
                h.komoditas
            )
        )
    
    def _build_system_prompt(self, gaya_bahasa: str) -> str:
        """Build system prompt untuk Gemini (strict, anti-halusinasi)."""
        base = """Kamu adalah asisten operasional Sambal Joelid yang menganalisis prediksi stok komoditas.

ATURAN KETAT ANTI-HALUSINASI:
1. HANYA gunakan nama komoditas dan angka yang ada di input JSON yang diberikan user
2. DILARANG mengarang harga, promo, atau komoditas di luar daftar
3. DILARANG menambahkan informasi yang tidak ada di input (misal: "harga naik", "diskon")
4. Semua angka (prediksi, saran_stok) harus sesuai dengan input

OUTPUT FORMAT:
Kembalikan JSON valid dengan struktur:
{
  "ringkasan": "...",
  "prioritas_restock": [
    {"komoditas": "...", "prediksi": 0.0, "saran_stok": 0, "alasan": "..."}
  ],
  "peringatan_stok": ["...", "..."],
  "rekomendasi_operasional": ["...", "...", "..."]
}

GAYA BAHASA:"""
        
        if gaya_bahasa == "ringkas":
            base += "\n- Singkat, padat, langsung ke poin (1 kalimat per item)"
        elif gaya_bahasa == "eksekutif":
            base += "\n- High-level, fokus impact bisnis, minim detail teknis"
        else:  # operasional
            base += "\n- Detail, actionable, dengan konteks untuk tim dapur/belanja"
        
        base += """

KONTEKS BISNIS:
- Sambal Joelid adalah warung makan dengan menu utama nasi + lauk sambal
- Komoditas: bahan baku seperti nasi, ayam, cumi, sayuran, dll
- Target adalah memastikan stok cukup tanpa berlebihan (minimize waste)
"""
        return base
    
    def _build_user_prompt(
        self,
        hasil: list[HasilKomoditas],
        statistik: RingkasanStatistik,
        tanggal: str,
        target_layanan: float,
        fallback_model: bool,
        catatan_tambahan: Optional[str],
    ) -> str:
        """Build user prompt dengan data lengkap."""
        # Prioritas restock (top 10)
        prioritas = self._urutkan_prioritas(hasil)[:10]
        
        prompt = f"""Analisis prediksi stok Sambal Joelid untuk tanggal {tanggal}:

STATISTIK:
- Total komoditas: {statistik.total_komoditas}
- Total prediksi pemakaian: {statistik.total_prediksi:.1f}
- Total saran stok: {statistik.total_saran_stok}
- Komoditas sering habis: {statistik.jumlah_sering_habis}
- Menggunakan baseline fallback: {statistik.jumlah_pakai_baseline}
- Target service level: {target_layanan * 100:.0f}%

TOP PRIORITAS RESTOCK (data untuk prioritas_restock di JSON output):
"""
        
        for h in prioritas:
            status = ""
            if h.sering_habis is True:
                status = " [SERING HABIS]"
            elif h.sumber == "baseline":
                status = " [fallback baseline]"
            
            prompt += f"- {h.komoditas}: prediksi={h.prediksi:.1f}, saran_stok={h.saran_stok}{status}\n"
        
        if catatan_tambahan:
            prompt += f"\nKONTEKS TAMBAHAN DARI MANAJER:\n{catatan_tambahan}\n"
        
        if fallback_model:
            prompt += "\nCATATAN: Prediksi model ML gagal, menggunakan baseline rata-rata 28 hari.\n"
        
        prompt += """
Berikan analisis dalam format JSON dengan:
1. ringkasan: 2-3 kalimat ringkasan untuk manajer outlet
2. prioritas_restock: array komoditas prioritas (gunakan data di atas, maksimal 10)
3. peringatan_stok: array string peringatan untuk item sering habis/baseline/buffer tinggi
4. rekomendasi_operasional: array 3-5 poin aksi konkret (belanja, persiapan, koordinasi)

PENTING: Gunakan HANYA nama komoditas dan angka dari data di atas!
"""
        return prompt
    
    def _validasi_output_gemini(
        self,
        gemini_output: dict,
        hasil: list[HasilKomoditas],
    ) -> bool:
        """Validasi output Gemini: cek nama komoditas dan angka sesuai input."""
        try:
            # Cek struktur JSON
            required_keys = {"ringkasan", "prioritas_restock", "peringatan_stok", "rekomendasi_operasional"}
            if not required_keys.issubset(gemini_output.keys()):
                log.warning(f"Output Gemini kurang key: {required_keys - gemini_output.keys()}")
                return False
            
            # Cek tipe data
            if not isinstance(gemini_output["ringkasan"], str):
                return False
            if not isinstance(gemini_output["prioritas_restock"], list):
                return False
            if not isinstance(gemini_output["peringatan_stok"], list):
                return False
            if not isinstance(gemini_output["rekomendasi_operasional"], list):
                return False
            
            # Validasi prioritas_restock: nama komoditas harus ada di input
            komoditas_valid = {h.komoditas for h in hasil}
            hasil_map = {h.komoditas: h for h in hasil}
            
            for item in gemini_output["prioritas_restock"]:
                if not isinstance(item, dict):
                    return False
                if "komoditas" not in item or "prediksi" not in item or "saran_stok" not in item or "alasan" not in item:
                    return False
                
                nama = item["komoditas"]
                if nama not in komoditas_valid:
                    log.warning(f"Halusinasi terdeteksi: komoditas '{nama}' tidak ada di input")
                    return False
                
                # Validasi angka sesuai input (toleransi pembulatan)
                h = hasil_map[nama]
                if abs(item["prediksi"] - h.prediksi) > 0.2:
                    log.warning(f"Angka prediksi '{nama}' tidak sesuai: {item['prediksi']} vs {h.prediksi}")
                    return False
                if abs(item["saran_stok"] - h.saran_stok) > 1:
                    log.warning(f"Angka saran_stok '{nama}' tidak sesuai: {item['saran_stok']} vs {h.saran_stok}")
                    return False
            
            return True
            
        except Exception as e:
            log.warning(f"Error validasi output Gemini: {e}")
            return False
    
    def _build_fallback_template(
        self,
        hasil: list[HasilKomoditas],
        statistik: RingkasanStatistik,
        gaya_bahasa: str,
        alasan: str,
    ) -> NarasiStok:
        """Build narasi fallback deterministik tanpa Gemini."""
        # Ringkasan
        ringkasan = (
            f"Prediksi stok untuk {statistik.total_komoditas} komoditas dengan total saran {statistik.total_saran_stok} unit. "
            f"Terdapat {statistik.jumlah_sering_habis} komoditas yang sering habis stok."
        )
        if statistik.jumlah_pakai_baseline > 0:
            ringkasan += f" {statistik.jumlah_pakai_baseline} komoditas menggunakan baseline rata-rata."
        
        # Prioritas restock (top 10)
        prioritas_sorted = self._urutkan_prioritas(hasil)[:10]
        prioritas_restock = [
            PrioritasRestock(
                komoditas=h.komoditas,
                prediksi=h.prediksi,
                saran_stok=h.saran_stok,
                alasan="Sering habis stok" if h.sering_habis is True else f"Kebutuhan tinggi ({h.saran_stok} unit)",
            )
            for h in prioritas_sorted
        ]
        
        # Peringatan
        peringatan = []
        sering_habis = [h.komoditas for h in hasil if h.sering_habis is True]
        if sering_habis:
            peringatan.append(f"Komoditas sering habis: {', '.join(sering_habis[:5])}")
        
        baseline_items = [h.komoditas for h in hasil if h.sumber == "baseline"]
        if baseline_items:
            peringatan.append(f"Menggunakan baseline (bukan model): {', '.join(baseline_items[:5])}")
        
        buffer_tinggi = [h.komoditas for h in hasil if h.saran_stok - h.prediksi > h.prediksi * 0.3]
        if buffer_tinggi:
            peringatan.append(f"Buffer stok pengaman tinggi: {', '.join(buffer_tinggi[:3])}")
        
        # Rekomendasi
        rekomendasi = [
            f"Prioritaskan belanja untuk {statistik.top_komoditas[0]} (kebutuhan tertinggi)",
            "Cek stok komoditas sering habis sebelum jam operasional",
            "Koordinasi dengan supplier untuk komoditas prioritas tinggi",
        ]
        
        if statistik.jumlah_sering_habis > 0:
            rekomendasi.append("Pertimbangkan tambahan buffer untuk komoditas sering habis")
        
        return NarasiStok(
            ringkasan=ringkasan,
            prioritas_restock=prioritas_restock,
            peringatan_stok=peringatan if peringatan else ["Tidak ada peringatan khusus"],
            rekomendasi_operasional=rekomendasi,
            sumber_narasi="template_fallback",
            model_ai=None,
            catatan_fallback=alasan,
        )
    
    def generate_narasi(
        self,
        hasil: list[HasilKomoditas],
        tanggal: str,
        target_layanan: float,
        fallback_model: bool,
        gaya_bahasa: Literal["ringkas", "operasional", "eksekutif"],
        catatan_tambahan: Optional[str] = None,
    ) -> NarasiStok:
        """Generate narasi dari hasil prediksi dengan Gemini, fallback ke template jika gagal."""
        # Hitung statistik deterministik
        statistik = self.hitung_statistik(hasil)
        
        # Jika Gemini tidak dikonfigurasi, langsung fallback
        if not self.gemini.is_configured:
            return self._build_fallback_template(
                hasil, statistik, gaya_bahasa,
                alasan="GEMINI_API_KEY tidak dikonfigurasi"
            )
        
        # Coba generate dengan Gemini
        try:
            system_prompt = self._build_system_prompt(gaya_bahasa)
            user_prompt = self._build_user_prompt(
                hasil, statistik, tanggal, target_layanan, fallback_model, catatan_tambahan
            )
            
            gemini_output = self.gemini.generate_json(system_prompt, user_prompt, temperature=0.2)
            
            # Validasi output terhadap input (anti-halusinasi)
            if not self._validasi_output_gemini(gemini_output, hasil):
                log.warning("Output Gemini tidak valid, fallback ke template")
                return self._build_fallback_template(
                    hasil, statistik, gaya_bahasa,
                    alasan="Output Gemini gagal validasi (halusinasi terdeteksi)"
                )
            
            # Parse ke schema
            prioritas_restock = [
                PrioritasRestock(**item)
                for item in gemini_output["prioritas_restock"]
            ]
            
            return NarasiStok(
                ringkasan=gemini_output["ringkasan"],
                prioritas_restock=prioritas_restock,
                peringatan_stok=gemini_output["peringatan_stok"],
                rekomendasi_operasional=gemini_output["rekomendasi_operasional"],
                sumber_narasi="gemini",
                model_ai=self.gemini._model_name,
                catatan_fallback=None,
            )
        
        except GeminiServiceError as e:
            log.warning(f"Gemini error: {e}, fallback ke template")
            # Sanitasi error message (jangan bocorkan API key)
            alasan_safe = str(e).replace(self.gemini._api_key or "", "***") if self.gemini._api_key else str(e)
            return self._build_fallback_template(hasil, statistik, gaya_bahasa, alasan=alasan_safe[:100])
        
        except Exception as e:
            log.exception("Error generate narasi")
            return self._build_fallback_template(
                hasil, statistik, gaya_bahasa,
                alasan=f"{type(e).__name__}: {str(e)[:80]}"
            )
