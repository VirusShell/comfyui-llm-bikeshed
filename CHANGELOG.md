# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **LLM Generate (Advanced)** image inputs for vision models: up to 10 optional IMAGE slots (`image_1`…`image_10`) that grow as you connect them. Images go into the user turn ahead of the prompt, in slot order, as base64 PNG `image_url` parts on `/v1/chat/completions`. A batch sends one image per frame; transparency is flattened onto white. New face widget `image_max_side` (default 1024, `0` = native) caps the longest side before sending. New face toggle `label_images` (default on) puts a Qwen-style `<imageN>` tag before each image when two or more are sent (a single image goes unlabeled), N being its slot number (`image_3` is `<image3>` even with `image_2` empty; batches add ` frame N`). Textgen, which moves images ahead of all text, gets one `Attached images, in order: …` line before the prompt instead. Off sends bare images. With no image connected the request is unchanged. Images are not carried in `meta`. Built for prompt-building with vision models such as the Qwen-Image 2.1 edit Prompt Enhancer on `llama-server` with `--mmproj`.
- **LLM Connection** `vision:` status line: says whether the loaded model accepts images (`yes` / `no` / `unknown`). `POST /llm-bikeshed/models/connection` now returns `vision` (`true` / `false` / `null`). Read from llama.cpp `GET /v1/models` `architecture.input_modalities` (falling back to `GET /props` `modalities.vision`) and LM Studio `GET /api/v1/models` `capabilities.vision`. Textgen and OpenAI do not report it.
- **LLM Provider: OAI Compatible** model choice `(use loaded model)`, now the default and the top of the refreshed list. At generate time the adapter asks the host what it is serving (LM Studio `loaded_instances`, Textgen `model/info`, llama.cpp / generic `GET /v1/models`) and sends that id. It never loads another model, and on Textgen it skips the force-load this node used to do. If nothing is loaded, generate fails with a clear message. Textgen without an API key sends an empty `model`, because Textgen chat answers with the resident checkpoint anyway. Not offered for OpenAI cloud. A saved model that is no longer on the host now falls back to `(use loaded model)` instead of the first catalog id. Picking a named model, or wiring `model_fallback`, behaves as before.

### Changed
- **LLM Generate (Advanced)** moved to the ComfyUI V3 node schema (`comfy_api.latest`), because autogrow inputs exist only in V3. Same node ID, same face widgets in the same order (`image_max_side` and `label_images` are appended after `seed`), same `text` / `meta` outputs, same always-rerun behaviour, `unload_on_interrupt` property, and chain-aware unload. Still registered through `NODE_CLASS_MAPPINGS`; every other node stays V1. Requires a ComfyUI with `comfy_api.latest` autogrow support (built against 0.49.3). Dev extras add `numpy` and `Pillow` for the image-encoding tests.
- Docs: custom-node and frontend work points at the [ComfyUI frontend extensions docs](https://github.com/Comfy-Org/ComfyUI_frontend/tree/main/docs/extensions) (`AGENTS.md`, `CODEBASE.md`, `CONTRIBUTING.md`, `.cursor/rules/comfyui-extensions.mdc`). `.cursor/` stays in git and is excluded from the registry archive. No version bump.
- Docs: R-1 / Q11 research on selected `model` vs loaded model per backend ([`docs/research/r1-q11-model-vs-loaded.md`](docs/research/r1-q11-model-vs-loaded.md)). Findings only. No select→default sync, no version bump.
- Docs honesty scrub (no version bump): [`WORKLIST.md`](WORKLIST.md) is the live queue. The resolution tracker, concept doc, and product-direction note are marked historical or candidate sources. Older notes that still described model-pick preload, always-on lifecycle embed, an open unload-on-cancel choice, in-progress relative imports, or publish-action `@main` now say what shipped (Q6, A-25, Q5, relative imports, action SHA pin).

### Removed
- Docs honesty cleanup (no version bump): superseded notes that are not the live queue. `docs/old/` (`CONCEPT.md`, `RESEARCH_BRIEF.md`, `COMFYUI_NODE_REFERENCE.md`), `docs/thorough-audit-2026-04-27.md`, `docs/design_review_update_2026-03-10.md`, `docs/qol-backlog.md` (items already on WORKLIST Deferred), `docs/proposals/textgen-rehaul.md`, `docs/proposals/textgen-rehaul-tasks.md` (did not ship), and `docs/proposals/ollama-removal-plan.md` (shipped in [0.3.0]; this changelog is the record). DOC-1 and DOC-2 stay ask-first. The in-repo general Comfy node reference is gone.

## [1.1.0] - 2026-09-28

### Changed
- **A-25 / D-2 / Manage VRAM** - **LLM Connection** uses one `manage_model_memory` toggle (default ON, UI label Manage VRAM). Textgen ON/OFF is the existing load-before / unload-after path. LM Studio ON keeps TTL and `context_length`; OFF embeds no lifecycle. The toggle is hidden for OpenAI, generic, and llama.cpp (router `/models/load` + `/models/unload` are not verified; chat still works; status says so). `POST /llm-bikeshed/models/connection` returns `manage_vram`. Model pick still does not load (Vir Q6). Legacy Provider and Lifecycle nodes stay registered.
- **Generate face (Q4 / max_tokens)** - **LLM Generate (Advanced)** is the intended spine. It keeps optional `provider` / `options` / `meta`, and adds face `max_tokens` above `seed` (default 1024). **LLM Generate (Basic)** stays registered. Temperature stays on Basic and on Options; it was not added to Advanced. Neither node was unregistered.
- **`max_tokens` 0** - output cap only. Widget min is 0 on Generate and on Options token fields (was 1). `0` omits that face limit (host default). On Advanced, `0` leaves an Options or meta limit in place; `1` or more replaces it. No prompt-length cap.
- **OpenAI knobs (Q9)** - the Generate face sends `max_completion_tokens` when the provider backend is `openai`, and `max_tokens` for other hosts. An Options `max_tokens` value still goes out as `max_tokens` (legacy). If both fields are set, `max_completion_tokens` wins. `seed` is sent when set, including `0`. Sampling params are not stripped for cloud. No native Anthropic.
- **Interrupt unload (Q5)** - right-click **Properties** → `unload_on_interrupt` (label "Unload on interrupt", default off) on both Generate nodes. Not a face widget. On Cancel, the pack unloads only when a lifecycle is embedded (Connection **Manage VRAM** ON, or a legacy lifecycle). Manage VRAM OFF does not unload. Queues that omit the workflow properties blob keep the default off. `js/generate_properties.js` registers the LiteGraph property.
- **DOC-3** — README, examples, and CODEBASE lead with **LLM Connection → LLM Generate (Advanced)**. No Options node on that path. Basic, Options, Provider, and Lifecycle stay registered and are documented as legacy. New example: `example_workflows/connection_generate.json` (Manage VRAM, face `max_tokens`, `seed`). `connection_basic.json` and the provider examples remain for migration. Advanced's example widgets include `max_tokens` and `seed`.
- Docs: lead README / CODEBASE / examples on **LLM Connection**; demote OAI Compatible, Textgen provider, and Lifecycle nodes to **Legacy / old graphs**; document `POST /llm-bikeshed/models/connection`.

### Fixed
- **Vir Q6 / no model-pick preload** - remove `ensure_load_on_select` from **LLM Connection** and stop select-triggered `POST /llm-bikeshed/models/ensure-loaded` in `js/llm_connection.js` and legacy `js/model_dropdown.js`. Changing the model COMBO no longer loads weights; load remains on generate / Manage VRAM. The `ensure-loaded` route stays for those paths.

## [1.0.3] - 2026-09-22

Pack version files already read **1.0.3** (no semver bump in the docs pass). Catches up CHANGELOG for tip work under that version line.

### Added
- **LLM Connection** (v4 surface) - adaptive `LLMConnection` node with `host_mode` (Auto or pinned backend), embedded Textgen / LM Studio VRAM face, secret-free status chrome, and catalog COMBO vs free-text model rules for llama.cpp / generic. Old Provider + Lifecycle nodes stay registered.
- **`POST /llm-bikeshed/models/connection`** - host_mode-aware model list + status (`detected` / `effective` / `face` / `catalog` / `auth_status` / `loaded_model`) for the Connection UI (`js/llm_connection.js`).
- **`js/llm_connection.js`** - Connection face extension (parity patterns with `model_dropdown.js`: debounced fetch, Refresh Models, read-only status widgets, ensure-loaded on select when enabled).
- Seed widgets on **LLM Generate (Advanced)** aligned to ComfyUI standard (Basic already had seed).
- Load-on-select / `POST /llm-bikeshed/models/ensure-loaded` helpers for backends that support explicit load (earlier on this version line).
- `presets/llamacpp_oai_system.txt` example system prompt for llama.cpp / OAI Compatible; `presets/README.txt` documents loader format.

### Fixed
- **Auth** - unify OAI-shaped key fallback with `oai_compat` so Refresh Models and Generate share the same resolution path.
- **CI / registry** - gate registry publish on `project.version` bumps; Ruff-friendly `version.py`; soften manual publish failures.

### Changed
- Docs: custom `/llm-bikeshed/*` client↔server routes called out as **not ComfyUI API-mode compatible**; generation remains graph dataflow (`CODEBASE.md`, README Architecture).
- `requirements.txt` now mirrors `pyproject.toml` runtime deps (`pyyaml`, `requests`) for honest git/Manager installs.
- README: llama.cpp via Connection / OAI Compatible quickstart (base URL without duplicated `/v1`).
- Docs: generate-node `IS_CHANGED` → `float("NaN")` documented as deliberate always-rerun (`CODEBASE.md`, node docstrings).
- `AGENTS.md`: short tool-neutral pointer to README / CODEBASE / docs (replaces root `CLAUDE.md`).
- Removed tracked `.claude/` and `specs/` Ralph artifacts from the git index (already gitignored).
- Docs: neutralized Claude Code / Ralph agent dialect in CODEBASE, lessons, blargh, concept, and research pointers.

## [1.0.2] - 2026-06-12

### Fixed
- **CI** - let `publish-node-action` own checkout (remove duplicate/invalid checkout flags) so registry publish can run.

## [1.0.1] - 2026-06-12

### Fixed

- **Packaging** — setuptools discovery scoped to Python modules so `pip install -e ".[dev]"` succeeds in CI (flat-layout dirs no longer break editable installs).

### Changed

- **CI** — GitHub Actions bumped to Node 24–compatible action versions (`checkout@v6`, `setup-python@v6`); registry publish pinned to `Comfy-Org/publish-node-action@1.0.1`.

## [1.0.0] - 2026-06-12

First public GitHub and ComfyUI Registry release. Core v1: OAI-compatible and Textgen providers, Basic/Advanced generation, per-provider options, lifecycle nodes, presets, and ComfyUI **Cancel** during LLM HTTP. Default branch is master.

### Security

- **Credentials no longer in execution outputs** — `LLM_PROVIDER` and `LLM_META` dicts no longer embed `api_key` / `admin_key`. Adapters resolve secrets from `config.yaml` / env at HTTP time via `config.auth.resolve_provider_auth`.
- **Removed unauthenticated `POST /llm-bikeshed/set-key`** — API keys must be set in `config.yaml` or environment variables; no runtime config writes from the browser.

### Removed

- **`write_api_key`** and **`POST /llm-bikeshed/set-key`** — unused by the frontend; posed an unauthenticated config write risk.
- **`POST /llm-bikeshed/reload-config`** — unused by the frontend; restart ComfyUI (or call `reload_config()` from Python) after editing `config.yaml`.

### Added

- **`example_workflows/`** — minimal template JSON files for basic generation, advanced options chaining, and Textgen.
- **`LICENSE`** — MIT license file (matches README and pyproject).
- **GitHub Actions CI** — `.github/workflows/test.yml` runs `pytest` and `ruff check` on push/PR.
- **`CONTRIBUTING.md`** — development setup, PR expectations, and scope notes for public GitHub contributors.
- **GitHub issue template** — minimal bug report form under `.github/ISSUE_TEMPLATE/`.

### Changed

- **Ruff cleanup** — fixed line length, unused import, and import sorting issues across the codebase.
- **Provenance audit abandoned** — backward inventory archived to `docs/the-archive/`; decision-time prevention docs remain authoritative.
- **README** — GitHub-oriented install URL, CI badge, development section, and ComfyUI Registry pointer.
- **`pyproject.toml`** — `readme`, `authors`, `keywords`, and GitHub `project.urls`.

## [0.3.0] - 2026-05-12

### Removed

- **Ollama as a first-class backend** — removed `OllamaAdapter` / `ollama_native`, `LLM Provider: Ollama`, `LLM Options: Ollama (Core)` and `(Extra)`, `POST /llm-bikeshed/models/ollama`, `PROVIDER_CONFIG.LLMProviderOllama` in `js/model_dropdown.js`, and `_fetch_models_ollama` plus the `providers.ollama` block from `config.example.yaml`. Workflows that still reference those node types will fail until rebuilt (use a dedicated Ollama pack or an OpenAI-compatible URL).

### Fixed

- **Options chaining** — `build_toggle_options` now reads `options_in` from `kwargs` so upstream options merge correctly for LM Studio and Textgen options nodes.

### Fixed

- **`model_list.py` shipped with the pack** — `server/endpoints.py` imports it for `POST /llm-bikeshed/models/oai-compat`, but the module was missing from the repo. Restores Textgen model dropdown behavior: when the detected backend is Textgen, the code prefers **`GET /v1/internal/model/list`** (matches the Textgen UI) before falling back to OpenAI-style **`GET /v1/models`**, with Bearer retries using `providers.text_gen_webui` / `oai_compat` keys via [`get_textgen_auth_keys`](config/__init__.py).

## [0.2.1] - 2026-05-10

### Fixed

- **LLM Lifecycle: Textgen** — added `manage_model_memory` BOOLEAN (default ON). Nodes with no widgets did not render inputs in ComfyUI; LM Studio lifecycle already had TTL/context widgets.

### Changed

- **Model dropdown** — initial model fetch runs after `queueMicrotask` so workflow-loaded COMBO values deserialize before the first refresh (reduces wrong or blank model labels after tab/graph switches).

## [0.2.0] - 2026-05-02

### Added

- **Backend auto-detection** — `detection.py` probes API endpoints to identify the backend at a URL (Ollama, llama.cpp, LM Studio, Textgen, OpenAI, or generic fallback).
- **Generic OAI-compatible provider** — single `LLM Provider: OAI Compatible` node replaces the three separate LM Studio, OpenAI, and Textgen provider nodes. Auto-detects backend and resolves API keys accordingly.
- **Composable lifecycle nodes** — `LLM Lifecycle: LM Studio` (TTL + context_length) and `LLM Lifecycle: Textgen` (presence-only) for opt-in VRAM management. Model management only activates when a lifecycle node is connected.
- **llama.cpp parameter allowlist** — llama.cpp backends now get a curated allowlist instead of dropping all params.
- **Generic backend passthrough** — unknown/unrecognized backends pass all JSON-safe params through unfiltered.
- **Backend detection endpoint** — `POST /llm-bikeshed/detect` returns the detected backend type for a URL.
- **API key entry endpoint** — `POST /llm-bikeshed/set-key` writes API keys to `config.yaml` from the frontend.
- **Consolidated model list endpoint** — `POST /llm-bikeshed/models/oai-compat` replaces the three per-backend model endpoints, with auth retry across all configured keys.
- **Backend indicator widget** — non-serialized `detected_backend` text widget on the OAI-compatible provider node shows the auto-detected backend type.
- **Detection tests** — 11 tests covering all backend detection paths and edge cases.
- **Lifecycle tests** — 5 tests for both lifecycle node types.

### Changed

- **Provider dict shape** — OAI-compat providers now use `lifecycle` key (dict or None) instead of `memory` key. Ollama provider unchanged (keeps `memory.keep_alive`).
- **Model management gating** — adapter load/unload calls are now gated on lifecycle presence AND lifecycle type matching the detected backend. No lifecycle = no model management.
- **Server endpoints** — removed `/llm-bikeshed/models/lm-studio`, `/models/openai`, `/models/text-gen-webui`; replaced by single `/models/oai-compat`.
- **JS frontend** — `PROVIDER_CONFIG` collapsed from 4 entries to 2 (OAI-compat + Ollama). URL change triggers debounced backend re-detection.

### Removed

- `LLMProviderLMStudio`, `LLMProviderOpenAI`, `LLMProviderTextGenWebUI` — replaced by `LLMProviderOAICompat`.
- `LLMGenerateTest` — test generation node superseded by `LLMGenerateAdvanced`.
- `LLMOptionsLMStudioTest` — test options node removed.

### Fixed

- `__init__.py` guarded with try/except to prevent pytest collection failures from relative imports.
- `defaultInput` deprecation warnings replaced with `forceInput` across all nodes.
- Textgen model dropdown auth retry now uses `get_admin_key("text_gen_webui")` so configured `admin_key` applies.

## [0.1.0] - 2026-03-13

### Added

- **Provider nodes** for three local LLM backends:
  - LM Studio (`LLM Provider: LM Studio`) with TTL-based model memory management
  - Ollama (`LLM Provider: Ollama`) with keep_alive-based model memory management
  - text-generation-webui (`LLM Provider: text-gen-webui`) with explicit model load/unload lifecycle
- **Generation nodes** for text generation:
  - Basic (`LLM Generate (Basic)`) — compact, inline params (temperature, max_tokens, seed)
  - Advanced (`LLM Generate (Advanced)`) — modular, accepts LLM_OPTIONS and LLM_META connections
- **Options nodes** for per-backend inference parameters:
  - Ollama Core Options — 7 common params with sentinel-value pattern
  - Ollama Extra Options — 10 advanced params with toggle pattern
  - LM Studio Options — 9 params with toggle pattern
  - text-gen-webui Options — 12 params with toggle pattern
- **Utility nodes:**
  - Preset Loader — loads .txt files from `presets/` directory
  - Load Text File — loads .txt files from ComfyUI's input folder
- **Adapter layer** with two adapters covering all backends:
  - Ollama Native adapter (`POST /api/chat`)
  - OpenAI-Compatible adapter (`POST /v1/chat/completions`) for LM Studio and text-gen-webui
- **YAML configuration** system with merge-on-load (`config.example.yaml` + `config.yaml`)
- **API key security** — keys resolved from config or environment variables, never stored in workflow JSON
- **Dynamic model dropdowns** via frontend JS querying running backends
- **PromptServer endpoints** for model lists (per-backend) and config reload
- **Graph introspection** for VRAM-aware unload deferral across chained generation nodes
- **Meta passthrough** (LLM_META) for chaining generation nodes without re-specifying provider/options
- **VALIDATE_INPUTS** on generation nodes for pre-execution checks
- **Structured error messages** with backend name, URL, HTTP status, and response body
