"use client";

import { Loader2, Sparkles } from "lucide-react";
import { useState } from "react";

import { Card, buttonClass } from "@/components/ui";
import { api } from "@/lib/api";
import { setAuth } from "@/lib/auth";

export default function LoginPage() {
  const [username, setUsername] = useState("demo");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { token, user } = await api.login(username, password);
      setAuth(token, user);
      const next = new URLSearchParams(window.location.search).get("next");
      // Only same-site paths, so the link cannot send the user elsewhere after login.
      window.location.assign(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed.");
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen place-items-center bg-canvas p-4">
      <Card className="w-full max-w-sm px-6 py-7">
        <div className="mb-5 flex items-center gap-2.5">
          <span className="grid h-10 w-10 place-items-center rounded-2xl bg-accent text-white">
            <Sparkles className="h-5 w-5" />
          </span>
          <div>
            <h1 className="text-[18px] font-semibold tracking-tight">ADashboard</h1>
            <p className="text-[11.5px] text-muted">Sign in to continue</p>
          </div>
        </div>
        <form onSubmit={submit} className="space-y-3">
          <label className="block text-[12px] font-medium">
            Username
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              required
              className="mt-1 w-full rounded-2xl border border-line bg-white px-3.5 py-2.5 text-[13px] outline-none focus:border-accent/50"
            />
          </label>
          <label className="block text-[12px] font-medium">
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
              autoFocus
              className="mt-1 w-full rounded-2xl border border-line bg-white px-3.5 py-2.5 text-[13px] outline-none focus:border-accent/50"
            />
          </label>
          {error ? (
            <p role="alert" className="text-[12px] text-red-600">
              {error}
            </p>
          ) : null}
          <button type="submit" disabled={busy} className={buttonClass({ size: "md" }) + " w-full justify-center"}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Sign in
          </button>
        </form>
      </Card>
    </div>
  );
}
