import React, { useEffect, useState } from "react";
import AeroVaultLogo from "./AeroVaultLogo";

export default function SplashScreen({ onComplete }) {
  const [exiting, setExiting] = useState(false);

  useEffect(() => {
    const reduceMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    const exitDelay = reduceMotion ? 150 : 780;
    const doneDelay = reduceMotion ? 320 : 1080;

    const exitTimer = setTimeout(() => setExiting(true), exitDelay);
    const doneTimer = setTimeout(() => onComplete(), doneDelay);

    return () => {
      clearTimeout(exitTimer);
      clearTimeout(doneTimer);
    };
  }, [onComplete]);

  return (
    <div
      aria-hidden="true"
      className={`fixed inset-0 z-[60] bg-canvas flex flex-col items-center justify-center transition-opacity duration-300 ${
        exiting ? "opacity-0 pointer-events-none" : "opacity-100"
      }`}
    >
      <div className="flex flex-col items-center gap-3.5">
        <div className="w-14 h-14 rounded-lg bg-surface border border-hairline flex items-center justify-center av-splash-logo">
          <AeroVaultLogo className="w-8 h-8 text-ink" />
        </div>
        <div className="text-lg font-semibold tracking-tight text-ink av-splash-wordmark">
          AeroVault
        </div>
      </div>
    </div>
  );
}
