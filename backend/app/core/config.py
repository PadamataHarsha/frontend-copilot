import math
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parents[2] / ".env")


class LLMConfigurationError(Exception):
    pass


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    model: str
    api_key: str
    timeout_seconds: float
    max_output_tokens: int

    @property
    def llm_max_output_tokens(self) -> int:
        return self.max_output_tokens

    @classmethod
    def from_env(cls) -> "LLMConfig":
        api_key = os.getenv("LLM_API_KEY", "").strip()
        if not api_key:
            raise LLMConfigurationError("LLM_API_KEY is not configured")

        try:
            timeout_seconds = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
            max_output_tokens = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "700"))
        except ValueError as error:
            raise LLMConfigurationError("LLM settings are invalid") from error

        if timeout_seconds <= 0 or max_output_tokens <= 0:
            raise LLMConfigurationError("LLM settings are invalid")

        return cls(
            base_url=os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1"),
            model=os.getenv("LLM_MODEL", "qwen/qwen3.8-27b"),
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_output_tokens=min(max_output_tokens, 700),
        )


@dataclass(frozen=True)
class UC2LLMConfig:
    provider: str
    model: str
    api_key: str | None
    timeout_seconds: float
    max_output_tokens: int

    @classmethod
    def from_env(cls) -> "UC2LLMConfig":
        provider = os.getenv("UC2_LLM_PROVIDER", "gemini").strip().lower()
        try:
            max_output_tokens = int(
                os.getenv("UC2_LLM_MAX_OUTPUT_TOKENS", "3000").strip()
            )
            if provider == "gemini":
                timeout_seconds = float(
                    os.getenv("GEMINI_TIMEOUT_SECONDS", "60").strip()
                )
            elif provider == "groq":
                timeout_seconds = float(os.getenv("LLM_TIMEOUT_SECONDS", "30").strip())
            else:
                raise LLMConfigurationError(
                    "UC2_LLM_PROVIDER must be gemini or groq"
                )
        except ValueError as error:
            raise LLMConfigurationError("UC2 LLM settings are invalid") from error

        if (
            max_output_tokens <= 0
            or timeout_seconds <= 0
            or not math.isfinite(timeout_seconds)
        ):
            raise LLMConfigurationError("UC2 LLM settings are invalid")

        if provider == "gemini":
            api_key = os.getenv("GEMINI_API_KEY", "").strip()
            if not api_key:
                raise LLMConfigurationError("GEMINI_API_KEY is not configured")
            model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
            if not model:
                raise LLMConfigurationError("GEMINI_MODEL is not configured")
        else:
            api_key = None
            model = os.getenv("LLM_MODEL", "qwen/qwen3.8-27b").strip()
            if not model:
                raise LLMConfigurationError("LLM_MODEL is not configured")

        return cls(
            provider=provider,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )


@dataclass(frozen=True)
class UC3LLMConfig:
    provider: str
    model: str
    api_key: str
    timeout_seconds: float
    max_output_tokens: int

    @classmethod
    def from_env(cls) -> "UC3LLMConfig":
        provider = os.getenv("UC3_LLM_PROVIDER", "gemini").strip().lower()
        if provider != "gemini":
            raise LLMConfigurationError("UC3_LLM_PROVIDER must be gemini")

        try:
            max_output_tokens = int(
                os.getenv("UC3_LLM_MAX_OUTPUT_TOKENS", "3500").strip()
            )
            timeout_seconds = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "60").strip())
        except ValueError as error:
            raise LLMConfigurationError("UC3 LLM settings are invalid") from error

        if (
            max_output_tokens <= 0
            or timeout_seconds <= 0
            or not math.isfinite(timeout_seconds)
        ):
            raise LLMConfigurationError("UC3 LLM settings are invalid")

        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured")

        model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        if not model:
            raise LLMConfigurationError("GEMINI_MODEL is not configured")

        return cls(
            provider=provider,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )


@dataclass(frozen=True)
class UC6LLMConfig:
    provider: str
    model: str
    api_key: str
    timeout_seconds: float
    max_output_tokens: int

    @classmethod
    def from_env(cls) -> "UC6LLMConfig":
        provider = os.getenv("UC6_LLM_PROVIDER", "gemini").strip().lower()
        if provider != "gemini":
            raise LLMConfigurationError("UC6_LLM_PROVIDER must be gemini")

        try:
            max_output_tokens = int(
                os.getenv("UC6_LLM_MAX_OUTPUT_TOKENS", "3000").strip()
            )
            timeout_seconds = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "60").strip())
        except ValueError as error:
            raise LLMConfigurationError("UC6 LLM settings are invalid") from error

        if (
            max_output_tokens <= 0
            or timeout_seconds <= 0
            or not math.isfinite(timeout_seconds)
        ):
            raise LLMConfigurationError("UC6 LLM settings are invalid")

        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured")

        model = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest").strip()
        if not model:
            raise LLMConfigurationError("GEMINI_MODEL is not configured")

        return cls(
            provider=provider,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )


@dataclass(frozen=True)
class UC13LLMConfig:
    provider: str
    model: str
    api_key: str
    timeout_seconds: float
    max_output_tokens: int

    @classmethod
    def from_env(cls) -> "UC13LLMConfig":
        provider = os.getenv("UC13_LLM_PROVIDER", "gemini").strip().lower()
        if provider != "gemini":
            raise LLMConfigurationError("UC13_LLM_PROVIDER must be gemini")

        try:
            max_output_tokens = int(
                os.getenv("UC13_LLM_MAX_OUTPUT_TOKENS", "5000").strip()
            )
            timeout_seconds = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "60").strip())
        except ValueError as error:
            raise LLMConfigurationError("UC13 LLM settings are invalid") from error

        if (
            max_output_tokens <= 0
            or timeout_seconds <= 0
            or not math.isfinite(timeout_seconds)
        ):
            raise LLMConfigurationError("UC13 LLM settings are invalid")

        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured")

        model = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest").strip()
        if not model:
            raise LLMConfigurationError("GEMINI_MODEL is not configured")

        return cls(
            provider=provider,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )


def get_settings() -> LLMConfig:
    return LLMConfig.from_env()
