/**
 * Returns the headers to send to the API with a visitor's request.
 *
 * The API believes `X-Real-IP` only next to the secret, and counts sign-in attempts by it.
 * So set PROXY_SECRET only where the host overwrites X-Real-IP itself, as Vercel does.
 */
export function proxyHeaders(incoming: Headers, secret: string | undefined): Headers {
  const headers = new Headers(incoming);
  // A visitor must not be able to pass for the proxy.
  headers.delete("x-proxy-secret");
  if (secret) headers.set("x-proxy-secret", secret);
  return headers;
}
