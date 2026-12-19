import test from "node:test";
import assert from "node:assert/strict";
import gateway from "../gateway.mjs";

const host = "gateway.example.workers.dev";
const origin = "https://" + host;
const env = {
  ALLOWED_HOST: host,
  ASSETS: { fetch: () => new Response("original catalog") },
  INDUSTRY: {
    fetch: async request => Response.json({
      url: request.url, method: request.method,
      origin: request.headers.get("Origin"), body: await request.text(),
    }),
  },
};

test("catalog paths keep serving the existing asset binding", async () => {
  const response = await gateway.fetch(new Request(origin + "/assets/data.js"), env);
  assert.equal(await response.text(), "original catalog");
});

test("industry strips the prefix and preserves query parameters", async () => {
  const request = new Request(origin + "/industry/group?id=demo", {
    headers: { "Cf-Access-Jwt-Assertion": "authenticated-at-edge" },
  });
  const response = await gateway.fetch(request, env);
  assert.equal((await response.json()).url, origin + "/group?id=demo");
});

test("decision requests keep their method, browser origin and body", async () => {
  const request = new Request(origin + "/industry/decisions", {
    method: "POST", body: "state=approved&note=review",
    headers: { "Origin": origin, "Cf-Access-Jwt-Assertion": "authenticated-at-edge" },
  });
  const response = await gateway.fetch(request, env);
  assert.deepEqual(await response.json(), {
    url: origin + "/decisions", method: "POST", origin,
    body: "state=approved&note=review",
  });
});

test("missing Access identity and other hostnames cannot reach industry", async () => {
  for (const request of [
    new Request(origin + "/industry/"),
    new Request("https://preview.example.com/industry/", {
      headers: { "Cf-Access-Jwt-Assertion": "supplied-by-caller" },
    }),
  ]) {
    assert.equal((await gateway.fetch(request, env)).status, 403);
  }
});

test("industry stays closed when ALLOWED_HOST is not configured", async () => {
  const request = new Request(origin + "/industry/", {
    headers: { "Cf-Access-Jwt-Assertion": "authenticated-at-edge" },
  });
  const { ALLOWED_HOST, ...withoutHost } = env;
  assert.equal((await gateway.fetch(request, withoutHost)).status, 403);
  assert.equal((await gateway.fetch(request, { ...env, ALLOWED_HOST: "" })).status, 403);
});
