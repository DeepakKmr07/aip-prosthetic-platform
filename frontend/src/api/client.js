import { downloadDemoFile, handleDemoApiRequest } from './staticDemoFallback';

const STORAGE_KEY = 'aip_api_base_url';
const AUTH_STORAGE_KEY = 'aip_api_basic_auth';
const SESSION_TOKEN_KEY = 'aip_session_token';
const ENV_API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');
let demoFallbackActive = false;

export function isDemoFallbackActive() {
  return demoFallbackActive;
}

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

function encodeBasicToken(username, password) {
  const bytes = new TextEncoder().encode(`${username}:${password}`);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 1) {
    bin += String.fromCharCode(bytes[i]);
  }
  return btoa(bin);
}

export function getApiBasicToken() {
  try {
    return window.sessionStorage.getItem(AUTH_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function setApiCredentials(username, password) {
  const user = (username || '').trim();
  const pass = password || '';
  try {
    if (user && pass) {
      window.sessionStorage.setItem(AUTH_STORAGE_KEY, encodeBasicToken(user, pass));
    } else {
      window.sessionStorage.removeItem(AUTH_STORAGE_KEY);
    }
  } catch {
    // ignore storage restriction
  }
}

export function clearApiCredentials() {
  try {
    window.sessionStorage.removeItem(AUTH_STORAGE_KEY);
  } catch {
    // ignore storage restriction
  }
}

export function getSessionToken() {
  try {
    return window.sessionStorage.getItem(SESSION_TOKEN_KEY) || window.localStorage.getItem(SESSION_TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

export function setSessionToken(token, remember = false) {
  try {
    window.sessionStorage.removeItem(SESSION_TOKEN_KEY);
    window.localStorage.removeItem(SESSION_TOKEN_KEY);
    if (token) {
      if (remember) {
        window.localStorage.setItem(SESSION_TOKEN_KEY, token);
      } else {
        window.sessionStorage.setItem(SESSION_TOKEN_KEY, token);
      }
    }
  } catch {
    // ignore storage restriction
  }
}

export function clearSessionToken() {
  try {
    window.sessionStorage.removeItem(SESSION_TOKEN_KEY);
    window.localStorage.removeItem(SESSION_TOKEN_KEY);
  } catch {
    // ignore storage restriction
  }
}

function buildAuthHeaders(existingHeaders = {}) {
  const headers = new Headers(existingHeaders);
  if (!headers.has('Authorization')) {
    const bearer = getSessionToken();
    if (bearer) {
      headers.set('Authorization', `Bearer ${bearer}`);
    } else {
      const basic = getApiBasicToken();
      if (basic) {
        headers.set('Authorization', `Basic ${basic}`);
      }
    }
  }
  return headers;
}

async function request(url, options = {}) {
  const base = getApiBaseUrl();
  const isFallbackSafe = !url.startsWith('/api/auth/login') && !url.startsWith('/api/auth/register') && !url.startsWith('/api/auth/me');
  try {
    const res = await fetch(`${base}${url}`, {
      ...options,
      headers: buildAuthHeaders(options.headers),
    });
    if (!res.ok) {
      if (isFallbackSafe && (res.status === 404 || res.status >= 500)) {
        demoFallbackActive = true;
        return handleDemoApiRequest(url, options);
      }
      let message = `Request failed (${res.status})`;
      try {
        const errBody = await res.json();
        if (typeof errBody.detail === 'string') {
          message = errBody.detail;
        } else if (errBody.detail && errBody.detail.issues) {
          message = `${errBody.detail.message}: ${errBody.detail.issues.join(' ')}`;
        } else if (errBody.detail && errBody.detail.message) {
          message = errBody.detail.message;
        }
      } catch {
        // keep default status error
      }
      const apiErr = new Error(message);
      apiErr.status = res.status;
      throw apiErr;
    }
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      demoFallbackActive = false;
      return res.json();
    }
    if (isFallbackSafe) {
      demoFallbackActive = true;
      return handleDemoApiRequest(url, options);
    }
    const err = new Error('Backend API did not return JSON');
    err.status = 404;
    throw err;
  } catch (networkErr) {
    if (isFallbackSafe && !networkErr.status) {
      demoFallbackActive = true;
      return handleDemoApiRequest(url, options);
    }
    throw networkErr;
  }
}

async function downloadFile(path, { defaultFilename = 'download.bin', openInNewTab = false } = {}) {
  if (demoFallbackActive) {
    return downloadDemoFile(path, { defaultFilename, openInNewTab });
  }
  const base = getApiBaseUrl();
  try {
    const res = await fetch(`${base}${path}`, {
      method: 'GET',
      headers: buildAuthHeaders(),
    });
    if (!res.ok) {
      if (res.status === 404 || res.status >= 500) {
        demoFallbackActive = true;
        return downloadDemoFile(path, { defaultFilename, openInNewTab });
      }
      const err = new Error(`Download failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    const blob = await res.blob();
    const disp = res.headers.get('content-disposition') || '';
    const match = disp.match(/filename="?([^";\n]+)"?/i);
    const filename = match ? match[1] : defaultFilename;
    const objUrl = URL.createObjectURL(blob);
    if (openInNewTab) {
      window.open(objUrl, '_blank', 'noopener,noreferrer');
    } else {
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
    setTimeout(() => URL.revokeObjectURL(objUrl), 20000);
  } catch (err) {
    if (!err.status) {
      demoFallbackActive = true;
      return downloadDemoFile(path, { defaultFilename, openInNewTab });
    }
    throw err;
  }
}

export const api = {
  get baseUrl() {
    return getApiBaseUrl();
  },
  downloadFile,
  authStatus: () => request('/api/auth/status'),
  registerClinician: (payload) =>
    request('/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  loginClinician: (identifier, password) =>
    request('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ identifier, password }),
    }),
  getMe: () => request('/api/auth/me'),
  logoutClinician: () => request('/api/auth/logout', { method: 'POST' }),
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
