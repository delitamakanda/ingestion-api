import time

from openai import AsyncOpenAI
from openai.types.responses import Response

from ingestion_api.core.logging import get_logger
from ingestion_api.core.metrics import LLM_DURATION_SECONDS, LLM_REQUESTS_TOTAL
from ingestion_api.llm.providers.base import LLMProvider, T
from ingestion_api.llm.usage.models import LLMUsage
from ingestion_api.llm.usage.recorder import LLMUsageRecorder

logger = get_logger(__name__)


class OpenAILLMProvider(LLMProvider):
    def __init__(self, api_key: str, model: str = "gpt-6.1-terra", usage_recorder: LLMUsageRecorder | None = None):
        self.client = AsyncOpenAI(api_key=api_key)
        self.model = model
        self.usage_recorder = usage_recorder if usage_recorder is not None else LLMUsageRecorder()

    def _record_usage(self, response: Response) -> None:
        usage = response.usage

        if usage is None:
            self.usage_recorder.record_missing(provider="openai", model=response.model or self.model)
            return

        input_details = usage.input_tokens_details
        output_details = usage.output_tokens_details

        self.usage_recorder.record(
            provider="openai",
            usage=LLMUsage(
                model=response.model or self.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cached_input_tokens=input_details.cached_tokens if input_details else 0,
                reasoning_tokens=output_details.reasoning_tokens if output_details else 0,
            ),
        )

    async def structured(self, *, system_prompt: str, user_prompt: str, schema: type[T]) -> T:
        start_time = time.perf_counter()
        try:
            response = await self.client.responses.parse(
                model=self.model,
                instructions=system_prompt,
                input=user_prompt,
                text_format=schema,
            )
            self._record_usage(response)

            if response.output_parsed is None:
                raise ValueError("LLM returned no parsable structured output")

        except Exception as exc:
            logger.error(
                "openai_llm_provider.structured.failed",
                model=self.model,
                error_type=type(exc).__name__,
            )
            LLM_REQUESTS_TOTAL.labels("failed").inc()
            raise
        else:
            LLM_REQUESTS_TOTAL.labels("completed").inc()
            return response.output_parsed
        finally:
            LLM_DURATION_SECONDS.observe(time.perf_counter() - start_time)

    async def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        start_time = time.perf_counter()
        try:
            response = await self.client.responses.create(
                model=self.model,
                instructions=system_prompt,
                input=user_prompt,
            )
            self._record_usage(response)
        except Exception as exc:
            logger.error(
                "openai_llm_provider.generate_text.failed",
                model=self.model,
                error_type=type(exc).__name__,
            )
            LLM_REQUESTS_TOTAL.labels("failed").inc()
            raise
        else:
            LLM_REQUESTS_TOTAL.labels("completed").inc()
            return response.output_text
        finally:
            LLM_DURATION_SECONDS.observe(time.perf_counter() - start_time)
