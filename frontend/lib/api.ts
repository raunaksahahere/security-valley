/** Client for the showcase API in backend/app/main.py, reached through the /api rewrite. */

const STORE = "security-valley-session";

type Finding = { title: string; history: { status: string }[] };
export type Memory = {
  findings: Finding[];
  dead_ends: { area: string; reason: string }[];
  decisions: { text: string }[];
};
export type Line = { kind: string; text: string };
export type Assessment = { lines: Line[]; requests: number };

class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
  }
}

let session: string | null = null;

export function hasSession() {
  try { session ??= localStorage.getItem(STORE); } catch { /* private mode */ }
  return session !== null;
}

async function request<T>(path: string, body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method: body ? "POST" : "GET",
      headers: { "Content-Type": "application/json", "X-Showcase-Session": session ?? "" },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new ApiError("The server could not be reached. Check your connection and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail : "The server is still waking up. Try again in a minute.";
    throw new ApiError(message, response.status);
  }
  return data;
}

async function newSession() {
  session = (await request<{ session: string }>("sessions", {})).session;
  try { localStorage.setItem(STORE, session); } catch { /* private mode */ }
}

/** Call the API, starting a new session when there is none or the old one has ended. */
export async function call<T>(path: string, body?: object): Promise<T> {
  if (!hasSession()) await newSession();
  try {
    return await request<T>(path, body);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error;
    await newSession();
    return request<T>(path, body);
  }
}
