"""ComfyUI IMAGE tensors to base64 PNG data URLs for OpenAI-style chat content."""

from __future__ import annotations

import base64
import io

# Qwen-Image 2.1 documents up to 10 reference images; names match its
# ``<image1>``-style 1-based references.
IMAGE_SLOT_NAMES: tuple[str, ...] = tuple(f"image_{i}" for i in range(1, 11))

IMAGE_MAX_SIDE_DEFAULT = 1024


def ordered_images(images: dict | None) -> list[tuple[int, object]]:
    """``(slot number, value)`` for connected autogrow slots, in slot order."""
    if not images:
        return []
    return [
        (number, images[name])
        for number, name in enumerate(IMAGE_SLOT_NAMES, start=1)
        if images.get(name) is not None
    ]


def labeled_image_urls(
    slots: list[tuple[int, object]], max_side: int = 0
) -> list[tuple[str, str]]:
    """``(label, data URL)`` per frame, labels named after the slot.

    ``image_3`` is ``<image3>`` even when earlier slots are empty, so prompts
    can name the socket they see. A batch adds `` frame N`` per frame.
    """
    out: list[tuple[str, str]] = []
    for number, batch in slots:
        urls = images_to_data_urls([batch], max_side)
        if len(urls) == 1:
            out.append((f"<image{number}>", urls[0]))
        else:
            out.extend(
                (f"<image{number}> frame {frame}", url)
                for frame, url in enumerate(urls, start=1)
            )
    return out


def images_to_data_urls(images: list, max_side: int = 0) -> list[str]:
    """Encode each frame of each IMAGE batch as a PNG data URL, in order.

    ComfyUI IMAGE values are float ``[B, H, W, C]`` in 0..1. A batch adds one
    entry per frame. Alpha is flattened onto white because vision encoders
    read RGB only. ``max_side >= 1`` downscales so the longest side fits;
    smaller images are never enlarged. ``0`` sends native size.
    """
    import numpy as np
    from PIL import Image

    urls: list[str] = []
    for batch in images:
        array = batch.cpu().numpy() if hasattr(batch, "cpu") else np.asarray(batch)
        if array.ndim == 3:
            array = array[None]
        for frame in array:
            pixels = np.clip(frame * 255.0, 0, 255).round().astype(np.uint8)
            channels = pixels.shape[-1]
            if channels == 1:
                gray = np.ascontiguousarray(pixels[..., 0])
                img = Image.fromarray(gray).convert("RGB")
            elif channels == 4:
                rgba = Image.fromarray(pixels)
                img = Image.new("RGB", rgba.size, (255, 255, 255))
                img.paste(rgba, mask=rgba.getchannel("A"))
            else:
                img = Image.fromarray(np.ascontiguousarray(pixels[..., :3]))
            if max_side >= 1 and max(img.size) > max_side:
                img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            encoded = base64.b64encode(buf.getvalue()).decode("ascii")
            urls.append(f"data:image/png;base64,{encoded}")
    return urls
