// Passes Zemen's Chapa payment calls through from outside Google Cloud, which
// Chapa answers with 403. It can only start a payment, check one and list banks;
// payouts are left out on purpose.
//
// No extra password: a caller must send a Chapa key whose SHA-256 is in
// ALLOWED_KEY_HASHES (comma separated). Keys are never stored or logged.

const CHAPA = "https://api.chapa.co";
const ROUTES = [
  ["POST", /^\/v1\/transaction\/initialize$/],
  ["GET", /^\/v1\/transaction\/verify\/[A-Za-z0-9_.-]{1,100}$/],
  ["GET", /^\/v1\/banks$/],
];
const MAX_BODY = 20_000;

const reply = (status, message) =>
  Response.json({ status: "failed", message, data: null }, { status });

async function sha256(text) {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function relay(request, allowedKeyHashes) {
  const { pathname } = new URL(request.url);
  if (!ROUTES.some(([method, path]) => method === request.method && path.test(pathname))) {
    return reply(404, "Not a relayed route");
  }
  const authorization = request.headers.get("authorization") ?? "";
  const key = authorization.replace(/^Bearer /, "");
  const allowed = (allowedKeyHashes ?? "").split(",").map((h) => h.trim()).filter(Boolean);
  if (!key || !allowed.includes(await sha256(key))) return reply(401, "Relay: key not allowed");

  let body;
  if (request.method === "POST") {
    body = await request.text();
    if (body.length > MAX_BODY) return reply(413, "Relay: body too large");
  }
  let upstream;
  try {
    upstream = await fetch(CHAPA + pathname, {
      method: request.method,
      headers: { authorization, accept: "application/json", "content-type": "application/json" },
      body,
      redirect: "manual",
      signal: AbortSignal.timeout(18_000),
    });
  } catch {
    return reply(502, "Relay: Chapa did not answer");
  }
  return new Response(await upstream.text(), {
    status: upstream.status,
    headers: {
      "content-type": upstream.headers.get("content-type") ?? "application/json",
      "cache-control": "no-store",
    },
  });
}
