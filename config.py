from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8"
    )
    secret_key: SecretStr
    algorithm : str = "HS256"
    access_token_expire_minutes : int = 7 * 24 * 60 # 7 days, so a login doesn't end in the middle of a workout

settings = Settings() #loaded from .env