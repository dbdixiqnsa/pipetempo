from pathlib import Path
from typing import List, Literal, Optional, Tuple, Type, Union

from pydantic import AnyHttpUrl, BaseModel, Field
from pydantic_core import Url
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.sources import PydanticBaseSettingsSource

from plombery.config.parser import SettingsFileSource
from plombery.schemas import NotificationRule

BASE_SETTINGS_FOLDER = Path()


class ResourceLimits(BaseModel):
    max_run_memory_mb: int = Field(1024, ge=64)
    cpu_high_percent: int = Field(85, ge=15, le=100)
    memory_high_percent: int = Field(85, ge=15, le=99)


class Settings(BaseSettings):
    resource_limits: ResourceLimits = Field(default_factory=ResourceLimits)
    allowed_origins: Union[List[AnyHttpUrl], Literal["*"]] = [
        "http://localhost:5173", "http://127.0.0.1:5173"
    ]
    data_path: Path = Field(default_factory=Path.cwd)
    max_upload_size: int = 5 * 1024 * 1024  # 5 MiB cap for uploaded pipeline scripts
    database_url: str = "sqlite:///./plombery.db"
    database_auth_token: Optional[str] = None
    frontend_url: AnyHttpUrl = Url("http://localhost:8000")
    notifications: Optional[List[NotificationRule]] = None

    model_config = SettingsConfigDict(
        env_file=BASE_SETTINGS_FOLDER / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: Type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> Tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            file_secret_settings,
            SettingsFileSource(settings_cls),
        )
