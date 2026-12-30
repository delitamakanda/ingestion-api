from ingestion_api.core.logging import get_logger
from ingestion_api.core.metrics import LLM_TOKENS_TOTAL, LLM_USAGE_MISSING_TOTAL
from ingestion_api.llm.usage.models import LLMUsage

logger = get_logger(__name__)


class LLMUsageRecorder:
    def record(self, *, provider: str, usage: LLMUsage) -> None:
        token_counts = {
            "input_uncached": usage.uncached_input_tokens,
            "input_cached": usage.cached_input_tokens,
            "output_visible": (usage.output_tokens - usage.reasoning_tokens),
            "output_reasoning": usage.reasoning_tokens,
        }

        for token_type, count in token_counts.items():
            LLM_TOKENS_TOTAL.labels(provider=provider, model=usage.model, token_type=token_type).inc(count)

        logger.info(
            "llm.usage.recorded",
            provider=provider,
            model=usage.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_input_tokens=usage.cached_input_tokens,
            reasoning_tokens=usage.reasoning_tokens,
            total_tokens=usage.total_tokens,
        )

    def record_missing(self, *, provider: str, model: str) -> None:
        LLM_USAGE_MISSING_TOTAL.labels(provider=provider, model=model).inc()
        logger.warning(
            "llm.usage.missing",
            provider=provider,
            model=model,
        )
