"""OpenAI-compatible adapter for LM Studio, Textgen, and OpenAI Chat Completions."""

from __future__ import annotations

import logging

import requests

from .base import _is_json_safe, _raise_on_error, _safe_get, _safe_post

try:
    from ..config.auth import resolve_provider_auth
    from ..model_list import USE_LOADED_MODEL, sync_resolve_loaded_model
except ImportError:
    from config.auth import resolve_provider_auth
    from model_list import USE_LOADED_MODEL, sync_resolve_loaded_model

logger = logging.getLogger("llm-bikeshed")


def _is_placeholder_model(name: str) -> bool:
    s = (name or "").strip()
    return not s or s.startswith("(")

# Per-backend parameter allowlists — only these are forwarded to the API.
BACKEND_ALLOWLISTS: dict[str, set[str]] = {
    "openai": {
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
        "seed",
        "stop",
        "presence_penalty",
        "frequency_penalty",
    },
    "lm_studio": {
        "temperature",
        "top_p",
        "max_tokens",
        "seed",
        "stop",
        "top_k",
        "repeat_penalty",
        "presence_penalty",
        "frequency_penalty",
    },
    "text_gen_webui": {
        "temperature",
        "top_p",
        "max_tokens",
        "seed",
        "stop",
        "top_k",
        "min_p",
        "repeat_penalty",
        "presence_penalty",
        "frequency_penalty",
        "typical_p",
        "tfs",
    },
    "llamacpp": {
        "temperature",
        "top_p",
        "max_tokens",
        "seed",
        "stop",
        "top_k",
        "min_p",
        "repeat_penalty",
        "presence_penalty",
        "frequency_penalty",
    },
}

# Per-backend parameter name mapping (OAI names match, but structure
# exists for future backends that need renaming).
NAME_MAPS: dict[str, dict[str, str]] = {
    "openai": {},
    "lm_studio": {},
    "text_gen_webui": {"tfs_z": "tfs"},
    "llamacpp": {},
}


def _iter_lm_studio_model_entries(body: dict) -> list[tuple[str, list[dict]]]:
    """Parse ``GET /api/v1/models`` JSON into (model_key, loaded_instances) pairs.

    LM Studio REST API uses ``models[].key`` (see ``lm-studio-lifecycle-verified.md``).
    Accept OpenAI-shaped ``data[].id`` as a fallback for older mocks/tests.
    """
    entries: list[tuple[str, list[dict]]] = []
    models = body.get("models")
    if isinstance(models, list):
        for item in models:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if key is None:
                continue
            instances = item.get("loaded_instances")
            entries.append(
                (str(key), instances if isinstance(instances, list) else [])
            )
        return entries
    data = body.get("data")
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            mid = item.get("id")
            if mid is None:
                continue
            instances = item.get("loaded_instances")
            entries.append(
                (str(mid), instances if isinstance(instances, list) else [])
            )
    return entries


_TOKEN_LIMIT_KEYS = ("max_tokens", "max_completion_tokens")


def _omit_nonpositive_token_limits(params: dict) -> None:
    """Drop output-token fields that are 0 or negative.

    ``0`` means omit / host default. ``>= 1`` is sent. This is output length
    only; the pack does not cap the prompt.
    """
    for key in _TOKEN_LIMIT_KEYS:
        value = params.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and value < 1:
            del params[key]


def _dedupe_openai_token_limits(params: dict) -> None:
    """If both OpenAI token fields are set, keep ``max_completion_tokens``.

    A lone ``max_tokens`` stays. Legacy Options and hosts that need that
    field still send it. New Generate-face OpenAI paths write
    ``max_completion_tokens`` themselves. Do not strip other cloud params.
    """
    if "max_completion_tokens" in params and "max_tokens" in params:
        del params["max_tokens"]


def _is_processing_interrupt(exc: BaseException) -> bool:
    """True for ComfyUI cancel, including the out-of-process fallback."""
    if type(exc).__name__ == "InterruptProcessingException":
        return True
    return isinstance(exc, RuntimeError) and str(exc) == "Processing interrupted"


class OAICompatAdapter:
    """Adapter for OpenAI-compatible LLM endpoints (OpenAI API, LM Studio, Textgen)."""

    BACKEND_ALLOWLISTS = BACKEND_ALLOWLISTS
    NAME_MAPS = NAME_MAPS

    def generate(
        self,
        provider: dict,
        messages: list[dict],
        options: dict,
        skip_unload: bool = False,
        *,
        unload_on_interrupt: bool = False,
    ) -> str:
        """Send a chat completion request and return the generated text."""
        url: str = provider["url"]
        model: str = provider["model"]
        backend: str = provider["backend"]
        if model == USE_LOADED_MODEL:
            model = self._resolve_loaded_model(url, backend)

        # Build messages array from prompt + optional system_prompt.
        # Messages are passed in ready-to-use format by the generation node.

        # Filter and map options against backend allowlist.
        allowlist = BACKEND_ALLOWLISTS.get(backend)
        name_map = NAME_MAPS.get(backend, {})
        filtered: dict = {}
        for key, value in options.items():
            if not _is_json_safe(value):
                logger.warning(
                    "Dropping non-JSON-safe param '%s' (value=%r) for backend '%s'",
                    key,
                    value,
                    backend,
                )
                continue
            if allowlist is None:
                filtered[key] = value
            elif key in allowlist:
                mapped_key = name_map.get(key, key)
                filtered[mapped_key] = value
            else:
                logger.info(
                    "Dropping unsupported param '%s' for backend '%s'",
                    key,
                    backend,
                )

        _omit_nonpositive_token_limits(filtered)
        if backend == "openai":
            _dedupe_openai_token_limits(filtered)

        lifecycle = provider.get("lifecycle")
        lc_type = lifecycle.get("type") if lifecycle else None

        try:
            text = self._chat_completion(
                provider,
                messages,
                filtered,
                backend=backend,
                model=model,
                url=url,
                lifecycle=lifecycle,
                lc_type=lc_type,
                skip_unload=skip_unload,
            )
        except BaseException as exc:
            if unload_on_interrupt and _is_processing_interrupt(exc):
                # Cancel aborts the chain. Unload only when a lifecycle is
                # embedded (Manage VRAM ON or a legacy lifecycle). OFF embeds
                # nothing, so this cannot override that policy.
                if lifecycle:
                    logger.info(
                        "Interrupt unload requested; lifecycle present "
                        "for backend '%s'",
                        backend,
                    )
                self._unload_managed_model(provider, model, backend)
            raise

        # Unload model if last in chain and lifecycle is active.
        if not skip_unload:
            self._unload_managed_model(provider, model, backend)

        return text

    def _resolve_loaded_model(self, url: str, backend: str) -> str:
        """Turn ``USE_LOADED_MODEL`` into the id the host is serving."""
        loaded = sync_resolve_loaded_model(url, backend)
        if loaded:
            logger.info("Using loaded model '%s' on %s", loaded, backend)
            return loaded
        if backend == "text_gen_webui":
            # Textgen chat ignores ``model`` and answers with the resident
            # checkpoint; ``model/info`` needs an API key to name it.
            return ""
        if backend == "openai":
            raise RuntimeError(
                f"[llm-bikeshed] {backend} at {url} has no loaded model. "
                "Pick a model from the dropdown."
            )
        raise RuntimeError(
            f"[llm-bikeshed] {backend} at {url} reports no loaded model. "
            "Load one on the host, or pick a model from the dropdown."
        )

    def _chat_completion(
        self,
        provider: dict,
        messages: list[dict],
        filtered: dict,
        *,
        backend: str,
        model: str,
        url: str,
        lifecycle: dict | None,
        lc_type: str | None,
        skip_unload: bool,
    ) -> str:
        """Load if needed, POST chat completions, return message text."""
        # Textgen does not JIT-load on chat. Load the selected model when the
        # provider allows it (Textgen provider manage_model_memory, or OAI
        # Compatible auto-load at Textgen URLs). Unload stays lifecycle-gated.
        load_before = provider.get("load_before_generate")
        if load_before is None and backend == "text_gen_webui":
            load_before = True
        if (
            backend == "text_gen_webui"
            and load_before
            and not _is_placeholder_model(model)
        ):
            self._ensure_model_loaded(provider, model)
        elif lifecycle and lc_type == "lm_studio" and backend == "lm_studio":
            self._ensure_model_loaded_lm_studio(
                provider, model, lifecycle,
            )
        elif lifecycle and lc_type != backend:
            logger.info(
                "Lifecycle type '%s' doesn't match backend '%s'"
                " — skipping model management",
                lc_type,
                backend,
            )

        # Build request payload. Sampling keys already filtered; seed stays
        # when the caller set it (including 0). No cloud-only strip.
        payload: dict = {
            "model": model,
            "messages": messages,
            "stream": False,
            **filtered,
        }

        # Handle LM Studio TTL for model memory management.
        if lifecycle and lc_type == "lm_studio" and backend == "lm_studio":
            ttl = lifecycle.get("ttl")
            if ttl is not None:
                if skip_unload:
                    ttl = max(ttl * 10, 300)
                payload["ttl"] = ttl

        # Build headers with optional auth.
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            **self._auth_headers(provider),
        }

        # Send request.
        endpoint = f"{url.rstrip('/')}/v1/chat/completions"
        timeout = provider.get("timeout", 120)
        post_kwargs: dict = {
            "json": payload,
            "headers": headers,
            "timeout": timeout,
        }
        if backend == "text_gen_webui":
            post_kwargs["on_interrupt"] = lambda: self._stop_generation_textgen(
                provider
            )
        response = _safe_post(endpoint, backend, **post_kwargs)

        _raise_on_error(response, backend, endpoint)

        data = response.json()
        return data["choices"][0]["message"]["content"]

    def _unload_managed_model(
        self, provider: dict, model: str, backend: str
    ) -> None:
        """Unload when the provider embedded a matching lifecycle.

        No lifecycle (Connection Manage VRAM OFF, or a host with no pack
        unload path) is a no-op.
        """
        lifecycle = provider.get("lifecycle")
        if not lifecycle:
            return
        lc_type = lifecycle.get("type")
        if lc_type == "text_gen_webui" and backend == "text_gen_webui":
            self._unload_model_text_gen_webui(provider)
        elif lc_type == "lm_studio" and backend == "lm_studio":
            self._unload_model_lm_studio(provider, model)

    def _auth_headers(self, provider: dict) -> dict[str, str]:
        """Build headers for routes gated by Textgen ``--api-key`` (e.g. chat).

        On Textgen, ``GET /v1/internal/model/info`` is also API-key gated (not
        admin). If only ``admin_key`` is set in config, Bearer admin is wrong
        for that route when the server also has a distinct ``--api-key``.
        """
        api_key, admin_key = resolve_provider_auth(provider)
        key = api_key
        if provider.get("backend") == "text_gen_webui":
            key = api_key or admin_key
        if key:
            return {"Authorization": f"Bearer {key}"}
        return {}

    def _admin_headers(self, provider: dict) -> dict[str, str]:
        """Build headers for Textgen internal list/load/unload (``--admin-key``)."""
        api_key, admin_key = resolve_provider_auth(provider)
        key = admin_key or api_key
        if key:
            return {"Authorization": f"Bearer {key}"}
        return {}

    # ── LM Studio model management ──────────────────────────────────
    # See docs/research/lm-studio-lifecycle-verified.md

    def _resolve_lm_studio_instance_id(
        self, provider: dict, model: str
    ) -> str | None:
        """Return loaded ``instance_id`` for *model*, or None if not loaded."""
        url = provider["url"]
        headers = self._auth_headers(provider)
        timeout = provider.get("timeout", 120)
        try:
            resp = _safe_get(
                f"{url}/api/v1/models",
                "lm_studio",
                headers=headers,
                timeout=timeout,
            )
            if not resp.ok:
                return None
            for key, instances in _iter_lm_studio_model_entries(resp.json()):
                if key != model or not instances:
                    continue
                inst_id = instances[0].get("id")
                return str(inst_id) if inst_id is not None else None
        except requests.RequestException:
            return None
        return None

    def _ensure_model_loaded_lm_studio(
        self, provider: dict, model: str, lifecycle: dict | None = None
    ) -> None:
        """Check if model is loaded with correct context_length, load if needed."""
        url = provider["url"]
        headers = self._auth_headers(provider)
        timeout = provider.get("timeout", 120)
        desired_ctx = lifecycle.get("context_length") if lifecycle else None

        # Check current state via /api/v1/models.
        try:
            resp = _safe_get(
                f"{url}/api/v1/models",
                "lm_studio",
                headers=headers,
                timeout=timeout,
            )
            if resp.ok:
                for key, instances in _iter_lm_studio_model_entries(resp.json()):
                    if key != model:
                        continue
                    if not instances:
                        break  # Model known but not loaded
                    # Model is loaded — check context_length if we care.
                    if desired_ctx is None:
                        return  # Loaded, no ctx requirement
                    inst_cfg = instances[0].get("config", {})
                    if inst_cfg.get("context_length") == desired_ctx:
                        return  # Loaded with correct ctx
                    # Wrong context_length — unload and reload.
                    logger.info(
                        "LM Studio model '%s' loaded with ctx=%s, need %s — reloading",
                        model,
                        inst_cfg.get("context_length"),
                        desired_ctx,
                    )
                    inst_id = instances[0].get("id")
                    self._unload_model_lm_studio(
                        provider,
                        model,
                        instance_id=str(inst_id) if inst_id is not None else None,
                    )
                    break
        except requests.RequestException:
            pass  # Proceed to load attempt

        # Load model with optional context_length.
        load_payload: dict = {"model": model}
        if desired_ctx is not None:
            load_payload["context_length"] = desired_ctx
        load_payload["echo_load_config"] = True

        logger.info(
            "Loading model '%s' on LM Studio%s...",
            model,
            f" (ctx={desired_ctx})" if desired_ctx else "",
        )
        load_url = f"{url}/api/v1/models/load"
        load_resp = _safe_post(
            load_url,
            "lm_studio",
            json=load_payload,
            headers=headers,
            timeout=timeout,
        )
        _raise_on_error(load_resp, "lm_studio", load_url)

    def _unload_model_lm_studio(
        self,
        provider: dict,
        model: str,
        *,
        instance_id: str | None = None,
    ) -> None:
        """Unload model from LM Studio.

        Uses bare ``requests.post`` (not interruptible) — post-generation cleanup
        after ComfyUI already unblocked; same pattern as Textgen unload.
        """
        url = provider["url"]
        headers = self._auth_headers(provider)
        resolved = instance_id or self._resolve_lm_studio_instance_id(
            provider, model
        )
        unload_id = resolved or model
        try:
            requests.post(
                f"{url}/api/v1/models/unload",
                json={"instance_id": unload_id},
                headers=headers,
                timeout=30,
            )
        except requests.ConnectionError:
            logger.warning(
                "LM Studio is offline at %s — skipping unload", url
            )
        except requests.Timeout:
            logger.warning(
                "LM Studio unload timed out at %s", url
            )
        except requests.RequestException as e:
            logger.warning("Failed to unload LM Studio model: %s", e)

    # ── text-gen-webui model management ──────────────────────────────
    # See docs/research/textgen-lifecycle-verified.md (API key: model/info + chat;
    # admin key: internal model list / load / unload).

    def _ensure_model_loaded(self, provider: dict, model: str) -> None:
        """Check if correct model is loaded on text-gen-webui, load if needed."""
        url = provider["url"]
        info_headers = self._auth_headers(provider)
        load_headers = self._admin_headers(provider)
        timeout = provider.get("timeout", 120)

        # Check currently loaded model.
        try:
            info_resp = _safe_get(
                f"{url}/v1/internal/model/info",
                "text_gen_webui",
                headers=info_headers,
                timeout=timeout,
            )
            if not info_resp.ok:
                raise requests.HTTPError(response=info_resp)
            raw = info_resp.json().get("model_name", "")
            current = (
                None
                if raw is None
                else (None if str(raw).strip().lower() in ("", "none") else str(raw))
            )
            if current == model:
                return  # Already loaded
        except requests.RequestException:
            pass  # Proceed to load attempt

        logger.info("Loading model '%s' on text-gen-webui...", model)
        load_url = f"{url}/v1/internal/model/load"
        load_resp = _safe_post(
            load_url,
            "text_gen_webui",
            json={"model_name": model},
            headers=load_headers,
            timeout=timeout,
        )
        _raise_on_error(load_resp, "text_gen_webui", load_url)

    def _stop_generation_textgen(self, provider: dict) -> None:
        """Ask Textgen to stop in-flight generation (ComfyUI Cancel).

        Uses ``POST /v1/internal/stop-generation`` (API key when configured).
        See ``docs/research/textgen-lifecycle-verified.md``.
        """
        url = provider["url"]
        headers = self._auth_headers(provider)
        stop_url = f"{url.rstrip('/')}/v1/internal/stop-generation"
        try:
            requests.post(stop_url, headers=headers, timeout=5)
        except requests.RequestException as exc:
            logger.warning(
                "Textgen stop-generation failed at %s: %s", stop_url, exc
            )

    def _unload_model_text_gen_webui(self, provider: dict) -> None:
        """Unload current model from text-gen-webui."""
        url = provider["url"]
        headers = self._admin_headers(provider)
        try:
            requests.post(
                f"{url}/v1/internal/model/unload",
                headers=headers,
                timeout=30,
            )
        except requests.ConnectionError:
            logger.warning(
                "text_gen_webui is offline at %s — skipping unload", url
            )
        except requests.Timeout:
            logger.warning(
                "text_gen_webui unload timed out at %s", url
            )
        except requests.RequestException as e:
            logger.warning("Failed to unload model: %s", e)
