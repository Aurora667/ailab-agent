"""DeepSeek Files API client."""

import os
from pathlib import Path

import requests
from dotenv import load_dotenv
from file_manager.storage import (
    SUPPORTED_FILE_TYPES,
    get_file_media_type,
)

ENV_PATH = (
    Path(__file__).resolve().parents[3]
    / ".env"
)

load_dotenv(ENV_PATH, override=False)

BASE_URL = "https://api.deepseek.com"

MODEL_NAME = "deepseek-flash"

XLSX_MIME_TYPE = (
    "application/vnd.openxmlformats-"
    "officedocument.spreadsheetml.sheet"
)

REMOTE_FILE_TTL = 3600


def get_deepseek_api_key():

    api_key = os.getenv("DEEPSEEK_API_KEY")

    if not api_key:
        raise RuntimeError(
            "DEEPSEEK_API_KEY is missing"
        )

    return api_key


class DeepSeekFilesClient:

    def __init__(self, api_key=None):

        self.api_key = (
            api_key or get_deepseek_api_key()
        )

    def _request(self, method, path, **kwargs):

        response = requests.request(
            method=method,
            url=f"{BASE_URL}{path}",
            headers={
                "Authorization": (
                    f"Bearer {self.api_key}"
                )
            },
            timeout=(15, 120),
            **kwargs,
        )

        response.raise_for_status()

        return response.json()


    def upload_file(
        self,
        filename: str,
        content: bytes,
        *,
        purpose: str = "user_data",
    ) -> str:

        suffix = Path(filename).suffix.lower()

        if suffix not in SUPPORTED_FILE_TYPES:
            raise ValueError(
                f"Unsupported file type: {suffix}"
            )

        if not content:
            raise ValueError("Empty file content")

        if purpose != "user_data":
            raise ValueError(
                "Only user_data purpose is supported yet"
            )

        media_type = get_file_media_type(filename)

        result = self._request(
            "POST",
            "/files",
            data={
                "purpose": purpose,
                "expires_after[anchor]": "created_at",
                "expires_after[seconds]": str(
                    REMOTE_FILE_TTL
                ),
            },
            files={
                "file": (
                    filename,
                    content,
                    media_type,
                )
            },
        )

        file_id = result.get("id")

        if (
            not isinstance(file_id, str)
            or not file_id.startswith("file-api-")
        ):
            raise RuntimeError(
                "Invalid DeepSeek file ID"
            )

        return file_id

    def upload_excel(
        self,
        filename: str,
        content: bytes,
    ) -> str:
        """Backward-compatible Excel upload."""

        if Path(filename).suffix.lower() != ".xlsx":
            raise ValueError("Expected XLSX file")

        return self.upload_file(
            filename,
            content,
        )
    def delete_file(self, file_id: str):

        result = self._request(
            "DELETE",
            f"/files/{file_id}",
        )

        if result.get("deleted") is not True:

            raise RuntimeError(
                "DeepSeek file cleanup failed"
            )