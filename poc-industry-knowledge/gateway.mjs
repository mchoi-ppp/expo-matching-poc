// Existing catalog files stay in their original asset binding.
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/industry" && !url.pathname.startsWith("/industry/")) {
      return env.ASSETS.fetch(request);
    }
    // ALLOWED_HOST is a Worker plain_text binding set by deploy_cloudflare.py.
    // Without it nothing is allowed through.
    if (!env.ALLOWED_HOST || url.hostname !== env.ALLOWED_HOST ||
        !request.headers.get("Cf-Access-Jwt-Assertion")) {
      return new Response("Cloudflare Access 로그인이 필요합니다.", { status: 403 });
    }
    url.pathname = url.pathname.slice("/industry".length) || "/";
    return env.INDUSTRY.fetch(new Request(url, request));
  },
};
