"""Lightweight RAG service menggunakan TF-IDF dan scikit-learn (tanpa dependency berat)."""
import json
import logging
import os
from pathlib import Path
from typing import Optional

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

log = logging.getLogger("forecast")


class RAGService:
    """RAG service dengan TF-IDF hybrid (word + char n-grams) untuk retrieval cepat."""
    
    def __init__(self, knowledge_dir: Optional[str] = None):
        if knowledge_dir is None:
            # Default ke knowledge/ di root repo
            knowledge_dir = Path(__file__).resolve().parents[2] / "knowledge"
        
        self.knowledge_dir = Path(knowledge_dir)
        self.documents = []
        self.vectorizer_word = None
        self.vectorizer_char = None
        self.tfidf_matrix_word = None
        self.tfidf_matrix_char = None
        self.ready = False
        
        # Load documents
        self._load_documents()
    
    def _load_documents(self):
        """Load semua file JSON dari knowledge directory."""
        try:
            if not self.knowledge_dir.exists():
                log.warning(f"Knowledge directory tidak ditemukan: {self.knowledge_dir}")
                self.ready = False
                return
            
            documents = []
            for json_file in self.knowledge_dir.glob("*.json"):
                try:
                    with open(json_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    
                    if isinstance(data, list):
                        for doc in data:
                            doc["sumber_file"] = json_file.name
                            documents.append(doc)
                    else:
                        log.warning(f"File {json_file.name} bukan array JSON")
                
                except json.JSONDecodeError as e:
                    log.error(f"Error parsing {json_file.name}: {e}")
                except Exception as e:
                    log.error(f"Error loading {json_file.name}: {e}")
            
            if not documents:
                log.warning("Tidak ada dokumen yang berhasil dimuat")
                self.ready = False
                return
            
            self.documents = documents
            self._build_index()
            self.ready = True
            log.info(f"RAG service ready: {len(documents)} dokumen dari {len(list(self.knowledge_dir.glob('*.json')))} file")
        
        except Exception as e:
            log.exception(f"Error loading knowledge base: {e}")
            self.ready = False
    
    def _build_index(self):
        """Build TF-IDF index (word n-grams + char n-grams)."""
        if not self.documents:
            return
        
        # Gabungkan judul + konten + kata_kunci untuk indexing
        texts = []
        for doc in self.documents:
            text_parts = [
                doc.get("judul", ""),
                doc.get("konten", ""),
                " ".join(doc.get("kata_kunci", []))
            ]
            texts.append(" ".join(text_parts))
        
        # Word n-grams (1-2)
        self.vectorizer_word = TfidfVectorizer(
            ngram_range=(1, 2),
            max_features=5000,
            strip_accents="unicode",
            lowercase=True,
        )
        self.tfidf_matrix_word = self.vectorizer_word.fit_transform(texts)
        
        # Char n-grams (3-5) untuk typo tolerance
        self.vectorizer_char = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            max_features=3000,
            strip_accents="unicode",
            lowercase=True,
        )
        self.tfidf_matrix_char = self.vectorizer_char.fit_transform(texts)
    
    def retrieve(
        self,
        query: str,
        top_k: int = 4,
        min_score: float = 0.08,
        kategori: Optional[str] = None,
        dokumen_tambahan: Optional[list[dict]] = None,
    ) -> list[dict]:
        """Retrieve dokumen relevan dari knowledge base.
        
        Args:
            query: Query pencarian
            top_k: Maksimal dokumen yang dikembalikan
            min_score: Threshold minimum similarity score
            kategori: Filter berdasarkan kategori (opsional)
            dokumen_tambahan: Dokumen live dari Express (prioritas tinggi)
        
        Returns:
            List dokumen dengan field: id, judul, kategori, sumber_file, konten, skor, cuplikan
        """
        if not self.ready:
            log.warning("RAG service belum ready, return empty")
            return []
        
        if not query.strip():
            return []
        
        try:
            # Transform query
            query_vec_word = self.vectorizer_word.transform([query])
            query_vec_char = self.vectorizer_char.transform([query])
            
            # Cosine similarity (word + char weighted)
            sim_word = cosine_similarity(query_vec_word, self.tfidf_matrix_word).flatten()
            sim_char = cosine_similarity(query_vec_char, self.tfidf_matrix_char).flatten()
            
            # Gabungkan skor (word 70%, char 30%)
            scores = 0.7 * sim_word + 0.3 * sim_char
            
            # Filter by kategori
            valid_indices = []
            for i, doc in enumerate(self.documents):
                if kategori and doc.get("kategori") != kategori:
                    continue
                if scores[i] >= min_score:
                    valid_indices.append(i)
            
            # Sort by score descending
            valid_indices = sorted(valid_indices, key=lambda i: (-scores[i], self.documents[i].get("id", "")))
            
            # Build results
            results = []
            for i in valid_indices[:top_k]:
                doc = self.documents[i]
                konten = doc.get("konten", "")
                cuplikan = konten[:200] + "..." if len(konten) > 200 else konten
                
                results.append({
                    "id": doc.get("id", f"doc_{i}"),
                    "judul": doc.get("judul", ""),
                    "kategori": doc.get("kategori", ""),
                    "sumber_file": doc.get("sumber_file", ""),
                    "skor": round(float(scores[i]), 4),
                    "cuplikan": cuplikan,
                })
            
            # Tambahkan dokumen live dari Express jika ada
            if dokumen_tambahan:
                for doc_live in dokumen_tambahan[:2]:  # Maksimal 2 dokumen live
                    results.insert(0, {
                        "id": doc_live.get("id", "live"),
                        "judul": doc_live.get("judul", "Informasi Live"),
                        "kategori": doc_live.get("kategori", "live"),
                        "sumber_file": "express_live",
                        "skor": 1.0,  # Prioritas tertinggi
                        "cuplikan": doc_live.get("konten", "")[:200],
                    })
            
            return results
        
        except Exception as e:
            log.exception(f"Error retrieving documents: {e}")
            return []
    
    def reload(self):
        """Reload knowledge base (untuk refresh tanpa restart)."""
        log.info("Reloading knowledge base...")
        self._load_documents()
    
    def status(self) -> dict:
        """Return status RAG service."""
        sumber_file = list(set(doc.get("sumber_file", "") for doc in self.documents))
        kategori = list(set(doc.get("kategori", "") for doc in self.documents))
        
        return {
            "ready": self.ready,
            "jumlah_dokumen": len(self.documents),
            "sumber_file": sorted(sumber_file),
            "kategori": sorted(kategori),
        }
