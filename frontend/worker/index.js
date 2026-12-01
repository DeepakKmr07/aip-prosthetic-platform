/**
 * Edge HTTP Basic Authentication gate for AiP Clinical Studio & Explorer
 * Deployed on Cloudflare Workers Static Assets ($0 Free Tier) using encrypted Secrets.
 */

const encoder = new TextEncoder();
const decoder = new TextDecoder();

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'no-referrer',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
};

function timingSafeEqualStr(a, b) {
  const aBytes = encoder.encode(a);
  const bBytes = encoder.encode(b);
  if (aBytes.byteLength !== bBytes.byteLength) {
    return !crypto.subtle.timingSafeEqual(aBytes, aBytes);
  }
  return crypto.subtle.timingSafeEqual(aBytes, bBytes);
}

function parseBasicAuth(headerValue) {
  if (!headerValue || !headerValue.toLowerCase().startsWith('basic ')) {
    return null;
  }
  const encoded = headerValue.slice(6).trim();
  if (!encoded) return null;
  try {
    const binary = atob(encoded);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    const decoded = decoder.decode(bytes);
    const sep = decoded.indexOf(':');
    if (sep === -1) return null;
    return {
      user: decoded.slice(0, sep),
      pass: decoded.slice(sep + 1),
    };
  } catch {
    return null;
  }
}

function unauthorizedResponse() {
  return new Response('Authentication required', {
    status: 401,
    headers: {
      'WWW-Authenticate': 'Basic realm="AiP Clinical Studio", charset="UTF-8"',
      'Cache-Control': 'no-store',
      ...SECURITY_HEADERS,
    },
  });
}

export default {
  async fetch(request, env) {
    const expectedUser = (env.AUTH_USER || '').trim();
    const expectedPass = env.AUTH_PASSWORD || '';

    // Fail closed if edge auth secrets have not been provisioned
    if (!expectedUser || !expectedPass) {
      return new Response('Authentication secrets not configured', {
        status: 503,
        headers: { 'Cache-Control': 'no-store', ...SECURITY_HEADERS },
      });
    }

    const creds = parseBasicAuth(request.headers.get('authorization'));
    if (!creds) {
      return unauthorizedResponse();
    }

    const userOk = timingSafeEqualStr(creds.user, expectedUser);
    const passOk = timingSafeEqualStr(creds.pass, expectedPass);
    if ((userOk & passOk) !== 1) {
      return unauthorizedResponse();
    }

    const url = new URL(request.url);
    if (url.pathname.startsWith('/api/')) {
      return new Response(
        JSON.stringify({ detail: 'Static Cloudflare Worker frontend: connect your local or tunnel Python FastAPI backend.' }),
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

    const forwardHeaders = new Headers(request.headers);
    forwardHeaders.delete('authorization');
    const assetRequest = new Request(request.url, {
      method: request.method,
      headers: forwardHeaders,
    });

    const assetResponse = await env.ASSETS.fetch(assetRequest);
    const responseHeaders = new Headers(assetResponse.headers);
    for (const [key, val] of Object.entries(SECURITY_HEADERS)) {
      if (!responseHeaders.has(key)) {
        responseHeaders.set(key, val);
      }
    }
    const contentType = responseHeaders.get('content-type') || '';
    if (contentType.includes('text/html')) {
      responseHeaders.set('Cache-Control', 'private, no-store');
    }

    return new Response(assetResponse.body, {
      status: assetResponse.status,
      statusText: assetResponse.statusText,
      headers: responseHeaders,
    });
  },
};
