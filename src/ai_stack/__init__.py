"""ai-stack -- lifecycle supervisor for the local AI stack.

Starts, stops, restarts and reports the status of the local LLM stack
(Ollama, vLLM, ollama-proxy/llm-gateway, n8n) as a single unit. This is the
lifecycle/orchestration counterpart to ai-doctor (diagnosis) and vllm-monitor
(live metrics); it deliberately does not duplicate either of them.
"""

__version__ = "0.1.0"
