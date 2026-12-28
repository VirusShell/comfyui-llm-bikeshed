# Self-audit — 2026-12

**Date:** 2026-12-28  
**Pack tip audited:** `b952d4b` (`master`)  
**Released stamp:** v1.1.0 (`b61be6b`, 2026-09-28). Registry lists **1.1.0**. Git tags: **`v1.0.0` only**.  
**Scope:** Research only. No product code, no `LLM*` class-id renames, no version bump, no publish.  
**Stance:** Challenge locked decisions. Rank by impact × confidence. Mark product-shape changes **ask-first**.

This note is not the live queue. [`WORKLIST.md`](../../WORKLIST.md) stays the queue. Do not implement from this file without Vir.

---

## How this audit was done (methodology)

The project already has a write-time provenance rule ([`provenance-and-reverification.md`](provenance-and-reverification.md)) and a prevention prompt. The failure mode this pass targeted is different: **locked product answers that later code, docs, or UX contradict**, plus **pytest-green confidence** that previously shipped a pack that would not import inside ComfyUI ([`docs/lessons-learned.md`](../lessons-learned.md) 2026-03-15).

Process used:

1. Read live truth first: `README.md`, `CODEBASE.md`, `WORKLIST.md`, `CHANGELOG.md`, `AGENTS.md`.
2. Fan out three independent reads (code, architecture, tests+git). Treat those reports as hypotheses.
3. Re-read the cited source for every high-impact claim. Drop or downgrade anything that did not survive the second read.
4. Check upstream Comfy docs for V1/V3 and Nodes 2.0 (access date 2026-12-28).
5. Run `python -m pytest -q` and `ruff check .` on this VM. Record skips.
6. Rank findings. Separate **decision was wrong**, **decision was right but implementation drifted**, **decision right, keep**.
7. Anything that unregisters nodes, changes the intended spine, adds temperature, implements Q11, restores preload, or changes credential UX is **ask-first**.

What this process still cannot do: live LM Studio / Textgen / llama.cpp / ComfyUI Nodes 2.0. Default-port probes from an agent VM are invalid ([`docs/lessons-learned.md`](../lessons-learned.md) 2026-06-17).

**Process refinements for the next agent pass:**

- Treat a locked Vir answer as a hypothesis until the tip still matches it.
- After any JS/route rip (Q6), grep remaining callers and rewrite docs that still claim the old wiring.
- After a “historical” stamp, re-read the historical file for rows that still contradict WORKLIST (D-4).
- CI green is not Comfy import proof. V3 tests skipped in CI are not proof.
- Research notes that change product shape stay ask-first even when the evidence is strong.

---

## Proof on this VM

| Gate | Result |
|------|--------|
| `python -m pytest -q` | **270 passed, 1 skipped** in 1.37s |
| Skip | `tests/test_generate_advanced_v3.py:15` — `could not import 'comfy_api.latest'` |
| `ruff check .` | **All checks passed** |
| GitHub Actions Test on `b952d4b` | success (2026-12-27), same skip expected: CI installs `.[dev]` only (`.github/workflows/test.yml`) |

Tracked tree at tip: **96** files, **26** pack `.py` + **16** `tests/test_*.py` + `conftest.py`, **27** paths under `docs/`. `CODEBASE.md` still says ~100 files, 40 Python, 35 docs paths at v1.1.0.

---

## Ranked findings

Score = impact (1–5) × confidence (1–5). Highest first.

### 1. VRAM “OFF” is not one policy — OAI Compatible still loads Textgen when lifecycle is OFF

**Score:** 5 × 5 = 25  
**Class:** Decision was right (Manage VRAM / lifecycle OFF means the pack does not manage memory). Implementation drifted on the legacy OAI path.  
**Ask-first?** No for aligning the legacy flag with the toggle. Yes if the fix is “delete the OAI node.”

**Evidence**

- Connection OFF: `_connection_lifecycle` returns `(None, False)` (`nodes/providers.py` 311–312). Tests lock this (`tests/test_providers.py` ~245, 296).
- Textgen provider OFF: `lifecycle is None`, `load_before_generate is False` (`nodes/providers.py` 203–214; `tests/test_providers.py` 37–47).
- OAI Compatible: `load_before_generate` is `backend == "text_gen_webui" and resolved_model != USE_LOADED_MODEL` (`nodes/providers.py` 130–132). Lifecycle is copied through, including `{}` from Textgen lifecycle OFF (`nodes/lifecycle.py` 112–116).
- Adapter: load if `load_before`; unload only if `lifecycle` is truthy (`adapters/oai_compat.py` 282–290, 345–360). Empty `{}` is falsy, so unload is skipped.
- Reproduced on this VM: `LLMProviderOAICompat.build_provider(..., lifecycle={})` at a mocked Textgen URL returns `lifecycle {}` and `load_before True`.
- Tests **encode** the auto-load: `test_oai_compat_textgen_auto_load_flag` asserts `load_before_generate is True` with `lifecycle None` (`tests/test_providers.py` 97–112). That was the 2026-07-09 fix for “selection ignored without load” (`docs/lessons-learned.md`).

**Cost now:** A user who wires **LLM Lifecycle: Textgen** OFF, or leaves lifecycle disconnected, can still load weights and then not unload them. Connection and the Textgen provider already treat OFF as “do not load.” Three faces, three meanings of OFF.

**Reversible fix:** Make OAI Compatible `load_before_generate` follow the connected lifecycle (or default `(use loaded model)` and never load). Keep a regression test for lifecycle OFF. Do not restore select-preload.

---

### 2. Intended Connection spine cannot say “use whatever is loaded”; the demoted OAI node can

**Score:** 5 × 5 = 25  
**Class:** Q11 select-always was a reasonable lock against silent overwrite. Shipping `(use loaded model)` only on **legacy OAI Compatible** (`02bee8d`, 2026-12) made the lock incomplete on the path README tells people to use.  
**Ask-first?** **Yes** — adding the sentinel to Connection is a Q11 / product-shape change (WORKLIST: “Do not implement sync, select-preload, or Q11 UI until Vir greenlights”).

**Evidence**

- Connection `VALIDATE_INPUTS` rejects any model starting with `(` (`nodes/providers.py` 427–432). Default COMBO is `(refresh to load)` (353).
- OAI Compatible default is `(use loaded model)` (`nodes/providers.py` 47–56, 76–77; `js/model_dropdown.js` 11–19). Textgen provider `useLoadedOption: false` (`js/model_dropdown.js` 19).
- Adapter resolves the sentinel at generate time and never loads (`adapters/oai_compat.py` 245–263).
- R-1: select-always; refresh never copies `loaded_model` into `model`; **no live host probed** (`docs/research/r1-q11-model-vs-loaded.md`).
- 2026-07-09 lesson: dropdown looked fine, queue failed unless the resident model was selected. Q6 then removed load-on-select (`a385e7a`). Connection still has no “use loaded” escape.

**Cost now:** Local single-slot hosts (Textgen, llama.cpp `-m`) can show `loaded: X` while generate sends a stale named pick. The workaround lives on the node Q1 wants to retire.

**Reversible fix (ask-first):** Offer `(use loaded model)` on Connection for faces that have a loaded-model concept. Keep select-always for named picks. Do not auto-sync.

---

### 3. Q6 + select-always + Manage VRAM OFF is the sharp local-host failure mode

**Score:** 5 × 4 = 20  
**Class:** Q6 (pick must not load) is right for VRAM. Combined with select-always and default-or-optional Manage VRAM OFF, generate can target a model the host is not serving.  
**Ask-first?** Restoring preload is ask-first (explicitly rejected). Clearer generate-time errors and Connection “use loaded” are the reversible path; the latter is still ask-first.

**Evidence**

- Q6 ripped JS `ensure-loaded` on combo change (`a385e7a`). Grep of `js/` finds **no** `ensure-loaded` caller.
- Textgen does not JIT-load on chat (`adapters/oai_compat.py` 279–281; R-1).
- Manage VRAM default ON (`nodes/providers.py` 373–377) hides the failure for new Textgen/LM Studio graphs. OFF is a supported choice (README).
- Lesson 2026-07-09 severity High; Q6 superseded only the COMBO-callback half of that fix.

**Reversible fix:** On generate, if Manage VRAM is OFF and the named model is not the resident id, fail with the loaded id in the message. Needs a live Textgen/LM Studio check.

---

### 4. CI never imports ComfyUI; V3 Advanced tests always skip; JS has no tests

**Score:** 5 × 5 = 25  
**Class:** Decision right (keep a cheap unit CI). Implementation drifted: the pack’s worst historical bug was “150 tests passed, ComfyUI import failed,” and the new V3 node is untested in CI.  
**Ask-first?** No.

**Evidence**

- `.github/workflows/test.yml`: Python 3.11 only; `pip install -e ".[dev]"`; ruff; pytest. No ComfyUI, no `comfy_api`, no JS.
- `tests/test_generate_advanced_v3.py` `importorskip("comfy_api.latest")`. This VM: skipped. CI: same.
- `CODEBASE.md` Testing table says `test_endpoints.py` covers “PromptServer route handlers (mocked).” The module docstring is “Tests for model list resolution.” It never imports `server.endpoints`.
- `tests/test_detection.py`: **one** mocked Textgen case. No LM Studio / llama.cpp / OpenAI / Ollama priority tests.
- No `package.json` or JS spec files under `js/`.
- Lessons 2026-03-15: absolute imports passed pytest and broke ComfyUI (`nodes` shadowed by ComfyUI `nodes.py`).

**Cost now:** Relative-import regressions, V3 schema drift, Nodes 2.0 widget breakage, and `/llm-bikeshed/*` route bugs can all ship green.

**Reversible fix:** Add a CI job that imports the pack with a stub or real `comfy_api` if feasible; at minimum fail CI if V3 tests skip on a Comfy image. Add route-handler tests. Add detection cases per backend. JS smoke is harder; a live Comfy checklist is the honest gate.

---

### 5. Pack entry: one `ImportError` blanks every node

**Score:** 4 × 5 = 20  
**Class:** Empty mappings for pytest-outside-Comfy was reasonable. Coupling Advanced’s hard `from comfy_api.latest import io` (`nodes/generate_advanced.py` 11) to the whole registry is drift after the V3 move (`5c71eb1`).  
**Ask-first?** No.

**Evidence**

- `__init__.py` 3–51: any `ImportError` sets both mappings to `{}`.
- README: “LLM Generate (Advanced) is a V3 node; the other nodes use the V1 spec. Built against ComfyUI 0.49.3.”
- `pyproject.toml` `[tool.comfy] requires-comfyui` is commented out (line 54).
- Unreleased multi-image work raised the Comfy floor without a version bump.

**Cost now:** An older ComfyUI, a broken V3 import, or a typo in any registered module hides Connection and Basic too. Failure mode is an empty category.

**Reversible fix:** Import V1 nodes even if Advanced fails; log the Advanced error. Set `requires-comfyui` when Vir wants a floor. Ask-first only if unregistering Advanced.

---

### 6. Dual product: 12 nodes, three Textgen paths, Q1 “then unregister” still open

**Score:** 4 × 5 = 20  
**Class:** Q1 retain-until-confirmed was right in 2026-09. Three months later the second product is still fully wired. That is process holding the pack back, not an engineering impossibility.  
**Ask-first?** **Yes** — unregister/hide is registry + deletes (WORKLIST).

**Evidence**

- `__init__.py` registers 12 class ids.
- User feedback 2026-06-17: “Provider redundancy (UX, unresolved)” (`docs/research/user-feedback-2026-06-17.md`).
- WORKLIST Q1 (2026-09-28): retain until Connection confirmed; then unregister/hide. Ask-first follow-through still `[ ]`.
- OAI Compatible docstring and log still steer Textgen users to **LLM Provider: Textgen**, not Connection (`nodes/providers.py` 30–34, 107–114).
- Duplicate lifecycle dicts: Connection `_connection_lifecycle`, Textgen provider toggle, `nodes/lifecycle.py`. Duplicate JS: `llm_connection.js` (554 lines) and `model_dropdown.js` (369).
- Legacy routes still live: `/models/oai-compat`, `/models/textgen`, `/detect` (`server/endpoints.py`).

**Cost now:** Palette noise, three VRAM stories, every auth/VRAM change lands twice, docs speak “intended” and “legacy” forever.

**Reversible fix before unregister:** Point OAI logs/docs at Connection. Category labels already say legacy in README; node titles still look first-class. Unregister stays ask-first.

---

### 7. Intended Generate spine cannot set temperature

**Score:** 4 × 5 = 20  
**Class:** Q3 said at most average-user knobs, “likely `max_tokens`, maybe temperature.” Q4 shipped `max_tokens` and left temperature on Basic/Options only (`6a66275`, CHANGELOG 1.1.0).  
**Ask-first?** **Yes** — adding a face widget changes the Advanced contract and saved `widgets_values` order.

**Evidence**

- Advanced schema: no `temperature` (`nodes/generate_advanced.py` 44–103). V3 test asserts absence (`tests/test_generate_advanced_v3.py` 27) — skipped in CI.
- Basic still has `temperature` default 0.7 (`nodes/generation.py` 170–173).
- README: “Temperature is not on this face. Host default applies unless a legacy Basic or Options node sets it.”
- WORKLIST Deferred: Options merge/delete still parked; Q3 docs direction “probably no separate Options.”

**Cost now:** The recommended graph is less capable than Basic for the most common sampling knob. Users who need temperature must attach a legacy Options wall or leave the spine.

**Reversible fix (ask-first):** Optional temperature on Advanced, default “omit / host default,” without bringing back the toggle wall.

---

### 8. Docs claim `ensure-loaded` still serves generate / Manage VRAM; generate does not call it

**Score:** 4 × 5 = 20  
**Class:** Keeping the route after Q6 was a conservative choice. Docs drifted: they still describe a generate/VRAM caller that does not exist.  
**Ask-first?** No for docs honesty. Removing the public route is a small API cleanup; confirm nothing external POSTs it.

**Evidence**

- README line 135: “`POST /llm-bikeshed/models/ensure-loaded` remains available for those paths” (generate / Manage VRAM).
- CODEBASE table and CHANGELOG 1.1.0 Q6: same claim.
- Generate load is `OAICompatAdapter._ensure_model_loaded` / `_ensure_model_loaded_lm_studio` (`adapters/oai_compat.py`), not the HTTP route.
- `js/` has zero callers. R-1 already noted “No JS caller of that route remains.”
- Route still implements llama.cpp `POST /models/load` (`model_list.py` 639–659) while Connection hides Manage VRAM because those routes are “not verified.”
- Zero tests for the route or `sync_ensure_model_loaded`.

**Reversible fix:** Rewrite README/CODEBASE/CHANGELOG to say the route is unused by the pack UI and generate path. Then either delete it or keep it as an undocumented helper. Wire llama.cpp VRAM only after a live router probe (ask-first if that changes the Connection face).

---

### 9. Q7 locked “no full restart”; README and config still require restart

**Score:** 3 × 5 = 15  
**Class:** Removing unauthenticated `reload-config` / `set-key` in 1.0.0 was right (`753d568`, CHANGELOG 1.0.0). Q7 later asked for Refresh Node Definitions / config reload without a full restart. That half never shipped.  
**Ask-first?** **Yes** — credential / auth UX (WORKLIST escalate).

**Evidence**

- WORKLIST Q3–Q7 text: “Refresh Node Definitions/config reload is the happy path after settings updates rather than a full restart.”
- README line 115: “After editing `config.yaml`, **restart ComfyUI**.”
- `config.example.yaml` lines 4: same.
- `reload_config()` exists (`config/__init__.py` 46–50) with no route and no UI.
- Tracker P-5 stamped shipped for reload-config **removal**.

**Cost now:** Longest intentional gap among Q1–Q10. Agents can treat Q7 as done because WORKLIST lists the Q3–Q7 block under Done as “Docs lock only.”

**Reversible fix (ask-first):** A local-only reload that does not accept keys from the browser, or document Q7 as refused. Do not restore unauthenticated `set-key`.

---

### 10. Multi-image + vision status + V3 landed on tip without live test or version bump

**Score:** 4 × 4 = 16  
**Class:** Feature direction is in scope (local vision hosts). Shipping without live QA repeats the pack’s code-read pattern.  
**Ask-first?** Live test is already on WORKLIST. Removing images would be ask-first.

**Evidence**

- WORKLIST Ask-first: “code landed, not live-tested… Awaiting Vir's live test.”
- CHANGELOG `[Unreleased]`: images, vision line, `(use loaded model)`.
- `version.py` / `pyproject.toml` still **1.1.0**. Registry **1.1.0** (2026-09-28). Tip is four feature commits past that (`02bee8d`…`b952d4b`).
- README cites LM Studio base64 bug 1752 and Textgen mmproj-on-load gap as unverified.
- V3 tests skipped here and in CI.

**Reversible fix:** Vir live-tests old workflow load, llama-server vision, text-only regression. Then bump MINOR per `docs/VERSIONING.md`. Do not publish from this audit.

---

### 11. Frontend is LiteGraph/DOM-era; Nodes 2.0 and store-backed widgets are unverified

**Score:** 4 × 3 = 12  
**Class:** JS patterns were fitted to Vue-node quirks around frontend 1.39–1.45. Comfy has since shipped Nodes 2.0 and a Pinia widget store. The pack has not re-verified.  
**Ask-first?** No for a compatibility pass. Yes if the pass changes widget names or COMBO↔text behavior.

**Evidence**

- Official Nodes 2.0 page (docs.comfy.org/interface/nodes-2, modified 2026-10-11): Vue renderer; “Some custom nodes may require updates”; LiteGraph remains toggleable.
- Widget migration (docs.comfy.org/custom-nodes/js/widgets-migration, modified 2026-11-03): values live in a store; `node.widgets` may be `undefined`; prefer `addWidget` / `addCustomWidget`; unique names.
- Pack JS already uses `node.widgets?.find` and `node.addWidget` (`js/llm_connection.js` 71–72, 342+). That part is aligned.
- Riskier mutations: `modelWidget.type = "text"` then restore combo (`js/llm_connection.js` 186–210); `widget.hidden`; `widget.inputEl` DOM lock and URL listeners (76–132); `setDirtyCanvas`; LiteGraph `node.addProperty` for `unload_on_interrupt` (`js/generate_properties.js`).
- Platform findings still titled “Applies to: ComfyUI V1 node spec” (`docs/reference/comfyui-platform-findings.md`).
- Built-against stamp: ComfyUI 0.49.3 / frontend 1.61.21 (README). No Nodes 2.0 empirical note in-repo.

**Reversible fix:** Live checklist on current Comfy Desktop: Connection face hide/show, COMBO→text, Refresh Models, Properties flag, Nodes 2.0 on and off. Record results in a research note. Do not rewrite JS until a failure is seen.

---

### 12. V1 is not removed, but new features land only on V3; the pack is split

**Score:** 3 × 5 = 15  
**Class:** Staying on V1 for most nodes is still supported. Moving only Advanced to V3 was forced by autogrow images. That split is accidental architecture.  
**Ask-first?** Migrating all nodes is a large implementation, not a silent cleanup. Removing images to return to V1 is ask-first.

**Evidence**

- docs.comfy.org custom-node properties (modified 2026-10-23): V1 “still fully supported.”
- V3 migration guide (modified 2026-11-30): “future extensions to node features will only be added to V3 schema.” `comfy_api.latest` “still under development”; “more changes will be made to it without warning.” Prefer a numbered API (`v0_0_2`) for stability.
- Pack imports `comfy_api.latest` (`nodes/generate_advanced.py` 11).
- Registration stays `NODE_CLASS_MAPPINGS`. CODEBASE claims “ComfyUI ignores `comfy_entrypoint` when that mapping exists.” That claim is **not** re-verified against current ComfyUI in this pass.
- Systems map original non-goal: “No V3 spike.” Advanced is now V3.
- Advanced `validate_inputs` returns `True` always (`nodes/generate_advanced.py` 130–131), so placeholder models are not rejected on the V3 node the way Connection rejects them.

**Reversible fix:** Pin a numbered `comfy_api` if `latest` breaks. Plan a V3 migration only when a V3-only feature is needed again. Add a live import test. Do not rename `LLMGenerateAdvanced`.

---

### 13. Tag and version hygiene stopped after v1.0.0

**Score:** 3 × 5 = 15  
**Class:** Registry publish from `pyproject.toml` works. `docs/VERSIONING.md` step 4 (“Tag `vX.Y.Z`”) was not followed for 1.0.1, 1.0.2, 1.0.3, or 1.1.0.  
**Ask-first?** Tagging is release process; this audit does not tag.

**Evidence**

- `git tag -l` → `v1.0.0` only (`a8e6949`, 2026-06-12).
- GitHub tags API: same single tag. GitHub releases: empty list.
- Registry version history: 1.1.0, 1.0.3, 1.0.0, 0.3.0.
- Release commits without tags: `d4a57ec` 1.0.1, `8ed5463` 1.0.2, `800b580` 1.0.3, `b61be6b` 1.1.0.
- Publish workflow skips unless `project.version` changes (`.github/workflows/publish_registry.yml`). Tip `b952d4b` publish run succeeded as a skip (no bump).

**Reversible fix:** On the next real release, tag and push `vX.Y.Z`. Optionally backfill tags for 1.0.1–1.1.0 if Vir wants history to match the registry.

---

### 14. Docs layout still fights the honesty cleanup

**Score:** 3 × 5 = 15  
**Class:** Naming WORKLIST as the live queue was right. The remaining tree still has superseded siblings, a stale tracker row, and CODEBASE counts that no longer match.  
**Ask-first?** DOC-1 / DOC-2 stay ask-first. Stamping D-4 and deleting a superseded pointer is cleanup.

**Evidence**

- `docs/research/2026-09-28-model-vs-loaded-per-backend.md` is a superseded pointer still sitting next to R-1.
- `docs/resolution_tracker.md` D-4 still **Tabled** and still names OAI Compatible as llama first-class. Systems map and WORKLIST say D-4 closed / Connection.
- WORKLIST header date **2026-09-30** while December items sit under Ask-first.
- `CODEBASE.md` line 3: ~100 files, 40 Python, 35 docs. Tip: 96 / 43 py / 27 docs.
- `docs/lessons-learned.md` 64–70 still says `requirements.txt` is comment-only and lists pillow/numpy as runtime. Current `requirements.txt` mirrors `pyyaml` and `requests`.
- Highest historical churn: deleted `specs/` progress files (72 and 70 commits), then README/CHANGELOG/WORKLIST. Process docs moved more often than adapters.
- Gitea: migration recorded in archive/tracker only. No live Gitea remote on this checkout (`origin` is GitHub). Mirror lag cannot be measured from here.
- Abandoned audit prompts live in both `docs/research/` and `docs/the-archive/`.

**Reversible fix:** One docs pass: stamp D-4, drop or archive the superseded Q11 pointer, refresh CODEBASE counts, fix the lessons requirements paragraph, bump WORKLIST date. Do not reopen DOC-1/DOC-2.

---

### 15. Detection is thin, uncached, and still privileges an Ollama label

**Score:** 3 × 4 = 12  
**Class:** Parallel probes and Ollama removal were right. Leaving an Ollama fingerprint after native support died is leftover product signal.  
**Ask-first?** Restoring native Ollama is ask-first. Dropping the probe/label is cleanup.

**Evidence**

- `detection.py` 89–111: `/api/version` with `version` wins over llama.cpp `/health`.
- Connection Auto remaps `ollama` → generic face (`nodes/providers.py` 282–283). JS still labels `ollama: "Ollama"` (`js/llm_connection.js` 38; `js/model_dropdown.js`).
- `tests/test_pack_no_ollama.py` guards adapters/nodes, not the fingerprint.
- Connection Refresh: `resolve_connection_backends` detects, then `sync_resolve_connection_models` → `_sync_resolve_oai_compat_models` detects **again** (`server/endpoints.py` 173–184; `model_list.py` 412, 741–747).
- `detect_backend` has no cache. Provider execute runs it on the Comfy thread (`nodes/providers.py` 105, 451).

**Reversible fix:** Cache detect for one Refresh. Stop returning `ollama` or map it before the UI label. Add detection tests per backend. Live-check a host that answers both `/api/version` and `/health`.

---

### 16. Generate errors are loud; list/detect/parse errors are quiet or raw

**Score:** 3 × 4 = 12  
**Class:** Loud generate failures were right (Q7 auth flag). Quiet UI routes were right for PromptServer. Chat JSON parse was never given the same treatment.  
**Ask-first?** No.

**Evidence**

- `_raise_on_error` wraps HTTP failures; 401/403 name auth slots (`adapters/base.py` 38–73).
- Model list returns `[]` on transport failure (`model_list.py` ~313–323). Connection shows `auth_status`; a wrong key can still look like an empty catalog.
- Chat success path: `data["choices"][0]["message"]["content"]` with no guard (`adapters/oai_compat.py` 342–343).
- `_safe_get` maps Timeout but not ConnectionError (`adapters/base.py` 112–127).
- Unload/stop failures are log-only (`adapters/oai_compat.py` ~505–514, 568–573).

**Reversible fix:** Wrap chat JSON errors in `RuntimeError` with backend and URL. Surface list 401 on Connection status (partially there). Keep unload non-fatal.

---

### 17. `requests` + no retry is a coherent local-first choice; a few edges are unfinished

**Score:** 2 × 4 = 8  
**Class:** **Decision right, keep** the sync `requests` client and two runtime deps. Drift: no Session reuse, no transport retry, SSL verify not configurable in-pack.

**Evidence**

- `requirements.txt` / `pyproject.toml`: `pyyaml`, `requests` only.
- Timeouts: probe 4s (`detection.py` 19); generate uses provider timeout (default 120); Textgen stop 5s.
- Auth retry on 401/403 for model list only (`model_list.py` 426–440). No urllib3 Retry.
- Interrupt path uses a one-shot `Session` (`adapters/interrupt.py`).
- No `verify=` in the pack.

**Reversible fix:** Optional `verify` / CA path in `config.yaml` if a live self-signed host needs it. Do not add provider SDKs.

---

### 18. Secrets handling is one of the strongest decisions in the pack

**Score:** keep (high confidence)  
**Class:** **Decision right, keep.**

**Evidence**

- No key widgets. Resolve at HTTP time (`config/auth.py`).
- `public_provider` strips keys from meta (`nodes/generation.py` 252, 318–321).
- Tests: `tests/test_workflow_json_security.py`, provider dicts, config describe.
- 1.0.0 removed unauthenticated `set-key`.

**Keep.** Do not put keys back on nodes. Q7 reload must not reopen browser key writes.

---

### 19. Always-rerun generate fingerprints are correct

**Score:** keep  
**Class:** **Decision right, keep.**

**Evidence:** `LLMGenerate.IS_CHANGED` and Advanced `fingerprint_inputs` return `float("NaN")` (`nodes/generation.py` 195–202; `nodes/generate_advanced.py` 120–127). Comfy docs: NaN means always changed. Providers omit `IS_CHANGED` (A-11).

**Keep.** Do not “fix” to a stable hash.

---

### 20. Single OAI adapter, local `/v1`, no dedicated llama.cpp process manager

**Score:** keep, with a VRAM caveat  
**Class:** **Decision right, keep** the no-dedicated-node lock (Q8 / D-4). llama.cpp Manage VRAM hidden is **right until verified**, but the unused ensure-loaded helper already POSTs `/models/load`.

**Evidence:** README out of scope; `LOAD_CAPABLE_BACKENDS` omits llamacpp (`nodes/providers.py` 247–251); `test_llamacpp_chat_does_not_call_router_load`; R-1 documents router APIs from upstream code read, not a live pack probe.

**Keep** chat-via-Connection. Ask-first before a dedicated node. Implementation-ok to probe router routes on a live llama-server, then decide.

---

### 21. Native Ollama removal

**Score:** keep  
**Class:** **Decision right, keep** (`0de7435`, CHANGELOG 0.3.0). Residual fingerprint is finding 15, not a reason to restore `/api/chat`.

---

### 22. Interrupt polling on the Comfy thread

**Score:** keep, host gaps remain  
**Class:** **Decision right, keep** cooperative cancel (`adapters/interrupt.py`). Q5 property default off is a product lock. LM Studio still does not stop inference (empirical 2026-06-17 FAIL).

**Ask-first?** Changing default-off or adding a face widget. Host stop APIs are research.

---

### 23. Flat root modules vs packages

**Score:** 2 × 4 = 8  
**Class:** **Decision right, keep** the split. `detection.py` / `model_list.py` at root avoid adapter↔server cycles. Cost: `model_list.py` is ~748 lines (list + load + vision + logging). `graph/` for ~62 lines is fine.

**Reversible fix:** Split `model_list.py` by list / load / vision when the next feature touches it. Not urgent.

---

### 24. Manage VRAM default ON

**Score:** product taste  
**Class:** Solves “I forgot lifecycle.” Costs users who already loaded in the host UI.  
**Ask-first?** Changing the default.

Evidence: default `True` (`nodes/providers.py` 376); README quick start leaves it ON. Empirical chain QA still deferred (WORKLIST A-15/A-18/A-19/A-22).

---

## Decision ledger

| Decision | Verdict | Notes |
|----------|---------|--------|
| Connection → Advanced spine | **Right, keep** | Docs and example lead here. Temperature gap and missing “use loaded” keep it from being complete. Ask-first to change the spine. |
| Manage VRAM toggle on Connection | **Right, keep** | Default ON is taste (ask-first). OFF semantics drifted on OAI Compatible (finding 1). |
| Q11 select-always | **Right as a ban on silent sync; incomplete** | Named pick must not be overwritten. Connection needs an explicit loaded choice (ask-first). |
| Legacy nodes still registered | **Was right; now holding the pack back** | Unregister is ask-first. Docs/log voice can move now. |
| Options nodes | **Q3 direction right; fate unfinished** | Ask-first to merge/delete. Temperature on Advanced is the missing average-user knob (ask-first). |
| No dedicated llama.cpp node | **Right, keep** | VRAM hidden until router routes are verified live. |
| Ollama native removal | **Right, keep** | Drop leftover fingerprint/label (cleanup). |
| Q6 no model-pick preload | **Right, keep** | Incomplete without generate-time load UX / use-loaded. Do not restore preload. |
| Q5 interrupt unload property, default off | **Right as a lock; discoverability is weak** | Ask-first to change default or promote to face. |
| Dual V1/V3 | **Forced by images; not a migration plan** | V1 still supported. Pin/test V3. |
| Custom PromptServer routes | **Right for UI discovery; not API-mode** | Honestly documented. Headless needs baked URL/model. |
| Keys in config/env only | **Right, keep** | Q7 reload UX unfinished (ask-first). |
| `(use loaded model)` on OAI only | **Wrong place** | Belongs on Connection if anywhere (ask-first). |
| Multi-image without live test | **Feature ok; proof missing** | WORKLIST already waiting on Vir. |
| `IS_CHANGED` NaN | **Right, keep** | |
| Sync `requests` | **Right, keep** | |
| `__init__.py` swallow ImportError | **Wrong now** | Blank registry hides V1 nodes when V3 import fails. |

---

## Git history signals

177 commits on `master` at audit time.

| Signal | Evidence | What it suggests |
|--------|----------|------------------|
| Preload add → rip | `21c745c` add; `a385e7a` Q6 rip; route kept | UX band-aid reversed; docs still describe the leftover route as live |
| Ollama add → remove | `0de7435` (−1102 lines) | Dual adapter was the wrong product; removal stuck |
| reload-config add → remove | `a2a9d58` then `753d568` | Security beat convenience; Q7 never replaced the UX |
| Registry CI thrash | `bdc8c33` … `0450730` same day | Publish path was under-specified; later gated on version bump |
| Seed widget fixes | `893d4c2`, `dc05fed`, `21b6022` | Comfy widget contract easy to miss without live UI |
| Docs churn | README 30, CHANGELOG 29, WORKLIST 22, systems map 14 | Direction recorded in prose more often than in tests |
| specs/ churn then delete | 72 + 70 commits, then untracked | Parallel process system abandoned |

Reversals that stuck (Ollama, unauthenticated key routes) look like good corrections. Reversals that left orphans (ensure-loaded route, Ollama fingerprint, Q7 restart) look like incomplete corrections.

---

## Open questions (live host or owner taste)

1. On real Textgen, does OAI Compatible + Lifecycle OFF load the named model and leave it resident?
2. Connection + Manage VRAM OFF + named model ≠ resident: what error does the user see on Textgen, LM Studio, llama.cpp `-m`, llama.cpp router?
3. Should Connection offer `(use loaded model)`? (Q11 UI — Vir)
4. Should Advanced grow an optional temperature? (Vir)
5. Unregister legacy nodes now that Connection has shipped since 1.0.3 / 1.1.0? (Vir / registry)
6. Q7: implement a safe config reload, or officially refuse and edit WORKLIST?
7. Manage VRAM default ON vs OFF? (Vir)
8. `unload_on_interrupt` default off: keep hidden, or accept that Cancel often leaves VRAM occupied?
9. Live llama.cpp router: do `/models/load` and `/models/unload` work well enough to show Manage VRAM?
10. Nodes 2.0 on current Comfy Desktop: Connection COMBO→text, hidden Manage VRAM, Refresh Models, Properties flag.
11. Does current ComfyUI still load a V3 `io.ComfyNode` from `NODE_CLASS_MAPPINGS` without `comfy_entrypoint`?
12. Multi-image: old workflow load, llama-server `--mmproj`, Textgen vision, LM Studio base64 (bug 1752).
13. Does anything outside this repo still POST `/llm-bikeshed/models/ensure-loaded`?
14. Self-signed HTTPS local hosts: does default `requests` verify break real setups?
15. After a backend swap at the same URL with no widget change, does cached `LLM_PROVIDER["backend"]` stay wrong until re-exec?
16. DOC-1 / DOC-2 corpus disposition (already ask-first).

---

## What this pass could not verify

- Any live LLM host or ComfyUI UI (this VM has neither).
- Nodes 2.0 rendering of pack widgets.
- V3 schema tests (skipped: no `comfy_api`).
- Pack import inside ComfyUI.
- Registry publish contents beyond the public listing (1.1.0).
- Whether a private Gitea mirror still exists or lags GitHub.
- Empirical lifecycle chain QA (still deferred on WORKLIST).
- llama.cpp router load/unload from a running server.

---

## Suggested next research (not implementation)

1. Vir live-test script: Connection → Advanced, Textgen and LM Studio, Manage VRAM ON/OFF, Cancel, one vision prompt.
2. Nodes 2.0 + legacy canvas checklist for the three JS files.
3. Docs honesty pass for findings 8, 13, 14 (no product shape).
4. Ask Vir the product questions in 3–8 above before any overhaul.

Do not bump version, publish, unregister nodes, or rename `LLM*` ids from this note.
