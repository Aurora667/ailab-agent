"""Workspace file and task schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FileReference(BaseModel):

    model_config = ConfigDict(extra="forbid")

    kind: Literal["upload", "artifact"]

    file_id: str = Field(
        pattern=r"^[0-9a-f]{32}$"
    )

    task_id: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{32}$",
    )

    @model_validator(mode="after")
    def validate_reference(self):

        if self.kind == "artifact" and not self.task_id:
            raise ValueError(
                "Artifact reference requires task_id"
            )

        if self.kind == "upload" and self.task_id:
            raise ValueError(
                "Upload reference must not contain task_id"
            )

        return self


class SnapshotReference(BaseModel):

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(
        pattern=r"^[0-9a-f]{32}$"
    )

    paths: list[str] = Field(
        min_length=1,
        max_length=128,
    )



class WorkspaceTaskRequest(BaseModel):

    model_config = ConfigDict(extra="forbid")

    task: str = Field(
        min_length=1,
        max_length=20000,
    )

    source: FileReference | None = None

    mode: Literal["analysis", "artifact"] = "artifact"

    restore: SnapshotReference | None = None


class GeneratedFile(BaseModel):

    file_id: str
    filename: str
    media_type: str
    size_bytes: int
    download_path: str


class GeneratedFilesArtifact(BaseModel):

    type: Literal["ailab_generated_files"] = (
        "ailab_generated_files"
    )

    task_id: str
    thread_id: str
    files: list[GeneratedFile]


class WorkspaceTaskResult(BaseModel):

    status: Literal["success"] = "success"

    task_id: str

    content: str

    artifact: GeneratedFilesArtifact | None = None