"""HTTP helpers to list models from LLM backends (PromptServer + unit tests)."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

import requests

try:
    from .detection import detect_backend, normalize_oai_base_url
except ImportError:
    from detection import detect_backend, normalize_oai_base_url

logger = logging.getLogger("llm-bikeshed")

# Model COMBO choice: send whatever the host has loaded at generate time.
USE_LOADED_MODEL = "(use loaded model)"

# URL (normalized) -> monotonic time of last WARNING for connection refused
_refused_warn_at: dict[str, float] = {}


def _is_likely_connection_refused(exc: BaseException) -> bool:
    if isinstance(exc, requests.ConnectionError):
        return True
    errno = getattr(exc, "errno", None)
    if errno is not None and int(errno) in (111, 61, 10061):
        return True
    msg = str(exc).lower()
    return "connection refused" in msg or "actively refused" in msg


def _log_transport_fail(where: str, url: str, exc: BaseException) -> None:
    """Log unreachable hosts: first hit WARNING, repeats within 30s DEBUG."""
    if not _is_likely_connection_refused(exc):
        logger.info("%s failed (%s): %s", where, url, exc)
        return
    key = url.strip()
    now = time.monotonic()
    prev = _refused_warn_at.get(key)
    if prev is None or (now - prev) >= 30.0:
        logger.warning("%s: unreachable (%s): %s", where, url, exc)
        _refused_warn_at[key] = now
    else:
        logger.debug("%s: repeated unreachable (%s)", where, url)


def _unique_keys(*candidates: str | None) -> list[str]:
    """Deduplicate non-empty key strings preserving order."""
    out: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _model_ids_from_oai_models_body(data: dict) -> list[str]:
    """Extract model id strings from common OpenAI-style JSON shapes."""
    ids: list[str] = []
    rows = data.get("data")
    if isinstance(rows, list):
        for item in rows:
            if isinstance(item, str):
                ids.append(item)
            elif isinstance(item, dict):
                mid = item.get("id")
                if mid is not None:
                    ids.append(str(mid))
    if not ids:
        rows = data.get("models")
        if isinstance(rows, list):
            for item in rows:
                if isinstance(item, str):
                    ids.append(item)
                elif isinstance(item, dict):
                    mid = item.get("id") or item.get("name")
                    if mid is not None:
                        ids.append(str(mid))
    return [x for x in ids if x]


def _loaded_model_ids_from_oai_models_body(data: dict) -> list[str]:
    """Return model ids marked ``status.value == loaded`` (llama.cpp router mode)."""
    loaded: list[str] = []
    rows = data.get("data")
    if not isinstance(rows, list):
        return loaded
    for item in rows:
        if not isinstance(item, dict):
            continue
        status = item.get("status")
        if not isinstance(status, dict) or status.get("value") != "loaded":
            continue
        mid = item.get("id")
        if mid is not None:
            loaded.append(str(mid))
    return loaded


def _loaded_model_from_lm_studio_rest(body: dict) -> str | None:
    """First model key with a non-empty ``loaded_instances`` list."""
    models = body.get("models")
    if not isinstance(models, list):
        return None
    for item in models:
        if not isinstance(item, dict):
            continue
        instances = item.get("loaded_instances")
        if not isinstance(instances, list) or not instances:
            continue
        key = item.get("key")
        if key is not None:
            return str(key)
    return None


def _fetch_lm_studio_loaded_model(
    url: str, api_key: str | None = None, timeout: int = 10
) -> str | None:
    """``GET /api/v1/models`` — first loaded model key, if any."""
    url = normalize_oai_base_url(url)
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        response = requests.get(
            f"{url.rstrip('/')}/api/v1/models",
            headers=headers,
            timeout=timeout,
        )
        if not response.ok:
            return None
        data = response.json()
        if not isinstance(data, dict):
            return None
        return _loaded_model_from_lm_studio_rest(data)
    except requests.RequestException as e:
        _log_transport_fail("LM Studio loaded model", url, e)
        return None
    except (TypeError, ValueError, KeyError):
        return None


def _fetch_loaded_model_from_oai_models(
    url: str, api_key: str | None = None, timeout: int = 10
) -> str | None:
    """Parse ``GET /v1/models`` for llama.cpp-style loaded status or a sole model."""
    url = normalize_oai_base_url(url)
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        response = requests.get(
            f"{url.rstrip('/')}/v1/models",
            headers=headers,
            timeout=timeout,
        )
        if not response.ok:
            return None
        data = response.json()
        if not isinstance(data, dict):
            return None
        loaded = _loaded_model_ids_from_oai_models_body(data)
        if loaded:
            return loaded[0]
        ids = _model_ids_from_oai_models_body(data)
        if len(ids) == 1:
            return ids[0]
        return None
    except requests.RequestException as e:
        _log_transport_fail("OAI-compat loaded model", url, e)
        return None
    except (TypeError, ValueError, KeyError):
        return None


def _model_names_from_textgen_internal_list(data: dict) -> list[str]:
    """Parse ``model_names`` from text-generation-webui internal list JSON."""
    names = data.get("model_names")
    if not isinstance(names, list):
        return []
    return [str(x) for x in names if x]


def _normalize_textgen_loaded_model_name(name: object) -> str | None:
    """Return a displayable loaded-model name, or None if VRAM is idle."""
    if name is None:
        return None
    s = str(name).strip()
    if not s or s.lower() == "none":
        return None
    return s


# Textgen internal HTTP + auth split: docs/research/textgen-lifecycle-verified.md


def _fetch_textgen_loaded_model_from_info(
    url: str,
    api_key: str | None = None,
    timeout: int = 10,
) -> str | None:
    """``GET /v1/internal/model/info`` (Textgen ``--api-key`` when set)."""
    url = normalize_oai_base_url(url)
    endpoint = f"{url.rstrip('/')}/v1/internal/model/info"
    if not api_key:
        return None
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    try:
        response = requests.get(endpoint, headers=headers, timeout=timeout)
        if not response.ok:
            return None
        data = response.json()
        if not isinstance(data, dict):
            return None
        return _normalize_textgen_loaded_model_name(data.get("model_name"))
    except requests.RequestException as e:
        _log_transport_fail("Textgen model/info", url, e)
        return None
    except (TypeError, ValueError, KeyError):
        return None


def _fetch_models_text_gen_internal(
    url: str,
    admin_key: str | None = None,
    api_key: str | None = None,
    timeout: int = 10,
) -> list[str]:
    """Fetch model names from text-generation-webui ``GET /v1/internal/model/list``.

    The OpenAI-compatible ``/v1/models`` route on Textgen often omits or
    misrepresents on-disk models; the internal list matches the UI.

    When a key is configured, try Bearer auth first (avoids an extra failing
    unauthenticated round-trip on locked-down instances).
    """
    url = normalize_oai_base_url(url)
    endpoint = f"{url.rstrip('/')}/v1/internal/model/list"
    header_sets: list[dict[str, str]] = []
    for key in _unique_keys(admin_key, api_key):
        header_sets.append(
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            }
        )
    header_sets.append({"Content-Type": "application/json"})

    last_status: int | None = None
    for headers in header_sets:
        try:
            response = requests.get(endpoint, headers=headers, timeout=timeout)
            if not response.ok:
                last_status = response.status_code
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                return []
            out = _model_names_from_textgen_internal_list(data)
            if out:
                return out
        except requests.HTTPError as e:
            if e.response is not None:
                last_status = e.response.status_code
            if e.response is not None and e.response.status_code in (401, 403):
                continue
            logger.info("Textgen internal model list failed (%s): %s", url, e)
        except requests.RequestException as e:
            _log_transport_fail("Textgen internal model list", url, e)
        except (KeyError, TypeError, ValueError) as e:
            logger.info("Textgen internal model list parse error: %s", e)
    if last_status is not None:
        logger.info(
            "Textgen internal model list got no names from %s (last HTTP %s)",
            url,
            last_status,
        )
    return []


def _fetch_models_oai_compat(
    url: str, api_key: str | None = None, timeout: int = 10
) -> list[str]:
    """Fetch model IDs from any OAI-compatible ``GET /v1/models`` endpoint.

    Works for LM Studio, OpenAI, Textgen (via its OAI-compat layer),
    llama.cpp, and any other endpoint that returns ``{data: [{id: ...}]}``.

    Raises ``requests.HTTPError`` on 401/403 so callers can retry with auth.
    """
    url = normalize_oai_base_url(url)
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        response = requests.get(
            f"{url.rstrip('/')}/v1/models", headers=headers, timeout=timeout
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            return []
        return _model_ids_from_oai_models_body(data)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code in (401, 403):
            raise
        logger.info("OAI-compat model fetch failed (%s): %s", url, e)
        return []
    except requests.RequestException as e:
        _log_transport_fail("OAI-compat model fetch", url, e)
        return []
    except (KeyError, TypeError, ValueError) as e:
        logger.info("OAI-compat model response parse error: %s", e)
        return []


def _sync_resolve_textgen_models(url: str) -> tuple[list[str], str, str | None]:
    """List Textgen models without ``detect_backend`` (dedicated provider / UI).

    Uses internal ``model/list`` + ``model/info`` first, then ``/v1/models``
    with key retries. Backend id in the tuple is always ``text_gen_webui``.
    Auth keys come from the same helpers as generate (``get_textgen_auth_keys`` /
    ``api_keys_for_backend``).
    """
    try:
        from .config import get_textgen_auth_keys
        from .config.auth import api_keys_for_backend
    except ImportError:
        try:
            from config import get_textgen_auth_keys
            from config.auth import api_keys_for_backend
        except ImportError:
            get_textgen_auth_keys = None  # type: ignore[assignment]
            api_keys_for_backend = None  # type: ignore[assignment]

    tk, ak = None, None
    if get_textgen_auth_keys is not None:
        tk, ak = get_textgen_auth_keys()

    loaded_early: str | None = None
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_i = pool.submit(
            _fetch_models_text_gen_internal,
            url, admin_key=ak, api_key=tk,
        )
        fut_l = pool.submit(
            _fetch_textgen_loaded_model_from_info, url, api_key=tk,
        )
        internal = fut_i.result()
        loaded_early = fut_l.result()
    if internal:
        return internal, "text_gen_webui", loaded_early

    try:
        models = _fetch_models_oai_compat(url, api_key=tk)
    except requests.HTTPError:
        models = []
        keys_to_try: list[str] = []
        if api_keys_for_backend is not None:
            keys_to_try = api_keys_for_backend("text_gen_webui")
        for key in keys_to_try:
            try:
                models = _fetch_models_oai_compat(url, api_key=key)
                if models:
                    break
            except requests.HTTPError:
                continue
        if not models:
            logger.info(
                "Textgen model list: no models from %s after internal list and "
                "/v1/models key retries — check API key in config "
                "(providers.text_gen_webui or oai_compat)",
                url,
            )
    return models, "text_gen_webui", loaded_early


def _sync_resolve_oai_compat_models(url: str) -> tuple[list[str], str, str | None]:
    """Resolve model IDs and backend id for the OAI-compat dropdown.

    Returns:
        ``(model_ids, backend, loaded_model)`` where ``backend`` matches
        ``detection.detect_backend``. For Textgen, ``loaded_model`` is parsed from
        ``GET /v1/internal/model/info`` when an API key is available; otherwise
        ``None``.

    Auth uses the same ``resolve_provider_auth`` / ``api_keys_for_backend``
    chain as generate so a key only under ``oai_compat`` works for LM Studio /
    llama.cpp list and chat alike.
    """
    try:
        from .config.auth import api_keys_for_backend, resolve_provider_auth
    except ImportError:
        try:
            from config.auth import api_keys_for_backend, resolve_provider_auth
        except ImportError:
            api_keys_for_backend = None  # type: ignore[assignment]
            resolve_provider_auth = None  # type: ignore[assignment]

    api_key_prelim = None
    if resolve_provider_auth is not None:
        api_key_prelim, _ = resolve_provider_auth({"backend": "oai_compat"})
    backend = detect_backend(url, api_key=api_key_prelim)

    if backend == "text_gen_webui":
        return _sync_resolve_textgen_models(url)

    loaded_model: str | None = None
    resolved_key: str | None = None
    if resolve_provider_auth is not None:
        resolved_key, _ = resolve_provider_auth({"backend": backend})
    else:
        resolved_key = api_key_prelim

    try:
        models = _fetch_models_oai_compat(url, api_key=resolved_key)
    except requests.HTTPError:
        models = []
        keys_to_try: list[str] = []
        if api_keys_for_backend is not None:
            keys_to_try = api_keys_for_backend(backend)
        for key in keys_to_try:
            if key == resolved_key:
                continue
            try:
                models = _fetch_models_oai_compat(url, api_key=key)
                if models:
                    resolved_key = key
                    break
            except requests.HTTPError:
                continue
        if not models:
            logger.info(
                "OAI-compat: no models from %s after /v1/models key retries — "
                "check API key in config on this ComfyUI host "
                "(providers.%s or providers.oai_compat)",
                url,
                backend,
            )

    if backend == "lm_studio":
        loaded_model = _fetch_lm_studio_loaded_model(url, api_key=resolved_key)
    elif backend in ("llamacpp", "generic", "openai"):
        loaded_model = _fetch_loaded_model_from_oai_models(
            url, api_key=resolved_key,
        )

    return models, backend, loaded_model


def sync_resolve_loaded_model(url: str, backend: str) -> str | None:
    """Model id the host is serving right now, for ``USE_LOADED_MODEL``.

    Same probes as the ``loaded_model`` status line. OpenAI cloud has no
    loaded model, so it always returns ``None``.
    """
    try:
        from .config.auth import resolve_provider_auth
    except ImportError:
        from config.auth import resolve_provider_auth

    if backend == "openai":
        return None
    api_key, _ = resolve_provider_auth({"backend": backend})
    if backend == "text_gen_webui":
        return _fetch_textgen_loaded_model_from_info(url, api_key=api_key)
    if backend == "lm_studio":
        return _fetch_lm_studio_loaded_model(url, api_key=api_key)
    return _fetch_loaded_model_from_oai_models(url, api_key=api_key)


def _vision_from_architecture(item: dict) -> bool | None:
    """``architecture.input_modalities`` (llama.cpp ``/v1/models`` and router)."""
    arch = item.get("architecture")
    if not isinstance(arch, dict):
        return None
    modalities = arch.get("input_modalities")
    if not isinstance(modalities, list):
        return None
    return "image" in modalities


def _vision_from_oai_models_body(data: dict) -> bool | None:
    """Vision flag of the loaded (or sole) model in a ``/v1/models`` body."""
    rows = data.get("data")
    if not isinstance(rows, list):
        return None
    items = [r for r in rows if isinstance(r, dict)]
    for item in items:
        status = item.get("status")
        if isinstance(status, dict) and status.get("value") == "loaded":
            return _vision_from_architecture(item)
    if len(items) == 1:
        return _vision_from_architecture(items[0])
    return None


def _vision_from_llamacpp_props(data: dict) -> bool | None:
    """``GET /props`` ``modalities.vision`` (llama.cpp without ``architecture``)."""
    modalities = data.get("modalities")
    if not isinstance(modalities, dict):
        return None
    vision = modalities.get("vision")
    return vision if isinstance(vision, bool) else None


def _vision_from_lm_studio_rest(body: dict) -> bool | None:
    """``capabilities.vision`` of the first model with loaded instances."""
    models = body.get("models")
    if not isinstance(models, list):
        return None
    for item in models:
        if not isinstance(item, dict):
            continue
        instances = item.get("loaded_instances")
        if not isinstance(instances, list) or not instances:
            continue
        caps = item.get("capabilities")
        if not isinstance(caps, dict):
            return None
        vision = caps.get("vision")
        return vision if isinstance(vision, bool) else None
    return None


def _fetch_json(
    url: str, path: str, api_key: str | None, where: str, timeout: int = 10
) -> dict | None:
    """GET ``{url}{path}`` and return a JSON object body, else ``None``."""
    url = normalize_oai_base_url(url)
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        response = requests.get(
            f"{url.rstrip('/')}{path}", headers=headers, timeout=timeout,
        )
        if not response.ok:
            return None
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as e:
        _log_transport_fail(where, url, e)
        return None
    except (TypeError, ValueError):
        return None


def sync_resolve_vision(url: str, backend: str) -> bool | None:
    """Whether the model the host is serving accepts image input.

    ``None`` means the host does not say: OpenAI cloud, Textgen, no model
    loaded, or a host without capability metadata.
    """
    try:
        from .config.auth import resolve_provider_auth
    except ImportError:
        from config.auth import resolve_provider_auth

    if backend in ("openai", "text_gen_webui"):
        return None
    api_key, _ = resolve_provider_auth({"backend": backend})
    if backend == "lm_studio":
        body = _fetch_json(url, "/api/v1/models", api_key, "LM Studio vision")
        return _vision_from_lm_studio_rest(body) if body else None
    body = _fetch_json(url, "/v1/models", api_key, "OAI-compat vision")
    vision = _vision_from_oai_models_body(body) if body else None
    if vision is None:
        props = _fetch_json(url, "/props", api_key, "llama.cpp props")
        vision = _vision_from_llamacpp_props(props) if props else None
    return vision


def _is_placeholder_model_name(name: str) -> bool:
    s = (name or "").strip()
    return not s or s.startswith("(")


def sync_ensure_model_loaded(
    url: str, model: str, backend: str | None = None, timeout: int = 120
) -> tuple[bool, str | None]:
    """Load *model* on backends that require an explicit load before chat.

    Returns ``(True, None)`` on success, else ``(False, error_message)``.
  """
    name = (model or "").strip()
    if _is_placeholder_model_name(name):
        return False, "invalid or placeholder model name"

    url_n = normalize_oai_base_url(url)
    try:
        from .config.auth import resolve_provider_auth
    except ImportError:
        try:
            from config.auth import resolve_provider_auth
        except ImportError:
            resolve_provider_auth = None  # type: ignore[assignment]

    if backend is None:
        api_prelim = None
        if resolve_provider_auth is not None:
            api_prelim, _ = resolve_provider_auth({"backend": "oai_compat"})
        backend = detect_backend(url_n, api_key=api_prelim)

    if backend == "text_gen_webui":
        return sync_textgen_load_model(url_n, name, timeout=timeout)

    if backend == "lm_studio":
        api_key = None
        if resolve_provider_auth is not None:
            api_key, _ = resolve_provider_auth({"backend": "lm_studio"})
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        try:
            response = requests.post(
                f"{url_n.rstrip('/')}/api/v1/models/load",
                json={"model": name, "echo_load_config": True},
                headers=headers,
                timeout=timeout,
            )
            if response.ok:
                return True, None
            body = (response.text or "")[:300]
            return False, f"HTTP {response.status_code}: {body}".strip()
        except requests.RequestException as e:
            _log_transport_fail("LM Studio model load", url_n, e)
            return False, str(e)

    if backend == "llamacpp":
        api_key = None
        if resolve_provider_auth is not None:
            api_key, _ = resolve_provider_auth({"backend": "llamacpp"})
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        try:
            response = requests.post(
                f"{url_n.rstrip('/')}/models/load",
                json={"model": name},
                headers=headers,
                timeout=timeout,
            )
            if response.ok:
                return True, None
            body = (response.text or "")[:300]
            return False, f"HTTP {response.status_code}: {body}".strip()
        except requests.RequestException as e:
            _log_transport_fail("llama.cpp model load", url_n, e)
            return False, str(e)

    return False, f"backend {backend!r} does not support explicit model load"


def sync_textgen_load_model(
    url: str, model: str, timeout: int = 120
) -> tuple[bool, str | None]:
    """POST ``/v1/internal/model/load`` on Textgen (admin Bearer from config).

    Returns ``(True, None)`` on HTTP success, else ``(False, error_message)``.
    """
    name = (model or "").strip()
    if _is_placeholder_model_name(name):
        return False, "invalid or placeholder model name"

    try:
        from .config import get_textgen_auth_keys
        from .config.auth import resolve_provider_auth
    except ImportError:
        try:
            from config import get_textgen_auth_keys
            from config.auth import resolve_provider_auth
        except ImportError:
            get_textgen_auth_keys = None  # type: ignore[assignment]
            resolve_provider_auth = None  # type: ignore[assignment]

    url_n = normalize_oai_base_url(url)
    api_prelim = None
    if resolve_provider_auth is not None:
        api_prelim, _ = resolve_provider_auth({"backend": "oai_compat"})
    backend = detect_backend(url_n, api_key=api_prelim)
    if backend != "text_gen_webui":
        return False, f"backend is {backend!r}, not Textgen"

    tk, ak = (None, None)
    if get_textgen_auth_keys is not None:
        tk, ak = get_textgen_auth_keys()

    endpoint = f"{url_n.rstrip('/')}/v1/internal/model/load"
    header_sets: list[dict[str, str]] = []
    for key in _unique_keys(ak, tk):
        header_sets.append(
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            },
        )
    header_sets.append({"Content-Type": "application/json"})

    last_err: str | None = None
    for headers in header_sets:
        try:
            response = requests.post(
                endpoint,
                json={"model_name": name},
                headers=headers,
                timeout=timeout,
            )
            if response.status_code in (401, 403):
                last_err = f"HTTP {response.status_code}"
                continue
            if response.ok:
                return True, None
            body = (response.text or "")[:300]
            return False, f"HTTP {response.status_code}: {body}".strip()
        except requests.RequestException as e:
            _log_transport_fail("Textgen model load", url_n, e)
            last_err = str(e)
    return False, last_err or "load failed"

def sync_resolve_connection_models(
    url: str,
    effective_backend: str,
    *,
    catalog: bool,
) -> tuple[list[str], str, str | None]:
    """List models for LLM Connection using the *effective* backend rules.

    Non-catalog modes (llama.cpp / generic) return an empty list — the UI uses
    a free-text model id. Catalog modes reuse Textgen-internal or OAI list paths.
    """
    if not catalog:
        return [], effective_backend, None
    if effective_backend == "text_gen_webui":
        models, _backend, loaded = _sync_resolve_textgen_models(url)
        return models, effective_backend, loaded
    models, _detected, loaded = _sync_resolve_oai_compat_models(url)
    return models, effective_backend, loaded

