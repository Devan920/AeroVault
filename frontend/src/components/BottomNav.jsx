import React from "react";
import { Clock, HardDrive, Image as ImageIcon, PieChart } from "lucide-react";
import { triggerHaptic } from "../utils/haptics";

export default function BottomNav({
  activeView,
  storageOpen,
  onSelectView,
  onOpenStorage,
}) {
  const tabs = [
    { id: "browse", label: "Files", icon: HardDrive, active: activeView === "browse" && !storageOpen },
    { id: "recent", label: "Recent", icon: Clock, active: activeView === "recent" && !storageOpen },
    { id: "media", label: "Media", icon: ImageIcon, active: activeView === "media" && !storageOpen },
    { id: "storage", label: "Storage", icon: PieChart, active: storageOpen },
  ];

  return (
    <nav
      aria-label="Primary navigation"
      className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-surface/95 backdrop-blur-sm border-t border-hairline pb-[env(safe-area-inset-bottom)]"
    >
      <div className="grid grid-cols-4 w-full">
        {tabs.map(({ id, label, icon: Icon, active }) => (
          <button
            key={id}
            type="button"
            onClick={() => {
              triggerHaptic("light");
              if (id === "storage") {
                onOpenStorage();
              } else {
                onSelectView(id);
              }
            }}
            className={`av-pressable relative min-h-[56px] min-w-[40px] flex flex-col items-center justify-center gap-1 px-1 py-1.5 ${
              active ? "text-accent" : "text-inkMuted hover:text-ink"
            }`}
          >
            {active && (
              <span
                aria-hidden="true"
                className="absolute top-0 inset-x-7 h-[2px] rounded-full bg-accent transition-opacity duration-200"
              />
            )}
            <Icon className="w-[19px] h-[19px] shrink-0" strokeWidth={active ? 1.85 : 1.5} />
            <span className="text-[11px] font-medium leading-none truncate max-w-full">
              {label}
            </span>
          </button>
        ))}
      </div>
    </nav>
  );
}
