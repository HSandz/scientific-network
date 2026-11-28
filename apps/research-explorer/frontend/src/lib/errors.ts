/** API errors: a short message for the page, the raw detail for the console only. */
export class ApiError extends Error {
  status: number;
  constructor(detail: string, status: number) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
  }
}

export function userMessage(error: unknown): string {
  const status = (error as { status?: number } | null)?.status;
  if (status === 404) return "This was not found in the graph.";
  if (status === 422 || status === 400) return "The server did not accept this request.";
  if (status === 429) return "Too many requests. Wait a moment, then try again.";
  if (status === 503) return "The graph service is not available right now.";
  if (status) return "The server could not load this.";
  return "The server could not be reached.";
}

/** Whether asking again can help: the network, the server or the rate limit, not a bad or missing address. */
export function canRetry(error: unknown): boolean {
  const status = (error as { status?: number } | null)?.status;
  return !status || status >= 500 || status === 429;
}

const logged = new WeakSet<object>();

export function logApiError(error: unknown): void {
  if (!error || typeof error !== "object" || logged.has(error)) return;
  logged.add(error);
  console.warn("API request failed:", (error as { status?: number }).status ?? "", (error as Error).message);
}

/** Canvas errors: a 422 carries a written instruction ("Reset these filters"); keep it. */
export function canvasMessage(error: unknown): string {
  logApiError(error);
  const e = error as { status?: number; message?: string } | null;
  return e?.status === 422 && e.message && !e.message.startsWith("HTTP") ? e.message : userMessage(error);
}
