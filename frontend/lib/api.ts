"use client";

/** Client for the API in backend/app/main.py, reached through the /api rewrite. */

import { useAuth } from "@clerk/nextjs";
import { useCallback } from "react";

type Event = { at: string; status: string; run?: string; note?: string };
export type Finding = {
  id: string; title: string; severity: string; status: string;
  endpoint?: string; category?: string; history: Event[];
};
export type DeadEnd = { id?: string; area: string; attempted?: string; reason: string; retry_when?: string };
export type Decision = { id?: string; text: string; at?: string };
export type Memory = { findings: Finding[]; dead_ends: DeadEnd[]; decisions: Decision[] };
export type Line = { kind: string; text: string };
export type Assessment = { lines: Line[]; requests: number };
export type AssetEntry = { identity: string; kind: string; space: string; base_url: string | null; first_seen: string; last_used: string };
export type Activity = { at: string; action: string; asset: string; summary: string };
export type Account = { mcp_url: string; assets: AssetEntry[]; activity: Activity[] };

export class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
  }
}

async function request<T>(path: string, token: string | null, body?: object): Promise<T> {
  if (!token) throw new ApiError("Sign in to continue.", 401);
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method: body ? "POST" : "GET",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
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

/** Call the API as the signed-in person. Clerk hands out a fresh session token each time. */
export function useApi() {
  const { getToken } = useAuth();
  return useCallback(
    async <T,>(path: string, body?: object): Promise<T> => request<T>(path, await getToken(), body),
    [getToken],
  );
}

/** Download a file from the API as the signed-in person, under the name the server gives it. */
export function useDownload() {
  const { getToken } = useAuth();
  return useCallback(async (path: string) => {
    const token = await getToken();
    if (!token) throw new ApiError("Sign in to continue.", 401);
    let response: Response;
    try {
      response = await fetch(`/api/${path}`, { headers: { Authorization: `Bearer ${token}` } });
    } catch {
      throw new ApiError("The server could not be reached. Check your connection and try again.");
    }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new ApiError(typeof data.detail === "string" ? data.detail : "The report could not be made. Try again in a minute.", response.status);
    }
    const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ?? "security-valley-report";
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await response.blob());
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
  }, [getToken]);
}
