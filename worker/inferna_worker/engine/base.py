"""Abstract base class for inference engines."""

from __future__ import annotations

from abc import ABC, abstractmethod


class BaseEngine(ABC):
    """Abstract base for inference engines.

    Subclasses implement the concrete lifecycle for a specific inference
    server (vLLM, SGLang, llama.cpp, …). All I/O is asynchronous.
    """

    @abstractmethod
    async def start(
        self,
        model_id: str,
        hf_repo_id: str,
        **kwargs,
    ) -> None:
        """Launch the inference engine subprocess.

        Args:
            model_id: Internal deployment identifier.
            hf_repo_id: HuggingFace repository ID for the model.
            **kwargs: Engine-specific options (quantization, parallelism, …).
        """
        ...

    @abstractmethod
    async def stop(self) -> None:
        """Shut down the inference engine gracefully."""
        ...

    @abstractmethod
    async def health(self) -> bool:
        """Return ``True`` when the engine is serving requests normally."""
        ...

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """``True`` while the engine subprocess is alive."""
        ...

    @property
    @abstractmethod
    def port(self) -> int | None:
        """The port the engine is (or was) listening on, or ``None``."""
        ...

    @property
    @abstractmethod
    def endpoint_url(self) -> str | None:
        """Full ``http://127.0.0.1:<port>`` URL, or ``None``."""
        ...
