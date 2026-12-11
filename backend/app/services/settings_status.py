"""Shared derived status for configured integrations."""


def llm_configured(
    provider: str | None,
    base_url: str | None,
    model: str | None,
    api_key: str | None,
) -> bool:
    """Return whether the stored LLM settings are enough to use the LLM."""
    # Ollama runs locally and does not require an API key.
    if provider == "ollama":
        return bool(provider and base_url and model)
    return bool(provider and base_url and model and api_key)
