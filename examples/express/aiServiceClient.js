// Node.js 18+, ESM. CommonJS: await import('./aiServiceClient.js').
// AI_SERVICE_URL=https://hafourenai-sambal-joelid-ai.hf.space (Hugging Face Spaces).
export class AIServiceError extends Error {
  constructor(status, kode, pesan, rincian = null) {
    super(pesan);
    Object.assign(this, { status, kode, pesan, rincian });
  }
}

async function request(path, payload, timeoutMs, authenticated = true) {
  const base = process.env.AI_SERVICE_URL?.replace(/\/+$/, '');
  const key = process.env.AI_SERVICE_API_KEY;
  if (!base || (authenticated && !key)) {
    throw new AIServiceError(503, 'AI_BELUM_DIKONFIGURASI', 'Konfigurasi layanan AI belum lengkap.');
  }
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new AIServiceError(500, 'TIMEOUT_TIDAK_VALID', 'Timeout harus positif.');
  }
  for (let attempt = 0; attempt < 2; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let retry = false;
    try {
      const response = await fetch(`${base}${path}`, {
        method: payload === undefined ? 'GET' : 'POST',
        headers: {
          ...(authenticated ? { 'X-API-Key': key } : {}),
          ...(payload === undefined ? {} : { 'Content-Type': 'application/json' }),
        },
        body: payload === undefined ? undefined : JSON.stringify(payload),
        signal: controller.signal,
        redirect: 'error',
      });
      const text = await response.text();
      let data;
      try { data = JSON.parse(text); } catch { data = null; }
      if (attempt === 0 && [502, 503, 504].includes(response.status)) {
        retry = true;
      } else if (!response.ok) {
        const error = data?.error;
        const { kode, pesan, rincian, ...extra } = error && typeof error === 'object' ? error : {};
        const redact = value => typeof value === 'string' && key ? value.split(key).join('***') : value;
        throw new AIServiceError(response.status, redact(kode) || 'AI_HTTP_ERROR',
          redact(pesan) || `Layanan AI mengembalikan HTTP ${response.status}.`,
          JSON.parse(JSON.stringify(rincian ?? extra, (_, value) => redact(value))));
      } else if (!data || typeof data !== 'object' || Array.isArray(data)) {
        throw new AIServiceError(502, 'AI_RESPONSE_TIDAK_VALID', 'Respons AI bukan JSON object.');
      } else {
        return data;
      }
    } catch (error) {
      if (error instanceof AIServiceError) throw error;
      throw new AIServiceError(controller.signal.aborted ? 504 : 502,
        controller.signal.aborted ? 'AI_TIMEOUT' : 'AI_NETWORK_ERROR',
        controller.signal.aborted ? 'Waktu tunggu layanan AI habis.' : 'Layanan AI tidak dapat dihubungi.');
    } finally {
      clearTimeout(timer);
    }
    if (retry) await new Promise(resolve => setTimeout(resolve, 3000));
  }
}

export const checkHealth = (timeoutMs = 60000) => request('/health', undefined, timeoutMs, false);
export const predictForecast = (payload, timeoutMs = 60000) => request('/api/v1/forecast', payload, timeoutMs);
// Kontrak datar: payload forecast utuh boleh diteruskan tanpa pemetaan field.
export const generateNarasi = (payload, timeoutMs = 35000) => request('/api/v1/narasi', payload, timeoutMs);
export const generateNarrative = (payload, timeoutMs = 35000) => request('/api/v1/forecast/narrative', payload, timeoutMs);
export const classifyIntent = (payload, timeoutMs = 20000) => request('/api/v1/intent', payload, timeoutMs);
export const chat = (payload, timeoutMs = 35000) => request('/api/v1/chat', payload, timeoutMs);
export const getRagStatus = (timeoutMs = 20000) => request('/api/v1/rag/status', undefined, timeoutMs);
