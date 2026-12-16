"""AILab Skill Management API."""

import json

from typing import Literal

from fastapi import (
    APIRouter,
    HTTPException,
    File,
    Form,
    UploadFile,
)

from pydantic import BaseModel, Field

from skill_manager.config import (
    MAX_SKILL_BYTES,
    MAX_PACKAGE_FILES,
    MAX_RESOURCE_BYTES,
    MAX_PACKAGE_BYTES,
    MAX_ZIP_BYTES,
)

from skill_manager.registry import (
    list_skills,
    install_skill,
    delete_skill,
)

from skill_manager.package_importer import (
    install_folder,
    install_zip,
)


router = APIRouter(
    prefix="/skills",
    tags=["Skill Management"],
)


class SkillImportRequest(BaseModel):

    content: str = Field(
        min_length=1,
        max_length=MAX_SKILL_BYTES,
    )


# ==================================================
# 1. 获取已安装技能
# ==================================================

@router.get("")
def get_skills():

    return {
        "skills": list_skills(),
    }


# ==================================================
# 2. 导入单个 SKILL.md
# ==================================================

@router.post("/import", status_code=201)
def import_skill(request: SkillImportRequest):

    try:

        skill = install_skill(
            request.content
        )

    except FileExistsError as exc:

        raise HTTPException(
            status_code=409,
            detail="Skill already exists.",
        ) from exc

    except ValueError as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    return {
        "message": "Skill installed successfully.",
        "skill": skill,
    }


# ==================================================
# 3. 导入完整技能包
# ==================================================

@router.post("/import/package", status_code=201)
def import_skill_package(
    kind: Literal["folder", "zip"] = Form(...),
    files: list[UploadFile] = File(...),
    paths: str = Form("[]"),
):

    try:

        # ------------------------------------------
        # ZIP 导入
        # ------------------------------------------

        if kind == "zip":

            if len(files) != 1:
                raise ValueError(
                    "Please upload exactly one ZIP file."
                )

            file = files[0]

            if not (file.filename or "").lower().endswith(".zip"):
                raise ValueError(
                    "Expected a ZIP file."
                )

            data = file.file.read(
                MAX_ZIP_BYTES + 1
            )

            skill = install_zip(data)

        # ------------------------------------------
        # 文件夹导入
        # ------------------------------------------

        else:

            if not 0 < len(files) <= MAX_PACKAGE_FILES:
                raise ValueError(
                    "Invalid number of uploaded files."
                )

            try:

                relative_paths = json.loads(paths)

            except json.JSONDecodeError as exc:

                raise ValueError(
                    "Invalid relative paths."
                ) from exc

            if (
                not isinstance(relative_paths, list)
                or len(relative_paths) != len(files)
                or not all(
                    isinstance(path, str)
                    for path in relative_paths
                )
            ):
                raise ValueError(
                    "File paths do not match uploaded files."
                )

            package_files = []

            total_size = 0

            for path, file in zip(relative_paths, files):

                data = file.file.read(
                    MAX_RESOURCE_BYTES + 1
                )

                if len(data) > MAX_RESOURCE_BYTES:
                    raise ValueError(
                        f"Resource too large: {path}"
                    )

                total_size += len(data)

                if total_size > MAX_PACKAGE_BYTES:
                    raise ValueError(
                        "Package exceeds size limit."
                    )

                package_files.append(
                    (path, data)
                )

            skill = install_folder(
                package_files
            )

    except FileExistsError as exc:

        raise HTTPException(
            status_code=409,
            detail="Skill already exists.",
        ) from exc

    except ValueError as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    finally:

        for file in files:
            file.file.close()

    return {
        "message": "Skill package installed successfully.",
        "skill": skill,
    }

# ==================================================
# 4. 删除已安装技能
# ==================================================

@router.delete("/{name}")
def remove_skill(name: str):

    try:

        result = delete_skill(name)

    except FileNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail="Skill not found.",
        ) from exc

    except ValueError as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except OSError as exc:

        raise HTTPException(
            status_code=500,
            detail="Failed to delete skill directory.",
        ) from exc

    return {
        "message": "Skill deleted successfully.",
        "skill": result,
    }