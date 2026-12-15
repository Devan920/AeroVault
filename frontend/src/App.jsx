import React, { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, RefreshCw, Upload, WifiOff } from "lucide-react";
import { api, formatErrorMessage, uploadFile } from "./api/client";
import { triggerHaptic, triggerHapticNotification } from "./utils/haptics";
import BottomNav from "./components/BottomNav";
import Breadcrumbs from "./components/Breadcrumbs";
import FileBrowser from "./components/FileBrowser";
import {
  ApkUpdateModal,
  DeleteConfirmModal,
  MoveModal,
  NewFolderModal,
  RenameModal,
  StorageModal,
} from "./components/Modals";
import PreviewModal from "./components/PreviewModal";
import Sidebar from "./components/Sidebar";
import SplashScreen from "./components/SplashScreen";
import TopBar from "./components/TopBar";
import UploadQueue from "./components/UploadQueue";
import { setupAutoUpdater, triggerSafeReload } from "./utils/updater";

const SPLASH_SESSION_KEY = "aerovault_splash_shown";
const MAX_CONCURRENT_FILES = 1;

export default function App() {
  const [showSplash, setShowSplash] = useState(() => {
    try {
      return !sessionStorage.getItem(SPLASH_SESSION_KEY);
    } catch {
      return true;
    }
  });

  const [activeView, setActiveView] = useState("browse");
  const [currentFolderId, setCurrentFolderId] = useState(null);
  const [breadcrumbs, setBreadcrumbs] = useState([{ id: null, name: "My Drive" }]);
  const [folders, setFolders] = useState([]);
  const [files, setFiles] = useState([]);
  const [stats, setStats] = useState(null);
  const [loadingDrive, setLoadingDrive] = useState(false);

  const [viewMode, setViewMode] = useState("list");
  const [sortBy, setSortBy] = useState("name");
  const [sortOrder, setSortOrder] = useState("asc");

  const [searchQuery, setSearchQuery] = useState("");
  const [searchCategory, setSearchCategory] = useState("all");

  const [storageModalOpen, setStorageModalOpen] = useState(false);
  const [newFolderOpen, setNewFolderOpen] = useState(false);
  const [renameTarget, setRenameTarget] = useState(null);
  const [moveTarget, setMoveTarget] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [previewFile, setPreviewFile] = useState(null);

  const [uploads, setUploads] = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const [toast, setToast] = useState(null);
  const [connectionIssue, setConnectionIssue] = useState(() =>
    typeof navigator !== "undefined" && navigator.onLine === false ? "offline" : null
  );
  const [pendingWebUpdate, setPendingWebUpdate] = useState(false);
  const [apkUpdateInfo, setApkUpdateInfo] = useState(null);

  const [menuCloseSignal, setMenuCloseSignal] = useState(0);
  const [actionMenuOpen, setActionMenuOpen] = useState(false);

  const dragCounterRef = useRef(0);
  const fileInputRef = useRef(null);
  const uploadControllersRef = useRef(new Map());
  const pendingUploadQueueRef = useRef([]);
  const activeFileUploadsRef = useRef(0);
  const driveLoadSeqRef = useRef(0);
  const currentViewRef = useRef({ activeView: "browse", currentFolderId: null, isSearching: false });
  const backHandlerRef = useRef(null);

  const handleSplashComplete = useCallback(() => {
    try {
      sessionStorage.setItem(SPLASH_SESSION_KEY, "1");
    } catch {
      // ignore
    }
    setShowSplash(false);
  }, []);

  const showToast = useCallback((message, tone = "info") => {
    const safeMessage =
      typeof message === "string"
        ? message
        : formatErrorMessage(message, "Notice");
    setToast({ id: Date.now(), message: safeMessage, tone });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3200);
    return () => clearTimeout(timer);
  }, [toast]);

  // Sync Capacitor native status bar / splash screen & prevent WebView context menu on UI chrome.
  useEffect(() => {
    const plugins = typeof window !== "undefined" ? window.Capacitor?.Plugins : null;
    try {
      plugins?.StatusBar?.setBackgroundColor?.({ color: "#0B0C0E" })?.catch?.(() => {});
      plugins?.StatusBar?.setStyle?.({ style: "DARK" })?.catch?.(() => {});
      plugins?.SplashScreen?.hide?.({ fadeOutDuration: 220 })?.catch?.(() => {});
    } catch {
      // ignore outside native wrapper
    }

    const handleContextMenu = (e) => {
      const target = e.target;
      if (
        target instanceof Element &&
        target.closest('input, textarea, select, [data-selectable="true"]')
      ) {
        return;
      }
      e.preventDefault();
    };
    document.addEventListener("contextmenu", handleContextMenu);
    return () => document.removeEventListener("contextmenu", handleContextMenu);
  }, []);

  const loadStats = useCallback(async () => {
    try {
      const s = await api.getStats();
      setStats(s);
    } catch {
      // ignore
    }
  }, []);

  const isSearching = Boolean(searchQuery.trim()) || searchCategory !== "all";

  useEffect(() => {
    currentViewRef.current = { activeView, currentFolderId, isSearching };
  }, [activeView, currentFolderId, isSearching]);

  const loadDriveData = useCallback(async ({ silent = false } = {}) => {
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      setConnectionIssue("offline");
      return;
    }

    const requestSeq = ++driveLoadSeqRef.current;
    if (!silent) {
      setLoadingDrive(true);
    }
    const slowTimer = setTimeout(() => {
      if (typeof navigator === "undefined" || navigator.onLine !== false) {
        setConnectionIssue((prev) => (prev === "offline" ? prev : "waking"));
      }
    }, 1600);

    try {
      if (isSearching) {
        const res = await api.searchDrive(searchQuery.trim(), searchCategory);
        if (requestSeq !== driveLoadSeqRef.current) return;
        setFolders(res.folders);
        setFiles(res.files);
      } else {
        const res = await api.listDrive({
          folderId: activeView === "browse" ? currentFolderId : null,
          view: activeView,
          sortBy,
          sortOrder,
        });
        if (requestSeq !== driveLoadSeqRef.current) return;
        setBreadcrumbs(res.breadcrumbs);
        setFolders(res.folders);
        setFiles(res.files);
      }
      setConnectionIssue(null);
    } catch (err) {
      if (requestSeq !== driveLoadSeqRef.current) return;
      if (typeof navigator !== "undefined" && navigator.onLine === false) {
        setConnectionIssue("offline");
      } else if (!err?.status || err.status >= 502) {
        setConnectionIssue("reconnecting");
      } else {
        showToast(formatErrorMessage(err, "Failed to load drive"), "error");
      }
    } finally {
      clearTimeout(slowTimer);
      if (requestSeq === driveLoadSeqRef.current) {
        setLoadingDrive(false);
      }
    }
  }, [
    isSearching,
    searchQuery,
    searchCategory,
    activeView,
    currentFolderId,
    sortBy,
    sortOrder,
    showToast,
  ]);

  useEffect(() => {
    const handleOnline = () => {
      setConnectionIssue(null);
      loadDriveData({ silent: true });
      loadStats();
    };
    const handleOffline = () => {
      setConnectionIssue("offline");
    };
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [loadDriveData, loadStats]);

  const hasActiveUploads = uploads.some((u) => u.status === "uploading");

  useEffect(() => {
    return setupAutoUpdater({
      onWebUpdateDetected: () => setPendingWebUpdate(true),
      onApkUpdateAvailable: (info) => setApkUpdateInfo(info),
    });
  }, []);

  useEffect(() => {
    if (!pendingWebUpdate || hasActiveUploads || previewFile) return;
    const timer = setTimeout(() => {
      triggerSafeReload();
    }, 1200);
    return () => clearTimeout(timer);
  }, [pendingWebUpdate, hasActiveUploads, previewFile]);

  useEffect(() => {
    const delay = isSearching ? 220 : 0;
    const timer = setTimeout(() => {
      loadDriveData();
    }, delay);
    return () => clearTimeout(timer);
  }, [isSearching, loadDriveData]);

  useEffect(() => {
    loadStats();
  }, [loadStats]);

  const handleNavigateFolder = (folderId) => {
    setSearchQuery("");
    setSearchCategory("all");
    setActiveView("browse");
    setCurrentFolderId(folderId);
  };

  const handleSelectView = (view) => {
    setStorageModalOpen(false);
    setSearchQuery("");
    setSearchCategory("all");
    setActiveView(view);
    if (view === "browse") {
      setCurrentFolderId(null);
    }
  };

  const handleCreateFolder = async (name) => {
    const targetParent = activeView === "browse" ? currentFolderId : null;
    await api.createFolder(name, targetParent);
    triggerHapticNotification("success");
    showToast(`Created "${name}"`);
    await Promise.all([loadDriveData({ silent: true }), loadStats()]);
  };

  const handleRenameItem = async (kind, id, newName) => {
    if (kind === "folder") {
      await api.updateFolder(id, { name: newName });
    } else {
      await api.updateFile(id, { name: newName });
    }
    showToast(`Renamed to "${newName}"`);
    await loadDriveData({ silent: true });
  };

  const handleMoveItem = async (kind, id, destinationFolderId) => {
    if (kind === "folder") {
      await api.updateFolder(id, { parent_id: destinationFolderId });
    } else {
      await api.updateFile(id, { folder_id: destinationFolderId });
    }
    showToast("Moved");
    await loadDriveData({ silent: true });
  };

  const handleDeleteItem = async (kind, id) => {
    if (kind === "folder") {
      await api.deleteFolder(id);
    } else {
      await api.deleteFile(id);
    }
    triggerHapticNotification("success");
    showToast(`${kind === "folder" ? "Folder" : "File"} deleted`);
    await Promise.all([loadDriveData({ silent: true }), loadStats()]);
  };

  const handleDownloadFile = (file) => {
    const link = document.createElement("a");
    link.href = api.getContentUrl(file.id, true);
    link.download = file.name;
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  const pumpUploadQueue = useCallback(() => {
    const runUploadJob = async (job) => {
      try {
        const uploadedFile = await uploadFile(job.file, job.targetFolderId, {
          signal: job.controller.signal,
          onProgress: (progress) => {
            setUploads((prev) =>
              prev.map((u) =>
                u.id === job.entryId
                  ? {
                      ...u,
                      percent: progress.percent,
                      speedBytesPerSec: progress.speedBytesPerSec,
                      etaSeconds: progress.etaSeconds,
                    }
                  : u
              )
            );
          },
        });

        triggerHapticNotification("success");
        setUploads((prev) =>
          prev.map((u) =>
            u.id === job.entryId
              ? {
                  ...u,
                  status: "done",
                  percent: 100,
                  speedBytesPerSec: 0,
                  etaSeconds: 0,
                }
              : u
          )
        );

        const viewNow = currentViewRef.current;
        if (uploadedFile && uploadedFile.id) {
          const belongsInCurrentView =
            (!viewNow.isSearching &&
              viewNow.activeView === "browse" &&
              (uploadedFile.folder_id ?? null) === (viewNow.currentFolderId ?? null)) ||
            viewNow.activeView === "recent" ||
            (viewNow.activeView === "media" &&
              ["image", "video", "audio"].includes(uploadedFile.preview_kind));
          if (belongsInCurrentView) {
            setFiles((prev) => {
              const withoutDup = prev.filter((item) => item.id !== uploadedFile.id);
              return [uploadedFile, ...withoutDup];
            });
          }
        }

        await Promise.all([loadDriveData({ silent: true }), loadStats()]);
      } catch (err) {
        const isAbort = err?.name === "AbortError";
        const readableError = isAbort
          ? null
          : formatErrorMessage(err, "Upload failed");
        if (!isAbort) {
          triggerHapticNotification("error");
          if (import.meta.env?.DEV) {
            console.error(
              `[AeroVault Upload Queue Error] file=${job.file?.name || "untitled"} status=${err?.status ?? "unknown"} message=${readableError}`
            );
          }
          showToast(`${job.file?.name || "Upload"}: ${readableError}`, "error");
        }
        setUploads((prev) =>
          prev.map((u) =>
            u.id === job.entryId
              ? {
                  ...u,
                  status: isAbort ? "cancelled" : "error",
                  speedBytesPerSec: 0,
                  etaSeconds: 0,
                  error: readableError,
                }
              : u
          )
        );
      } finally {
        uploadControllersRef.current.delete(job.entryId);
        activeFileUploadsRef.current = Math.max(0, activeFileUploadsRef.current - 1);
        pumpUploadQueue();
      }
    };

    while (
      activeFileUploadsRef.current < MAX_CONCURRENT_FILES &&
      pendingUploadQueueRef.current.length > 0
    ) {
      const job = pendingUploadQueueRef.current.shift();
      if (!job || job.controller.signal.aborted) continue;

      activeFileUploadsRef.current += 1;
      void runUploadJob(job);
    }
  }, [loadDriveData, loadStats, showToast]);

  const enqueueUploads = useCallback(
    (fileList) => {
      const picked = Array.from(fileList || []);
      if (picked.length === 0) return;

      triggerHaptic("medium");
      const targetFolderId = activeView === "browse" ? currentFolderId : null;

      picked.forEach((file) => {
        const entryId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
        const controller = new AbortController();
        uploadControllersRef.current.set(entryId, controller);

        setUploads((prev) => [
          {
            id: entryId,
            filename: file.name,
            totalBytes: file.size,
            percent: 0,
            speedBytesPerSec: 0,
            etaSeconds: 0,
            status: "uploading",
            error: null,
          },
          ...prev,
        ]);

        pendingUploadQueueRef.current.push({
          entryId,
          file,
          targetFolderId,
          controller,
        });
      });

      pumpUploadQueue();
    },
    [activeView, currentFolderId, pumpUploadQueue]
  );

  const handleCancelUpload = (uploadEntryId) => {
    const controller = uploadControllersRef.current.get(uploadEntryId);
    if (controller) controller.abort();
    pendingUploadQueueRef.current = pendingUploadQueueRef.current.filter(
      (j) => j.entryId !== uploadEntryId
    );
    setUploads((prev) =>
      prev.map((u) =>
        u.id === uploadEntryId && u.status === "uploading"
          ? { ...u, status: "cancelled", speedBytesPerSec: 0, etaSeconds: 0 }
          : u
      )
    );
  };

  const handleDismissUpload = (uploadEntryId) => {
    setUploads((prev) => prev.filter((u) => u.id !== uploadEntryId));
  };

  const handleClearFinishedUploads = () => {
    setUploads((prev) => prev.filter((u) => u.status === "uploading"));
  };

  const handleDragEnter = (e) => {
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    dragCounterRef.current += 1;
    setIsDragging(true);
  };

  const handleDragOver = (e) => {
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    dragCounterRef.current = Math.max(0, dragCounterRef.current - 1);
    if (dragCounterRef.current === 0) {
      setIsDragging(false);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    dragCounterRef.current = 0;
    setIsDragging(false);
    if (e.dataTransfer?.files?.length) {
      enqueueUploads(e.dataTransfer.files);
    }
  };

  const currentFolderName = breadcrumbs[breadcrumbs.length - 1]?.name || "My Drive";
  const canGoBack =
    activeView === "browse" && breadcrumbs.length > 1 && !isSearching;
  const parentFolderCrumb =
    breadcrumbs.length > 1 ? breadcrumbs[breadcrumbs.length - 2] : null;

  backHandlerRef.current = () => {
    if (apkUpdateInfo) {
      setApkUpdateInfo(null);
      return true;
    }
    if (deleteTarget) {
      setDeleteTarget(null);
      return true;
    }
    if (moveTarget) {
      setMoveTarget(null);
      return true;
    }
    if (renameTarget) {
      setRenameTarget(null);
      return true;
    }
    if (newFolderOpen) {
      setNewFolderOpen(false);
      return true;
    }
    if (storageModalOpen) {
      setStorageModalOpen(false);
      return true;
    }
    if (actionMenuOpen) {
      setMenuCloseSignal((n) => n + 1);
      return true;
    }
    if (previewFile) {
      setPreviewFile(null);
      return true;
    }
    if (isSearching) {
      setSearchQuery("");
      setSearchCategory("all");
      return true;
    }
    if (activeView === "browse" && currentFolderId !== null) {
      handleNavigateFolder(parentFolderCrumb?.id ?? null);
      return true;
    }
    if (activeView !== "browse") {
      handleSelectView("browse");
      return true;
    }
    return false;
  };

  useEffect(() => {
    const appPlugin = typeof window !== "undefined" ? window.Capacitor?.Plugins?.App : null;
    if (!appPlugin?.addListener) return undefined;

    let backHandle = null;
    let stateHandle = null;
    let disposed = false;

    Promise.resolve(
      appPlugin.addListener("backButton", () => {
        const handled = backHandlerRef.current?.();
        if (!handled) {
          appPlugin.minimizeApp?.()?.catch?.(() => {});
        }
      })
    )
      .then((handle) => {
        if (disposed) {
          handle?.remove?.();
        } else {
          backHandle = handle;
        }
      })
      .catch(() => {});

    Promise.resolve(
      appPlugin.addListener("appStateChange", ({ isActive }) => {
        if (isActive) {
          loadDriveData({ silent: true });
          loadStats();
        }
      })
    )
      .then((handle) => {
        if (disposed) {
          handle?.remove?.();
        } else {
          stateHandle = handle;
        }
      })
      .catch(() => {});

    return () => {
      disposed = true;
      backHandle?.remove?.();
      stateHandle?.remove?.();
    };
  }, [loadDriveData, loadStats]);

  const inSubLayer = Boolean(
    apkUpdateInfo ||
      deleteTarget ||
      moveTarget ||
      renameTarget ||
      newFolderOpen ||
      storageModalOpen ||
      actionMenuOpen ||
      previewFile ||
      isSearching ||
      (activeView === "browse" && currentFolderId !== null) ||
      activeView !== "browse"
  );
  const hasPushedHistoryRef = useRef(false);

  useEffect(() => {
    const isNative = Boolean(window.Capacitor?.isNativePlatform?.());
    if (isNative || typeof window === "undefined") return;
    if (inSubLayer && !hasPushedHistoryRef.current) {
      window.history.pushState({ aerovaultLayer: true }, "");
      hasPushedHistoryRef.current = true;
    }
  }, [inSubLayer]);

  useEffect(() => {
    const isNative = Boolean(window.Capacitor?.isNativePlatform?.());
    if (isNative || typeof window === "undefined") return;
    const handlePopState = () => {
      hasPushedHistoryRef.current = false;
      backHandlerRef.current?.();
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const mobileTitle = isSearching
    ? "Search"
    : activeView === "recent"
      ? "Recent"
      : activeView === "media"
        ? "Media"
        : breadcrumbs.length > 1
          ? currentFolderName
          : "AeroVault";

  return (
    <>
      {showSplash && <SplashScreen onComplete={handleSplashComplete} />}

      <div
        className="min-h-screen min-h-[100dvh] bg-canvas text-ink flex w-full max-w-[100vw] overflow-x-hidden relative"
        onDragEnter={handleDragEnter}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <input
          ref={fileInputRef}
          type="file"
          multiple
          className="hidden"
          onChange={(e) => {
            enqueueUploads(e.target.files);
            e.target.value = "";
          }}
        />

        <Sidebar
          activeView={activeView}
          onSelectView={handleSelectView}
          onNewFolder={() => setNewFolderOpen(true)}
          onTriggerUpload={() => fileInputRef.current?.click()}
          onOpenAbout={() => setStorageModalOpen(true)}
          stats={stats}
        />

        <div className="flex-1 flex flex-col min-w-0 w-full">
          <TopBar
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            searchCategory={searchCategory}
            onSearchCategoryChange={setSearchCategory}
            viewMode={viewMode}
            onViewModeChange={setViewMode}
            sortBy={sortBy}
            onSortByChange={setSortBy}
            sortOrder={sortOrder}
            onSortOrderToggle={() =>
              setSortOrder((prev) => (prev === "asc" ? "desc" : "asc"))
            }
            onRefresh={() => {
              loadDriveData();
              loadStats();
            }}
            refreshing={loadingDrive}
            canGoBack={canGoBack}
            onGoBack={() => handleNavigateFolder(parentFolderCrumb?.id ?? null)}
            mobileTitle={mobileTitle}
          />

            <main className="flex-1 w-full max-w-[1440px] mx-auto px-3 sm:px-4 lg:px-6 pt-3.5 pb-[calc(84px+env(safe-area-inset-bottom))] lg:pb-12 min-w-0">
              {pendingWebUpdate && (
                <div className="av-view-enter mb-3 px-3.5 py-2.5 rounded-lg bg-surface border border-accent/35 flex items-center justify-between gap-2.5 text-xs">
                  <div className="flex items-center gap-2 min-w-0 text-ink">
                    <Loader2 className="w-3.5 h-3.5 text-accent animate-spin shrink-0" strokeWidth={1.75} />
                    <span className="truncate">
                      {hasActiveUploads
                        ? "Update ready — reloading when uploads finish"
                        : "Update available — Reloading…"}
                    </span>
                  </div>
                  {!hasActiveUploads && (
                    <button
                      type="button"
                      onClick={() => triggerSafeReload()}
                      className="av-pressable inline-flex items-center px-2.5 h-7 rounded-md bg-accent hover:bg-accentHover text-white font-medium shrink-0"
                    >
                      Reload
                    </button>
                  )}
                </div>
              )}

              {connectionIssue && (
                <div className="av-view-enter mb-3 px-3.5 py-2.5 rounded-lg bg-surface border border-hairline flex items-center justify-between gap-2.5 text-xs">
                  <div className="flex items-center gap-2 min-w-0 text-inkMuted">
                    {connectionIssue === "waking" ? (
                      <Loader2 className="w-3.5 h-3.5 text-accent animate-spin shrink-0" strokeWidth={1.75} />
                    ) : (
                      <WifiOff className="w-3.5 h-3.5 text-[#F28B82] shrink-0" strokeWidth={1.5} />
                    )}
                    <span className="truncate">
                      {connectionIssue === "offline"
                        ? "You are offline — waiting for connection"
                        : connectionIssue === "waking"
                          ? "Waking up cloud server — this may take a moment..."
                          : "Connection interrupted — unable to reach server"}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      triggerHaptic("light");
                      loadDriveData();
                      loadStats();
                    }}
                    className="av-pressable inline-flex items-center gap-1.5 px-2.5 h-7 rounded-md bg-surfaceHover hover:bg-hairline text-ink font-medium shrink-0"
                  >
                    <RefreshCw className="w-3 h-3" strokeWidth={1.5} />
                    <span>Retry</span>
                  </button>
                </div>
              )}

              <Breadcrumbs
                breadcrumbs={breadcrumbs}
                activeView={activeView}
                isSearching={isSearching}
                searchQuery={searchQuery}
                onNavigateFolder={handleNavigateFolder}
                onNewFolder={() => setNewFolderOpen(true)}
                onTriggerUpload={() => fileInputRef.current?.click()}
              />

              <div key={`${activeView}-${currentFolderId || "root"}`} className="av-view-enter">
                <FileBrowser
                  folders={folders}
                  files={files}
                  viewMode={viewMode}
                  loading={loadingDrive}
                  isSearching={isSearching}
                  currentFolderName={currentFolderName}
                  onOpenFolder={handleNavigateFolder}
                  onPreviewFile={setPreviewFile}
                  onDownloadFile={handleDownloadFile}
                  onRename={(kind, item) => setRenameTarget({ kind, item })}
                  onMove={(kind, item) => setMoveTarget({ kind, item })}
                  onDelete={(kind, item) => setDeleteTarget({ kind, item })}
                  onTriggerUpload={() => fileInputRef.current?.click()}
                  closeMenuSignal={menuCloseSignal}
                  onActionMenuOpenChange={setActionMenuOpen}
                />
              </div>
            </main>
          </div>

          <BottomNav
            activeView={activeView}
            storageOpen={storageModalOpen}
            onSelectView={handleSelectView}
            onOpenStorage={() => setStorageModalOpen(true)}
          />

          {isDragging && (
            <div className="fixed inset-0 z-50 bg-canvas/90 flex items-center justify-center p-6 pointer-events-none">
              <div className="bg-surface border-2 border-dashed border-accent rounded-xl px-10 py-8 text-center max-w-sm w-full">
                <div className="w-11 h-11 rounded-lg bg-surfaceHover border border-hairline flex items-center justify-center mx-auto mb-3">
                  <Upload className="w-5 h-5 text-accent" strokeWidth={1.5} />
                </div>
                <div className="text-sm font-semibold text-ink">
                  Drop files to upload
                </div>
                <div className="text-xs text-inkMuted mt-1 truncate">
                  Destination:{" "}
                  <span className="text-ink">
                    {activeView === "browse" ? currentFolderName : "My Drive"}
                  </span>
                </div>
              </div>
            </div>
          )}

          <UploadQueue
            items={uploads}
            onCancel={handleCancelUpload}
            onDismiss={handleDismissUpload}
            onClearFinished={handleClearFinishedUploads}
          />

          <PreviewModal
            file={previewFile}
            files={files}
            onSelectFile={setPreviewFile}
            onClose={() => setPreviewFile(null)}
            onDownload={handleDownloadFile}
          />

          <NewFolderModal
            open={newFolderOpen}
            onClose={() => setNewFolderOpen(false)}
            onCreate={handleCreateFolder}
          />

          <RenameModal
            target={renameTarget}
            onClose={() => setRenameTarget(null)}
            onRename={handleRenameItem}
          />

          <MoveModal
            target={moveTarget}
            onClose={() => setMoveTarget(null)}
            onMove={handleMoveItem}
          />

          <DeleteConfirmModal
            target={deleteTarget}
            onClose={() => setDeleteTarget(null)}
            onDelete={handleDeleteItem}
          />

        <StorageModal
          open={storageModalOpen}
          stats={stats}
          onClose={() => setStorageModalOpen(false)}
          onRefresh={() => {
            loadDriveData();
            loadStats();
          }}
        />

        <ApkUpdateModal
          updateInfo={apkUpdateInfo}
          onClose={() => setApkUpdateInfo(null)}
        />

        {toast && (
          <div
            className={`fixed bottom-[calc(68px+env(safe-area-inset-bottom))] lg:bottom-5 left-1/2 -translate-x-1/2 z-50 px-3.5 py-2 rounded-lg text-xs font-medium bg-surfaceModal border shadow-xl max-w-[90vw] sm:max-w-md whitespace-normal break-words text-center ${
              toast.tone === "error"
                ? "border-[#E5534B]/40 text-[#F28B82]"
                : "border-hairline text-ink"
            }`}
          >
            {toast.message}
          </div>
        )}
      </div>
    </>
  );
}
