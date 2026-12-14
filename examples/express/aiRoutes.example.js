import { Router } from 'express';
import * as ai from './aiServiceClient.js';

// Mount setelah express.json(): app.use('/api/ai', createAiRouter({...})).
// Inject middleware auth aplikasi serta adapter database project Express.
// Upstream Hugging Face Spaces: https://hafourenai-sambal-joelid-ai.hf.space.
export function createAiRouter({ requireUser, requireStaff, loadCatalog, loadForecast }) {
  const router = Router();
  router.use(requireUser);
  const handle = fn => async (req, res, next) => {
    try { res.json(await fn(req)); } catch (error) { next(error); }
  };
  router.get('/health', handle(() => ai.checkHealth()));
  router.post('/forecast', requireStaff, handle(req => ai.predictForecast(req.body)));
  router.post('/narasi', requireStaff, handle(req => ai.generateNarasi(req.body)));
  router.post('/narrative', requireStaff, handle(req => ai.generateNarrative(req.body)));
  router.post('/intent', handle(req => ai.classifyIntent(req.body)));
  router.post('/chat', (req, res, next) => {
    if (req.body.mode === 'operasional') return requireStaff(req, res, next);
    next();
  }, handle(async req => {
    // Adapter wajib memvalidasi akses cabang berdasarkan user terautentikasi.
    const catalog = await loadCatalog(req.user, req.body.cabang ?? 'Cervino');
    const stock = req.body.mode === 'operasional'
      ? await loadForecast(req.user, req.body.cabang ?? 'Cervino') : null;
    return ai.chat({
      pesan: req.body.pesan,
      mode: req.body.mode ?? 'pelanggan',
      cabang: req.body.cabang ?? 'Cervino',
      riwayat_chat: req.body.riwayat_chat ?? [],
      konteks_katalog: catalog,
      konteks_stok: stock,
    });
  }));
  router.use((error, req, res, next) => {
    if (!(error instanceof ai.AIServiceError)) return next(error);
    const { status, kode, pesan, rincian } = error;
    res.status(status).json({ status, kode, pesan, rincian });
  });
  return router;
}
