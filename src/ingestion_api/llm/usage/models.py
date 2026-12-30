from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LLMUsage:
    model: str
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0
    reasoning_tokens: int = 0

    def __post_init__(self):
        values = (
            self.input_tokens,
            self.output_tokens,
            self.cached_input_tokens,
            self.reasoning_tokens,
        )

        if any(value < 0 for value in values):
            raise ValueError("Invalid value for input_tokens")

        if self.cached_input_tokens > self.input_tokens:
            raise ValueError("cached_input_tokens cannot be greater than input_tokens")

        if self.reasoning_tokens > self.output_tokens:
            raise ValueError("reasoning_tokens cannot be greater than output_tokens")

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def uncached_input_tokens(self) -> int:
        return self.input_tokens - self.cached_input_tokens
