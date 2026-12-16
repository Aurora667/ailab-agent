
"""DeepSeek multimodal message compatibility adapter."""

from typing import Any

from langchain_deepseek import ChatDeepSeek

from langchain_core.language_models import (
    LanguageModelInput,
)

from langchain_core.messages import ToolMessage


class ChatDeepSeekWithFiles(ChatDeepSeek):

    def _get_request_payload(
        self,
        input_: LanguageModelInput,
        *,
        stop: list[str] | None = None,
        **kwargs: Any,
    ) -> dict:

        # ==================================================
        # 1. Inspect original LangChain messages
        # ==================================================

        messages = self._convert_input(
            input_
        ).to_messages()

        tool_content = {}

        for message in messages:

            if not isinstance(message, ToolMessage):
                continue

            if not isinstance(message.content, list):
                continue

            blocks = message.content

            # Fail closed: never serialize raw image Base64
            # into an ordinary tool message string.
            if any(
                isinstance(block, dict)
                and block.get("type") == "image"
                for block in blocks
            ):

                raise ValueError(
                    "Unprojected tool image. "
                    "MultimodalProjectionMiddleware "
                    "is required."
                )

            has_remote_file = any(
                isinstance(block, dict)
                and block.get("type") == "file"
                and isinstance(
                    block.get("file_id"), str
                )
                and block["file_id"].startswith(
                    "file-api-"
                )
                for block in blocks
            )

            if not has_remote_file:
                continue

            normalized = []

            for block in blocks:

                if isinstance(block, str):

                    normalized.append({
                        "type": "text",
                        "text": block,
                    })

                elif (
                    isinstance(block, dict)
                    and block.get("type") == "text"
                    and isinstance(
                        block.get("text"), str
                    )
                ):

                    normalized.append({
                        "type": "text",
                        "text": block["text"],
                    })

                elif (
                    isinstance(block, dict)
                    and block.get("type") == "file"
                    and isinstance(
                        block.get("file_id"), str
                    )
                    and block["file_id"].startswith(
                        "file-api-"
                    )
                ):

                    normalized.append({
                        "type": "file",
                        "file_id": block["file_id"],
                    })

                else:

                    raise ValueError(
                        "Unsupported multimodal "
                        "tool content block"
                    )

            call_id = message.tool_call_id

            if call_id in tool_content:

                raise ValueError(
                    "Duplicate multimodal tool call ID"
                )

            tool_content[call_id] = normalized

        # ==================================================
        # 2. Build native DeepSeek payload
        # ==================================================

        payload = super()._get_request_payload(
            messages,
            stop=stop,
            **kwargs,
        )

        restored_ids = set()

        for message in payload.get("messages", []):

            role = message.get("role")

            # ==============================================
            # 3. Restore multimodal ToolMessage
            # ==============================================

            if role == "tool":

                call_id = message.get("tool_call_id")

                if call_id in tool_content:

                    if call_id in restored_ids:

                        raise ValueError(
                            "Duplicate tool result "
                            "in model payload"
                        )

                    message["content"] = (
                        tool_content[call_id]
                    )

                    restored_ids.add(call_id)

                continue

            # ==============================================
            # 4. Preserve existing user file adaptation
            # ==============================================

            if role != "user":
                continue

            content = message.get("content")

            if not isinstance(content, list):
                continue

            normalized = []

            for block in content:

                if (
                    isinstance(block, dict)
                    and block.get("type") == "file"
                ):

                    nested_file = block.get("file")

                    if isinstance(nested_file, dict):

                        file_id = nested_file.get(
                            "file_id"
                        )

                        if (
                            isinstance(file_id, str)
                            and file_id.startswith(
                                "file-api-"
                            )
                            and "file_data"
                            not in nested_file
                        ):

                            normalized.append({
                                "type": "file",
                                "file_id": file_id,
                            })

                            continue

                normalized.append(block)

            message["content"] = normalized

        if restored_ids != set(tool_content):

            raise RuntimeError(
                "Multimodal tool messages "
                "were lost during serialization"
            )

        return payload