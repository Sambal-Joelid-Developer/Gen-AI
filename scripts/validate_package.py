"""Validasi artefak deployment tanpa memuat pickle atau membutuhkan dependency."""
import json
from pathlib import Path


def validate(root):
    model_dir = root / "models"
    meta = json.loads((model_dir / "meta.json").read_text(encoding="utf-8"))
    names = meta["komponen_model"] + list(meta["model_kuantil_stok_pengaman"].values())
    if not names:
        raise ValueError("Daftar model kosong")
    for name in names:
        path = model_dir / name
        if path.resolve().parent != model_dir.resolve() or not path.is_file():
            raise ValueError(f"Model hilang atau path tidak valid: {name}")
        with path.open("rb") as handle:
            prefix = handle.read(128)
        if prefix.startswith(b"version https://git-lfs.github.com/spec/v1") or path.stat().st_size < 100_000:
            raise ValueError(f"Model masih pointer LFS atau terlalu kecil: {name}")
    count = 0
    ids = set()
    for name in ("menu_katalog.json", "outlet_faq.json", "sop_stok_operasional.json"):
        documents = json.loads((root / "knowledge" / name).read_text(encoding="utf-8"))
        if not isinstance(documents, list) or not documents:
            raise ValueError(f"Knowledge kosong/tidak valid: {name}")
        for doc in documents:
            if not all(isinstance(doc.get(key), str) and doc[key].strip()
                       for key in ("id", "judul", "kategori", "konten")) or doc["id"] in ids:
                raise ValueError(f"Dokumen tidak valid/duplikat: {name}")
            ids.add(doc["id"])
        count += len(documents)
    print(f"PASS: {len(names)} artefak model, {count} dokumen knowledge")


if __name__ == "__main__":
    validate(Path(__file__).resolve().parents[1])
