import React, { useState } from "react";
import { Cloud, Eye, EyeOff, Lock, ArrowRight } from "lucide-react";

export default function AuthScreen({ onAuthenticated }) {
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e) {
    e.preventDefault();
    if (!password.trim() || loading) return;
    setLoading(true);
    setError("");
    try {
      await onAuthenticated(password);
    } catch (err) {
      setError(err.message || "Unable to unlock drive");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 relative overflow-hidden">
      {/* Subtle Frutiger Aero ambient orbs */}
      <div className="pointer-events-none absolute -top-24 left-1/4 w-96 h-96 rounded-full bg-sky-500/10 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-24 right-1/4 w-96 h-96 rounded-full bg-teal-400/10 blur-3xl" />

      <div className="w-full max-w-md aero-glass rounded-3xl p-8 relative z-10">
        <div className="flex flex-col items-center text-center mb-7">
          <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-sky-400/25 via-cyan-400/15 to-teal-400/25 border border-sky-300/30 shadow-aero-glow flex items-center justify-center mb-4">
            <Cloud className="w-8 h-8 text-sky-300" />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">AeroDrive</h1>
          <p className="text-sm text-slate-400 mt-1.5">
            Enter your personal PIN or password to unlock your vault
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400 mb-2">
              Access PIN / Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                autoFocus
                autoComplete="current-password"
                className="w-full bg-slate-950/60 border border-white/10 focus:border-sky-400/60 focus:ring-2 focus:ring-sky-400/20 rounded-xl pl-10 pr-11 py-3 text-sm text-white placeholder:text-slate-500 outline-none transition"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200 p-1 rounded-lg transition"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {error && (
            <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-400/25 rounded-xl px-3.5 py-2.5">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || !password.trim()}
            className="w-full aero-pill-btn text-white font-medium text-sm py-3 rounded-xl flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {loading ? (
              <span>Unlocking...</span>
            ) : (
              <>
                <span>Unlock Drive</span>
                <ArrowRight className="w-4 h-4" />
              </>
            )}
          </button>
        </form>
      </div>
    </div>
  );
}
