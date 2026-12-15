import { api } from "../api/client.js";

export const CLIENT_APP_VERSION = "2.0.0";
const RELOAD_GUARD_KEY = "aerovault_last_sw_reload";
const CHECK_INTERVAL_MS = 5 * 60 * 1000;
const MIN_VERSION_POLL_GAP_MS = 90 * 1000;

export function parseSemverParts(raw) {
  const cleaned = String(raw || "")
    .trim()
    .replace(/^v/i, "")
    .split("-")[0];
  if (!cleaned) return [0, 0, 0];
  const nums = cleaned.split(".").map((part) => {
    const n = Number.parseInt(part, 10);
    return Number.isFinite(n) && n >= 0 ? n : 0;
  });
  return [nums[0] || 0, nums[1] || 0, nums[2] || 0];
}

export function compareSemver(a, b) {
  const pa = parseSemverParts(a);
  const pb = parseSemverParts(b);
  for (let i = 0; i < 3; i += 1) {
    if (pa[i] < pb[i]) return -1;
    if (pa[i] > pb[i]) return 1;
  }
  return 0;
}

export function triggerSafeReload() {
  try {
    const now = Date.now();
    const last = Number(sessionStorage.getItem(RELOAD_GUARD_KEY) || 0);
    if (now - last < 12000) return false;
    sessionStorage.setItem(RELOAD_GUARD_KEY, String(now));
  } catch {
    // ignore storage failures
  }
  window.location.reload();
  return true;
}

export function setupAutoUpdater({
  onWebUpdateDetected,
  onApkUpdateAvailable,
}) {
  if (typeof window === "undefined") return () => {};

  let disposed = false;
  let lastVersionCheckAt = 0;
  let notifiedWebUpdate = false;
  const hadControllerOnBoot = Boolean(navigator.serviceWorker?.controller);

  const notifyWebUpdate = (registration) => {
    if (disposed || notifiedWebUpdate) return;
    notifiedWebUpdate = true;
    if (registration?.waiting) {
      registration.waiting.postMessage({ type: "SKIP_WAITING" });
    }
    onWebUpdateDetected?.();
  };

  async function checkServerVersion(force = false) {
    const now = Date.now();
    if (!force && now - lastVersionCheckAt < MIN_VERSION_POLL_GAP_MS) return;
    if (typeof navigator !== "undefined" && navigator.onLine === false) return;
    lastVersionCheckAt = now;

    try {
      const serverMeta = await api.getVersion();
      if (disposed || !serverMeta) return;

      const isNative = Boolean(window.Capacitor?.isNativePlatform?.());
      if (isNative) {
        let installedVersion = "1.0.0";
        try {
          const info = await window.Capacitor?.Plugins?.App?.getInfo?.();
          if (info?.version) installedVersion = String(info.version);
        } catch {
          // Older native shells without @capacitor/app remain at 1.0.0.
        }
        const targetVersion = serverMeta.min_apk_version || serverMeta.version;
        if (
          targetVersion &&
          compareSemver(installedVersion, targetVersion) < 0
        ) {
          onApkUpdateAvailable?.({
            currentVersion: installedVersion,
            latestVersion: serverMeta.version || targetVersion,
            minApkVersion: serverMeta.min_apk_version || targetVersion,
            downloadUrl:
              serverMeta.apk_download_url ||
              "https://github.com/Devan920/AeroVault/releases/latest",
          });
        }
      } else if (
        serverMeta.version &&
        compareSemver(CLIENT_APP_VERSION, serverMeta.version) < 0
      ) {
        try {
          const reg = await navigator.serviceWorker?.getRegistration?.();
          await reg?.update?.();
        } catch {
          // ignore sw update errors
        }
        notifyWebUpdate(null);
      }
    } catch {
      // Quietly ignore offline/transient version poll errors.
    }
  }

  let regRef = null;
  const onControllerChange = () => {
    if (!hadControllerOnBoot || disposed) return;
    notifyWebUpdate(regRef);
  };

  const attachRegistration = async () => {
    if (!("serviceWorker" in navigator)) return;
    try {
      const reg = await navigator.serviceWorker.getRegistration();
      if (!reg || disposed) return;
      regRef = reg;

      if (reg.waiting && hadControllerOnBoot) {
        notifyWebUpdate(reg);
      }

      reg.addEventListener("updatefound", () => {
        const nextWorker = reg.installing;
        if (!nextWorker) return;
        nextWorker.addEventListener("statechange", () => {
          if (
            nextWorker.state === "installed" &&
            navigator.serviceWorker.controller
          ) {
            notifyWebUpdate(reg);
          }
        });
      });

      await reg.update().catch(() => {});
    } catch {
      // ignore SW unsupported environments
    }
  };

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("controllerchange", onControllerChange);
    attachRegistration();
  }

  checkServerVersion(true);

  const handleForeground = () => {
    if (document.visibilityState === "hidden") return;
    regRef?.update?.().catch(() => {});
    checkServerVersion(false);
  };

  window.addEventListener("focus", handleForeground);
  document.addEventListener("visibilitychange", handleForeground);
  const timer = window.setInterval(() => {
    regRef?.update?.().catch(() => {});
    checkServerVersion(false);
  }, CHECK_INTERVAL_MS);

  return () => {
    disposed = true;
    window.clearInterval(timer);
    window.removeEventListener("focus", handleForeground);
    document.removeEventListener("visibilitychange", handleForeground);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.removeEventListener(
        "controllerchange",
        onControllerChange
      );
    }
  };
}
