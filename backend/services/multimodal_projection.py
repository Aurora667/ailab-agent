"""Task-scoped image attachment offload and multimodal request projection."""
import asyncio
import base64
import hashlib
import logging
import tempfile
import threading

from pathlib import Path, PurePosixPath

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage

from file_manager.storage import validate_supported_file

MAX_ATTACHMENT_TOTAL_BYTES = 128 * 1024 * 1024

ATTACHMENT_KEY = "ailab_image_attachment"

logger = logging.getLogger(__name__)


# ==================================================
# 1. Image configuration
# ==================================================

IMAGE_SUFFIXES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}

SUFFIX_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

MAX_TOOL_IMAGE_BYTES = 20 * 1024 * 1024


# ==================================================
# 2. Task-scoped local and remote image registry
# ==================================================

class TaskImageRegistry:

    def __init__(self, files_client, prepare_file):

        self.files_client = files_client
        self.prepare_file = prepare_file

        # (mime_type, sha256) -> remote file ID
        self._cache = {}

        # Only files uploaded by this registry.
        self._owned_ids = set()

        self._lock = threading.Lock()
        self._closed = False
        # Task-scoped local attachment storage
        self._attachment_dir = None

        # attachment_id -> (path, mime_type)
        self._attachments = {}

        self._attachment_bytes = 0

    @staticmethod
    def _key(data, mime_type):

        return (
            mime_type,
            hashlib.sha256(data).hexdigest(),
        )

    # --------------------------------------------------
    # Register the original uploaded image
    # --------------------------------------------------

    def seed_source(
        self,
        filename,
        original,
        file_id,
    ):

        suffix = PurePosixPath(
            filename
        ).suffix.lower()

        mime_type = SUFFIX_MIME.get(suffix)

        if mime_type is None:
            return

        key = self._key(original, mime_type)

        with self._lock:

            if self._closed:
                raise RuntimeError(
                    "Image registry is closed"
                )

            self._cache[key] = file_id

        logger.info(
            "[Image Projection] Source image cached"
        )

    def register_attachment(self, filename, original):

        suffix = PurePosixPath(filename).suffix.lower()
        mime_type = SUFFIX_MIME.get(suffix)

        if mime_type is None:
            raise ValueError("Unsupported image type")

        if not isinstance(original, bytes):
            raise ValueError("Invalid image data")

        if not 0 < len(original) <= MAX_TOOL_IMAGE_BYTES:
            raise ValueError("Invalid image size")

        # Reuse existing safety validation.
        validate_supported_file(PurePosixPath(filename).name, original)

        digest = hashlib.sha256(original).hexdigest()

        attachment_id = f"sha256:{digest}"

        with self._lock:

            if self._closed:
                raise RuntimeError("Image registry is closed")

            cached = self._attachments.get(attachment_id)

            if cached is not None:

                if cached[1] != mime_type:
                    raise ValueError("Attachment MIME mismatch")

                logger.info(
                    "[Attachment] Local cache hit: %s",
                    digest[:12],
                )

            else:

                if (
                    self._attachment_bytes + len(original)
                    > MAX_ATTACHMENT_TOTAL_BYTES
                ):
                    raise ValueError(
                        "Task attachment budget exceeded"
                    )

                if self._attachment_dir is None:

                    self._attachment_dir = (
                        tempfile.TemporaryDirectory(
                            prefix="ailab-attachments-"
                        )
                    )

                path = (
                    Path(self._attachment_dir.name)
                    / f"{digest}{IMAGE_SUFFIXES[mime_type]}"
                )

                path.write_bytes(original)

                self._attachments[attachment_id] = (
                    path,
                    mime_type,
                )

                self._attachment_bytes += len(original)

                logger.info(
                    "[Attachment] Stored: %s, %s bytes",
                    digest[:12],
                    len(original),
                )

        return {
            "attachment_id": attachment_id,
            "mime_type": mime_type,
            "filename": PurePosixPath(filename).name,
            "size": len(original),
        }
    # --------------------------------------------------
    # Decode, validate, preprocess and upload
    # --------------------------------------------------

    def resolve_image(self, block):

        mime_type = block.get("mime_type")
        encoded = block.get("base64")

        if mime_type not in IMAGE_SUFFIXES:

            raise ValueError(
                "Unsupported tool image MIME type"
            )

        if not isinstance(encoded, str) or not encoded:

            raise ValueError(
                "Missing tool image Base64 content"
            )

        max_encoded = (
            4 * ((MAX_TOOL_IMAGE_BYTES + 2) // 3)
        )

        if len(encoded) > max_encoded:

            raise ValueError(
                "Tool image exceeds size limit"
            )

        original = base64.b64decode(
            encoded,
            validate=True,
        )

        return self.resolve_bytes(original, mime_type)

    def resolve_bytes(self, original, mime_type):

        if mime_type not in IMAGE_SUFFIXES:
            raise ValueError("Unsupported tool image MIME type")

        if not isinstance(original, bytes):
            raise ValueError("Invalid image data")

        if not 0 < len(original) <= MAX_TOOL_IMAGE_BYTES:

            raise ValueError(
                "Invalid tool image size"
            )

        key = self._key(original, mime_type)

        # Serialize cache lookup and upload.
        # Prevent duplicate uploads during concurrent calls.
        with self._lock:

            if self._closed:

                raise RuntimeError(
                    "Image registry is closed"
                )

            cached = self._cache.get(key)

            if cached is not None:

                logger.info(
                    "[Image Projection] Cache hit: %s",
                    key[1][:12],
                )

                return cached

            filename = (
                f"tool_image_{key[1][:16]}"
                f"{IMAGE_SUFFIXES[mime_type]}"
            )

            # Reuse existing file safety validation.
            validate_supported_file(
                filename,
                original,
            )

            # Reuse existing image preprocessing.
            model_filename, model_content = (
                self.prepare_file(
                    filename,
                    original,
                )
            )

            remote_id = self.files_client.upload_file(
                model_filename,
                model_content,
            )

            self._owned_ids.add(remote_id)
            self._cache[key] = remote_id

            logger.info(
                "[Image Projection] Uploaded: "
                "%s, %s -> %s bytes",
                filename,
                len(original),
                len(model_content),
            )

            return remote_id

    # --------------------------------------------------
    # Resolve a local immutable attachment reference
    # --------------------------------------------------

    def resolve_attachment(self, attachment_id):

        if not isinstance(attachment_id, str):
            raise ValueError("Invalid image attachment ID")

        with self._lock:

            if self._closed:
                raise RuntimeError("Image registry is closed")

            record = self._attachments.get(attachment_id)

            if record is None:
                raise ValueError("Unknown image attachment")

            path, mime_type = record
            original = path.read_bytes()

        # A local attachment contains the exact bytes observed
        # during read_file, even if the Sandbox path is overwritten.
        return self.resolve_bytes(original, mime_type)

    # --------------------------------------------------
    # Project original messages into model context
    # --------------------------------------------------

    def project_messages(self, messages):

        projected = []

        for message in messages:

            # New path: State contains attachment metadata, not Base64.
            if isinstance(message, ToolMessage):
                artifact = message.artifact

                if (
                    isinstance(artifact, dict)
                    and ATTACHMENT_KEY in artifact
                ):
                    attachment = artifact[ATTACHMENT_KEY]

                    if not isinstance(attachment, dict):
                        raise ValueError("Invalid image attachment")

                    remote_id = self.resolve_attachment(
                        attachment["attachment_id"]
                    )

                    if isinstance(message.content, str):
                        blocks = [
                            {"type": "text", "text": message.content}
                        ] if message.content else []
                    elif isinstance(message.content, list):
                        blocks = list(message.content)
                    else:
                        raise ValueError("Invalid tool message content")

                    blocks.append({
                        "type": "file",
                        "file_id": remote_id,
                    })

                    # Non-destructive projection: retain original State.
                    projected.append(
                        message.model_copy(
                            update={"content": blocks}
                        )
                    )

                    logger.info(
                        "[Image Projection] ToolMessage projected: %s",
                        message.tool_call_id,
                    )

                    continue

            # Legacy Base64 compatibility path.
            if (
                not isinstance(message, ToolMessage)
                or not isinstance(message.content, list)
            ):

                projected.append(message)
                continue

            blocks = []
            changed = False

            for block in message.content:

                if (
                    isinstance(block, dict)
                    and block.get("type") == "image"
                ):

                    remote_id = self.resolve_image(
                        block
                    )

                    blocks.append({
                        "type": "file",
                        "file_id": remote_id,
                    })

                    changed = True

                else:

                    # Preserve text and other blocks.
                    blocks.append(block)

            if changed:

                projected.append(
                    message.model_copy(
                        update={"content": blocks}
                    )
                )

                logger.info(
                    "[Image Projection] "
                    "ToolMessage projected: %s",
                    message.tool_call_id,
                )

            else:

                projected.append(message)

        return projected

    # --------------------------------------------------
    # Task lifecycle cleanup
    # --------------------------------------------------

    def close(self):

        with self._lock:

            if self._closed:
                return

            self._closed = True

            remote_ids = list(self._owned_ids)

            self._owned_ids.clear()
            self._cache.clear()

            attachment_dir = self._attachment_dir
            self._attachment_dir = None
            self._attachments.clear()
            self._attachment_bytes = 0

        if attachment_dir is not None:
            try:
                attachment_dir.cleanup()
                logger.info("[Attachment] Local storage cleaned up")
            except Exception as exc:
                logger.warning(
                    "[Attachment] Cleanup failed: %s",
                    type(exc).__name__,
                )

        for remote_id in remote_ids:

            try:

                self.files_client.delete_file(
                    remote_id
                )

                logger.info(
                    "[Image Projection] "
                    "Remote tool image deleted"
                )

            except Exception as exc:

                logger.warning(
                    "[Image Projection] "
                    "Remote image cleanup failed: %s",
                    type(exc).__name__,
                )


# ==================================================
# 3. Tool interception and model request middleware
# ==================================================

class MultimodalProjectionMiddleware(AgentMiddleware):

    def __init__(self, registry, backend=None):

        super().__init__()

        self.registry = registry
        self.backend = backend

    # --------------------------------------------------
    # Identify image read_file calls
    # --------------------------------------------------

    def _get_image_path(self, request):

        if self.backend is None:
            return None

        call = request.tool_call

        if call.get("name") != "read_file":
            return None

        # Never resurrect an unregistered or unavailable tool.
        if getattr(request, "tool", None) is None:
            return None

        args = call.get("args", {})

        if not isinstance(args, dict):
            return None

        path = args.get("file_path")

        if not isinstance(path, str):
            return None

        if PurePosixPath(path).suffix.lower() not in SUFFIX_MIME:
            return None

        return path

    # --------------------------------------------------
    # Download actual bytes without native Base64 encoding
    # --------------------------------------------------

    def _read_image(self, path, tool_call_id):

        try:
            # The task-owned Docker Backend remains responsible for
            # path normalization, allowed roots, symlink and size checks.
            responses = self.backend.download_files([path])

            if len(responses) != 1:
                raise RuntimeError("Invalid download response")

            result = responses[0]

            if result.error or result.content is None:
                raise ValueError("Image download failed")

            attachment = self.registry.register_attachment(
                filename=path,
                original=result.content,
            )

            logger.info(
                "[Attachment] Image read intercepted: %s",
                attachment["attachment_id"][:19],
            )

            return ToolMessage(
                name="read_file",
                tool_call_id=tool_call_id,
                content=(
                    f"Image read successfully: {path}. "
                    "The image is attached for visual analysis."
                ),
                artifact={ATTACHMENT_KEY: attachment},
                status="success",
            )

        except Exception as exc:
            logger.warning(
                "[Attachment] Image read failed: %s",
                type(exc).__name__,
            )

            return ToolMessage(
                name="read_file",
                tool_call_id=tool_call_id,
                content=(
                    "Image read failed. Check the file path, "
                    "access permissions, format and size."
                ),
                status="error",
            )

    # --------------------------------------------------
    # Intercept only supported image reads
    # --------------------------------------------------

    def wrap_tool_call(self, request, handler):

        path = self._get_image_path(request)

        if path is None:
            return handler(request)

        return self._read_image(path, request.tool_call["id"])

    async def awrap_tool_call(self, request, handler):

        path = self._get_image_path(request)

        if path is None:
            return await handler(request)

        return await asyncio.to_thread(
            self._read_image,
            path,
            request.tool_call["id"],
        )

    # --------------------------------------------------
    # Project image attachments before each model request
    # --------------------------------------------------

    def wrap_model_call(
        self,
        request,
        handler,
    ):

        messages = self.registry.project_messages(
            request.messages
        )

        return handler(
            request.override(
                messages=messages
            )
        )

    async def awrap_model_call(
        self,
        request,
        handler,
    ):

        # Files API currently uses synchronous HTTP.
        # Move upload/preprocessing away from the event loop.
        messages = await asyncio.to_thread(
            self.registry.project_messages,
            request.messages,
        )

        return await handler(
            request.override(
                messages=messages
            )
        )