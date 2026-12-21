export function getApiBaseUrl(
  configuredUrl: string | undefined,
  developmentFallback: string | undefined,
): string {
  const value = configuredUrl?.trim();
  if (!value) {
    return developmentFallback ?? "";
  }

  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error("VITE_API_URL must be an absolute HTTP or HTTPS URL.");
  }
  if (
    (url.protocol !== "http:" && url.protocol !== "https:")
    || !url.hostname
    || url.username
    || url.password
    || url.search
    || url.hash
  ) {
    throw new Error(
      "VITE_API_URL must be an HTTP or HTTPS URL without credentials, query, or fragment.",
    );
  }
  if (!["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)) {
    throw new Error("VITE_API_URL must point to the loopback interface for IrisVote.");
  }
  return value.replace(/\/+$/, "");
}

export const API_BASE_URL = getApiBaseUrl(
  import.meta.env.VITE_API_URL,
  import.meta.env.DEV ? "http://localhost:8000" : undefined,
);
