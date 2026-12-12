"""Smoke test server AI: python scripts/smoke_test.py --api-key KEY."""
import argparse
import json
import sys
import urllib.request
import urllib.error


INTENTS = {"sapaan", "tanya_menu", "pemesanan", "tanya_stok_prediksi",
           "tanya_info_outlet", "keluhan_atau_handoff", "di_luar_cakupan"}
PATHS = {"/health", "/api/v1/forecast", "/api/v1/forecast/narrative",
         "/api/v1/narasi", "/api/v1/intent", "/api/v1/chat", "/api/v1/rag/status"}
NARRATIVE = {
    "cabang": "Cervino", "tanggal": "2026-11-01", "target_layanan": 0.8,
    "hasil": [
        {"komoditas": "ayam", "prediksi": 15.2, "saran_stok": 18, "sumber": "model", "sering_habis": True},
        {"komoditas": "nasi", "prediksi": 42.5, "saran_stok": 48, "sumber": "model"},
        {"komoditas": "the_tawar", "prediksi": 3, "saran_stok": 4, "sumber": "baseline"},
    ],
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:7860")
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--hf-token")
    parser.add_argument("--timeout", type=float, default=60)
    args = parser.parse_args(argv)
    if not args.timeout > 0 or args.timeout == float("inf"):
        parser.error("--timeout harus positif dan finite")

    def request(path, payload=None, auth=True):
        headers = {"Accept": "application/json"}
        if auth:
            headers["X-API-Key"] = args.api_key
        if args.hf_token:
            headers["Authorization"] = "Bearer " + args.hf_token
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(args.url.rstrip("/") + path, data=data, headers=headers)
        try:
            response = urllib.request.urlopen(req, timeout=args.timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw)
            except ValueError:
                body = {}
            return response.code, body

    checks = [
        ("health", "/health", None, False, lambda s, b: s == 200 and b.get("status") == "ok"),
        ("docs", "/docs", None, False, lambda s, b: s == 200),
        ("openapi", "/openapi.json", None, False, lambda s, b: s == 200 and PATHS <= set(b.get("paths", {}))),
        ("auth negatif", "/api/v1/intent", {"pesan": "Halo"}, False, lambda s, b: s == 401),
        ("RAG", "/api/v1/rag/status", None, True, lambda s, b: s == 200 and b.get("ready") is True),
        ("intent", "/api/v1/intent", {"pesan": "Mau pesan 2 ayam dan 1 es teh manis"}, True,
         lambda s, b: s == 200 and b.get("intent") in INTENTS),
        ("chat", "/api/v1/chat", {"pesan": "Ada menu apa saja di cabang Cervino?"}, True,
         lambda s, b: s == 200 and isinstance(b.get("jawaban"), str) and bool(b["jawaban"].strip())),
        ("narasi", "/api/v1/narasi", NARRATIVE, True,
         lambda s, b: s == 200 and bool(b.get("ringkasan", "").strip())
         and isinstance(b.get("rekomendasi"), list) and bool(b["rekomendasi"])
         and b.get("sumber") in {"gemini", "template"}),
        ("forecast/narrative", "/api/v1/forecast/narrative", NARRATIVE, True,
         lambda s, b: s == 200 and bool(b.get("narasi", {}).get("ringkasan", "").strip())),
    ]
    failures = 0
    for name, path, payload, auth, validate in checks:
        try:
            status, body = request(path, payload, auth)
            passed = validate(status, body)
            detail = f"HTTP {status}"
            if passed and name in {"intent", "chat", "narasi", "forecast/narrative"}:
                source = {
                    "intent": body.get("sumber_klasifikasi"),
                    "chat": body.get("sumber_jawaban"),
                    "narasi": body.get("sumber"),
                    "forecast/narrative": body.get("narasi", {}).get("sumber_narasi"),
                }[name]
                detail += f" (source={source or 'unknown'})"
        except Exception as error:
            passed, detail = False, type(error).__name__
        failures += not passed
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
