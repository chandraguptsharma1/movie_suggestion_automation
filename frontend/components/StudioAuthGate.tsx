"use client";

import React, { useEffect, useState } from "react";
import { Lock } from "lucide-react";
import { API_BASE_URL, MEDIA_BASE_URL, getStudioKey, setStudioKey } from "@/lib/api";

let fetchPatched = false;

function ensureAuthFetchPatched() {
  if (typeof window === "undefined" || fetchPatched) return;
  fetchPatched = true;
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;

    const isBackendRequest =
      rawUrl.startsWith(API_BASE_URL) || rawUrl.startsWith(MEDIA_BASE_URL);

    let nextInit = init;
    if (isBackendRequest) {
      const key = getStudioKey();
      if (key) {
        const headers = new Headers(
          init?.headers || (input instanceof Request ? input.headers : undefined)
        );
        if (!headers.has("X-Studio-Key")) {
          headers.set("X-Studio-Key", key);
        }
        nextInit = { ...init, headers };
      }
    }

    const response = await originalFetch(input, nextInit);
    if (
      isBackendRequest &&
      response.status === 401 &&
      !rawUrl.endsWith("/auth/verify")
    ) {
      window.dispatchEvent(new Event("studio-auth-required"));
    }
    return response;
  };
}

export function StudioAuthGate({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<"checking" | "unlocked" | "locked">("checking");
  const [keyInput, setKeyInput] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    ensureAuthFetchPatched();
    let active = true;

    async function checkAuth() {
      try {
        const res = await fetch(`${API_BASE_URL}/auth/status`, {
          cache: "no-store",
          signal: AbortSignal.timeout(8000),
        });
        if (!res.ok) {
          if (active) setStatus("unlocked");
          return;
        }
        const data = await res.json();
        if (!data.auth_required) {
          if (active) setStatus("unlocked");
          return;
        }
        const saved = getStudioKey();
        if (!saved) {
          if (active) setStatus("locked");
          return;
        }
        const verify = await fetch(`${API_BASE_URL}/auth/verify`, {
          method: "POST",
          headers: { "X-Studio-Key": saved },
          cache: "no-store",
        });
        if (active) setStatus(verify.ok ? "unlocked" : "locked");
      } catch {
        if (active) setStatus("unlocked");
      }
    }

    void checkAuth();
    const onAuthRequired = () => setStatus("locked");
    window.addEventListener("studio-auth-required", onAuthRequired);
    return () => {
      active = false;
      window.removeEventListener("studio-auth-required", onAuthRequired);
    };
  }, []);

  async function handleUnlock(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = keyInput.trim();
    if (!trimmed) {
      setError("Studio access key enter karein.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const verify = await fetch(`${API_BASE_URL}/auth/verify`, {
        method: "POST",
        headers: { "X-Studio-Key": trimmed },
        cache: "no-store",
      });
      if (!verify.ok) {
        setError("Galat access key. Hugging Face Secrets me STUDIO_ACCESS_KEY check karein.");
        return;
      }
      setStudioKey(trimmed);
      setKeyInput("");
      setStatus("unlocked");
    } catch {
      setError("Backend se connection nahi ho paya. Thodi der baad retry karein.");
    } finally {
      setSubmitting(false);
    }
  }

  if (status === "checking") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-sm text-slate-400">
        Connecting to Movie Studio…
      </div>
    );
  }

  if (status === "locked") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 p-4">
        <form
          onSubmit={(e) => void handleUnlock(e)}
          className="w-full max-w-sm space-y-4 rounded-2xl border border-white/10 bg-slate-900 p-6 shadow-2xl"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-rose-500/15 text-rose-400">
              <Lock className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold text-white">Movie Studio Access</h1>
              <p className="text-xs text-slate-400">Apna Studio Access Key enter karein</p>
            </div>
          </div>

          <input
            type="password"
            value={keyInput}
            onChange={(e) => setKeyInput(e.target.value)}
            placeholder="STUDIO_ACCESS_KEY"
            autoFocus
            className="w-full rounded-xl border border-white/10 bg-slate-950 px-3.5 py-2.5 text-sm text-white outline-none focus:border-rose-500"
          />

          {error && <p className="text-xs text-rose-400">{error}</p>}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-bold text-white hover:bg-rose-500 disabled:opacity-50"
          >
            {submitting ? "Verifying…" : "Unlock Studio"}
          </button>
        </form>
      </div>
    );
  }

  return <>{children}</>;
}
