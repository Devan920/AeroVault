const PART_CONCURRENCY = 4;
const PART_MAX_RETRIES = 2;

const DEFAULT_HEADERS = {
  "X-Requested-With": "XMLHttpRequest",
};

const BACKEND_LEAK_RE = /discord|webhook|node|chunk|round[- ]?robin|message[_\s]?id|bot/i;

export function extractErrorDetail(raw) {
  if (raw === null || raw === undefined) return "";
  if (typeof raw === "string") return raw.trim();
  if (typeof raw === "number" || typeof raw === "boolean") return String(raw);
  if (raw instanceof Error) {
    return extractErrorDetail(raw.detail ?? raw.message);
  }
  if (Array.isArray(raw)) {
    const parts = raw
      .map((item) => {
        if (item && typeof item === "object") {
          const loc = Array.isArray(item.loc)
            ? item.loc
                .filter((seg) => seg !== "body" && seg !== "query" && seg !== "path")
                .join(".")
            : "";
          const msg = extractErrorDetail(
            item.msg ?? item.message ?? item.detail ?? item.error
          );
          if (loc && msg) return `${loc}: ${msg}`;
          if (msg) return msg;
        }
        return extractErrorDetail(item);
      })
      .filter(Boolean);
    return [...new Set(parts)].join("; ");
  }
  if (typeof raw === "object") {
    const nested = raw.detail ?? raw.message ?? raw.msg ?? raw.error;
    if (nested !== undefined && nested !== raw) {
      const formatted = extractErrorDetail(nested);
      if (formatted) return formatted;
    }
    try {
      const serialized = JSON.stringify(raw);
      return serialized === "{}" ? "" : serialized;
    } catch {
      return "Unexpected error";
    }
  }
  return "";
}

function sanitizeErrorMessage(raw, status, fallback = "") {
  let msg = extractErrorDetail(raw).replace(/^Value error,\s*/i, "").trim();
  if (!msg || msg === "[object Object]") {
    msg = fallback || `Request failed (${status || "error"})`;
  }
  if (BACKEND_LEAK_RE.test(msg)) {
    if (status === 503) return "Cloud storage is temporarily unavailable.";
    if (status === 502) return "Cloud storage could not process this file right now.";
    return "An unexpected storage error occurred. Please try again.";
  }
  return msg;
}

export function formatErrorMessage(errOrRaw, fallback = "Unexpected error") {
  const status =
    errOrRaw && typeof errOrRaw === "object" ? errOrRaw.status : undefined;
  return sanitizeErrorMessage(errOrRaw, status, fallback);
}

function parseErrorPayload(rawText) {
  if (!rawText) return { parsed: null, text: "" };
  try {
    return { parsed: JSON.parse(rawText), text: rawText };
  } catch {
    const trimmed = rawText.trim();
    if (trimmed.startsWith("<")) {
      return { parsed: null, text: "" };
    }
    return { parsed: null, text: trimmed.slice(0, 300) };
  }
}

function buildHeaders(extra = {}) {
  return {
    ...DEFAULT_HEADERS,
    ...extra,
  };
}

function logApiError(tag, { method = "GET", path, status, parsed, rawText }) {
  let bodySummary = "";
  if (parsed !== null && parsed !== undefined) {
    try {
      bodySummary = JSON.stringify(parsed);
    } catch {
      bodySummary = extractErrorDetail(parsed);
    }
  } else if (rawText) {
    bodySummary = String(rawText).trim().slice(0, 400);
  }
  console.error(
    `${tag} ${method} ${path} status=${status}${bodySummary ? ` body=${bodySummary}` : ""}`
  );
}

async function apiRequest(path, options = {}) {
  const headers = buildHeaders(options.headers || {});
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

  const rawText = await response.text();
  const { parsed, text } = parseErrorPayload(rawText);

  if (!response.ok) {
    logApiError("[AeroVault API Error]", {
      method: options.method || "GET",
      path,
      status: response.status,
      parsed,
      rawText,
    });
    const rawDetail = parsed?.detail ?? parsed?.message ?? parsed?.error ?? parsed ?? text;
    const message = sanitizeErrorMessage(
      rawDetail,
      response.status,
      `Request failed (${response.status})`
    );
    const err = new Error(message);
    err.status = response.status;
    err.detail = parsed?.detail ?? rawDetail;
    throw err;
  }

  return parsed;
}

export const api = {
  getVersion: () => apiRequest("/api/version"),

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
      headers: buildHeaders(),
    });
    if (!response.ok) {
      const rawText = await response.text().catch(() => "");
      const { parsed, text } = parseErrorPayload(rawText);
      logApiError("[AeroVault Preview Error]", {
        method: "GET",
        path: `/api/files/${fileId}/content`,
        status: response.status,
        parsed,
        rawText,
      });
      throw new Error(
        sanitizeErrorMessage(
          parsed?.detail ?? parsed?.message ?? text,
          response.status,
          "Failed to load file preview"
        )
      );
    }
    return response.text();
  },

  fetchPdfBlobUrl: async (fileId) => {
    const response = await fetch(`/api/files/${fileId}/content`, {
      credentials: "include",
      headers: buildHeaders(),
    });
    if (!response.ok) {
      const rawText = await response.text().catch(() => "");
      const { parsed, text } = parseErrorPayload(rawText);
      logApiError("[AeroVault PDF Preview Error]", {
        method: "GET",
        path: `/api/files/${fileId}/content`,
        status: response.status,
        parsed,
        rawText,
      });
      throw new Error(
        sanitizeErrorMessage(
          parsed?.detail ?? parsed?.message ?? text,
          response.status,
          "Failed to load document preview"
        )
      );
    }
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
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          resolve({});
        }
      } else {
        const { parsed, text } = parseErrorPayload(xhr.responseText || "");
        logApiError("[AeroVault Upload Chunk Error]", {
          method: "PUT",
          path: `/api/files/uploads/${uploadId}/chunks/${partIndex}`,
          status: xhr.status,
          parsed,
          rawText: xhr.responseText || "",
        });
        const rawDetail = parsed?.detail ?? parsed?.message ?? parsed?.error ?? parsed ?? text;
        const message = sanitizeErrorMessage(
          rawDetail,
          xhr.status,
          `Upload failed (${xhr.status})`
        );
        const err = new Error(message);
        err.status = xhr.status;
        err.detail = parsed?.detail ?? rawDetail;
        reject(err);
      }
    };

    xhr.onerror = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
      logApiError("[AeroVault Upload Chunk Network Error]", {
        method: "PUT",
        path: `/api/files/uploads/${uploadId}/chunks/${partIndex}`,
        status: xhr.status || 0,
        parsed: null,
        rawText: "Network error",
      });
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
    console.error(
      `[AeroVault Upload Failed] file=${file?.name || "untitled"} size=${file?.size ?? 0} status=${err?.status ?? "unknown"} detail=${extractErrorDetail(err?.detail ?? err?.message)}`
    );
    try {
      await apiRequest(`/api/files/uploads/${uploadId}`, { method: "DELETE" });
    } catch {
      // ignore cleanup error
    }
    throw err;
  }
}
