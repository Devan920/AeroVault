const DEFAULT_HEADERS = {
  "X-Requested-With": "XMLHttpRequest",
};

async function apiRequest(path, options = {}) {
  const headers = {
    ...DEFAULT_HEADERS,
    ...(options.headers || {}),
  };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(path, {
    credentials: "include",
    ...options,
    headers,
  });

  if (response.status === 204) {
    return null;
  }

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  }

  if (!response.ok) {
    const err = new Error(data?.detail || `Request failed (${response.status})`);
    err.status = response.status;
    throw err;
  }

  return data;
}

export const api = {
  checkSession: () => apiRequest("/api/auth/session"),
  login: (password) =>
    apiRequest("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
  logout: () => apiRequest("/api/auth/logout", { method: "POST" }),

  listDrive: ({ folderId = null, view = "browse", sortBy = "name", sortOrder = "asc" } = {}) => {
    const params = new URLSearchParams({ view, sort_by: sortBy, sort_order: sortOrder });
    if (folderId) params.set("folder_id", folderId);
    return apiRequest(`/api/drive?${params.toString()}`);
  },

  searchDrive: (query, category = "all") => {
    const params = new URLSearchParams({ q: query, category });
    return apiRequest(`/api/drive/search?${params.toString()}`);
  },

  getStats: () => apiRequest("/api/drive/stats"),

  createFolder: (name, parentId = null) =>
    apiRequest("/api/folders", {
      method: "POST",
      body: JSON.stringify({ name, parent_id: parentId }),
    }),

  updateFolder: (folderId, payload) =>
    apiRequest(`/api/folders/${folderId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteFolder: (folderId) =>
    apiRequest(`/api/folders/${folderId}`, { method: "DELETE" }),

  updateFile: (fileId, payload) =>
    apiRequest(`/api/files/${fileId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteFile: (fileId) =>
    apiRequest(`/api/files/${fileId}`, { method: "DELETE" }),

  getContentUrl: (fileId, download = false) =>
    `/api/files/${fileId}/content${download ? "?download=1" : ""}`,

  fetchTextPreview: async (fileId) => {
    const response = await fetch(`/api/files/${fileId}/content`, {
      credentials: "include",
      headers: { ...DEFAULT_HEADERS },
    });
    if (!response.ok) throw new Error("Failed to load file preview");
    return response.text();
  },
};

function sendChunkWithProgress(uploadId, chunkIndex, chunkBlob, { signal, onChunkProgress }) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Upload cancelled", "AbortError"));
      return;
    }

    const xhr = new XMLHttpRequest();
    xhr.open("PUT", `/api/files/uploads/${uploadId}/chunks/${chunkIndex}`, true);
    xhr.withCredentials = true;
    xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");

    const onAbort = () => {
      xhr.abort();
      reject(new DOMException("Upload cancelled", "AbortError"));
    };

    if (signal) {
      signal.addEventListener("abort", onAbort, { once: true });
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onChunkProgress) {
        onChunkProgress(event.loaded, event.total);
      }
    };

    xhr.onload = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          resolve({});
        }
      } else {
        let detail = `Chunk upload failed (${xhr.status})`;
        try {
          const parsed = JSON.parse(xhr.responseText);
          if (parsed?.detail) detail = parsed.detail;
        } catch {
          // ignore
        }
        const err = new Error(detail);
        err.status = xhr.status;
        reject(err);
      }
    };

    xhr.onerror = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
      reject(new Error("Network error while uploading chunk"));
    };

    const formData = new FormData();
    formData.append("chunk", chunkBlob, `part_${chunkIndex}.bin`);
    xhr.send(formData);
  });
}

export async function uploadFileChunked(file, folderId = null, { signal, onProgress } = {}) {
  const initData = await apiRequest("/api/files/uploads/init", {
    method: "POST",
    signal,
    body: JSON.stringify({
      filename: file.name || "untitled",
      mime_type: file.type || "application/octet-stream",
      total_size: file.size,
      folder_id: folderId,
    }),
  });

  const { upload_id: uploadId, chunk_size: chunkSize, total_chunks: totalChunks } = initData;
  const startedAt = performance.now();

  if (onProgress) {
    onProgress({
      uploadedChunks: 0,
      totalChunks,
      uploadedBytes: 0,
      totalBytes: file.size,
      percent: totalChunks === 0 ? 100 : 0,
      speedBytesPerSec: 0,
    });
  }

  try {
    let completedBytes = 0;

    for (let index = 0; index < totalChunks; index++) {
      if (signal?.aborted) {
        throw new DOMException("Upload cancelled", "AbortError");
      }

      const start = index * chunkSize;
      const end = Math.min(file.size, start + chunkSize);
      const blob = file.slice(start, end);

      await sendChunkWithProgress(uploadId, index, blob, {
        signal,
        onChunkProgress: (loaded) => {
          if (!onProgress) return;
          const totalLoaded = Math.min(file.size, completedBytes + loaded);
          const elapsed = Math.max(0.1, (performance.now() - startedAt) / 1000);
          onProgress({
            uploadedChunks: index,
            activeChunk: index + 1,
            totalChunks,
            uploadedBytes: totalLoaded,
            totalBytes: file.size,
            percent: file.size > 0 ? Math.min(99, Math.round((totalLoaded / file.size) * 100)) : 100,
            speedBytesPerSec: totalLoaded / elapsed,
          });
        },
      });

      completedBytes += end - start;
      if (onProgress) {
        const elapsed = Math.max(0.1, (performance.now() - startedAt) / 1000);
        onProgress({
          uploadedChunks: index + 1,
          activeChunk: index + 1,
          totalChunks,
          uploadedBytes: completedBytes,
          totalBytes: file.size,
          percent: file.size > 0 ? Math.min(99, Math.round((completedBytes / file.size) * 100)) : 100,
          speedBytesPerSec: completedBytes / elapsed,
        });
      }
    }

    const completedFile = await apiRequest(`/api/files/uploads/${uploadId}/complete`, {
      method: "POST",
      signal,
    });

    if (onProgress) {
      onProgress({
        uploadedChunks: totalChunks,
        activeChunk: totalChunks,
        totalChunks,
        uploadedBytes: file.size,
        totalBytes: file.size,
        percent: 100,
        speedBytesPerSec: 0,
      });
    }

    return completedFile;
  } catch (err) {
    // Clean up partial upload on cancellation or failure
    try {
      await apiRequest(`/api/files/uploads/${uploadId}`, { method: "DELETE" });
    } catch {
      // ignore cleanup error
    }
    throw err;
  }
}
