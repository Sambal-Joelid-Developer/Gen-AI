"""Chatbot orchestrator dengan RAG, intent classification, dan anti-hallucination guardrails."""
import logging
from typing import Literal, Optional

from ..schemas import HasilKomoditas
from .gemini_client import GeminiService, GeminiServiceError
from .intent_service import IntentService
from .rag_service import RAGService

log = logging.getLogger("forecast")


class ChatbotService:
    """Service untuk orkestrasi chatbot stateless dengan RAG dan intent."""
    
    def __init__(
        self,
        gemini_service: GeminiService,
        intent_service: IntentService,
        rag_service: RAGService
    ):
        self.gemini = gemini_service
        self.intent_service = intent_service
        self.rag_service = rag_service
    
    def _build_rag_query(self, pesan: str, entitas: dict) -> str:
        """Build query RAG yang diperkaya dengan entitas."""
        query_parts = [pesan]
        
        # Tambahkan komoditas yang disebutkan
        if entitas.get("komoditas"):
            query_parts.extend(entitas["komoditas"])
        
        return " ".join(query_parts)
    
    def _build_grounding_context(
        self,
        sumber_rag: list[dict],
        konteks_katalog: Optional[list[dict]],
        konteks_stok: Optional[list[dict]],
        konteks_tambahan: Optional[str],
    ) -> str:
        """Build konteks grounding dari RAG + data live."""
        context_parts = []
        
        # Konteks live dari Express (prioritas tertinggi)
        if konteks_katalog:
            context_parts.append("=== KATALOG MENU LIVE (PRIORITAS DATA) ===")
            for item in konteks_katalog[:10]:
                harga_text = f"Rp {item['harga']:,.0f}" if item.get('harga') else "[harga cek ke outlet]"
                tersedia = "✓" if item.get('tersedia', True) else "✗ (habis)"
                context_parts.append(f"- {item['komoditas']}: {harga_text} {tersedia}")
                if item.get('catatan'):
                    context_parts.append(f"  Catatan: {item['catatan']}")
            context_parts.append("")
        
        if konteks_stok:
            context_parts.append("=== PREDIKSI STOK HARI INI (DARI SISTEM) ===")
            for item in konteks_stok[:10]:
                context_parts.append(
                    f"- {item.komoditas}: prediksi={item.prediksi:.1f}, saran_stok={item.saran_stok}, "
                    f"sering_habis={'Ya' if item.sering_habis else 'Tidak'}"
                )
            context_parts.append("")
        
        # Dokumen RAG
        if sumber_rag:
            context_parts.append("=== INFORMASI DARI KNOWLEDGE BASE ===")
            for doc in sumber_rag:
                context_parts.append(f"[{doc['kategori']}] {doc['judul']}")
                context_parts.append(doc['cuplikan'])
                context_parts.append("")
        
        # Konteks tambahan
        if konteks_tambahan:
            context_parts.append("=== KONTEKS TAMBAHAN ===")
            context_parts.append(konteks_tambahan)
            context_parts.append("")
        
        return "\n".join(context_parts)
    
    def _build_system_prompt(self, mode: str) -> str:
        """Build system prompt dengan guardrails anti-halusinasi."""
        base = f"""Kamu adalah asisten chatbot Sambal Joelid yang membantu {'pelanggan' if mode == 'pelanggan' else 'tim operasional'}.

ATURAN KETAT ANTI-HALUSINASI:
1. HANYA gunakan informasi dari KONTEKS yang diberikan user
2. JANGAN mengarang harga, jam buka, alamat, atau stok aktual jika tidak ada di konteks
3. JANGAN sebut prediksi/saran stok sebagai "stok aktual/tersedia"
4. Jika informasi tidak tersedia di konteks, katakan jujur dan arahkan ke admin/outlet

FORMAT JAWABAN:
- Bahasa Indonesia yang ramah dan profesional
- {'Ringkas dan to-the-point' if mode == 'pelanggan' else 'Detail dan actionable untuk operasional'}
- Jika data tidak lengkap, sampaikan dengan jujur

CAKUPAN:
- Menu dan harga (dari konteks katalog live jika ada)
- Prediksi stok (dari konteks stok, bukan stok aktual)
- Info outlet (dari knowledge base)
- Panduan operasional (untuk mode operasional)
"""
        
        if mode == "pelanggan":
            base += """
TONE: Ramah, helpful, customer-friendly. Gunakan sapaan yang sopan."""
        else:
            base += """
TONE: Profesional, fokus pada aksi dan data. Berikan insight operasional jika relevan."""
        
        return base
    
    def _build_user_prompt(
        self,
        pesan: str,
        intent: str,
        confidence: float,
        riwayat: list[dict],
        grounding_context: str,
    ) -> str:
        """Build user prompt dengan konteks lengkap."""
        prompt_parts = []
        
        # Riwayat (maksimal 6 pesan terakhir)
        if riwayat:
            prompt_parts.append("=== RIWAYAT PERCAKAPAN ===")
            for msg in riwayat[-6:]:
                role = "User" if msg.get("role") == "user" else "Bot"
                prompt_parts.append(f"{role}: {msg.get('content', '')}")
            prompt_parts.append("")
        
        # Intent & confidence
        prompt_parts.append(f"=== INTENT TERDETEKSI: {intent} (confidence: {confidence:.2f}) ===")
        prompt_parts.append("")
        
        # Grounding context
        if grounding_context.strip():
            prompt_parts.append(grounding_context)
        
        # Pesan user
        prompt_parts.append("=== PESAN USER SAAT INI ===")
        prompt_parts.append(pesan)
        prompt_parts.append("")
        prompt_parts.append("Jawab berdasarkan konteks di atas. Jika info tidak ada di konteks, katakan dengan jujur.")
        
        return "\n".join(prompt_parts)
    
    def _fallback_response(
        self,
        intent: str,
        sumber_rag: list[dict],
        konteks_stok: Optional[list[dict]],
        konteks_katalog: Optional[list[dict]],
    ) -> tuple[str, str]:
        """Generate fallback response deterministik tanpa Gemini.
        
        Returns:
            (jawaban, sumber_jawaban)
        """
        # Sapaan
        if intent == "sapaan":
            return (
                "Halo! Selamat datang di Sambal Joelid Cervino. Ada yang bisa saya bantu hari ini?",
                "rule_based"
            )
        
        # Keluhan atau handoff
        if intent == "keluhan_atau_handoff":
            return (
                "Mohon maaf atas ketidaknyamanan yang Anda alami. Permintaan ini perlu ditangani admin. "
                "Aplikasi akan memproses permintaan handoff; admin belum tentu sudah terhubung.",
                "rule_based"
            )
        
        # Jika ada hasil RAG relevan
        if sumber_rag and not (
            (konteks_stok and intent == "tanya_stok_prediksi")
            or (konteks_katalog and intent in ("tanya_menu", "pemesanan"))
        ):
            info_parts = []
            for doc in sumber_rag[:3]:
                info_parts.append(f"**{doc['judul']}**: {doc['cuplikan']}")
            
            jawaban = "Berikut informasi yang saya temukan:\n\n" + "\n\n".join(info_parts)
            
            if intent in ["tanya_menu", "pemesanan"]:
                jawaban += "\n\nUntuk informasi harga dan ketersediaan terkini, silakan hubungi outlet atau tanyakan ke staf kami."
            
            return jawaban, "rag_fallback"
        
        # Jika ada konteks stok
        if konteks_stok and intent == "tanya_stok_prediksi":
            top_items = sorted(konteks_stok, key=lambda x: x.saran_stok, reverse=True)[:5]
            jawaban = "Berikut prediksi dari konteks yang dikirim (bukan stok aktual, 5 teratas):\n\n"
            for item in top_items:
                jawaban += f"- {item.komoditas}: prediksi {item.prediksi:.1f}, saran stok {item.saran_stok}\n"
            
            sering_habis = [i.komoditas for i in konteks_stok if i.sering_habis]
            if sering_habis:
                jawaban += f"\n⚠️ Item sering habis: {', '.join(sering_habis[:3])}"
            
            return jawaban, "rag_fallback"
        
        # Jika ada konteks katalog
        if konteks_katalog:
            jawaban = "Katalog live dari outlet:\n\n"
            for item in konteks_katalog[:8]:
                harga_text = f"Rp {item['harga']:,.0f}" if item.get('harga') is not None else "[cek ke outlet]"
                status = {True: "tersedia", False: "habis", None: "belum dikonfirmasi"}[item.get('tersedia')]
                jawaban += f"- {item['komoditas']}: {harga_text} ({status})\n"
            
            jawaban += "\nUntuk menu lengkap dan pemesanan, silakan hubungi outlet kami."
            return jawaban, "rag_fallback"
        
        # Default: tidak ada konteks
        return (
            "Maaf, saya belum memiliki informasi yang cukup untuk menjawab pertanyaan Anda. "
            "Silakan hubungi admin atau staf outlet untuk bantuan lebih lanjut.",
            "rag_fallback"
        )
    
    def chat(self, req: dict) -> dict:
        """Main chat method - orchestrator untuk intent, RAG, dan Gemini.
        
        Args:
            req: ChatRequest sebagai dict
        
        Returns:
            ChatResponse sebagai dict
        """
        pesan = req["pesan"]
        mode = req.get("mode", "pelanggan")
        riwayat = req.get("riwayat_chat", [])
        konteks_katalog = req.get("konteks_katalog")
        konteks_stok = req.get("konteks_stok")
        if konteks_stok:
            konteks_stok = [HasilKomoditas(**item) if isinstance(item, dict) else item for item in konteks_stok]
        konteks_tambahan = req.get("konteks_tambahan")
        top_k = req.get("top_k", 4)
        
        # 1. Klasifikasi intent
        intent_result = self.intent_service.classify(pesan, riwayat)
        intent = intent_result["intent"]
        confidence = intent_result["confidence"]
        entitas = intent_result["entitas"]
        butuh_handoff = intent_result["butuh_handoff_admin"]
        alasan_handoff = intent_result["alasan_handoff"]
        
        # 2. RAG retrieval
        rag_query = self._build_rag_query(pesan, entitas)
        sumber_rag = self.rag_service.retrieve(rag_query, top_k=top_k)
        
        # 3. Build grounding context
        grounding_context = self._build_grounding_context(
            sumber_rag, konteks_katalog, konteks_stok, konteks_tambahan
        )
        
        # 4. Generate jawaban
        jawaban = None
        sumber_jawaban = None
        catatan_fallback = None
        model_ai = None
        
        # Jika Gemini tersedia, coba generate
        if self.gemini.is_configured:
            try:
                system_prompt = self._build_system_prompt(mode)
                user_prompt = self._build_user_prompt(pesan, intent, confidence, riwayat, grounding_context)
                
                jawaban = self.gemini.generate_text(system_prompt, user_prompt, temperature=0.3)
                sumber_jawaban = "gemini_rag"
                model_ai = self.gemini._model_name
            
            except GeminiServiceError as e:
                log.warning(f"Gemini error: {e}, fallback to rule-based")
                jawaban, sumber_jawaban = self._fallback_response(intent, sumber_rag, konteks_stok, konteks_katalog)
                catatan_fallback = f"Gemini error: {type(e).__name__}"
            
            except Exception as e:
                log.exception("Error generating chat response")
                jawaban, sumber_jawaban = self._fallback_response(intent, sumber_rag, konteks_stok, konteks_katalog)
                catatan_fallback = f"{type(e).__name__}: {str(e)[:80]}"
        else:
            # Fallback deterministik
            jawaban, sumber_jawaban = self._fallback_response(intent, sumber_rag, konteks_stok, konteks_katalog)
            catatan_fallback = "GEMINI_API_KEY tidak dikonfigurasi"
        
        # 5. Auto handoff jika tidak ada konteks yang berguna
        if not sumber_rag and not konteks_stok and not konteks_katalog and intent not in ["sapaan", "keluhan_atau_handoff"]:
            butuh_handoff = True
            if not alasan_handoff:
                alasan_handoff = "Tidak ada konteks yang tersedia untuk menjawab"
        
        return {
            "jawaban": jawaban,
            "intent": intent,
            "confidence": confidence,
            "entitas": entitas,
            "butuh_handoff_admin": butuh_handoff,
            "alasan_handoff": alasan_handoff,
            "sumber_rag": sumber_rag,
            "sumber_jawaban": sumber_jawaban,
            "model_ai": model_ai,
            "catatan_fallback": catatan_fallback,
        }
