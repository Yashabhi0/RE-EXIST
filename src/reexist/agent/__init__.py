"""Single-agent orchestration module.

Coordinates investigation planning, tool selection, budget enforcement,
and cross-lifecycle reasoning across BEFORELIFE and AFTERLIFE strategies.

Owner: Shared (orchestration lead: Developer B).
Status: Provider configuration and factory implemented (B11.01). Agent runtime,
reasoning stages, and foundation routing are scheduled for B11.02+.
"""

from reexist.agent.config import (
    DEFAULT_GROQ_BASE_URL,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_TEST_MODEL_NAME,
    ModelProviderConfig,
    ModelProviderKind,
)
from reexist.agent.exceptions import (
    AgentError,
    AgentProviderError,
    AgentRuntimeError,
    MissingProviderCredentialError,
    ModelBudgetExhaustedError,
    ModelExecutionError,
    OrchestrationError,
    ReasoningError,
    UnsupportedModelProviderError,
)
from reexist.agent.orchestrator import AgentOrchestrator
from reexist.agent.providers import (
    BaseModelProvider,
    GroqModelProvider,
    MockModelProvider,
    ModelProvider,
    OllamaModelProvider,
    OpenAICompatibleModelProvider,
    create_model_provider,
)
from reexist.agent.reasoning import (
    DeterministicReasoningStage,
    EpistemicTag,
    ReasoningResult,
    ReasoningStage,
    ReasoningTask,
    UntrustedTextSanitizer,
)
from reexist.agent.runtime import (
    AgentRuntime,
    MockModelExecutor,
    ModelExecutionOutcome,
    ModelExecutionRecord,
    ModelExecutionResult,
    ModelExecutor,
    ModelTaskResult,
)

__all__ = [
    "DEFAULT_GROQ_BASE_URL",
    "DEFAULT_OLLAMA_BASE_URL",
    "DEFAULT_TEST_MODEL_NAME",
    "AgentError",
    "AgentOrchestrator",
    "AgentProviderError",
    "AgentRuntime",
    "AgentRuntimeError",
    "BaseModelProvider",
    "DeterministicReasoningStage",
    "EpistemicTag",
    "GroqModelProvider",
    "MissingProviderCredentialError",
    "MockModelExecutor",
    "MockModelProvider",
    "ModelBudgetExhaustedError",
    "ModelExecutionError",
    "ModelExecutionOutcome",
    "ModelExecutionRecord",
    "ModelExecutionResult",
    "ModelExecutor",
    "ModelProvider",
    "ModelProviderConfig",
    "ModelProviderKind",
    "ModelTaskResult",
    "OllamaModelProvider",
    "OpenAICompatibleModelProvider",
    "OrchestrationError",
    "ReasoningError",
    "ReasoningResult",
    "ReasoningStage",
    "ReasoningTask",
    "UnsupportedModelProviderError",
    "UntrustedTextSanitizer",
    "create_model_provider",
]
