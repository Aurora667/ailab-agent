"""Task-scoped multimodal projection for vLLM."""

import base64

from pathlib import PurePosixPath

from langchain_core.messages import (
    HumanMessage,
    ToolMessage,
)

from services.multimodal_projection import (
    TaskImageRegistry,
    ATTACHMENT_KEY,
    SUFFIX_MIME,
)

from services.image_preprocessor import (
    prepare_model_file,
)


class VLLMTaskImageRegistry(TaskImageRegistry):

    def __init__(
        self,
        prepare_file=prepare_model_file,
        max_images=2,
    ):

        super().__init__(
            files_client=None,
            prepare_file=prepare_file,
        )

        if max_images < 1:

            raise ValueError(
                "max_images must be positive"
            )

        self.max_images = max_images

    # ==========================================
    # 1. Resolve local attachment to image_url
    # ==========================================

    def build_image_block(
        self,
        attachment_id,
    ):

        with self._lock:

            if self._closed:
                raise RuntimeError(
                    "Image registry is closed"
                )

            record = self._attachments.get(
                attachment_id
            )

            if record is None:
                raise ValueError(
                    "Unknown image attachment"
                )

            path, mime_type = record

            original = path.read_bytes()

        filename, content = self.prepare_file(
            path.name,
            original,
        )

        # Preprocessing may change the image format.
        mime_type = SUFFIX_MIME.get(
            PurePosixPath(filename).suffix.lower()
        )

        if mime_type is None:

            raise ValueError(
                "Unsupported model image format"
            )

        encoded = base64.b64encode(
            content
        ).decode("ascii")

        return {
            "type": "image_url",
            "image_url": {
                "url": (
                    f"data:{mime_type};base64,"
                    f"{encoded}"
                )
            },
        }

    # ==========================================
    # 2. Read attachment metadata from messages
    # ==========================================

    def get_attachment(self, message):

        if isinstance(message, ToolMessage):

            metadata = message.artifact

        elif isinstance(message, HumanMessage):

            metadata = message.additional_kwargs

        else:

            return None

        if not isinstance(metadata, dict):

            return None

        attachment = metadata.get(
            ATTACHMENT_KEY
        )

        if attachment is None:

            return None

        if (
            not isinstance(attachment, dict)
            or not isinstance(
                attachment.get("attachment_id"),
                str,
            )
        ):

            raise ValueError(
                "Invalid image attachment"
            )

        return attachment

    # ==========================================
    # 3. Select recent unique images
    # ==========================================

    def select_images(self, messages):

        selected = set()

        seen = set()

        for index in range(
            len(messages) - 1,
            -1,
            -1,
        ):

            attachment = self.get_attachment(
                messages[index]
            )

            if attachment is None:

                continue

            attachment_id = attachment[
                "attachment_id"
            ]

            if attachment_id in seen:

                continue

            seen.add(attachment_id)

            selected.add(index)

            if len(selected) >= self.max_images:

                break

        return selected

    # ==========================================
    # 4. Non-destructive model request projection
    # ==========================================

    def project_messages(self, messages):

        selected = self.select_images(
            messages
        )

        projected = []

        pending_tool_images = []

        def flush_tool_images():

            if not pending_tool_images:

                return

            projected.append(
                HumanMessage(
                    content=[
                        {
                            "type": "text",
                            "text": (
                                "The following images are "
                                "visual results from the "
                                "preceding tools, not a "
                                "new user task."
                            ),
                        },
                        *pending_tool_images,
                    ]
                )
            )

            pending_tool_images.clear()

        for index, message in enumerate(messages):

            # Never split a consecutive tool-result batch.
            if not isinstance(message, ToolMessage):

                flush_tool_images()

            # Fail closed for unexpected legacy raw images.
            if (
                isinstance(message, ToolMessage)
                and isinstance(message.content, list)
                and any(
                    isinstance(block, dict)
                    and block.get("type") in {
                        "image",
                        "image_url",
                    }
                    for block in message.content
                )
            ):

                raise ValueError(
                    "Unprojected tool image"
                )

            attachment = self.get_attachment(
                message
            )

            if attachment is None:

                projected.append(message)

                continue

            if isinstance(message.content, str):

                blocks = [
                    {
                        "type": "text",
                        "text": message.content,
                    }
                ]

            elif isinstance(message.content, list):

                blocks = list(message.content)

            else:

                raise ValueError(
                    "Invalid message content"
                )

            # Older images remain referenced but are not
            # repeatedly embedded into the model request.
            if index not in selected:

                blocks.append({
                    "type": "text",
                    "text": (
                        "This image is not attached to "
                        "the current model request. "
                        "Read it again if visual access "
                        "is required."
                    ),
                })

            else:

                image_block = self.build_image_block(
                    attachment["attachment_id"]
                )

                if isinstance(message, ToolMessage):

                    pending_tool_images.extend([
                        {
                            "type": "text",
                            "text": (
                                "Image from tool call "
                                f"{message.tool_call_id}: "
                                f"{attachment.get('filename', 'image')}"
                            ),
                        },
                        image_block,
                    ])

                else:

                    blocks.append(image_block)

            updates = {
                "content": blocks,
            }

            if isinstance(message, HumanMessage):

                extra = dict(
                    message.additional_kwargs
                )

                extra.pop(
                    ATTACHMENT_KEY,
                    None,
                )

                updates["additional_kwargs"] = extra

            projected.append(
                message.model_copy(
                    update=updates
                )
            )

        flush_tool_images()

        return projected