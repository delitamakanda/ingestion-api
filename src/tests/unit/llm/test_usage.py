from ingestion_api.llm.usage.models import LLMUsage


def test_llm_usage_total_tokens():
    usage = LLMUsage(
        model="test-model",
        input_tokens=1000,
        output_tokens=500,
        cached_input_tokens=200,
        reasoning_tokens=100,
    )
    assert usage.total_tokens == 1500
    assert usage.uncached_input_tokens == 800
