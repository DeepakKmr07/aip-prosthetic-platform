const STORAGE_KEY = 'aip_api_base_url';
const ENV_API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');

export function normalizeApiBaseUrl(rawUrl) {
  const trimmed = (rawUrl || '').trim().replace(/\/+$/, '');
  if (!trimmed) return '';
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error('Invalid URL format');
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('URL must start with http:// or https://');
  }
  return `${parsed.origin}${parsed.pathname === '/' ? '' : parsed.pathname.replace(/\/+$/, '')}`;
}

export function getApiBaseUrl() {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved) return saved.replace(/\/+$/, '');
  } catch {
    // ignore storage restriction
  }
  return ENV_API_BASE;
}

export function setApiBaseUrl(rawUrl) {
  const normalized = normalizeApiBaseUrl(rawUrl);
  try {
    if (normalized) {
      window.localStorage.setItem(STORAGE_KEY, normalized);
    } else {
      window.localStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // ignore storage restriction
  }
  return normalized;
}

async function request(url, options = {}) {
  const base = getApiBaseUrl();
  const res = await fetch(`${base}${url}`, options);
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (typeof err.detail === 'string') {
        message = err.detail;
      } else if (err.detail && err.detail.issues) {
        message = `${err.detail.message}: ${err.detail.issues.join(' ')}`;
      } else if (err.detail && err.detail.message) {
        message = err.detail.message;
      }
    } catch {
      // keep default status error
    }
    throw new Error(message);
  }
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    return res.json();
  }
  return res;
}

export const api = {
  get baseUrl() {
    return getApiBaseUrl();
  },
  getSpecs: (lang = 'en') => request(`/api/meta/specs?lang=${encodeURIComponent(lang)}`),
  listCases: () => request('/api/cases'),
  getCase: (id) => request(`/api/cases/${id}`),
  createCase: (payload) =>
    request('/api/cases', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteCase: (id) =>
    request(`/api/cases/${id}`, {
      method: 'DELETE',
    }),
  cleanupOrphans: () =>
    request('/api/cases/maintenance/cleanup-orphans', {
      method: 'POST',
    }),
  updateCase: (id, payload) =>
    request(`/api/cases/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  uploadScan: (id, file, autoRepair = true) => {
    const fd = new FormData();
    fd.append('file', file);
    return request(`/api/cases/${id}/upload-scan?auto_repair=${autoRepair}`, {
      method: 'POST',
      body: fd,
    });
  },
  generateSampleScan: (id, payload) =>
    request(`/api/cases/${id}/generate-sample-scan`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getMeshJson: (id, role, heatmapVs = null) => {
    const qs = heatmapVs ? `?heatmap_vs=${encodeURIComponent(heatmapVs)}` : '';
    return request(`/api/cases/${id}/meshes/${encodeURIComponent(role)}/json${qs}`);
  },
  autoLandmarks: (id) => request(`/api/cases/${id}/landmarks/auto`, { method: 'POST' }),
  saveLandmarks: (id, payload) =>
    request(`/api/cases/${id}/landmarks`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  aiPropose: (id, preferredTier = 'auto', lang = 'en') =>
    request(`/api/cases/${id}/ai-propose`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ preferred_tier: preferredTier, lang }),
    }),
  updateCadRevision: (id, payload) =>
    request(`/api/cases/${id}/revisions/current`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getTrimlinePreview: (id) => request(`/api/cases/${id}/trimline-preview`),
  getSliceProfile: (id) => request(`/api/cases/${id}/slice-profile`),
  troubleshoot: (payload) =>
    request('/api/troubleshoot', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  evaluateCam: (id, payload) =>
    request(`/api/cases/${id}/cam/evaluate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  compileCam: (id, payload) =>
    request(`/api/cases/${id}/cam/compile`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getLocalSlicers: () => request('/api/cam/slicers'),
  sliceBuild: (id, buildId, payload) =>
    request(`/api/cases/${id}/cam/builds/${buildId}/slice`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  dispatchBuild: (id, buildId, payload) =>
    request(`/api/cases/${id}/cam/builds/${buildId}/dispatch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  logFollowup: (id, formData) =>
    request(`/api/cases/${id}/followups`, {
      method: 'POST',
      body: formData,
    }),
  promoteToTraining: (id, scsScore = 8.8) =>
    request(`/api/cases/${id}/promote-to-training?scs_score=${scsScore}`, {
      method: 'POST',
    }),
  getDatasetsSummary: () => request('/api/datasets/summary'),
  generateSyntheticDataset: (payload) =>
    request('/api/datasets/generate-synthetic', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  importArchivePair: (formData) =>
    request('/api/datasets/import-pair', {
      method: 'POST',
      body: formData,
    }),
  trainModel: (payload) =>
    request('/api/models/train', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
};
