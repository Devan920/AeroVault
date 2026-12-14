import React, { useCallback, useEffect, useRef, useState } from "react";
import { UploadCloud } from "lucide-react";
import { api, uploadFileChunked } from "./api/client";
import AuthScreen from "./components/AuthScreen";
import Breadcrumbs from "./components/Breadcrumbs";
import FileBrowser from "./components/FileBrowser";
import {
  DeleteConfirmModal,
  MoveModal,
  NewFolderModal,
  RenameModal,
} from "./components/Modals";
import PreviewModal from "./components/PreviewModal";
import Sidebar from "./components/Sidebar";
import TopBar from "./components/TopBar";
import UploadQueue from "./components/UploadQueue";

export default function App() {
  const [authChecking, setAuthChecking] = useState(true);
  const [authenticated, setAuthenticated] = useState(false);

  const [activeView, setActiveView] = useState("browse");
  const [currentFolderId, setCurrentFolderId] = useState(null);
  const [breadcrumbs, setBreadcrumbs] = useState([{ id: null, name: "My Drive" }]);
  const [folders, setFolders] = useState([]);
  const [files, setFiles] = useState([]);
  const [stats, setStats] = useState(null);
  const [loadingDrive, setLoadingDrive] = useState(false);

  const [viewMode, setViewMode] = useState("grid");
  const [sortBy, setSortBy] = useState("name");
  const [sortOrder, setSortOrder] = useState("asc");

  const [searchQuery, setSearchQuery] = useState("");
  const [searchCategory, setSearchCategory] = useState("all");

  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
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

  const showToast = useCallback((message, tone = "info") => {
    setToast({ id: Date.now(), message, tone });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3600);
    return () => clearTimeout(timer);
  }, [toast]);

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
      if (err.status === 401) {
        setAuthenticated(false);
      } else {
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
      .checkSession()
      .then((res) => setAuthenticated(Boolean(res?.authenticated)))
      .catch(() => setAuthenticated(false))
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

  async function handleLogin(password) {
    await api.login(password);
    setAuthenticated(true);
  }

  async function handleLogout() {
    await api.logout();
    setAuthenticated(false);
    setFolders([]);
    setFiles([]);
    setPreviewFile(null);
  }

  const handleNavigateFolder = (folderId) => {
    setSearchQuery("");
    setSearchCategory("all");
    setActiveView("browse");
    setCurrentFolderId(folderId);
  };

  const handleSelectView = (view) => {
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
    showToast(`Created folder "${name}"`);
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
    showToast("Item moved");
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

  const enqueueUploads = useCallback(
    (fileList) => {
      const picked = Array.from(fileList || []);
      if (picked.length === 0) return;

      const targetFolderId = activeView === "browse" ? currentFolderId : null;

      picked.forEach((file) => {
        const uploadEntryId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
        const controller = new AbortController();
        uploadControllersRef.current.set(uploadEntryId, controller);

        setUploads((prev) => [
          {
            id: uploadEntryId,
            filename: file.name,
            totalBytes: file.size,
            uploadedChunks: 0,
            activeChunk: 1,
            totalChunks: Math.max(0, Math.ceil(file.size / (8 * 1024 * 1024))),
            percent: 0,
            speedBytesPerSec: 0,
            status: "uploading",
            error: null,
          },
          ...prev,
        ]);

        uploadFileChunked(file, targetFolderId, {
          signal: controller.signal,
          onProgress: (progress) => {
            setUploads((prev) =>
              prev.map((u) => (u.id === uploadEntryId ? { ...u, ...progress } : u))
            );
          },
        })
          .then(() => {
            setUploads((prev) =>
              prev.map((u) =>
                u.id === uploadEntryId
                  ? { ...u, status: "done", percent: 100, speedBytesPerSec: 0 }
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
                u.id === uploadEntryId
                  ? {
                      ...u,
                      status: isAbort ? "cancelled" : "error",
                      error: isAbort ? null : err.message || "Upload failed",
                    }
                  : u
              )
            );
          })
          .finally(() => {
            uploadControllersRef.current.delete(uploadEntryId);
          });
      });
    },
    [activeView, currentFolderId, loadDriveData, loadStats]
  );

  const handleCancelUpload = (uploadEntryId) => {
    const controller = uploadControllersRef.current.get(uploadEntryId);
    if (controller) controller.abort();
  };

  const handleDismissUpload = (uploadEntryId) => {
    setUploads((prev) => prev.filter((u) => u.id !== uploadEntryId));
  };

  const handleClearFinishedUploads = () => {
    setUploads((prev) => prev.filter((u) => u.status === "uploading"));
  };

  // Drag & Drop handlers on the app shell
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

  if (authChecking) {
    return (
      <div className="min-h-screen flex items-center justify-center text-slate-400 text-sm">
        Loading AeroDrive...
      </div>
    );
  }

  if (!authenticated) {
    return <AuthScreen onAuthenticated={handleLogin} />;
  }

  const currentFolderName = breadcrumbs[breadcrumbs.length - 1]?.name || "My Drive";

  return (
    <div
      className="min-h-screen flex text-slate-100 relative"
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
        stats={stats}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0">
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
          onOpenMobileSidebar={() => setMobileSidebarOpen(true)}
        />

        <main className="flex-1 p-4 lg:p-6 pb-24 max-w-[1600px] w-full mx-auto">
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

      {/* Full-window drag & drop glass overlay */}
      {isDragging && (
        <div className="fixed inset-0 z-50 bg-sky-950/55 backdrop-blur-md flex items-center justify-center p-6 pointer-events-none">
          <div className="aero-glass border-2 border-dashed border-sky-300/60 rounded-3xl px-12 py-10 text-center shadow-2xl">
            <div className="w-16 h-16 rounded-2xl bg-sky-400/20 border border-sky-300/40 flex items-center justify-center mx-auto mb-4">
              <UploadCloud className="w-8 h-8 text-sky-300" />
            </div>
            <div className="text-lg font-semibold text-white">
              Drop files to upload
            </div>
            <div className="text-sm text-sky-200/80 mt-1">
              Uploading to{" "}
              <span className="font-medium text-white">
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

      {toast && (
        <div
          className={`fixed bottom-5 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-2xl text-xs font-medium aero-glass shadow-xl ${
            toast.tone === "error"
              ? "border-rose-400/35 text-rose-200"
              : "border-sky-400/30 text-slate-100"
          }`}
        >
          {toast.message}
        </div>
      )}
    </div>
  );
}
