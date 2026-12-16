
"""Phase 09A - General-purpose file storage test."""

import io
import tempfile

from PIL import Image
from openpyxl import Workbook
from file_manager.storage import WorkspaceFileStore


def make_image(image_format):
    buffer = io.BytesIO()

    image = Image.new(
        "RGB",
        (640, 480),
        color="white",
    )

    image.save(buffer, format=image_format)

    return buffer.getvalue()


def make_excel():
    workbook = Workbook()
    sheet = workbook.active

    sheet.append(["Name", "Score"])
    sheet.append(["Alice", 95])
    sheet.append(["Bob", 88])

    buffer = io.BytesIO()
    workbook.save(buffer)

    return buffer.getvalue()


def main():

    print("=" * 60)
    print("AILab - Multimodal File Storage Test")
    print("=" * 60)

    test_files = [
        ("test.xlsx", make_excel()),
        ("chart.png", make_image("PNG")),
        ("photo.jpg", make_image("JPEG")),
        ("photo.webp", make_image("WEBP")),
        ("data.csv", b"name,score\nAlice,95\nBob,88"),
        ("notes.txt", b"AILab Workspace Test"),
        ("readme.md", b"# AILab Workspace"),
        ("config.json", b'{"model": "deepseek-flash"}'),
    ]

    with tempfile.TemporaryDirectory() as temp_dir:

        store = WorkspaceFileStore(root=temp_dir)

        user_id = "local-demo"
        thread_id = "phase09-test"

        print("\n[1] Valid file upload tests")

        for filename, data in test_files:

            metadata = store.save_upload(
                user_id,
                thread_id,
                filename,
                data,
            )

            restored_metadata, restored_data = (
                store.read_upload(
                    user_id,
                    thread_id,
                    metadata["file_id"],
                )
            )

            assert restored_data == data
            assert restored_metadata["filename"] == filename
            assert restored_metadata["sha256"] == metadata["sha256"]

            assert metadata["media_type"] != (
                "application/octet-stream"
            )

            print(
                f"[PASS] {filename:<15} "
                f"{len(data):>8} bytes | "
                f"{metadata['media_type']}"
            )

        print("\n[2] Invalid file rejection tests")

        invalid_files = [
            ("test.exe", b"unsupported binary"),
            ("fake.png", b"not an image"),
            ("fake.xlsx", b"not an excel"),
            ("invalid.json", b"{invalid json"),
            ("empty.txt", b""),
            ("fake.jpg", make_image("PNG")),
        ]

        for filename, data in invalid_files:

            try:
                store.save_upload(
                    user_id,
                    thread_id,
                    filename,
                    data,
                )

            except ValueError as exc:
                print(
                    f"[PASS] Rejected {filename}: {exc}"
                )

            else:
                raise AssertionError(
                    f"Invalid file accepted: {filename}"
                )

    print("\n" + "=" * 60)
    print("ALL MULTIMODAL STORAGE TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()