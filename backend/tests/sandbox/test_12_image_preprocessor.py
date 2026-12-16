
"""Phase 09B - Image preprocessing tests."""

import io

from PIL import Image

from services.image_preprocessor import (
    prepare_model_file,
    MAX_MODEL_IMAGE_SIDE,
    MAX_MODEL_IMAGE_PIXELS,
)


def make_image(
    width,
    height,
    image_format="PNG",
    mode="RGB",
    exif=None,
):

    image = Image.new(
        mode,
        (width, height),
        color="white",
    )

    buffer = io.BytesIO()

    kwargs = {}

    if exif is not None:
        kwargs["exif"] = exif

    image.save(
        buffer,
        format=image_format,
        **kwargs,
    )

    return buffer.getvalue()


def check_image(filename, original):

    model_filename, model_content = (
        prepare_model_file(filename, original)
    )

    with Image.open(io.BytesIO(original)) as source:

        original_size = source.size

    with Image.open(io.BytesIO(model_content)) as result:

        result.load()

        width, height = result.size

        assert max(width, height) <= (
            MAX_MODEL_IMAGE_SIDE
        )

        assert width * height <= (
            MAX_MODEL_IMAGE_PIXELS
        )

        print(f"[PASS] {filename}")
        print(f"  Original: {original_size}")
        print(f"  Model:    {result.size}")
        print(f"  Format:   {result.format}")
        print(f"  Bytes:    {len(original)} -> {len(model_content)}")

        return result.size


def main():

    print("=" * 60)
    print("AILab - Image Preprocessor Test")
    print("=" * 60)

    # 1. 普通文件不经过图片处理
    csv_data = b"name,score\nAlice,95"

    assert prepare_model_file(
        "test.csv",
        csv_data,
    ) == ("test.csv", csv_data)

    print("[PASS] Non-image passthrough")

    # 2. 小图片不重新编码
    small = make_image(640, 480)

    assert prepare_model_file(
        "small.png",
        small,
    ) == ("small.png", small)

    print("[PASS] Small PNG passthrough")

    # 3. 大尺寸图片
    check_image(
        "large.png",
        make_image(4000, 3000),
    )

    # 4. 超宽图片
    size = check_image(
        "wide.png",
        make_image(6000, 1000),
    )

    assert size == (2048, 341)

    # 5. JPEG
    check_image(
        "photo.jpg",
        make_image(3000, 2000, "JPEG"),
    )

    # 6. 透明通道保留
    transparent = make_image(
        2000,
        2000,
        mode="RGBA",
    )

    _, result = prepare_model_file(
        "transparent.png",
        transparent,
    )

    with Image.open(io.BytesIO(result)) as image:

        assert image.mode == "RGBA"

    print("[PASS] Alpha channel preserved")

    # 7. WebP 转换为 PNG
    webp = make_image(640, 480, "WEBP")

    filename, result = prepare_model_file(
        "sample.webp",
        webp,
    )

    assert filename == "sample.png"

    with Image.open(io.BytesIO(result)) as image:

        assert image.format == "PNG"

    print("[PASS] WebP to PNG")

    # 8. EXIF 图片方向纠正
    exif = Image.Exif()
    exif[274] = 6

    rotated = make_image(
        800,
        600,
        "JPEG",
        exif=exif,
    )

    size = check_image(
        "rotated.jpg",
        rotated,
    )

    assert size == (600, 800)

    print("[PASS] EXIF orientation corrected")

    print("=" * 60)
    print("ALL IMAGE PREPROCESSOR TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()