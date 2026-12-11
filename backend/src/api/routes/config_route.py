"""
config.py
Cau hinh cac tham so cho truy xuat va hoi dap voi LLM
"""

import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from src.api.api_schemas import (
    ApiResponse,
    ConfigData,
    ErrorResponse,
    SuccessResponse,
    UpdateConfigData,
)
from src.api.dependencies import get_config_data
from src.common.setting_config import get_settings
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

router = APIRouter(tags=["config"])

logger = setup_logger(name="config")


# GET: /api/v1/config
@router.get("/config", response_model=ApiResponse[ConfigData])
async def get_config(
    config_data: ConfigData = Depends(get_config_data),
) -> SuccessResponse[ConfigData]:
    """Trả về cấu hình hiện tại của hệ thống.

    Returns:
        ApiResponse bọc `ConfigData` mô tả các tham số cấu hình.
    """

    return SuccessResponse[ConfigData](
        message="Cấu hình hiện tại của hệ thống",
        result=config_data,
    )


# PUT /api/v1/config
@router.put("/config", response_model=ApiResponse[ConfigData])
async def update_config(
    update_data: UpdateConfigData,
    request: Request,
    current_config: ConfigData = Depends(get_config_data),
) -> SuccessResponse[ConfigData]:
    """Cập nhật cấu hình hiện tại của hệ thống.

    Args:
        update_data: Dữ liệu cập nhật cấu hình (các trường không None sẽ được cập nhật).
        request: Request hiện tại của FastAPI (dùng để truy cập app state).

    Returns:
        SuccessResponse bọc `ConfigData` mô tả các tham số cấu hình sau khi cập nhật.
    """
    update_dict = update_data.model_dump(exclude_unset=True)

    updated_config_dict = current_config.model_copy(update=update_dict)

    request.app.state.config_data = updated_config_dict

    FileUtil.save_json_file(
        data=updated_config_dict.model_dump(),
        dir=FileUtil.get_project_root() / "config",
        file_name="config.json",
    )

    logger.info(
        f"Cập nhật cấu hình thành công: {json.dumps(updated_config_dict.model_dump(), ensure_ascii=False, indent=2)}"
    )

    return SuccessResponse[ConfigData](
        message="Cập nhật cấu hình thành công",
        result=updated_config_dict,
    )
