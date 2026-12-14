import React, { useCallback, useEffect, useRef, useState } from "react";
import { Upload } from "lucide-react";
import {
  api,
  clearStoredToken,
  setUnauthorizedHandler,
  uploadFile,
} from "./api/client";
import AuthScreen from "./components/AuthScreen";
import BottomNav from "./components/BottomNav";
import Breadcrumbs from "./components/Breadcrumbs";
import FileBrowser from "./components/FileBrowser";
import {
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

const SPLASH_SESSION_KEY = "aerovault_splash_shown";
const MAX_CONCURRENT_FILES = 2;

export default function App() {
  const [showSplash, setShowSplash] = useState(() => {
    try {
      return !sessionStorage.getItem(SPLASH_SESSION_KEY);
    } catch {
      return true;
    }
  });
  const [authChecking, setAuthChecking] = useState(true);
  const [currentUser, setCurrentUser] = useState(null);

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

  const dragCounterRef = useRef(0);
  const fileInputRef = useRef(null);
  const uploadControllersRef = useRef(new Map());
  const pendingUploadQueueRef = useRef([]);
  const activeFileUploadsRef = useRef(0);

  const authenticated = Boolean(currentUser);

  const handleSplashComplete = useCallback(() => {
    try {
      sessionStorage.setItem(SPLASH_SESSION_KEY, "1");
    } catch {
      // ignore
    }
    setShowSplash(false);
  }, []);

  const resetToSignIn = useCallback(() => {
    clearStoredToken();
    setCurrentUser(null);
    setFolders([]);
    setFiles([]);
    setStats(null);
    setPreviewFile(null);
    setStorageModalOpen(false);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(resetToSignIn);
    return () => setUnauthorizedHandler(null);
  }, [resetToSignIn]);

  const showToast = useCallback((message, tone = "info") => {
    setToast({ id: Date.now(), message, tone });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3200);
    return () => clearTimeout(timer);
  }, [toast]);

  // Suppress accidental browser/WebView long-press context menu on non-input UI chrome.
  useEffect(() => {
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

  const loadDriveData = useCallback(async () => {
    if (!authenticated) return;
    setLoadingDrive(true);
    try {
      if (isSearching) {
        const res = await api.searchDrive(searchQuery.trim(), searchCategory);
        setFolders(res.folders);
        setFiles(res.files);
      } else {
        const res = await api.listDrive({
          folderId: activeView === "browse" ? currentFolderId : null,
          view: activeView,
          sortBy,
          sortOrder,
        });
        setBreadcrumbs(res.breadcrumbs);
        setFolders(res.folders);
        setFiles(res.files);
      }
    } catch (err) {
      if (err.status !== 401) {
        showToast(err.message || "Failed to load drive", "error");
      }
    } finally {
      setLoadingDrive(false);
    }
  }, [
    authenticated,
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
    api
      .getMe()
      .then((user) => setCurrentUser(user))
      .catch(() => {
        clearStoredToken();
        setCurrentUser(null);
      })
      .finally(() => setAuthChecking(false));
  }, []);

  useEffect(() => {
    if (!authenticated) return;
    const delay = isSearching ? 220 : 0;
    const timer = setTimeout(() => {
      loadDriveData();
    }, delay);
    return () => clearTimeout(timer);
  }, [authenticated, isSearching, loadDriveData]);

  useEffect(() => {
    if (authenticated) loadStats();
  }, [authenticated, loadStats]);

  async function handleSignIn(credentials) {
    const res = await api.login(credentials);
    setCurrentFolderId(null);
    setActiveView("browse");
    setCurrentUser(res.user);
  }

  async function handleRegister(payload) {
    const res = await api.register(payload);
    setCurrentFolderId(null);
    setActiveView("browse");
    setCurrentUser(res.user);
  }

  async function handleLogout() {
    await api.logout();
    resetToSignIn();
  }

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
    showToast(`Created "${name}"`);
    await Promise.all([loadDriveData(), loadStats()]);
  };

  const handleRenameItem = async (kind, id, newName) => {
    if (kind === "folder") {
      await api.updateFolder(id, { name: newName });
    } else {
      await api.updateFile(id, { name: newName });
    }
    showToast(`Renamed to "${newName}"`);
    await loadDriveData();
  };

  const handleMoveItem = async (kind, id, destinationFolderId) => {
    if (kind === "folder") {
      await api.updateFolder(id, { parent_id: destinationFolderId });
    } else {
      await api.updateFile(id, { folder_id: destinationFolderId });
    }
    showToast("Moved");
    await loadDriveData();
  };

  const handleDeleteItem = async (kind, id) => {
    if (kind === "folder") {
      await api.deleteFolder(id);
    } else {
      await api.deleteFile(id);
    }
    showToast(`${kind === "folder" ? "Folder" : "File"} deleted`);
    await Promise.all([loadDriveData(), loadStats()]);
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
    while (
      activeFileUploadsRef.current < MAX_CONCURRENT_FILES &&
      pendingUploadQueueRef.current.length > 0
    ) {
      const job = pendingUploadQueueRef.current.shift();
      if (!job || job.controller.signal.aborted) continue;

      activeFileUploadsRef.current += 1;
      uploadFile(job.file, job.targetFolderId, {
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
      })
        .then(() => {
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
          loadDriveData();
          loadStats();
        })
        .catch((err) => {
          const isAbort = err?.name === "AbortError";
          setUploads((prev) =>
            prev.map((u) =>
              u.id === job.entryId
                ? {
                    ...u,
                    status: isAbort ? "cancelled" : "error",
                    speedBytesPerSec: 0,
                    etaSeconds: 0,
                    error: isAbort ? null : err.message || "Upload failed",
                  }
                : u
            )
          );
        })
        .finally(() => {
          uploadControllersRef.current.delete(job.entryId);
          activeFileUploadsRef.current = Math.max(0, activeFileUploadsRef.current - 1);
          pumpUploadQueue();
        });
    }
  }, [loadDriveData, loadStats]);

  const enqueueUploads = useCallback(
    (fileList) => {
      const picked = Array.from(fileList || []);
      if (picked.length === 0) return;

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
    if (!authenticated) return;
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    dragCounterRef.current += 1;
    setIsDragging(true);
  };

  const handleDragOver = (e) => {
    if (!authenticated) return;
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  };

  const handleDragLeave = (e) => {
    if (!authenticated) return;
    e.preventDefault();
    dragCounterRef.current = Math.max(0, dragCounterRef.current - 1);
    if (dragCounterRef.current === 0) {
      setIsDragging(false);
    }
  };

  const handleDrop = (e) => {
    if (!authenticated) return;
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

      {authChecking ? (
        <div className="min-h-screen min-h-[100dvh] bg-canvas flex items-center justify-center text-inkMuted text-sm">
          Loading...
        </div>
      ) : !authenticated ? (
        <AuthScreen onSignIn={handleSignIn} onRegister={handleRegister} />
      ) : (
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
            user={currentUser}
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
              onLogout={handleLogout}
              canGoBack={canGoBack}
              onGoBack={() => handleNavigateFolder(parentFolderCrumb?.id ?? null)}
              mobileTitle={mobileTitle}
            />

            <main className="flex-1 w-full max-w-[1440px] mx-auto px-3 sm:px-4 lg:px-6 pt-3.5 pb-[calc(84px+env(safe-area-inset-bottom))] lg:pb-12 min-w-0">
              <Breadcrumbs
                breadcrumbs={breadcrumbs}
                activeView={activeView}
                isSearching={isSearching}
                searchQuery={searchQuery}
                onNavigateFolder={handleNavigateFolder}
                onNewFolder={() => setNewFolderOpen(true)}
                onTriggerUpload={() => fileInputRef.current?.click()}
              />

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
              />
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
            user={currentUser}
            stats={stats}
            onClose={() => setStorageModalOpen(false)}
            onLogout={handleLogout}
            onRefresh={() => {
              loadDriveData();
              loadStats();
            }}
          />

          {toast && (
            <div
              className={`fixed bottom-[calc(68px+env(safe-area-inset-bottom))] lg:bottom-5 left-1/2 -translate-x-1/2 z-50 px-3.5 py-2 rounded-lg text-xs font-medium bg-surfaceModal border shadow-xl max-w-[90vw] truncate ${
                toast.tone === "error"
                  ? "border-[#E5534B]/40 text-[#F28B82]"
                  : "border-hairline text-ink"
              }`}
            >
              {toast.message}
            </div>
          )}
        </div>
      )}
    </>
  );
}
