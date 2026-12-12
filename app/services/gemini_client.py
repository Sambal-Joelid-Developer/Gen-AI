"""Client untuk Google Gemini API."""
import logging
import os
import math
import re
from typing import Optional

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = types = None

log = logging.getLogger("forecast")


class GeminiServiceError(Exception):
    """Error saat memanggil Gemini API."""
    pass


class GeminiService:
    """Service untuk berinteraksi dengan Gemini API.
    
    Atribut:
        is_configured: True jika GEMINI_API_KEY telah diset.
    """
    
    def __init__(self):
        self._api_key: Optional[str] = os.environ.get("GEMINI_API_KEY", "").strip() or None
        self._model_name: str = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        self._client = None
        try:
            self._timeout = float(os.environ.get("GEMINI_TIMEOUT_SECONDS", "30"))
            if not math.isfinite(self._timeout) or self._timeout < 0.001:
                raise ValueError
        except ValueError:
            self._timeout = 30
            log.warning("GEMINI_TIMEOUT_SECONDS tidak valid; memakai 30 detik")
        
        if not self._api_key:
            log.warning("GEMINI_API_KEY tidak diset; layanan narasi dan chatbot tidak akan tersedia")
    
    @property
    def is_configured(self) -> bool:
        """Cek apakah Gemini API key sudah dikonfigurasi."""
        return self._api_key is not None
    
    def _get_client(self):
        """Lazy initialization untuk Gemini client."""
        if not self.is_configured:
            raise GeminiServiceError("GEMINI_API_KEY belum dikonfigurasi")
        
        if self._client is None:
            try:
                if genai is None:
                    raise ImportError("google-genai belum terpasang")
                client = genai.Client(
                    api_key=self._api_key,
                    http_options=types.HttpOptions(timeout=int(self._timeout * 1000)),
                )
                self._client = client
                self._types = types
                log.info("Gemini client diinisialisasi")
            except ImportError as e:
                raise GeminiServiceError(self._sanitize(f"Gagal import google.genai: {e}")) from None
            except Exception as e:
                raise GeminiServiceError(self._sanitize(f"Gagal inisialisasi Gemini client: {e}")) from None
        
        return self._client

    def _sanitize(self, message: str) -> str:
        if self._api_key:
            message = message.replace(self._api_key, "***")
        return message[:200]
    
    def generate_text(
        self, 
        system_prompt: str, 
        user_prompt: str, 
        temperature: float = 0.3
    ) -> str:
        """Generate teks dari Gemini.
        
        Args:
            system_prompt: Instruksi sistem untuk model.
            user_prompt: Prompt dari user.
            temperature: Kontrol kreativitas (0.0-1.0).
            
        Returns:
            Response teks dari Gemini.
            
        Raises:
            GeminiServiceError: Jika API gagal atau response kosong.
        """
        try:
            client = self._get_client()
            
            response = client.models.generate_content(
                model=self._model_name,
                contents=user_prompt,
                config=self._types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                    max_output_tokens=2048,
                ),
            )
            
            if not response.text or not response.text.strip():
                raise GeminiServiceError("Gemini mengembalikan response kosong")
            
            return response.text.strip()
            
        except GeminiServiceError:
            raise
        except Exception as e:
            log.error("Gemini API error: %s", self._sanitize(str(e)))
            raise GeminiServiceError(f"Gagal generate text: {type(e).__name__}") from None
    
    def generate_json(
        self, 
        system_prompt: str, 
        user_prompt: str, 
        temperature: float = 0.1
    ) -> dict:
        """Generate JSON dari Gemini dengan response schema.
        
        Args:
            system_prompt: Instruksi sistem untuk model.
            user_prompt: Prompt dari user.
            temperature: Kontrol kreativitas (0.0-1.0).
            
        Returns:
            Response JSON dari Gemini sebagai dict.
            
        Raises:
            GeminiServiceError: Jika API gagal, response bukan JSON, atau bukan object.
        """
        try:
            client = self._get_client()
            
            response = client.models.generate_content(
                model=self._model_name,
                contents=user_prompt,
                config=self._types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                    max_output_tokens=2048,
                    response_mime_type="application/json",
                ),
            )
            
            if not response.text:
                raise GeminiServiceError("Gemini mengembalikan response kosong")
            
            # Parse JSON
            import json
            try:
                text = response.text.strip()
                fence = re.fullmatch(r"```(?:json)?\s*\n?(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
                data = json.loads(fence.group(1) if fence else text)
            except json.JSONDecodeError as e:
                raise GeminiServiceError("Response bukan JSON valid") from None
            
            # Pastikan hasilnya dict (object), bukan array atau primitif
            if not isinstance(data, dict):
                raise GeminiServiceError(f"Response JSON bukan object, tipe: {type(data).__name__}")
            
            return data
            
        except GeminiServiceError:
            raise
        except Exception as e:
            log.error("Gemini API error: %s", self._sanitize(str(e)))
            raise GeminiServiceError(f"Gagal generate JSON: {type(e).__name__}") from None
