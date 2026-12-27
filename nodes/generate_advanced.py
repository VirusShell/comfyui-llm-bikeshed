"""LLM Generate (Advanced) on the ComfyUI V3 node schema.

V3 is required for the autogrow ``images`` input (no V1 equivalent). The class
stays registered under ``LLMGenerateAdvanced`` through the pack's V1
``NODE_CLASS_MAPPINGS``; ComfyUI dispatches on the class type, not the route.
Face widgets keep the V1 names and order so saved ``widgets_values`` line up.
"""

from __future__ import annotations

from comfy_api.latest import io

from .generation import (
    MAX_TOKENS_DEFAULT,
    MAX_TOKENS_MAX,
    MAX_TOKENS_TOOLTIP,
    generate_advanced,
)
from .images import IMAGE_MAX_SIDE_DEFAULT, IMAGE_SLOT_NAMES, ordered_images

_LLMProvider = io.Custom("LLM_PROVIDER")
_LLMOptions = io.Custom("LLM_OPTIONS")
_LLMMeta = io.Custom("LLM_META")


class LLMGenerateAdvanced(io.ComfyNode):
    """Intended Generate spine — Advanced shape plus an output-token knob.

    ``max_tokens`` sits above ``seed``. Optional provider / options / meta
    stay. Basic stays registered; this class is not a rename.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        image_template = io.Autogrow.TemplateNames(
            io.Image.Input("image", optional=True),
            names=list(IMAGE_SLOT_NAMES),
            min=1,
        )
        return io.Schema(
            node_id="LLMGenerateAdvanced",
            display_name="LLM Generate (Advanced)",
            category="LLM Bikeshed/generation",
            inputs=[
                io.String.Input("system_prompt", multiline=True, default=""),
                io.String.Input("prompt", multiline=True),
                io.Int.Input(
                    "max_tokens",
                    default=MAX_TOKENS_DEFAULT,
                    min=0,
                    max=MAX_TOKENS_MAX,
                    tooltip=MAX_TOKENS_TOOLTIP,
                ),
                io.Int.Input(
                    "seed",
                    default=0,
                    min=0,
                    max=0xFFFFFFFFFFFFFFFF,
                    control_after_generate=True,
                ),
                io.Int.Input(
                    "image_max_side",
                    default=IMAGE_MAX_SIDE_DEFAULT,
                    min=0,
                    max=16384,
                    tooltip=(
                        "Longest side in pixels for connected images before "
                        "sending. Smaller images are not enlarged. "
                        "0 sends native size."
                    ),
                ),
                io.Boolean.Input(
                    "label_images",
                    default=True,
                    tooltip=(
                        "With two or more images, put an <imageN> tag before "
                        "each one, N being its slot (image_3 is <image3>), so "
                        "prompts can name images directly. A single image is "
                        "sent unlabeled. Turn off to send bare images."
                    ),
                ),
                _LLMProvider.Input("provider", optional=True),
                _LLMOptions.Input("options", optional=True),
                _LLMMeta.Input(
                    "meta",
                    optional=True,
                    tooltip=(
                        "Accepts provider + options from an upstream "
                        "generation node. Explicit provider/options inputs "
                        "override meta values."
                    ),
                ),
                io.Autogrow.Input(
                    "images",
                    template=image_template,
                    optional=True,
                    tooltip=(
                        "Images for a vision model, sent in slot order "
                        "(image_1 first) ahead of the prompt. A batch sends "
                        "one image per frame. Refer to them as <image1>, "
                        "<image2>, ... in the system or user prompt."
                    ),
                ),
            ],
            outputs=[
                io.String.Output("text", display_name="text"),
                _LLMMeta.Output(
                    "meta",
                    display_name="meta",
                    tooltip=(
                        "Carries provider + options for chaining to "
                        "downstream generation nodes."
                    ),
                ),
            ],
            hidden=[io.Hidden.prompt, io.Hidden.unique_id, io.Hidden.extra_pnginfo],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs: object) -> float:
        """Always-rerun fingerprint (deliberate).

        Returning float("NaN") makes ComfyUI treat every queue as changed so LLM
        HTTP calls are not skipped by the cache. Do not replace with a stable
        hash unless product wants cached generate skips. See CODEBASE.md.
        """
        return float("NaN")

    @classmethod
    def validate_inputs(cls, **kwargs: object) -> bool:
        return True

    @classmethod
    def execute(
        cls,
        system_prompt: str,
        prompt: str,
        max_tokens: int = 0,
        seed: int = 0,
        image_max_side: int = 0,
        label_images: bool = True,
        provider: dict | None = None,
        options: dict | None = None,
        meta: dict | None = None,
        images: dict | None = None,
    ) -> io.NodeOutput:
        text, meta_out = generate_advanced(
            system_prompt,
            prompt,
            max_tokens=max_tokens,
            seed=seed,
            provider=provider,
            options=options,
            meta=meta,
            images=ordered_images(images),
            image_max_side=image_max_side,
            label_images=label_images,
            prompt_graph=cls.hidden.prompt,
            unique_id=cls.hidden.unique_id,
            extra_pnginfo=cls.hidden.extra_pnginfo,
        )
        return io.NodeOutput(text, meta_out)
