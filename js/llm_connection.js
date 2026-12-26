import { app } from "../../scripts/app.js";

/**
 * LLM Connection face (v4).
 *
 * Q1 status chrome: labeled disabled text widgets (serialize:false) + DOM lock —
 * same pattern as model_dropdown.js (pack already uses it; DomWidget/HTML not present).
 * Q2 model widget: one Python name `model` (COMBO). Catalog modes keep COMBO;
 * string-profile modes (llama.cpp / generic) switch the same widget to free-text.
 */

const ENDPOINT = "/llm-bikeshed/models/connection";
const DEFAULT_URL = "http://localhost:1234";

const INITIAL_FETCH_DEBOUNCE_MS = 600;
const URL_REFETCH_DEBOUNCE_MS = 500;

const READ_ONLY_WIDGET_OPTIONS = {
  serialize: false,
  disabled: true,
  read_only: true,
};

const PLACEHOLDER_VALUES = new Set(["(refresh to load)", "(no models found)"]);

const FACE_WIDGETS_ALL = new Set([
  "manage_model_memory",
  "ttl",
  "context_length",
]);
const LM_SECONDARY_WIDGETS = new Set(["ttl", "context_length"]);

const BACKEND_LABELS = {
  lm_studio: "LM Studio",
  text_gen_webui: "Textgen",
  openai: "OpenAI",
  llamacpp: "llama.cpp",
  ollama: "Ollama",
  generic: "Generic OAI",
  unknown: "Unknown",
};

const HOST_MODE_AUTO = "Auto (detect)";

function formatBackendName(backend) {
  if (backend === null || backend === undefined || backend === "") {
    return "Unknown";
  }
  return BACKEND_LABELS[backend] || String(backend);
}

function isRealModelName(value) {
  return Boolean(value) && !PLACEHOLDER_VALUES.has(String(value));
}

function markNodeDirty(node) {
  node.setDirtyCanvas(true, true);
  if (app.graph) {
    app.graph.setDirtyCanvas(true);
  }
}

function getWidgetUrl(urlWidget) {
  const raw = urlWidget?.value;
  if (raw === null || raw === undefined || String(raw).trim() === "") {
    return DEFAULT_URL;
  }
  return String(raw);
}

function getHostMode(node) {
  const w = node.widgets?.find((x) => x.name === "host_mode");
  return w?.value || HOST_MODE_AUTO;
}

/** Force read-only when Vue options are ignored (older ComfyUI). */
function attachReadOnlyWidget(widget) {
  if (!widget || widget.__llmBikeshedReadOnlyAttached) {
    return;
  }

  const apply = () => {
    const el = widget.inputEl;
    if (!el) {
      return false;
    }
    el.readOnly = true;
    el.disabled = true;
    el.tabIndex = -1;
    el.setAttribute("aria-readonly", "true");
    el.style.pointerEvents = "none";
    el.style.cursor = "default";
    return true;
  };

  const tryAttach = (attempt = 0) => {
    if (apply()) {
      widget.__llmBikeshedReadOnlyAttached = true;
      return;
    }
    if (attempt < 25) {
      requestAnimationFrame(() => tryAttach(attempt + 1));
    }
  };

  tryAttach();
}

function attachUrlInputListeners(urlWidget, onChange) {
  if (!urlWidget || urlWidget.__llmBikeshedUrlListenersAttached) {
    return;
  }

  const tryAttach = (attempt = 0) => {
    const inputEl = urlWidget.inputEl;
    if (!inputEl) {
      if (attempt < 20) {
        requestAnimationFrame(() => tryAttach(attempt + 1));
      }
      return;
    }
    if (urlWidget.__llmBikeshedUrlListenersAttached) {
      return;
    }
    urlWidget.__llmBikeshedUrlListenersAttached = true;
    const handler = () => onChange();
    inputEl.addEventListener("input", handler);
    inputEl.addEventListener("change", handler);
  };

  tryAttach();
}

function setWidgetVisible(widget, visible) {
  if (!widget) {
    return;
  }
  widget.hidden = !visible;
  if (widget.element) {
    widget.element.style.display = visible ? "" : "none";
  }
  // Comfy DOM input row
  const el = widget.inputEl || widget.buttonElement;
  if (el?.closest) {
    const row = el.closest(".widget") || el.parentElement;
    if (row && row.style) {
      row.style.display = visible ? "" : "none";
    }
  }
}

function manageToggleOn(node) {
  const mem = node.widgets?.find((w) => w.name === "manage_model_memory");
  return mem ? Boolean(mem.value) : true;
}

/**
 * Server flag wins when present. Fallback matches Textgen + LM Studio only.
 * llama.cpp stays unmanaged: router load/unload is not verified in this pack.
 */
function resolveCanManage(face, data) {
  if (data && typeof data.manage_vram === "boolean") {
    return data.manage_vram;
  }
  return face === "text_gen_webui" || face === "lm_studio";
}

function applyFaceVisibility(node, face, canManage) {
  const showManage = Boolean(canManage);
  const showLmParams = face === "lm_studio" && showManage && manageToggleOn(node);
  for (const w of node.widgets || []) {
    if (w.name === "manage_model_memory") {
      setWidgetVisible(w, showManage);
      w.disabled = !showManage;
    } else if (LM_SECONDARY_WIDGETS.has(w.name)) {
      setWidgetVisible(w, showLmParams);
    }
  }
  markNodeDirty(node);
}

/**
 * Q2: catalog → COMBO; string profile → free-text on the same `model` widget.
 * Stores original combo type so we can restore when mode flips back.
 */
function applyModelWidgetMode(modelWidget, catalog) {
  if (!modelWidget) {
    return;
  }
  if (modelWidget.__llmConnOrigType === undefined) {
    modelWidget.__llmConnOrigType = modelWidget.type;
    modelWidget.__llmConnOrigOptions = modelWidget.options
      ? { ...modelWidget.options, values: [...(modelWidget.options.values || [])] }
      : { values: [] };
  }
  if (catalog) {
    modelWidget.type = modelWidget.__llmConnOrigType || "combo";
    if (modelWidget.options && modelWidget.__llmConnOrigOptions) {
      modelWidget.options.values =
        modelWidget.options.values?.length
          ? modelWidget.options.values
          : modelWidget.__llmConnOrigOptions.values;
    }
  } else {
    // Free-text presentation; Python still receives model: str.
    modelWidget.type = "text";
    if (!isRealModelName(modelWidget.value)) {
      modelWidget.value = "";
    }
  }
}

function updateModelCombo(widget, models, savedValue) {
  const options = [...models];
  const current = widget.value;

  const pickPreferred = () => {
    if (isRealModelName(current) && options.includes(current)) {
      return current;
    }
    if (
      savedValue !== undefined &&
      isRealModelName(savedValue) &&
      options.includes(savedValue)
    ) {
      return savedValue;
    }
    if (isRealModelName(current) && !options.includes(current) && models.length === 0) {
      options.push(current);
      return current;
    }
    return options[0] ?? "(no models found)";
  };

  if (options.length === 0) {
    options.push("(no models found)");
  }

  if (!widget.options) {
    widget.options = {};
  }
  widget.options.values = options;
  const next = pickPreferred();
  if (widget.value !== next) {
    widget.value = next;
  }
}

function vramPolicyLine(face, node, canManage) {
  if (face === "llamacpp") {
    return (
      "VRAM: chat only — Manage memory hidden " +
      "(llama.cpp /models/load + /models/unload not verified)"
    );
  }
  if (!canManage) {
    return "VRAM: Manage memory hidden (host has no pack load path)";
  }
  if (!manageToggleOn(node)) {
    return "VRAM: manage off — pack will not load/unload";
  }
  if (face === "text_gen_webui") {
    return "VRAM: manage on — load before gen, unload after chain";
  }
  if (face === "lm_studio") {
    const ttlW = node.widgets?.find((w) => w.name === "ttl");
    const ttl = ttlW != null ? ttlW.value : 30;
    return `VRAM: manage on — LM Studio TTL ${ttl}s`;
  }
  return "VRAM: manage on";
}

function loadedStatusLine(catalog, loadedModel, face) {
  if (face === "openai" || (!catalog && face !== "lm_studio" && face !== "text_gen_webui")) {
    if (loadedModel === undefined || loadedModel === null || loadedModel === "") {
      return face === "openai" ? "loaded: n/a" : "loaded: n/a";
    }
  }
  if (loadedModel === undefined) {
    return "loaded: —";
  }
  if (!loadedModel) {
    return "loaded: (none)";
  }
  return `loaded: ${loadedModel}`;
}

function visionStatusLine(face, vision) {
  if (vision === true) {
    return "vision: yes — loaded model accepts images";
  }
  if (vision === false) {
    return "vision: no — loaded model is text only";
  }
  if (vision === undefined) {
    return "vision: —";
  }
  if (face === "openai") {
    return "vision: unknown (OpenAI does not report it)";
  }
  if (face === "text_gen_webui") {
    return "vision: unknown (Textgen does not report it)";
  }
  return "vision: unknown (no model loaded, or host does not report it)";
}

async function fetchConnection(url, hostMode) {
  try {
    const response = await app.api.fetchApi(ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, host_mode: hostMode }),
    });
    if (!response.ok) {
      return null;
    }
    return await response.json();
  } catch {
    return null;
  }
}

app.registerExtension({
  name: "llm-bikeshed.llm-connection",

  nodeCreated(node) {
    if (node.comfyClass !== "LLMConnection") {
      return;
    }

    const modelWidget = node.widgets?.find((w) => w.name === "model");
    const urlWidget = node.widgets?.find((w) => w.name === "url");
    const hostModeWidget = node.widgets?.find((w) => w.name === "host_mode");
    const manageWidget = node.widgets?.find((w) => w.name === "manage_model_memory");
    if (!modelWidget) {
      return;
    }
    if (manageWidget) {
      manageWidget.label = "Manage VRAM";
    }

    const statusDetected = node.addWidget(
      "text",
      "status_detected",
      "detected: —",
      () => {},
      READ_ONLY_WIDGET_OPTIONS,
    );
    const statusEffective = node.addWidget(
      "text",
      "status_effective",
      "using: —",
      () => {},
      READ_ONLY_WIDGET_OPTIONS,
    );
    const statusLoaded = node.addWidget(
      "text",
      "status_loaded",
      "loaded: —",
      () => {},
      READ_ONLY_WIDGET_OPTIONS,
    );
    const statusVision = node.addWidget(
      "text",
      "status_vision",
      "vision: —",
      () => {},
      READ_ONLY_WIDGET_OPTIONS,
    );
    const statusAuth = node.addWidget(
      "text",
      "status_auth",
      "auth: —",
      () => {},
      READ_ONLY_WIDGET_OPTIONS,
    );
    const statusVram = node.addWidget(
      "text",
      "status_vram_policy",
      "VRAM: —",
      () => {},
      READ_ONLY_WIDGET_OPTIONS,
    );
    const statusWidgets = [
      statusDetected,
      statusEffective,
      statusLoaded,
      statusVision,
      statusAuth,
      statusVram,
    ];
    for (const w of statusWidgets) {
      attachReadOnlyWidget(w);
    }

    let lastFace = null;
    let lastCanManage = false;

    const applyStatus = (data) => {
      const detected = data?.detected;
      const effective = data?.effective || data?.backend;
      const face = data?.face || effective;
      const catalog = Boolean(data?.catalog);
      const hostMode = getHostMode(node);
      const override = hostMode !== HOST_MODE_AUTO;
      const canManage = resolveCanManage(face, data);

      statusDetected.value = `detected: ${formatBackendName(detected)}`;
      if (override) {
        statusEffective.value = `using: ${formatBackendName(effective)} (override)`;
      } else {
        statusEffective.value = `using: ${formatBackendName(effective)} (auto)`;
      }
      statusLoaded.value = loadedStatusLine(catalog, data?.loaded_model, face);
      statusVision.value = visionStatusLine(face, data?.vision);
      statusAuth.value = data?.auth_status || "auth: —";
      lastFace = face;
      lastCanManage = canManage;
      statusVram.value = vramPolicyLine(face, node, canManage);

      for (const w of statusWidgets) {
        attachReadOnlyWidget(w);
      }

      applyFaceVisibility(node, face, canManage);
      applyModelWidgetMode(modelWidget, catalog);
      markNodeDirty(node);
    };

    const runFetch = async (initialSavedModel) => {
      const url = getWidgetUrl(urlWidget);
      const hostMode = getHostMode(node);
      const data = await fetchConnection(url, hostMode);
      if (!data) {
        applyStatus({
          detected: null,
          effective: "generic",
          face: "generic",
          catalog: false,
          loaded_model: undefined,
          auth_status: "auth: —",
        });
        applyModelWidgetMode(modelWidget, false);
        return;
      }
      applyStatus(data);
      if (data.catalog) {
        const saved =
          initialSavedModel !== undefined ? initialSavedModel : modelWidget.value;
        updateModelCombo(modelWidget, data.models || [], saved);
      }
      // Vir Q6: never load weights on URL/model pick; generate/VRAM own load.
    };

    let initialFetchTimer = null;
    const scheduleInitialFetch = () => {
      if (initialFetchTimer !== null) {
        clearTimeout(initialFetchTimer);
      }
      initialFetchTimer = setTimeout(() => {
        initialFetchTimer = null;
        runFetch(modelWidget.value);
      }, INITIAL_FETCH_DEBOUNCE_MS);
    };

    scheduleInitialFetch();
    node.__llmBikeshedScheduleConnectionFetch = scheduleInitialFetch;

    let urlRefetchTimer = null;
    const beginBusyStatus = () => {
      statusDetected.value = "detected: …";
      statusEffective.value = "using: …";
      statusLoaded.value = "loaded: —";
      statusVision.value = "vision: —";
      markNodeDirty(node);
    };

    const scheduleUrlRefetch = () => {
      // URL change never loads weights - only refetch list/status.
      beginBusyStatus();
      clearTimeout(urlRefetchTimer);
      urlRefetchTimer = setTimeout(() => {
        runFetch(undefined);
      }, URL_REFETCH_DEBOUNCE_MS);
    };

    if (urlWidget) {
      const orig = urlWidget.callback;
      urlWidget.callback = function (_value) {
        if (orig) {
          orig.call(this, _value);
        }
        scheduleUrlRefetch();
      };
      attachUrlInputListeners(urlWidget, scheduleUrlRefetch);
    }

    if (hostModeWidget) {
      const orig = hostModeWidget.callback;
      hostModeWidget.callback = function (value) {
        if (orig) {
          orig.call(this, value);
        }
        beginBusyStatus();
        runFetch(modelWidget.value);
      };
    }

    const origModelCallback = modelWidget.callback;
    modelWidget.callback = function (value) {
      if (origModelCallback) {
        origModelCallback.call(this, value);
      }
      // Vir Q6: model pick must NOT load weights; load only on generate / Manage VRAM.
      markNodeDirty(node);
      statusVram.value = vramPolicyLine(lastFace, node, lastCanManage);
    };

    // Refresh VRAM line when the toggle or LM Studio TTL/context changes.
    // Toggling Manage VRAM also shows/hides TTL and context_length.
    for (const name of FACE_WIDGETS_ALL) {
      const w = node.widgets?.find((x) => x.name === name);
      if (!w) {
        continue;
      }
      const orig = w.callback;
      w.callback = function (value) {
        if (orig) {
          orig.call(this, value);
        }
        if (name === "manage_model_memory") {
          applyFaceVisibility(node, lastFace, lastCanManage);
        }
        statusVram.value = vramPolicyLine(lastFace, node, lastCanManage);
        markNodeDirty(node);
      };
    }

    node.addWidget("button", "Refresh Models", null, () => {
      beginBusyStatus();
      runFetch(modelWidget.value);
    });

    // Hide VRAM widgets until the first status fetch names a capable face.
    applyFaceVisibility(node, null, false);
  },

  loadedGraphNode(node) {
    if (node.comfyClass !== "LLMConnection") {
      return;
    }
    node.__llmBikeshedScheduleConnectionFetch?.();
  },
});
