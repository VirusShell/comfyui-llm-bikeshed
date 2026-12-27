"""V3 schema checks for LLM Generate (Advanced).

Needs ComfyUI's ``comfy_api`` (and torch) on the path, so it is skipped in the
plain dev venv and CI. Run it from the ComfyUI root with its Python, e.g.
``python_embeded\\python.exe -m pytest <pack>\\tests\\test_generate_advanced_v3.py``
with ``ComfyUI`` on ``PYTHONPATH``.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

pytest.importorskip("comfy_api.latest")

from nodes.generate_advanced import LLMGenerateAdvanced  # noqa: E402
from nodes.images import IMAGE_SLOT_NAMES  # noqa: E402


def test_face_widgets_keep_v1_order() -> None:
    required = LLMGenerateAdvanced.INPUT_TYPES()["required"]
    assert list(required)[:4] == ["system_prompt", "prompt", "max_tokens", "seed"]
    assert list(required)[4:6] == ["image_max_side", "label_images"]
    assert required["label_images"][1]["default"] is True
    assert required["max_tokens"][1]["min"] == 0
    assert "temperature" not in required
    assert "unload_on_interrupt" not in required


def test_optional_sockets_and_autogrow_images() -> None:
    optional = LLMGenerateAdvanced.INPUT_TYPES()["optional"]
    assert {"provider", "options", "meta", "images"} <= set(optional)
    template = optional["images"][1]["template"]
    assert template["names"] == list(IMAGE_SLOT_NAMES)


def test_outputs_and_always_rerun() -> None:
    assert tuple(LLMGenerateAdvanced.RETURN_TYPES) == ("STRING", "LLM_META")
    assert tuple(LLMGenerateAdvanced.RETURN_NAMES) == ("text", "meta")
    fingerprint = LLMGenerateAdvanced.fingerprint_inputs()
    assert fingerprint != fingerprint


def test_execute_forwards_images_in_slot_order() -> None:
    from comfy_api.latest import io

    LLMGenerateAdvanced.hidden = io.HiddenHolder.from_dict({})
    with patch(
        "nodes.generate_advanced.generate_advanced", return_value=("t", {"m": 1})
    ) as run:
        out = LLMGenerateAdvanced.execute(
            "sys",
            "Hello",
            images={"image_2": "b", "image_1": "a"},
        )
    assert out.args == ("t", {"m": 1})
    assert run.call_args.kwargs["images"] == [(1, "a"), (2, "b")]
    assert run.call_args.kwargs["label_images"] is True
