/**
 * Lightweight native-first haptic feedback helper.
 * Prefers @capacitor/haptics when hosted inside the Capacitor Android shell,
 * falling back cleanly to the standard Web Vibration API on mobile browsers.
 */
function getCapacitorHaptics() {
  if (typeof window === "undefined") return null;
  return window.Capacitor?.Plugins?.Haptics || null;
}

export function triggerHaptic(style = "light") {
  try {
    const haptics = getCapacitorHaptics();
    if (haptics) {
      const mapped =
        style === "heavy" ? "HEAVY" : style === "medium" ? "MEDIUM" : "LIGHT";
      Promise.resolve(haptics.impact({ style: mapped })).catch(() => {});
      return;
    }
    if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
      navigator.vibrate(style === "heavy" ? 16 : 10);
    }
  } catch {
    // Haptics unsupported on this platform; ignore quietly.
  }
}

export function triggerHapticNotification(type = "success") {
  try {
    const haptics = getCapacitorHaptics();
    if (haptics) {
      const mapped =
        type === "error" ? "ERROR" : type === "warning" ? "WARNING" : "SUCCESS";
      Promise.resolve(haptics.notification({ type: mapped })).catch(() => {});
      return;
    }
    if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
      navigator.vibrate(type === "error" ? [14, 40, 14] : 12);
    }
  } catch {
    // Ignore unsupported vibration environments.
  }
}
