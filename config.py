import json
from pydantic_settings import BaseSettings
from typing import Dict, List


class Settings(BaseSettings):
    # Fathom API keys (up to 9)
    fathom_api_key_1: str = ""
    fathom_api_key_2: str = ""
    fathom_api_key_3: str = ""
    fathom_api_key_4: str = ""
    fathom_api_key_5: str = ""
    fathom_api_key_6: str = ""
    fathom_api_key_7: str = ""
    fathom_api_key_8: str = ""
    fathom_api_key_9: str = ""

    # Pipedrive
    pipedrive_api_token: str = ""
    pipedrive_domain: str = ""

    # OpenAI API
    openai_api_key: str = ""

    # Google Chat webhook URLs (JSON string: {"email": "webhook_url"})
    google_chat_webhook_map: str = "{}"

    # Webhook server
    webhook_host: str = "0.0.0.0"
    webhook_port: int = 8000
    webhook_base_url: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @property
    def fathom_api_keys(self) -> List[str]:
        keys = [
            self.fathom_api_key_1,
            self.fathom_api_key_2,
            self.fathom_api_key_3,
            self.fathom_api_key_4,
            self.fathom_api_key_5,
            self.fathom_api_key_6,
            self.fathom_api_key_7,
            self.fathom_api_key_8,
            self.fathom_api_key_9,
        ]
        return [k for k in keys if k]

    @property
    def pipedrive_base_url(self) -> str:
        return f"https://{self.pipedrive_domain}.pipedrive.com/api/v1"

    @property
    def google_chat_webhooks(self) -> Dict[str, str]:
        return json.loads(self.google_chat_webhook_map)


settings = Settings()
