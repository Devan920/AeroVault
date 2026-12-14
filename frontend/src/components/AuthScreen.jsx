import React, { useEffect, useState } from "react";
import { ArrowRight, Eye, EyeOff, Lock, Mail, User } from "lucide-react";
import { api } from "../api/client";
import AeroVaultLogo from "./AeroVaultLogo";

export default function AuthScreen({ onSignIn, onRegister }) {
  const [mode, setMode] = useState("login");
  const [allowRegistration, setAllowRegistration] = useState(true);
  const [hasUsers, setHasUsers] = useState(true);

  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api
      .getAuthConfig()
      .then((cfg) => {
        if (!active || !cfg) return;
        setAllowRegistration(Boolean(cfg.allow_registration));
        setHasUsers(Boolean(cfg.has_users));
        if (!cfg.has_users && cfg.allow_registration) {
          setMode("register");
        } else if (!cfg.allow_registration) {
          setMode("login");
        }
      })
      .catch(() => {
        // default to login if config check fails
      });
    return () => {
      active = false;
    };
  }, []);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError("");
  };

  async function handleSubmit(e) {
    e.preventDefault();
    if (loading) return;
    setError("");

    const cleanEmail = email.trim();
    if (!cleanEmail) {
      setError("Please enter your email address.");
      return;
    }

    if (mode === "register") {
      const cleanUser = username.trim();
      if (cleanUser.length < 2) {
        setError("Username must be at least 2 characters.");
        return;
      }
      if (password.length < 8) {
        setError("Password must be at least 8 characters.");
        return;
      }
      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }

      setLoading(true);
      try {
        await onRegister({
          email: cleanEmail,
          username: cleanUser,
          password,
        });
      } catch (err) {
        setError(err.message || "Unable to create account.");
      } finally {
        setLoading(false);
      }
      return;
    }

    if (!password) {
      setError("Please enter your password.");
      return;
    }

    setLoading(true);
    try {
      await onSignIn({ email: cleanEmail, password });
    } catch (err) {
      setError(err.message || "Unable to sign in.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen min-h-[100dvh] bg-canvas flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-sm bg-surface border border-hairline rounded-xl p-6 sm:p-7">
        <div className="flex items-center gap-3 mb-5">
          <div className="w-10 h-10 rounded-lg bg-surfaceHover border border-hairline flex items-center justify-center shrink-0">
            <AeroVaultLogo className="w-5 h-5 text-ink" />
          </div>
          <div className="min-w-0">
            <h1 className="text-lg font-semibold text-ink tracking-tight">AeroVault</h1>
            <p className="text-xs text-inkMuted">Cloud Storage</p>
          </div>
        </div>

        {allowRegistration && (
          <div className="grid grid-cols-2 bg-canvas border border-hairline rounded-lg p-1 mb-5">
            <button
              type="button"
              onClick={() => switchMode("login")}
              className={`h-9 text-xs font-medium rounded-md transition-colors duration-150 ${
                mode === "login"
                  ? "bg-surfaceHover text-ink"
                  : "text-inkMuted hover:text-ink"
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => switchMode("register")}
              className={`h-9 text-xs font-medium rounded-md transition-colors duration-150 ${
                mode === "register"
                  ? "bg-surfaceHover text-ink"
                  : "text-inkMuted hover:text-ink"
              }`}
            >
              Create account
            </button>
          </div>
        )}

        {mode === "register" && !hasUsers && (
          <p className="text-xs text-inkMuted mb-4 leading-relaxed">
            Create your primary account to get started.
          </p>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {mode === "register" && (
            <div>
              <label
                htmlFor="auth-username"
                className="block text-xs font-medium text-inkMuted mb-1.5"
              >
                Username
              </label>
              <div className="relative">
                <User
                  className="w-4 h-4 text-inkSubtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  strokeWidth={1.5}
                />
                <input
                  id="auth-username"
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Your name"
                  autoComplete="name"
                  className="w-full h-11 bg-canvas border border-hairline focus:border-accent rounded-lg pl-9 pr-3.5 text-base sm:text-sm text-ink placeholder:text-inkSubtle outline-none transition-colors duration-150"
                />
              </div>
            </div>
          )}

          <div>
            <label
              htmlFor="auth-email"
              className="block text-xs font-medium text-inkMuted mb-1.5"
            >
              Email
            </label>
            <div className="relative">
              <Mail
                className="w-4 h-4 text-inkSubtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                strokeWidth={1.5}
              />
              <input
                id="auth-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                autoFocus={mode === "login"}
                autoComplete="email"
                className="w-full h-11 bg-canvas border border-hairline focus:border-accent rounded-lg pl-9 pr-3.5 text-base sm:text-sm text-ink placeholder:text-inkSubtle outline-none transition-colors duration-150"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="auth-password"
              className="block text-xs font-medium text-inkMuted mb-1.5"
            >
              Password
            </label>
            <div className="relative">
              <Lock
                className="w-4 h-4 text-inkSubtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                strokeWidth={1.5}
              />
              <input
                id="auth-password"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "At least 8 characters" : "Enter password"}
                autoComplete={mode === "register" ? "new-password" : "current-password"}
                className="w-full h-11 bg-canvas border border-hairline focus:border-accent rounded-lg pl-9 pr-11 text-base sm:text-sm text-ink placeholder:text-inkSubtle outline-none transition-colors duration-150"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute right-0.5 top-1/2 -translate-y-1/2 w-10 h-10 flex items-center justify-center text-inkMuted hover:text-ink rounded-lg transition-colors duration-150"
              >
                {showPassword ? (
                  <EyeOff className="w-4 h-4" strokeWidth={1.5} />
                ) : (
                  <Eye className="w-4 h-4" strokeWidth={1.5} />
                )}
              </button>
            </div>
          </div>

          {mode === "register" && (
            <div>
              <label
                htmlFor="auth-confirm"
                className="block text-xs font-medium text-inkMuted mb-1.5"
              >
                Confirm password
              </label>
              <div className="relative">
                <Lock
                  className="w-4 h-4 text-inkSubtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  strokeWidth={1.5}
                />
                <input
                  id="auth-confirm"
                  type={showPassword ? "text" : "password"}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter password"
                  autoComplete="new-password"
                  className="w-full h-11 bg-canvas border border-hairline focus:border-accent rounded-lg pl-9 pr-3.5 text-base sm:text-sm text-ink placeholder:text-inkSubtle outline-none transition-colors duration-150"
                />
              </div>
            </div>
          )}

          {error && (
            <div className="text-xs text-[#F28B82] bg-[#E5534B]/10 border border-[#E5534B]/30 rounded-lg px-3 py-2.5">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full h-11 bg-accent hover:bg-accentHover text-white font-medium text-sm rounded-lg flex items-center justify-center gap-2 transition-colors duration-150 disabled:opacity-50 disabled:cursor-not-allowed mt-1"
          >
            <span>
              {loading
                ? mode === "register"
                  ? "Creating account..."
                  : "Signing in..."
                : mode === "register"
                  ? "Create account"
                  : "Sign in"}
            </span>
            {!loading && <ArrowRight className="w-4 h-4" strokeWidth={1.5} />}
          </button>
        </form>
      </div>

      <p className="mt-4 text-[11px] text-inkSubtle">
        Built by Devanarayanan
      </p>
    </div>
  );
}
