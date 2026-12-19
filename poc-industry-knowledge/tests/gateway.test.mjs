import test from "node:test";
import assert from "node:assert/strict";
import gateway from "../gateway.mjs";

const host = "gateway.example.workers.dev";
const origin = "https://" + host;
const AUD = "test-aud-tag";
const encoder = new TextEncoder();

const b64url = input => {
  const bytes = typeof input === "string" ? encoder.encode(input) : new Uint8Array(input);
  return Buffer.from(bytes).toString("base64url");
};

let teamCounter = 0;
const newTeam = () => `team${++teamCounter}.example.cloudflareaccess.com`;

async function newKey(kid) {
  const pair = await crypto.subtle.generateKey(
    { name: "RSASSA-PKCS1-v1_5", modulusLength: 2048,
      publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" },
    true, ["sign", "verify"]);
  const jwk = await crypto.subtle.exportKey("jwk", pair.publicKey);
  return { kid, privateKey: pair.privateKey, jwk: { ...jwk, kid, alg: "RS256", use: "sig" } };
}

async function sign(key, { header = {}, claims = {}, team }) {
  const now = Math.floor(Date.now() / 1000);
  const head = b64url(JSON.stringify({ alg: "RS256", kid: key.kid, typ: "JWT", ...header }));
  const body = b64url(JSON.stringify({
    iss: `https://${team}`, aud: [AUD], iat: now, exp: now + 3600, ...claims }));
  const signature = await crypto.subtle.sign(
    "RSASSA-PKCS1-v1_5", key.privateKey, encoder.encode(`${head}.${body}`));
  return `${head}.${body}.${b64url(signature)}`;
}

// Serves a JWKS for each team and counts how often it is fetched.
function stubJwks(keysByTeam) {
  const original = globalThis.fetch;
  const state = { calls: 0, fail: false };
  globalThis.fetch = async url => {
    state.calls += 1;
    if (state.fail) throw new Error("network down");
    const team = new URL(url).hostname;
    assert.equal(new URL(url).pathname, "/cdn-cgi/access/certs");
    return Response.json({ keys: (keysByTeam[team] ?? []).map(key => key.jwk) });
  };
  state.restore = () => { globalThis.fetch = original; };
  return state;
}

function makeEnv(team, overrides = {}) {
  return {
    ALLOWED_HOST: host, ACCESS_TEAM_DOMAIN: team, ACCESS_AUD: AUD,
    ASSETS: { fetch: () => new Response("original catalog") },
    INDUSTRY: {
      fetch: async request => Response.json({
        url: request.url, method: request.method,
        origin: request.headers.get("Origin"), body: await request.text(),
      }),
    },
    ...overrides,
  };
}

const industry = (token, path = "/industry/", init = {}) => new Request(origin + path, {
  ...init, headers: { ...(init.headers ?? {}), ...(token ? { "Cf-Access-Jwt-Assertion": token } : {}) },
});

// `publish` limits how many of the generated keys the key set contains at first.
async function withGateway(fn, { keys = ["k1"], publish = keys.length } = {}) {
  const team = newTeam();
  const generated = await Promise.all(keys.map(newKey));
  const jwks = stubJwks({ [team]: generated.slice(0, publish) });
  try {
    await fn({ team, key: generated[0], keys: generated, jwks, env: makeEnv(team) });
  } finally {
    jwks.restore();
  }
}

test("catalog paths keep serving the existing asset binding without a token", async () => {
  await withGateway(async ({ env, jwks }) => {
    const response = await gateway.fetch(new Request(origin + "/assets/data.js"), env);
    assert.equal(await response.text(), "original catalog");
    assert.equal(jwks.calls, 0);
  });
});

test("a correctly signed token reaches industry with the prefix stripped", async () => {
  await withGateway(async ({ env, key, team }) => {
    const token = await sign(key, { team });
    const response = await gateway.fetch(industry(token, "/industry/group?id=demo"), env);
    assert.equal(response.status, 200);
    assert.equal((await response.json()).url, origin + "/group?id=demo");
  });
});

test("decision requests keep their method, browser origin and body", async () => {
  await withGateway(async ({ env, key, team }) => {
    const token = await sign(key, { team });
    const response = await gateway.fetch(industry(token, "/industry/decisions", {
      method: "POST", body: "state=approved&note=review", headers: { Origin: origin },
    }), env);
    assert.deepEqual(await response.json(), {
      url: origin + "/decisions", method: "POST", origin, body: "state=approved&note=review",
    });
  });
});

test("missing token and other hostnames cannot reach industry", async () => {
  await withGateway(async ({ env, key, team }) => {
    assert.equal((await gateway.fetch(industry(null), env)).status, 403);
    const token = await sign(key, { team });
    const other = new Request("https://preview.example.com/industry/", {
      headers: { "Cf-Access-Jwt-Assertion": token } });
    assert.equal((await gateway.fetch(other, env)).status, 403);
  });
});

test("a header value that is not a signed token is rejected", async () => {
  await withGateway(async ({ env }) => {
    for (const value of ["authenticated-at-edge", "a.b.c", "a.b", ".."]) {
      assert.equal((await gateway.fetch(industry(value), env)).status, 403, value);
    }
  });
});

test("industry stays closed when any required binding is missing", async () => {
  await withGateway(async ({ env, key, team }) => {
    const token = await sign(key, { team });
    for (const name of ["ALLOWED_HOST", "ACCESS_TEAM_DOMAIN", "ACCESS_AUD"]) {
      for (const value of [undefined, ""]) {
        const broken = { ...env, [name]: value };
        assert.equal((await gateway.fetch(industry(token), broken)).status, 403, `${name}=${value}`);
      }
    }
  });
});

test("a token signed by a different key with the same kid is rejected", async () => {
  await withGateway(async ({ env, team }) => {
    const forger = await newKey("k1");
    assert.equal((await gateway.fetch(industry(await sign(forger, { team })), env)).status, 403);
  });
});

test("a token whose payload was changed after signing is rejected", async () => {
  await withGateway(async ({ env, key, team }) => {
    const [head, , signature] = (await sign(key, { team })).split(".");
    const forgedBody = b64url(JSON.stringify({
      iss: `https://${team}`, aud: [AUD], exp: Math.floor(Date.now() / 1000) + 99999, sub: "attacker" }));
    assert.equal(
      (await gateway.fetch(industry(`${head}.${forgedBody}.${signature}`), env)).status, 403);
  });
});

test("algorithms other than RS256 are rejected, including none", async () => {
  await withGateway(async ({ env, key, team }) => {
    for (const alg of ["none", "HS256", "RS512", "ES256"]) {
      const token = await sign(key, { team, header: { alg } });
      assert.equal((await gateway.fetch(industry(token), env)).status, 403, alg);
    }
    const head = b64url(JSON.stringify({ alg: "none", typ: "JWT" }));
    const body = b64url(JSON.stringify({ iss: `https://${team}`, aud: [AUD],
      exp: Math.floor(Date.now() / 1000) + 3600 }));
    assert.equal((await gateway.fetch(industry(`${head}.${body}.`), env)).status, 403);
  });
});

test("expired, not-yet-valid and exp-less tokens are rejected", async () => {
  await withGateway(async ({ env, key, team }) => {
    const now = Math.floor(Date.now() / 1000);
    const cases = {
      expired: { exp: now - 600 },
      notYetValid: { nbf: now + 600 },
      noExp: { exp: undefined },
      stringExp: { exp: String(now + 3600) },
    };
    for (const [label, claims] of Object.entries(cases)) {
      const token = await sign(key, { team, claims });
      assert.equal((await gateway.fetch(industry(token), env)).status, 403, label);
    }
  });
});

test("wrong issuer or audience is rejected, and an aud list containing ours is accepted", async () => {
  await withGateway(async ({ env, key, team }) => {
    const bad = [
      { iss: "https://evil.example.cloudflareaccess.com" },
      { aud: ["someone-else"] },
      { aud: "someone-else" },
      { aud: undefined },
    ];
    for (const claims of bad) {
      const token = await sign(key, { team, claims });
      assert.equal((await gateway.fetch(industry(token), env)).status, 403, JSON.stringify(claims));
    }
    const listed = await sign(key, { team, claims: { aud: ["other", AUD] } });
    assert.equal((await gateway.fetch(industry(listed), env)).status, 200);
    const single = await sign(key, { team, claims: { aud: AUD } });
    assert.equal((await gateway.fetch(industry(single), env)).status, 200);
  });
});

test("the key set is cached between requests", async () => {
  await withGateway(async ({ env, key, team, jwks }) => {
    const token = await sign(key, { team });
    for (let i = 0; i < 3; i += 1) {
      assert.equal((await gateway.fetch(industry(token), env)).status, 200);
    }
    assert.equal(jwks.calls, 1);
  });
});

test("an unknown kid triggers one refresh once the cache is old enough (key rotation)", async () => {
  await withGateway(async ({ env, keys, team, jwks }) => {
    const [oldKey, newKeyPair] = keys;
    const realNow = Date.now;
    try {
      assert.equal((await gateway.fetch(industry(await sign(oldKey, { team })), env)).status, 200);
      assert.equal(jwks.calls, 1);
      // Only the new key is published after rotation.
      jwks.restore();
      const rotated = stubJwks({ [team]: [newKeyPair] });
      Date.now = () => realNow() + 61_000;
      const token = await sign(newKeyPair, { team });
      assert.equal((await gateway.fetch(industry(token), env)).status, 200);
      assert.equal(rotated.calls, 1);
      rotated.restore();
    } finally {
      Date.now = realNow;
    }
  }, { keys: ["old", "new"], publish: 1 });
});

test("unknown kids cannot force a key fetch on every request", async () => {
  await withGateway(async ({ env, team, jwks }) => {
    const stranger = await newKey("not-published");
    for (let i = 0; i < 5; i += 1) {
      const token = await sign(stranger, { team });
      assert.equal((await gateway.fetch(industry(token), env)).status, 403);
    }
    assert.equal(jwks.calls, 1);
  });
});

test("when the key set cannot be fetched the answer is 503, never access", async () => {
  await withGateway(async ({ env, key, team, jwks }) => {
    jwks.fail = true;
    const token = await sign(key, { team });
    assert.equal((await gateway.fetch(industry(token), env)).status, 503);
  });
});
