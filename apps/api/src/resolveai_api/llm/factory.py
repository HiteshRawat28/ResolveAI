from resolveai_api.config import ApiSettings

from .provider import OpenAIModelProvider, ScriptedModelProvider, StructuredModelProvider


def build_model_provider(settings: ApiSettings) -> StructuredModelProvider:
    if settings.llm_provider == "scripted":
        return ScriptedModelProvider()
    if settings.openai_api_key is None:
        raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
    return OpenAIModelProvider(
        api_key=settings.openai_api_key,
        model=settings.llm_model,
        base_url=settings.openai_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        max_attempts=settings.llm_max_attempts,
        retry_base_seconds=settings.llm_retry_base_seconds,
        max_retry_delay_seconds=settings.llm_max_retry_delay_seconds,
        input_cost_per_million=settings.llm_input_cost_per_million,
        output_cost_per_million=settings.llm_output_cost_per_million,
    )
