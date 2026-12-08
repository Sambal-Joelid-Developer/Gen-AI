"""Pemuat model + prediksi. Mengikuti meta.json (komponen, fitur, baseline, kuantil)."""
from __future__ import annotations
import json, logging
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from . import features as F

log = logging.getLogger("forecast")
Z = {0.8: 0.84, 0.9: 1.28}        # aturan cadangan median28 + z*std14 (stok_pengaman_uji di meta.json)


class Predictor:
    def __init__(self, model_dir):
        d = Path(model_dir)
        self.meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        m = self.meta
        self.versi = m["versi_model"]
        self.fitur = m["fitur"]
        if self.fitur != F.FEATS:
            raise RuntimeError("meta.json['fitur'] tidak sama dengan features.FEATS (urutan/isi berbeda).")
        self.cabang = [c.lower() for c in m["cabang_didukung"]]
        self.dikeluarkan = set(m["komoditas_dikeluarkan"])
        self.komponen_nama = list(m["komponen_model"])
        self.komponen = [joblib.load(d / f) for f in self.komponen_nama]
        self.q = {float(k): joblib.load(d / v) for k, v in m["model_kuantil_stok_pengaman"].items()}
        self.baseline_ens = m["baseline_dalam_ensemble"]                 # roll_med_28
        self.baseline_cad = m["baseline_cadangan"]["kolom"]              # roll_mean_28
        lgb = next(c for c in self.komponen if isinstance(c, LGBMRegressor))
        self.kategori_item = list(lgb.booster_.pandas_categorical[0])    # kategori item_id saat latih
        for k in self.komponen + list(self.q.values()):
            n = getattr(k, "n_features_in_", len(self.fitur))
            if n != len(self.fitur):
                raise RuntimeError("Jumlah fitur model tidak sama dengan meta.json.")

    # ---- util
    def _x(self, F_, lgb=False):
        X = F_[self.fitur].copy()
        if lgb:
            X["item_id"] = pd.Categorical(X["item_id"], categories=self.kategori_item)
        return X

    def _pred_komponen(self, Xm):
        out = []
        for k in self.komponen:
            out.append(k.predict(self._x(Xm, lgb=True) if isinstance(k, LGBMRegressor) else Xm[self.fitur]))
        out.append(Xm[self.baseline_ens].to_numpy(float))
        return np.clip(np.mean(out, axis=0), 0, None)

    @staticmethod
    def _aturan(F_, kolom, target):
        z = Z[target]
        return np.ceil(F_[kolom].to_numpy(float) + z * F_["roll_std_14"].fillna(0).to_numpy(float)).astype(int)

    # ---- prediksi utama (model)
    def predict(self, Fx: pd.DataFrame, target: float) -> pd.DataFrame:
        Fx = Fx.reset_index(drop=True)
        if Fx[self.baseline_ens].isna().any():
            raise ValueError("roll_med_28 kosong; riwayat tidak cukup.")
        modeled = ~Fx["item"].isin(self.dikeluarkan)
        prediksi = Fx[self.baseline_ens].to_numpy(float).copy()           # komoditas dikeluarkan: median 28 hari
        saran = self._aturan(Fx, self.baseline_ens, target)
        sumber = np.array(["baseline"] * len(Fx), dtype=object)
        catatan = np.array([None] * len(Fx), dtype=object)
        catatan[~modeled.to_numpy()] = "tidak dimodelkan; memakai median 28 hari"
        Xm = Fx[modeled]
        p = self._pred_komponen(Xm)
        q = np.clip(self.q[target].predict(self._x(Xm, lgb=True)), 0, None)
        prediksi[modeled.to_numpy()] = p
        saran[modeled.to_numpy()] = np.ceil(np.maximum(q, p)).astype(int)
        sumber[modeled.to_numpy()] = "model"
        if not np.isfinite(prediksi).all():
            raise ValueError("prediksi tidak terhingga/NaN.")
        return pd.DataFrame({"item": Fx["item"], "prediksi": np.round(prediksi, 2), "saran_stok": saran,
                             "sumber": sumber, "catatan": catatan})

    # ---- cadangan: rata-rata 28 hari (meta.baseline_cadangan)
    def baseline_dari_fitur(self, Fx, target):
        Fx = Fx.reset_index(drop=True)
        b = Fx[self.baseline_cad].to_numpy(float)
        return pd.DataFrame({"item": Fx["item"], "prediksi": np.round(b, 2),
                             "saran_stok": self._aturan(Fx, self.baseline_cad, target),
                             "sumber": "baseline", "catatan": "cadangan: rata-rata 28 hari"})

    def baseline_dari_riwayat(self, L: pd.DataFrame, H, target):
        """Jalur terakhir bila pembuatan fitur gagal tak terduga: hanya memakai riwayat mentah."""
        H = pd.Timestamp(H)
        w = L[(L["date"] < H) & (L["date"] >= H - pd.Timedelta(days=28))]
        g = w.groupby("item")["pemakaian"]
        mean28 = g.mean()
        std14 = w[w["date"] >= H - pd.Timedelta(days=14)].groupby("item")["pemakaian"].std().reindex(mean28.index).fillna(0)
        saran = np.ceil(mean28 + Z[target] * std14).astype(int)
        return pd.DataFrame({"item": mean28.index, "prediksi": np.round(mean28.to_numpy(), 2), "saran_stok": saran.to_numpy(),
                             "sumber": "baseline", "catatan": "cadangan: rata-rata 28 hari (dari riwayat mentah)"})
