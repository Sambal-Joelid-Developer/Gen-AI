"""Intent classification dan entity extraction dengan hybrid approach (rule-based + Gemini)."""
import difflib
import logging
import re
from typing import Literal, Optional

from ..features import ITEMS
from .gemini_client import GeminiService, GeminiServiceError

log = logging.getLogger("forecast")

# Enum intent
IntentType = Literal[
    "sapaan",
    "tanya_menu",
    "pemesanan",
    "tanya_stok_prediksi",
    "tanya_info_outlet",
    "keluhan_atau_handoff",
    "di_luar_cakupan"
]

# Alias komoditas (untuk entity extraction yang lebih robust)
ITEM_ALIASES = {
    "the_manis": ["teh manis", "es teh", "esteh", "teh"],
    "the_tawar": ["teh tawar", "teh panas", "teh tanpa gula"],
    "n_jeruk": ["nutrisari", "minuman jeruk", "jeruk manis"],
    "telor": ["telur", "telur goreng", "telur dadar", "telor goreng", "telor dadar"],
    "nasi": ["nasi putih", "nasi"],
    "ayam": ["ayam goreng", "ayam sambal"],
    "cumi": ["cumi goreng", "cumi sambal", "cumi-cumi"],
    "lele": ["ikan lele", "lele goreng"],
    "nila": ["ikan nila", "nila goreng"],
    "bandeng": ["ikan bandeng", "bandeng goreng"],
    "sepat": ["ikan sepat"],
    "peda": ["ikan peda"],
    "jambal": ["jambal roti", "ikan jambal"],
    "belah": ["ikan belah", "ayam belah"],
    "tahu": ["tahu goreng", "tahu sambal"],
    "tempe": ["tempe goreng", "tempe sambal"],
    "terong": ["terong goreng", "terong balado"],
    "kangkung": ["kangkung tumis", "kangkung cah", "cah kangkung"],
    "kol": ["kol goreng", "kol tumis", "kubis"],
    "toge": ["tauge", "toge goreng", "tauge goreng"],
    "jukut": ["sayur asem", "sayur asam"],
    "pete": ["petai", "pete goreng"],
    "jengkol": ["jengkol goreng"],
    "ati": ["hati ayam", "ati ayam"],
    "ceker": ["ceker ayam", "kaki ayam"],
    "usus": ["usus ayam"],
    "kulit": ["kulit ayam", "kulit crispy"],
    "jeruk": ["jeruk peras", "jus jeruk"],
    "aqua": ["air mineral", "air", "aqua botol"],
}


class IntentService:
    """Service untuk klasifikasi intent dan ekstraksi entitas."""
    
    def __init__(self, gemini_service: GeminiService):
        self.gemini = gemini_service
    
    def _extract_komoditas_fuzzy(self, text: str) -> list[str]:
        """Ekstrak nama komoditas dari text dengan fuzzy matching."""
        text_lower = text.lower()
        found = set()
        
        # Cek alias terlebih dahulu (longest match first)
        for item, aliases in ITEM_ALIASES.items():
            for alias in sorted(aliases, key=len, reverse=True):
                if alias in text_lower:
                    found.add(item)
                    break
        
        # Fuzzy match dengan nama asli ITEMS
        words = text_lower.split()
        for word in words:
            if len(word) < 3:
                continue
            matches = difflib.get_close_matches(word, ITEMS, n=1, cutoff=0.8)
            if matches:
                found.add(matches[0])
        
        return sorted(found)
    
    def _extract_quantities(self, text: str, komoditas: list[str]) -> list[dict]:
        """Ekstrak kuantitas item dari text (misal: '2 ayam', 'nasi 3')."""
        text_lower = text.lower()
        pesanan = []
        
        # Pattern: angka + komoditas atau komoditas + angka
        for item in komoditas:
            # Cari semua alias
            aliases = sorted(set(ITEM_ALIASES.get(item, []) + [item]), key=len, reverse=True)
            
            for alias in aliases:
                # Pattern: "2 ayam" atau "ayam 2"
                pattern1 = rf'(\d+)\s+{re.escape(alias)}'
                pattern2 = rf'{re.escape(alias)}\s+(\d+)'
                
                match = re.search(pattern1, text_lower) or re.search(pattern2, text_lower)
                if match:
                    jumlah = int(match.group(1))
                    pesanan.append({"komoditas": item, "jumlah": jumlah})
                    break
        
        return pesanan
    
    def _check_handoff_triggers(self, text: str) -> tuple[bool, Optional[str]]:
        """Cek apakah ada trigger handoff keras (komplain, refund, dll)."""
        text_lower = text.lower()
        
        triggers = {
            "komplain_berat": ["refund", "kembalikan uang", "minta uang kembali", "tipu", "penipuan"],
            "eskalasi": ["bicara admin", "bicara cs", "minta admin", "hubungi admin", "call center"],
            "pesanan_salah": ["pesanan salah", "salah kirim", "bukan pesanan saya", "keliru"],
            "kualitas_buruk": ["busuk", "basi", "kotor", "jorok", "tidak layak"],
        }
        
        for kategori, keywords in triggers.items():
            for keyword in keywords:
                if keyword in text_lower:
                    return True, f"Terdeteksi {kategori}: '{keyword}'"
        
        return False, None
    
    def _rule_based_classify(self, pesan: str, riwayat: list[dict]) -> dict:
        """Klasifikasi rule-based sebagai fallback."""
        pesan_lower = pesan.lower()
        
        # Ekstrak entitas
        komoditas = self._extract_komoditas_fuzzy(pesan)
        pesanan = self._extract_quantities(pesan, komoditas)
        butuh_handoff, alasan_handoff = self._check_handoff_triggers(pesan)
        
        # Determine intent via keyword scoring
        intent_scores = {
            "sapaan": 0.0,
            "tanya_menu": 0.0,
            "pemesanan": 0.0,
            "tanya_stok_prediksi": 0.0,
            "tanya_info_outlet": 0.0,
            "keluhan_atau_handoff": 0.0,
            "di_luar_cakupan": 0.0,
        }
        
        # Keywords per intent
        if any(kw in pesan_lower for kw in ["halo", "hai", "hi", "selamat", "terima kasih", "thanks"]):
            intent_scores["sapaan"] += 0.5
        
        if any(kw in pesan_lower for kw in ["menu", "daftar", "ada apa", "punya apa", "jual apa", "harga"]):
            intent_scores["tanya_menu"] += 0.4
        
        if any(kw in pesan_lower for kw in ["pesan", "beli", "mau", "order", "ambil"]) or pesanan:
            intent_scores["pemesanan"] += 0.5
        
        if any(kw in pesan_lower for kw in ["prediksi", "stok", "forecast", "habis", "restock", "saran"]):
            intent_scores["tanya_stok_prediksi"] += 0.5
        
        if any(kw in pesan_lower for kw in ["lokasi", "alamat", "dimana", "jam buka", "buka jam", "bayar", "pembayaran"]):
            intent_scores["tanya_info_outlet"] += 0.4
        
        if any(re.search(r"\b" + re.escape(kw) + r"\b", pesan_lower) for kw in ["komplain", "keluhan", "salah", "telat", "lama", "tidak puas", "kecewa"]) or butuh_handoff:
            intent_scores["keluhan_atau_handoff"] += 0.6
            butuh_handoff = True
        
        # Pilih intent dengan skor tertinggi
        intent = max(intent_scores, key=intent_scores.get)
        confidence = intent_scores[intent]
        
        # Jika semua skor rendah, anggap di_luar_cakupan
        if confidence < 0.3:
            intent = "di_luar_cakupan"
            confidence = 0.5
        
        return {
            "intent": intent,
            "confidence": min(confidence, 0.95),
            "entitas": {
                "komoditas": komoditas,
                "pesanan": pesanan,
                "cabang": None,
                "tanggal": None,
            },
            "butuh_handoff_admin": butuh_handoff,
            "alasan_handoff": alasan_handoff,
            "sumber_klasifikasi": "rule_based",
            "model_ai": None,
        }
    
    def _build_gemini_prompt(self, pesan: str, riwayat: list[dict]) -> tuple[str, str]:
        """Build system dan user prompt untuk Gemini."""
        system_prompt = """Kamu adalah intent classifier untuk chatbot Sambal Joelid.

TASK: Klasifikasi pesan user ke salah satu intent dan ekstrak entitas.

INTENT YANG DIDUKUNG:
1. sapaan - salam, pembuka, terima kasih
2. tanya_menu - tanya menu, harga, rekomendasi
3. pemesanan - mau pesan/beli, menyebut jumlah
4. tanya_stok_prediksi - tanya prediksi/saran stok, item habis, forecast
5. tanya_info_outlet - lokasi, jam buka, cara pesan, pembayaran
6. keluhan_atau_handoff - komplain, pesanan salah, minta admin
7. di_luar_cakupan - topik di luar Sambal Joelid

OUTPUT JSON:
{
  "intent": "...",
  "confidence": 0.0-1.0,
  "entitas": {
    "komoditas": ["ayam", "nasi"],
    "pesanan": [{"komoditas": "ayam", "jumlah": 2}],
    "cabang": "Cervino",
    "tanggal": "2026-12-11"
  },
  "butuh_handoff_admin": false,
  "alasan_handoff": null
}

RULES:
- confidence tinggi (>0.8) jika jelas, rendah (<0.5) jika ambigu
- butuh_handoff_admin=true jika komplain berat, refund, atau user minta admin
- komoditas: hanya yang disebutkan explicit di pesan
- pesanan: ekstrak jumlah jika disebutkan (misal "2 ayam")
"""
        
        # Build context dari riwayat
        context = ""
        if riwayat:
            context = "RIWAYAT 3 PESAN TERAKHIR:\n"
            for msg in riwayat[-3:]:
                role = "User" if msg.get("role") == "user" else "Bot"
                context += f"{role}: {msg.get('content', '')}\n"
            context += "\n"
        
        user_prompt = f"""{context}PESAN USER SAAT INI:
{pesan}

Klasifikasikan intent dan ekstrak entitas dalam format JSON."""
        
        return system_prompt, user_prompt
    
    def _clear_intent(self, pesan: str, result: dict) -> Optional[str]:
        """Pola konservatif untuk shortcut; skor ini heuristik, bukan probabilitas."""
        text = re.sub(r"[^\w\s]", " ", pesan.lower())
        text = " ".join(text.split())
        greeting = r"(?:halo|hai|hi|selamat (?:pagi|siang|sore|malam)|terima kasih|thanks)"
        if re.fullmatch(rf"{greeting}(?: {greeting})*", text):
            return "sapaan"
        if re.search(r"\b(?:tidak|jangan|bukan|batal|kalau|jika|atau|tapi|dulu|bagaimana|berapa harga)\b", text):
            return None
        
        # Hapus semua nama komoditas dan alias
        remaining = text
        aliases = set(ITEMS)
        for values in ITEM_ALIASES.values():
            aliases.update(values)
        for alias in sorted(aliases, key=len, reverse=True):
            remaining = re.sub(r"\b" + re.escape(alias) + r"\b", " ", remaining)
        remaining = " ".join(remaining.split())  # normalize whitespace
        words = set(remaining.split())
        
        orders = result["entitas"]["pesanan"]
        order_words = {"mau", "pesan", "beli", "order", "tolong", "saya", "dan", "porsi",
                       "goreng", "sambal", "bakar", "rebus", "dadar", "panas", "dingin"}
        if (orders and all(item["jumlah"] > 0 for item in orders)
                and re.search(r"\b(?:pesan|beli|order)\b", text)
                and all(word.isdecimal() or word in order_words for word in words)):
            return "pemesanan"
        
        stock_words = {"berapa", "prediksi", "stok", "forecast", "saran", "restock",
                       "untuk", "dan", "besok", "hari", "ini", "tolong"}
        if (re.search(r"\b(?:prediksi|forecast|restock)\b", text)
                and result["entitas"]["komoditas"] and words <= stock_words):
            return "tanya_stok_prediksi"
        return None

    def classify(self, pesan: str, riwayat: Optional[list[dict]] = None,
                 izinkan_shortcut: bool = True) -> dict:
        """Klasifikasi intent dan ekstrak entitas.
        
        Args:
            pesan: Pesan user
            riwayat: History chat (list of {"role": "user"|"assistant", "content": str})
            izinkan_shortcut: Gunakan pola eksplisit dengan confidence >= 0.85.
        
        Returns:
            Dict dengan intent, confidence, entitas, butuh_handoff_admin, sumber_klasifikasi
        """
        if riwayat is None:
            riwayat = []
        
        # Rule-based pre-check
        rule_result = self._rule_based_classify(pesan, riwayat)
        
        # Jika trigger handoff keras, langsung return
        if rule_result["butuh_handoff_admin"]:
            return rule_result

        clear_intent = self._clear_intent(pesan, rule_result)
        if izinkan_shortcut and clear_intent:
            rule_result["intent"] = clear_intent
            rule_result["confidence"] = 0.9
            return rule_result
        
        # Jika Gemini tidak dikonfigurasi, return rule-based
        if not self.gemini.is_configured:
            return rule_result
        
        # Coba klasifikasi dengan Gemini
        try:
            system_prompt, user_prompt = self._build_gemini_prompt(pesan, riwayat)
            gemini_output = self.gemini.generate_json(system_prompt, user_prompt, temperature=0.1)
            
            # Validasi output
            if "intent" not in gemini_output or gemini_output["intent"] not in [
                "sapaan", "tanya_menu", "pemesanan", "tanya_stok_prediksi",
                "tanya_info_outlet", "keluhan_atau_handoff", "di_luar_cakupan"
            ]:
                log.warning(f"Intent Gemini tidak valid: {gemini_output.get('intent')}")
                return rule_result
            
            # Merge dengan rule-based (prioritaskan handoff dari rule)
            if rule_result["butuh_handoff_admin"]:
                gemini_output["butuh_handoff_admin"] = True
                gemini_output["alasan_handoff"] = rule_result["alasan_handoff"]
            
            gemini_output["sumber_klasifikasi"] = "gemini"
            gemini_output["model_ai"] = self.gemini._model_name
            
            return gemini_output
        
        except GeminiServiceError as e:
            log.warning(f"Gemini error: {e}, fallback to rule-based")
            return rule_result
        except Exception as e:
            log.exception(f"Error classifying intent: {e}")
            return rule_result
