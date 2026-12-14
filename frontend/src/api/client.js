const TOKEN_KEY = "aerovault_access_token";
const PART_CONCURRENCY = 4;
const PART_MAX_RETRIES = 2;

const DEFAULT_HEADERS = {
  "X-Requested-With": "XMLHttpRequest",
};

let unauthorizedHandler = null;

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

export function getStoredToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setStoredToken(token) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function clearStoredToken() {
  setStoredToken("");
}

function handleUnauthorized() {
  clearStoredToken();
  if (unauthorizedHandler) unauthorizedHandler();
}

function sanitizeErrorMessage(raw, status) {
  const msg = String(raw || "");
  if (!msg) return `Request failed (${status || "error"})`;
  if (/discord|webhook|node|chunk|round[- ]?robin|message[_\s]?id|bot/i.test(msg)) {
    if (status === 503) return "Cloud storage is temporarily unavailable.";
    if (status === 502) return "Cloud storage could not process this file right now.";
    return "An unexpected storage error occurred. Please try again.";
  }
  return msg;
}

function buildAuthHeaders(extra = {}) {
  const headers = {
    ...DEFAULT_HEADERS,
    ...extra,
  };
  const token = getStoredToken();
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

async function apiRequest(path, options = {}, { skipAuthRedirect = false } = {}) {
  const headers = buildAuthHeaders(options.headers || {});
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(path, {
    credentials: "include",
    ...options,
    headers,
  });

  if (response.status === 401 && !skipAuthRedirect) {
    handleUnauthorized();
  }

  if (response.status === 204) {
    return null;
  }

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  }

  if (!response.ok) {
    const err = new Error(sanitizeErrorMessage(data?.detail, response.status));
    err.status = response.status;
    throw err;
  }

  return data;
}

export const api = {
  getAuthConfig: () => apiRequest("/api/auth/config", {}, { skipAuthRedirect: true }),

  register: async ({ email, username, password }) => {
    const res = await apiRequest(
      "/api/auth/register",
      {
        method: "POST",
        body: JSON.stringify({ email, username, password }),
      },
      { skipAuthRedirect: true }
    );
    if (res?.access_token) setStoredToken(res.access_token);
    return res;
  },

  login: async ({ email, password }) => {
    const res = await apiRequest(
      "/api/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      },
      { skipAuthRedirect: true }
    );
    if (res?.access_token) setStoredToken(res.access_token);
    return res;
  },

  getMe: () => apiRequest("/api/auth/me", {}, { skipAuthRedirect: true }),

  logout: async () => {
    try {
      await apiRequest("/api/auth/logout", { method: "POST" }, { skipAuthRedirect: true });
    } finally {
      clearStoredToken();
    }
  },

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
      headers: buildAuthHeaders(),
    });
    if (response.status === 401) handleUnauthorized();
    if (!response.ok) throw new Error("Failed to load file preview");
    return response.text();
  },

  fetchPdfBlobUrl: async (fileId) => {
    const response = await fetch(`/api/files/${fileId}/content`, {
      credentials: "include",
      headers: buildAuthHeaders(),
    });
    if (response.status === 401) handleUnauthorized();
    if (!response.ok) throw new Error("Failed to load document preview");
    const blob = await response.blob();
    return URL.createObjectURL(blob);
  },
};

function sendPartOnce(uploadId, partIndex, partBlob, { signal, onPartProgress }) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Upload cancelled", "AbortError"));
      return;
    }

    const xhr = new XMLHttpRequest();
    xhr.open("PUT", `/api/files/uploads/${uploadId}/chunks/${partIndex}`, true);
    xhr.withCredentials = true;
    xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    const token = getStoredToken();
    if (token) {
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    }

    const onAbort = () => {
      xhr.abort();
      reject(new DOMException("Upload cancelled", "AbortError"));
    };

    if (signal) {
      signal.addEventListener("abort", onAbort, { once: true });
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onPartProgress) {
        onPartProgress(event.loaded, event.total);
      }
    };

    xhr.onload = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
      if (xhr.status === 401) handleUnauthorized();
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          resolve({});
        }
      } else {
        let detail = "";
        try {
          const parsed = JSON.parse(xhr.responseText);
          if (parsed?.detail) detail = parsed.detail;
        } catch {
          // ignore
        }
        const err = new Error(
          sanitizeErrorMessage(detail || `Upload failed (${xhr.status})`, xhr.status)
        );
        err.status = xhr.status;
        reject(err);
      }
    };

    xhr.onerror = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
      const err = new Error("Network error while uploading file");
      err.status = 0;
      reject(err);
    };

    // Stream raw binary Blob directly without multipart FormData overhead.
    xhr.send(partBlob);
  });
}

async function sendPartWithRetries(uploadId, partIndex, partBlob, opts) {
  let attempt = 0;
  while (true) {
    try {
      return await sendPartOnce(uploadId, partIndex, partBlob, opts);
    } catch (err) {
      if (err?.name === "AbortError") throw err;
      const retryable = !err?.status || err.status === 429 || err.status >= 500;
      if (!retryable || attempt >= PART_MAX_RETRIES) {
        throw err;
      }
      attempt += 1;
      if (opts?.onResetProgress) opts.onResetProgress();
      const delayMs = 250 * attempt + Math.random() * 180;
      await new Promise((r) => setTimeout(r, delayMs));
    }
  }
}

export async function uploadFile(file, folderId = null, { signal, onProgress } = {}) {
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

  const { upload_id: uploadId, chunk_size: partSize, total_chunks: totalParts } = initData;
  const startedAt = performance.now();

  if (onProgress) {
    onProgress({
      uploadedBytes: 0,
      totalBytes: file.size,
      percent: totalParts === 0 ? 100 : 0,
      speedBytesPerSec: 0,
      etaSeconds: 0,
    });
  }

  try {
    if (totalParts > 0) {
      const partLoaded = new Array(totalParts).fill(0);
      let nextIndex = 0;
      let lastSampleTime = startedAt;
      let lastSampleBytes = 0;
      let emaSpeed = 0;

      const emitProgress = (force = false) => {
        if (!onProgress) return;
        const now = performance.now();
        const totalLoaded = Math.min(
          file.size,
          partLoaded.reduce((acc, v) => acc + v, 0)
        );
        const dt = (now - lastSampleTime) / 1000;
        if (!force && dt < 0.12) return;

        if (dt >= 0.12) {
          const deltaBytes = Math.max(0, totalLoaded - lastSampleBytes);
          const instantSpeed = deltaBytes / dt;
          emaSpeed = emaSpeed > 0 ? emaSpeed * 0.72 + instantSpeed * 0.28 : instantSpeed;
          lastSampleTime = now;
          lastSampleBytes = totalLoaded;
        } else {
          const totalElapsed = Math.max(0.1, (now - startedAt) / 1000);
          emaSpeed = totalLoaded / totalElapsed;
        }

        const remainingBytes = Math.max(0, file.size - totalLoaded);
        const etaSeconds = emaSpeed > 1024 ? remainingBytes / emaSpeed : 0;
        const percent =
          file.size > 0
            ? Math.min(99, Math.round((totalLoaded / file.size) * 100))
            : 100;

        onProgress({
          uploadedBytes: totalLoaded,
          totalBytes: file.size,
          percent,
          speedBytesPerSec: emaSpeed,
          etaSeconds,
        });
      };

      const workerCount = Math.min(PART_CONCURRENCY, totalParts);
      const workers = Array.from({ length: workerCount }, async () => {
        while (true) {
          if (signal?.aborted) {
            throw new DOMException("Upload cancelled", "AbortError");
          }
          const idx = nextIndex++;
          if (idx >= totalParts) break;

          const start = idx * partSize;
          const end = Math.min(file.size, start + partSize);
          const partSizeExact = end - start;
          const blob = file.slice(start, end);

          await sendPartWithRetries(uploadId, idx, blob, {
            signal,
            onPartProgress: (loaded) => {
              partLoaded[idx] = Math.min(partSizeExact, loaded);
              emitProgress(false);
            },
            onResetProgress: () => {
              partLoaded[idx] = 0;
            },
          });

          partLoaded[idx] = partSizeExact;
          emitProgress(true);
        }
      });

      await Promise.all(workers);
    }

    const completedFile = await apiRequest(`/api/files/uploads/${uploadId}/complete`, {
      method: "POST",
      signal,
    });

    if (onProgress) {
      onProgress({
        uploadedBytes: file.size,
        totalBytes: file.size,
        percent: 100,
        speedBytesPerSec: 0,
        etaSeconds: 0,
      });
    }

    return completedFile;
  } catch (err) {
    try {
      await apiRequest(`/api/files/uploads/${uploadId}`, { method: "DELETE" });
    } catch {
      // ignore cleanup error
    }
    throw err;
  }
}
