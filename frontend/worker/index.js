/**
 * Edge Static Asset Router & Security Header Guard for AiP Clinical Studio & Explorer
 * Public UI routes (/, /explorer) are accessible to visitors, while source/dev paths stay blocked
 * and all backend/clinical/dev APIs remain protected by HTTP Basic Auth on the Python server.
 */

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'no-referrer',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
};

const BLOCKED_DEV_PREFIXES = ['/worker/', '/scripts/', '/backend/', '/.git', '/.env', '/.cloudflare'];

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
        headers: { 'Cache-Control': 'no-store', ...SECURITY_HEADERS },
      });
    }

    // Keep /api/* deterministic on static Workers origin
    if (lowerPath.startsWith('/api/')) {
      return new Response(
        JSON.stringify({ detail: 'Static Cloudflare Worker frontend: connect your authenticated Python FastAPI backend.' }),
        {
          status: 404,
          headers: {
            'Content-Type': 'application/json; charset=utf-8',
            'Cache-Control': 'no-store',
            ...SECURITY_HEADERS,
          },
        },
      );
    }

    const assetResponse = await env.ASSETS.fetch(request);
    const responseHeaders = new Headers(assetResponse.headers);
    for (const [key, val] of Object.entries(SECURITY_HEADERS)) {
      if (!responseHeaders.has(key)) {
        responseHeaders.set(key, val);
      }
    }

    return new Response(assetResponse.body, {
      status: assetResponse.status,
      statusText: assetResponse.statusText,
      headers: responseHeaders,
    });
  },
};
