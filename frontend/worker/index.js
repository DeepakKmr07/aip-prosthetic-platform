/**
 * Edge Static Asset Router, Security Header Guard, and Optional Full-Stack API Proxy
 * Serves UI routes (/, /explorer) and proxies /api/* to BACKEND_ORIGIN when configured so
 * any visitor accesses the entire CAD/CAM & 3D software from a single public URL with no CORS issues.
 */

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'no-referrer',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
};

const BLOCKED_DEV_PREFIXES = ['/worker/', '/scripts/', '/backend/', '/.git', '/.env', '/.cloudflare'];

function withSecurityHeaders(headersInit, extra = {}) {
  const headers = new Headers(headersInit);
  for (const [key, val] of Object.entries(SECURITY_HEADERS)) {
    if (!headers.has(key)) headers.set(key, val);
  }
  for (const [key, val] of Object.entries(extra)) {
    headers.set(key, val);
  }
  return headers;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const lowerPath = url.pathname.toLowerCase();

    // Block accidental exposure of source maps, hidden dotfiles, or dev paths
    if (
      lowerPath.endsWith('.map') ||
      BLOCKED_DEV_PREFIXES.some((prefix) => lowerPath.startsWith(prefix))
    ) {
      return new Response('Not found', {
        status: 404,
        headers: withSecurityHeaders({}, { 'Cache-Control': 'no-store' }),
      });
    }

    // Proxy /api/* cleanly to live Python CAD/CAM backend when BACKEND_ORIGIN is configured
    if (lowerPath.startsWith('/api/')) {
      const backendOrigin = (env.BACKEND_ORIGIN || '').trim().replace(/\/+$/, '');
      if (!backendOrigin) {
        return new Response(
          JSON.stringify({ detail: 'Static Cloudflare Worker frontend: connect a Python FastAPI backend.' }),
          {
            status: 404,
            headers: withSecurityHeaders(
              { 'Content-Type': 'application/json; charset=utf-8' },
              { 'Cache-Control': 'no-store' },
            ),
          },
        );
      }

      const upstreamUrl = `${backendOrigin}${url.pathname}${url.search}`;
      const proxyHeaders = new Headers(request.headers);
      proxyHeaders.delete('host');
      proxyHeaders.set('X-Forwarded-Host', url.host);

      try {
        const upstreamRes = await fetch(upstreamUrl, {
          method: request.method,
          headers: proxyHeaders,
          body: request.method === 'GET' || request.method === 'HEAD' ? undefined : request.body,
          redirect: 'manual',
        });
        return new Response(upstreamRes.body, {
          status: upstreamRes.status,
          statusText: upstreamRes.statusText,
          headers: withSecurityHeaders(upstreamRes.headers),
        });
      } catch (err) {
        return new Response(
          JSON.stringify({ detail: `Backend engine temporarily unavailable: ${err.message}` }),
          {
            status: 502,
            headers: withSecurityHeaders(
              { 'Content-Type': 'application/json; charset=utf-8' },
              { 'Cache-Control': 'no-store' },
            ),
          },
        );
      }
    }

    const assetResponse = await env.ASSETS.fetch(request);
    return new Response(assetResponse.body, {
      status: assetResponse.status,
      statusText: assetResponse.statusText,
      headers: withSecurityHeaders(assetResponse.headers),
    });
  },
};
