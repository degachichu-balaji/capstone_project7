export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

function errorMessage(status: number): string {
  if (status === 401) return "Unable to sign in or your session has expired.";
  if (status === 403) return "You do not have permission to perform this action.";
  if (status === 422) return "Please check the information you entered.";
  if (status === 409) return "A device with this ID already exists.";
  return "The request could not be completed. Please try again.";
}

export class ApiClient {
  constructor(
    private readonly token: string | null,
    private readonly sessionSignal: AbortSignal,
    private readonly onUnauthorized: () => void = () => {},
  ) {}

  async request(path: string, options: RequestInit = {}): Promise<unknown> {
    if (!/^\/(auth|devices|alerts|analytics)(?:\/|\?|$)/.test(path)) {
      throw new Error("Invalid API path.");
    }
    const url = new URL(path, window.location.origin);
    if (url.origin !== window.location.origin || !/^\/(auth|devices|alerts|analytics)(?:\/|$)/.test(url.pathname)) {
      throw new Error("Invalid API destination.");
    }
    const controller = new AbortController();
    const abort = () => controller.abort();
    const signals = [this.sessionSignal, options.signal].filter((signal): signal is AbortSignal => !!signal);
    signals.forEach((signal) => {
      if (signal.aborted) abort();
      else signal.addEventListener("abort", abort, { once: true });
    });
    const headers = new Headers(options.headers);
    if (this.token) headers.set("Authorization", `Bearer ${this.token}`);
    try {
      const response = await fetch(url, {
        ...options,
        headers,
        signal: controller.signal,
        credentials: "omit",
        redirect: "error",
      });
      if (!response.ok) {
        if (response.status === 401 && this.token && !controller.signal.aborted) this.onUnauthorized();
        throw new ApiError(response.status, errorMessage(response.status));
      }
      return await response.json();
    } catch (error) {
      if (controller.signal.aborted) throw new DOMException("Request cancelled", "AbortError");
      if (error instanceof ApiError) throw error;
      throw new Error("Unable to reach the NetPulse API. Please try again.");
    } finally {
      signals.forEach((signal) => signal.removeEventListener("abort", abort));
    }
  }
}