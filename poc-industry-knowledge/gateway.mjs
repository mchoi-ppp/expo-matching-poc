// Existing catalog files stay in their original asset binding.
//
// /industry requests must carry a Cloudflare Access JWT that this Worker verifies
// itself (RS256 signature, issuer, audience, expiry). Required bindings, all set by
// deploy_cloudflare.py from the git-ignored .env:
//   ALLOWED_HOST        hostname that may serve /industry
//   ACCESS_TEAM_DOMAIN  e.g. "<team>.cloudflareaccess.com"
//   ACCESS_AUD          the Access application's AUD tag
// If any of them is missing, /industry is closed.

const JWKS_TTL_MS = 10 * 60 * 1000;
const JWKS_MIN_REFRESH_MS = 60 * 1000;
const CLOCK_SKEW_SECONDS = 60;
const keySets = new Map(); // team domain -> { keys, fetchedAt }

const decodeBase64Url = value => {
  const base64 = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
  return Uint8Array.from(atob(padded), char => char.charCodeAt(0));
};

const decodeJson = part => JSON.parse(new TextDecoder().decode(decodeBase64Url(part)));

// Throws when the key set cannot be fetched; the caller answers 503 in that case.
async function loadKeys(teamDomain, { refresh = false } = {}) {
  const cached = keySets.get(teamDomain);
  const age = cached ? Date.now() - cached.fetchedAt : Infinity;
  if (cached && age < JWKS_TTL_MS && !(refresh && age >= JWKS_MIN_REFRESH_MS)) {
    return cached.keys;
  }
  const response = await fetch(`https://${teamDomain}/cdn-cgi/access/certs`);
  if (!response.ok) throw new Error(`key set request failed: ${response.status}`);
  const { keys } = await response.json();
  if (!Array.isArray(keys)) throw new Error("key set has no keys");
  keySets.set(teamDomain, { keys, fetchedAt: Date.now() });
  return keys;
}

async function verifyAccessJwt(token, env) {
  const parts = token.split(".");
  if (parts.length !== 3) return false;

  let header, payload, signature;
  try {
    header = decodeJson(parts[0]);
    payload = decodeJson(parts[1]);
    signature = decodeBase64Url(parts[2]);
  } catch {
    return false;
  }
  if (!header || header.alg !== "RS256" || typeof header.kid !== "string") return false;
  if (!payload || typeof payload !== "object") return false;

  const team = env.ACCESS_TEAM_DOMAIN;
  let jwk = (await loadKeys(team)).find(key => key.kid === header.kid);
  if (!jwk) jwk = (await loadKeys(team, { refresh: true })).find(key => key.kid === header.kid);
  if (!jwk || jwk.kty !== "RSA") return false;

  let valid;
  try {
    const key = await crypto.subtle.importKey(
      "jwk", { kty: "RSA", n: jwk.n, e: jwk.e, alg: "RS256", ext: true },
      { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    valid = await crypto.subtle.verify(
      "RSASSA-PKCS1-v1_5", key, signature, new TextEncoder().encode(`${parts[0]}.${parts[1]}`));
  } catch {
    return false;
  }
  if (!valid) return false;

  const now = Math.floor(Date.now() / 1000);
  if (typeof payload.exp !== "number" || payload.exp + CLOCK_SKEW_SECONDS < now) return false;
  if (payload.nbf !== undefined &&
      (typeof payload.nbf !== "number" || payload.nbf - CLOCK_SKEW_SECONDS > now)) return false;
  if (payload.iss !== `https://${team}`) return false;
  const audiences = Array.isArray(payload.aud) ? payload.aud : [payload.aud];
  return audiences.includes(env.ACCESS_AUD);
}

const denied = () => new Response("Cloudflare Access 로그인이 필요합니다.", { status: 403 });

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/industry" && !url.pathname.startsWith("/industry/")) {
      return env.ASSETS.fetch(request);
    }
    if (!env.ALLOWED_HOST || url.hostname !== env.ALLOWED_HOST ||
        !env.ACCESS_TEAM_DOMAIN || !env.ACCESS_AUD) {
      return denied();
    }
    const token = request.headers.get("Cf-Access-Jwt-Assertion");
    if (!token) return denied();
    try {
      if (!(await verifyAccessJwt(token, env))) return denied();
    } catch {
      return new Response("로그인 인증 키를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.", { status: 503 });
    }
    url.pathname = url.pathname.slice("/industry".length) || "/";
    return env.INDUSTRY.fetch(new Request(url, request));
  },
};
