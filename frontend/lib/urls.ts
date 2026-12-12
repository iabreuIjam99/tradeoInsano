/**
 * URL safety helpers for rendering external links coming from the API.
 *
 * Only absolute http(s) URLs with a hostname and no embedded credentials are
 * considered safe. Relative values (without a base), `javascript:`, `data:`
 * and other schemes are rejected so they are never rendered as `href`.
 */
export function isSafeHttpUrl(value: string | null | undefined): boolean {
  if (typeof value !== "string") return false;
  const candidate = value.trim();
  if (!candidate) return false;

  let url: URL;
  try {
    url = new URL(candidate);
  } catch {
    // Relative URLs, invalid ports, whitespace and other malformed values.
    return false;
  }

  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  if (!url.hostname) return false;
  if (url.username || url.password) return false;
  return true;
}
