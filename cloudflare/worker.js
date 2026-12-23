// A public address for your server, on Cloudflare's free plan and without buying a domain. It passes on
// only what the phone sends. All of that is sealed with your pairing code, so Cloudflare can't read it.
export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    const size = Number(request.headers.get('Content-Length') || 0);
    if (request.method === 'GET' && (path === '/health' || path === '/pair')) return env.SERVER.fetch('http://quick-reply:8787' + path);
    if (request.method !== 'POST' || path !== '/v2' || size > 40000) return new Response('Not found', { status: 404 });
    return env.SERVER.fetch('http://quick-reply:8787/v2', {
      method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: await request.text(),
    });
  },
};
