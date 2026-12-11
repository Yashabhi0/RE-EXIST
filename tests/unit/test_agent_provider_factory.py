"""Unit tests for the shared agent model provider factory."""

import httpx
import pytest

import reexist.agent as agent_module
import reexist.tools as tools_module
from reexist.agent import (
    DEFAULT_GROQ_BASE_URL,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_TEST_MODEL_NAME,
    GroqModelProvider,
    MissingProviderCredentialError,
    MockModelProvider,
    ModelProvider,
    ModelProviderConfig,
    ModelProviderKind,
    OllamaModelProvider,
    OpenAICompatibleModelProvider,
    UnsupportedModelProviderError,
    create_model_provider,
)


@pytest.mark.unit
def test_factory_constructs_ollama_provider_descriptor() -> None:
    """Ollama selection produces an inert local provider descriptor."""
    config = ModelProviderConfig(provider=ModelProviderKind.OLLAMA, model="llama3.2")
    provider = create_model_provider(config)

    assert isinstance(provider, OllamaModelProvider)
    assert isinstance(provider, ModelProvider)
    assert provider.kind is ModelProviderKind.OLLAMA
    assert provider.model_name == "llama3.2"
    assert provider.endpoint_url == DEFAULT_OLLAMA_BASE_URL
    assert provider.requires_api_key is False
    assert provider.timeout_seconds == 30.0
    assert provider.max_retries == 2


@pytest.mark.unit
def test_factory_honors_custom_ollama_endpoint() -> None:
    """Configurable Ollama base URLs are not replaced by the default."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.OLLAMA,
        model="llama3.2",
        base_url="http://localhost:11500",
    )
    provider = create_model_provider(config)

    assert provider.endpoint_url == "http://localhost:11500"


@pytest.mark.unit
def test_factory_constructs_groq_provider_with_credential() -> None:
    """Groq selection requires an API key and reports the cloud endpoint."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.GROQ,
        model="llama-3.3-70b-versatile",
        api_key="gsk_placeholder_key",
    )
    provider = create_model_provider(config)

    assert isinstance(provider, GroqModelProvider)
    assert provider.endpoint_url == DEFAULT_GROQ_BASE_URL
    assert provider.requires_api_key is True
    assert "gsk_placeholder_key" not in str(provider.redacted_summary())


@pytest.mark.unit
def test_factory_rejects_groq_without_credential() -> None:
    """Missing Groq credentials raise an explicit error, never a silent fallback."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.GROQ,
        model="llama-3.3-70b-versatile",
    )

    with pytest.raises(MissingProviderCredentialError) as error:
        create_model_provider(config)

    assert "GROQ_API_KEY" in str(error.value)
    assert error.value.code == "MISSING_PROVIDER_CREDENTIAL"


@pytest.mark.unit
def test_factory_constructs_openai_compatible_provider() -> None:
    """OpenAI-compatible endpoints keep their explicit base URL and credential."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.OPENAI_COMPATIBLE,
        model="serving-model",
        base_url="https://inference.example.internal/v1",
        api_key="sk_placeholder_key",
    )
    provider = create_model_provider(config)

    assert isinstance(provider, OpenAICompatibleModelProvider)
    assert provider.endpoint_url == "https://inference.example.internal/v1"


@pytest.mark.unit
def test_factory_rejects_openai_compatible_without_credential() -> None:
    """Missing endpoint credentials raise an actionable error naming the variable."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.OPENAI_COMPATIBLE,
        model="serving-model",
        base_url="https://inference.example.internal/v1",
    )

    with pytest.raises(MissingProviderCredentialError) as error:
        create_model_provider(config)

    assert "REEXIST_LLM_API_KEY" in str(error.value)


@pytest.mark.unit
def test_factory_constructs_offline_test_provider_without_credentials() -> None:
    """The test provider works fully offline with deterministic defaults."""
    provider = create_model_provider(ModelProviderConfig())

    assert isinstance(provider, MockModelProvider)
    assert provider.endpoint_url is None
    assert provider.requires_api_key is False
    assert provider.model_name == DEFAULT_TEST_MODEL_NAME


@pytest.mark.unit
def test_factory_rejects_unsupported_provider_identifier() -> None:
    """Unknown provider identifiers raise instead of substituting another model."""
    config = ModelProviderConfig()
    config.provider = "bogus"  # type: ignore[assignment]

    with pytest.raises(UnsupportedModelProviderError) as error:
        create_model_provider(config)

    assert error.value.code == "UNSUPPORTED_MODEL_PROVIDER"
    assert "bogus" in str(error.value)


@pytest.mark.unit
def test_factory_construction_is_deterministic_across_repeated_calls() -> None:
    """Repeated construction yields equivalent summaries and fresh instances."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.OLLAMA,
        model="llama3.2",
    )
    first = create_model_provider(config)
    second = create_model_provider(config)

    assert first is not second
    assert first.redacted_summary() == second.redacted_summary()


@pytest.mark.unit
def test_factory_construction_never_instantiates_http_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Constructing every provider category must not open any HTTP client."""

    def _forbidden_client(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Provider construction must not instantiate HTTP clients.")

    monkeypatch.setattr(httpx, "Client", _forbidden_client)
    monkeypatch.setattr(httpx, "AsyncClient", _forbidden_client)

    configs = [
        ModelProviderConfig(),
        ModelProviderConfig(provider=ModelProviderKind.OLLAMA, model="llama3.2"),
        ModelProviderConfig(
            provider=ModelProviderKind.GROQ,
            model="llama-3.3-70b-versatile",
            api_key="gsk_placeholder_key",
        ),
        ModelProviderConfig(
            provider=ModelProviderKind.OPENAI_COMPATIBLE,
            model="serving-model",
            base_url="https://inference.example.internal/v1",
            api_key="sk_placeholder_key",
        ),
    ]

    for config in configs:
        provider = create_model_provider(config)
        assert provider.redacted_summary()["kind"] == config.provider.value


@pytest.mark.unit
def test_agent_module_does_not_duplicate_shared_infrastructure() -> None:
    """Request budgets and HTTP transport remain solely owned by reexist.tools."""
    assert hasattr(tools_module, "RequestBudgetTracker")
    assert hasattr(tools_module, "SharedHttpTransport")

    assert not hasattr(agent_module, "RequestBudgetTracker")
    assert not hasattr(agent_module, "SharedHttpTransport")
