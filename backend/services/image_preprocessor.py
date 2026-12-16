
"""AILab image preprocessing for model requests."""

import io
import math

from pathlib import Path

from PIL import Image, ImageOps

from file_manager.storage import (
    IMAGE_FORMATS,
    validate_image,
)


# ==================================================
# 1. Model image budget
# ==================================================

MAX_MODEL_IMAGE_SIDE = 2048

MAX_MODEL_IMAGE_PIXELS = 1_700_000

JPEG_QUALITY = 90


# ==================================================
# 2. Calculate target resolution
# ==================================================

def calculate_target_size(width, height):

    scale = min(
        1.0,
        MAX_MODEL_IMAGE_SIDE / max(width, height),
        math.sqrt(
            MAX_MODEL_IMAGE_PIXELS / (width * height)
        ),
    )

    return (
        max(1, int(width * scale)),
        max(1, int(height * scale)),
    )


# ==================================================
# 3. Prepare model request file
# ==================================================

def prepare_model_file(
    filename: str,
    content: bytes,
) -> tuple[str, bytes]:

    suffix = Path(filename).suffix.lower()

    # 普通文件直接返回，不做任何修改
    if suffix not in IMAGE_FORMATS:
        return filename, content

    # 复用 File Store 的图片安全校验
    validate_image(filename, content)

    with Image.open(io.BytesIO(content)) as source:

        original_format = source.format

        orientation = source.getexif().get(274, 1)

        # 纠正 EXIF 方向
        image = ImageOps.exif_transpose(source)

        width, height = image.size

        target_size = calculate_target_size(
            width,
            height,
        )

        needs_resize = target_size != image.size

        has_alpha = (
            "A" in image.getbands()
            or "transparency" in image.info
        )

        # 小图片直接复用原始字节
        if (
            not needs_resize
            and orientation == 1
            and original_format in {"PNG", "JPEG"}
            and image.mode in {"RGB", "RGBA", "L"}
        ):
            return filename, content

        # 标准化像素通道
        image = image.convert(
            "RGBA" if has_alpha else "RGB"
        )

        # 等比例缩放，不主动放大
        if needs_resize:

            image = image.resize(
                target_size,
                Image.Resampling.LANCZOS,
            )

        # 仅重新编码模型请求版本
        buffer = io.BytesIO()

        stem = Path(filename).stem

        if original_format == "JPEG" and not has_alpha:

            output_filename = stem + ".jpg"

            image.save(
                buffer,
                format="JPEG",
                quality=JPEG_QUALITY,
                optimize=True,
            )

        else:

            output_filename = stem + ".png"

            image.save(
                buffer,
                format="PNG",
                optimize=True,
            )

        return (
            output_filename,
            buffer.getvalue(),
        )