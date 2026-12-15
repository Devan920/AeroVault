from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

import httpx

logger = logging.getLogger(__name__)

WEBHOOK_PATH_RE = re.compile(r"/webhooks/([^/]+)/([^/?]+)")


@dataclass
class WebhookNode:
    index: int
    webhook_id: str
    url: str
    query_params: tuple[tuple[str, str], ...] = ()
    cooldown_until: float = 0.0

    def upload_url(self) -> str:
        params = [(k, v) for k, v in self.query_params if k.lower() != "wait"]
        params.append(("wait", "true"))
        parts = urlsplit(self.url)
        return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), urlencode(params), ""))

    def info_url(self) -> str:
        params = [(k, v) for k, v in self.query_params if k.lower() != "wait"]
        parts = urlsplit(self.url)
        return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), urlencode(params), ""))

    def message_url(self, message_id: str) -> str:
        params = [(k, v) for k, v in self.query_params if k.lower() != "wait"]
        parts = urlsplit(self.url)
        base_path = f"{parts.path.rstrip('/')}/messages/{message_id}"
        return urlunsplit((parts.scheme, parts.netloc, base_path, urlencode(params), ""))


@dataclass
class UploadedChunkResult:
    webhook_index: int
    webhook_id: str
    message_id: str
    attachment_id: Optional[str]
    attachment_url: str
    url_expires_at: Optional[datetime]
    sha256: str
    size: int


def _normalize_webhook_endpoint(raw_url: str) -> tuple[str, tuple[tuple[str, str], ...]]:
    cleaned = raw_url.strip()
    parts = urlsplit(cleaned)
    base_url = urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))
    query_params = tuple(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False) if k.lower() != "wait"
    )
    return base_url, query_params


def _sanitize_response_snippet(response: httpx.Response, limit: int = 300) -> str:
    try:
        raw = response.text or ""
    except Exception:
        raw = ""
    cleaned = " ".join(raw.split())
    cleaned = WEBHOOK_PATH_RE.sub("/webhooks/[redacted]", cleaned)
    if len(cleaned) > limit:
        return cleaned[:limit] + "..."
    return cleaned


def extract_webhook_id(webhook_url: str) -> str:
    match = WEBHOOK_PATH_RE.search(webhook_url)
    if match:
        return match.group(1)
    return hashlib.sha256(webhook_url.encode("utf-8")).hexdigest()[:18]


def parse_url_expiry(url: str) -> Optional[datetime]:
    """Parse Discord CDN signed URL hex expiry parameter (`ex`)."""
    try:
        query = parse_qs(urlparse(url).query)
        ex_values = query.get("ex")
        if not ex_values:
            return None
        timestamp = int(ex_values[0], 16)
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


class WebhookConfigurationError(RuntimeError):
    """Raised when no storage webhooks are configured."""


class UpstreamStorageError(RuntimeError):
    """Raised when upstream storage operations fail after retries."""


class WebhookPool:
    """Manages round-robin rotation, concurrent upload semaphore, cooldowns, and streaming."""

    def __init__(
        self,
        webhook_urls: list[str],
        request_timeout: float = 60.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        client: Optional[httpx.AsyncClient] = None,
        max_concurrent_uploads: int = 8,
        single_webhook_delay: float = 0.35,
    ) -> None:
        self._nodes: list[WebhookNode] = []
        self._by_id: dict[str, WebhookNode] = {}
        for raw_url in webhook_urls:
            clean_raw = raw_url.strip()
            if not clean_raw:
                continue
            base_url, query_params = _normalize_webhook_endpoint(clean_raw)
            wh_id = extract_webhook_id(base_url)
            node = WebhookNode(
                index=len(self._nodes),
                webhook_id=wh_id,
                url=base_url,
                query_params=query_params,
            )
            self._nodes.append(node)
            self._by_id[wh_id] = node

        effective_concurrency = 1 if len(self._nodes) <= 1 else max(1, max_concurrent_uploads)
        self._cursor = 0
        self._lock = asyncio.Lock()
        self._upload_semaphore = asyncio.Semaphore(effective_concurrency)
        self._single_webhook_delay = max(0.0, single_webhook_delay)
        self._last_single_upload_ts = 0.0
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=15.0,
                read=request_timeout,
                write=request_timeout,
                pool=30.0,
            ),
            follow_redirects=True,
            limits=httpx.Limits(
                max_connections=32 if len(self._nodes) <= 1 else 100,
                max_keepalive_connections=10 if len(self._nodes) <= 1 else 40,
                keepalive_expiry=60.0,
            ),
            transport=transport,
        )

    @property
    def is_configured(self) -> bool:
        return len(self._nodes) > 0

    @property
    def node_count(self) -> int:
        return len(self._nodes)

    @property
    def nodes(self) -> tuple[WebhookNode, ...]:
        return tuple(self._nodes)

    @property
    def client(self) -> httpx.AsyncClient:
        return self._client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def get_node(
        self,
        webhook_id: str,
        webhook_index: Optional[int] = None,
    ) -> Optional[WebhookNode]:
        if webhook_index is not None and 0 <= webhook_index < len(self._nodes):
            indexed_node = self._nodes[webhook_index]
            if not webhook_id or indexed_node.webhook_id == webhook_id:
                return indexed_node
        if webhook_id in self._by_id:
            return self._by_id[webhook_id]
        if webhook_index is not None and 0 <= webhook_index < len(self._nodes):
            return self._nodes[webhook_index]
        if self._nodes:
            return self._nodes[0]
        return None

    async def _acquire_node(self) -> WebhookNode:
        if not self._nodes:
            raise WebhookConfigurationError(
                "No storage webhook endpoints configured. Set DISCORD_WEBHOOKS in .env."
            )

        wait_seconds = 0.0
        selected: Optional[WebhookNode] = None

        async with self._lock:
            now = time.monotonic()
            count = len(self._nodes)
            for offset in range(count):
                idx = (self._cursor + offset) % count
                candidate = self._nodes[idx]
                if now >= candidate.cooldown_until:
                    self._cursor = (idx + 1) % count
                    selected = candidate
                    break

            if selected is None:
                earliest_idx = min(
                    range(count), key=lambda i: self._nodes[i].cooldown_until
                )
                selected = self._nodes[earliest_idx]
                wait_seconds = max(0.0, selected.cooldown_until - now)
                self._cursor = (earliest_idx + 1) % count

        if wait_seconds > 0:
            await asyncio.sleep(min(wait_seconds, 10.0))
        return selected

    @staticmethod
    def _extract_retry_after(response: httpx.Response, default: float = 1.5) -> float:
        header_val = response.headers.get("retry-after") or response.headers.get(
            "x-ratelimit-reset-after"
        )
        if header_val:
            try:
                return max(0.1, float(header_val))
            except ValueError:
                pass
        try:
            data = response.json()
            if isinstance(data, dict) and "retry_after" in data:
                return max(0.1, float(data["retry_after"]))
        except Exception:
            pass
        return default

    async def _mark_cooldown(self, node: WebhookNode, delay: float) -> None:
        async with self._lock:
            node.cooldown_until = max(node.cooldown_until, time.monotonic() + delay)

    def _apply_rate_limit_headers(self, node: WebhookNode, response: httpx.Response) -> None:
        remaining = response.headers.get("x-ratelimit-remaining")
        reset_after = response.headers.get("x-ratelimit-reset-after")
        if remaining == "0" and reset_after:
            try:
                delay = max(0.05, float(reset_after))
                node.cooldown_until = max(node.cooldown_until, time.monotonic() + delay)
            except ValueError:
                pass

    async def upload_chunk(
        self,
        data: bytes,
        chunk_filename: str,
        max_retries: int = 5,
    ) -> UploadedChunkResult:
        if not self._nodes:
            raise WebhookConfigurationError(
                "No storage webhook endpoints configured. Set DISCORD_WEBHOOKS in .env."
            )

        attempts = max(1, max_retries + 1)
        digest = hashlib.sha256(data).hexdigest()
        last_error: Optional[Exception] = None
        last_status: str | int = "unknown"
        last_snippet = ""

        async with self._upload_semaphore:
            for attempt in range(attempts):
                node = await self._acquire_node()
                if len(self._nodes) == 1 and self._single_webhook_delay > 0 and self._last_single_upload_ts > 0:
                    elapsed = time.monotonic() - self._last_single_upload_ts
                    if elapsed < self._single_webhook_delay:
                        await asyncio.sleep(self._single_webhook_delay - elapsed)

                upload_url = node.upload_url()
                try:
                    response = await self._client.post(
                        upload_url,
                        files={"files[0]": (chunk_filename, data, "application/octet-stream")},
                    )
                except httpx.RequestError as exc:
                    last_error = exc
                    last_status = type(exc).__name__
                    last_snippet = str(exc)[:300]
                    if len(self._nodes) == 1:
                        self._last_single_upload_ts = time.monotonic()
                    logger.warning(
                        "discord_chunk_retry node=%d chunk=%s attempt=%d/%d status=%s detail=%r",
                        node.index,
                        chunk_filename,
                        attempt + 1,
                        attempts,
                        last_status,
                        last_snippet,
                    )
                    if attempt < attempts - 1:
                        await asyncio.sleep(
                            min(0.5 * (2**attempt) + random.uniform(0.0, 0.15), 10.0)
                        )
                    continue

                if len(self._nodes) == 1:
                    self._last_single_upload_ts = time.monotonic()

                if response.status_code == 429:
                    retry_after = min(self._extract_retry_after(response), 10.0)
                    await self._mark_cooldown(node, retry_after)
                    last_status = 429
                    last_snippet = _sanitize_response_snippet(response)
                    last_error = UpstreamStorageError("Rate limited while storing file chunk")
                    logger.warning(
                        "discord_chunk_retry node=%d chunk=%s attempt=%d/%d status=429 retry_after=%.2fs response=%r",
                        node.index,
                        chunk_filename,
                        attempt + 1,
                        attempts,
                        retry_after,
                        last_snippet,
                    )
                    continue

                if response.status_code >= 500:
                    last_status = response.status_code
                    last_snippet = _sanitize_response_snippet(response)
                    last_error = UpstreamStorageError(
                        f"Upstream returned {response.status_code} during chunk upload"
                    )
                    logger.warning(
                        "discord_chunk_retry node=%d chunk=%s attempt=%d/%d status=%d response=%r",
                        node.index,
                        chunk_filename,
                        attempt + 1,
                        attempts,
                        response.status_code,
                        last_snippet,
                    )
                    if attempt < attempts - 1:
                        await asyncio.sleep(
                            min(0.5 * (2**attempt) + random.uniform(0.0, 0.15), 10.0)
                        )
                    continue

                if response.status_code not in (200, 201):
                    snippet = _sanitize_response_snippet(response)
                    if (
                        len(self._nodes) > 1
                        and response.status_code in (400, 401, 403, 404)
                        and attempt < attempts - 1
                    ):
                        await self._mark_cooldown(node, 300.0)
                        last_status = response.status_code
                        last_snippet = snippet
                        last_error = UpstreamStorageError(
                            f"Storage node returned {response.status_code}"
                        )
                        logger.error(
                            "discord_chunk_failed_rotating node=%d chunk=%s status=%d response=%r",
                            node.index,
                            chunk_filename,
                            response.status_code,
                            snippet,
                        )
                        continue
                    logger.error(
                        "discord_chunk_failed node=%d chunk=%s status=%d response=%r",
                        node.index,
                        chunk_filename,
                        response.status_code,
                        snippet,
                    )
                    raise UpstreamStorageError(
                        f"Storage node rejected chunk upload (status {response.status_code})"
                    )

                self._apply_rate_limit_headers(node, response)
                try:
                    payload = response.json()
                except ValueError as exc:
                    snippet = _sanitize_response_snippet(response)
                    logger.error(
                        "discord_chunk_failed node=%d chunk=%s status=%d reason=invalid_json response=%r",
                        node.index,
                        chunk_filename,
                        response.status_code,
                        snippet,
                    )
                    raise UpstreamStorageError("Storage node returned malformed metadata") from exc

                attachments = payload.get("attachments") or []
                if not attachments:
                    snippet = _sanitize_response_snippet(response)
                    logger.error(
                        "discord_chunk_failed node=%d chunk=%s status=%d reason=missing_attachment response=%r",
                        node.index,
                        chunk_filename,
                        response.status_code,
                        snippet,
                    )
                    raise UpstreamStorageError(
                        "Storage node response did not include attachment metadata"
                    )

                att = attachments[0]
                att_url = str(att["url"])
                return UploadedChunkResult(
                    webhook_index=node.index,
                    webhook_id=str(payload.get("webhook_id") or node.webhook_id),
                    message_id=str(payload["id"]),
                    attachment_id=str(att["id"]) if att.get("id") is not None else None,
                    attachment_url=att_url,
                    url_expires_at=parse_url_expiry(att_url),
                    sha256=digest,
                    size=len(data),
                )

        logger.error(
            "discord_chunk_failed chunk=%s attempts=%d status=%s response=%r",
            chunk_filename,
            attempts,
            last_status,
            last_snippet,
        )
        raise UpstreamStorageError(
            f"Failed to store file chunk after {attempts} attempts (status {last_status}): {last_error}"
        )

    async def refresh_chunk_url(
        self,
        webhook_id: str,
        message_id: str,
        webhook_index: Optional[int] = None,
    ) -> Optional[tuple[str, Optional[datetime]]]:
        node = self.get_node(webhook_id, webhook_index=webhook_index)
        if node is None:
            return None

        msg_url = node.message_url(message_id)
        for attempt in range(3):
            try:
                response = await self._client.get(msg_url)
            except httpx.RequestError:
                await asyncio.sleep(0.3 * (attempt + 1))
                continue

            if response.status_code == 429:
                delay = self._extract_retry_after(response, default=1.0)
                await asyncio.sleep(min(delay, 3.0))
                continue

            if response.status_code == 404:
                return None

            if response.status_code != 200:
                return None

            payload = response.json()
            attachments = payload.get("attachments") or []
            if not attachments:
                return None
            fresh_url = str(attachments[0]["url"])
            return fresh_url, parse_url_expiry(fresh_url)

        return None

    async def delete_message(
        self,
        webhook_id: str,
        message_id: str,
        webhook_index: Optional[int] = None,
    ) -> None:
        node = self.get_node(webhook_id, webhook_index=webhook_index)
        if node is None:
            return

        delete_url = node.message_url(message_id)
        for _ in range(2):
            try:
                response = await self._client.delete(delete_url)
                if response.status_code == 429:
                    delay = self._extract_retry_after(response, default=1.0)
                    await asyncio.sleep(min(delay, 3.0))
                    continue
                return
            except httpx.RequestError:
                return

    async def stream_chunk_range(
        self,
        *,
        url: str,
        url_expires_at: Optional[datetime],
        webhook_id: str,
        webhook_index: Optional[int],
        message_id: str,
        chunk_size: int,
        local_start: int,
        local_end: int,
        on_url_refreshed: Optional[Callable[[str, Optional[datetime]], None]] = None,
    ) -> AsyncIterator[bytes]:
        """Stream bytes [local_start, local_end] from a chunk, refreshing URL via webhook when needed."""
        active_url = url
        now = datetime.now(timezone.utc)

        needs_refresh = not active_url or url_expires_at is None
        if not needs_refresh and url_expires_at is not None:
            expires_utc = (
                url_expires_at.replace(tzinfo=timezone.utc)
                if url_expires_at.tzinfo is None
                else url_expires_at
            )
            if (expires_utc - now).total_seconds() < 120:
                needs_refresh = True

        if needs_refresh:
            refreshed = await self.refresh_chunk_url(
                webhook_id, message_id, webhook_index=webhook_index
            )
            if refreshed is not None:
                active_url, fresh_exp = refreshed
                if on_url_refreshed:
                    on_url_refreshed(active_url, fresh_exp)

        if not active_url:
            raise UpstreamStorageError("Unable to resolve chunk attachment URL")

        is_partial = not (local_start == 0 and local_end == chunk_size - 1)
        headers = {"Range": f"bytes={local_start}-{local_end}"} if is_partial else {}

        for attempt in range(2):
            async with self._client.stream("GET", active_url, headers=headers) as resp:
                if resp.status_code in (401, 403, 404, 410) and attempt == 0:
                    refreshed = await self.refresh_chunk_url(
                        webhook_id, message_id, webhook_index=webhook_index
                    )
                    if refreshed is not None:
                        active_url, fresh_exp = refreshed
                        if on_url_refreshed:
                            on_url_refreshed(active_url, fresh_exp)
                        continue

                if resp.status_code not in (200, 206):
                    raise UpstreamStorageError(
                        f"Failed to retrieve stored file chunk (status {resp.status_code})"
                    )

                if resp.status_code == 206 or not is_partial:
                    async for part in resp.aiter_bytes(chunk_size=65536):
                        if part:
                            yield part
                    return

                offset = 0
                target_len = (local_end - local_start) + 1
                emitted = 0
                async for part in resp.aiter_bytes(chunk_size=65536):
                    if not part:
                        continue
                    part_start = offset
                    part_end = offset + len(part) - 1
                    offset += len(part)

                    if part_end < local_start:
                        continue
                    if part_start > local_end:
                        break

                    slice_start = max(0, local_start - part_start)
                    slice_end = min(len(part), local_end - part_start + 1)
                    window = part[slice_start:slice_end]
                    if window:
                        emitted += len(window)
                        yield window
                    if emitted >= target_len:
                        break
                return
