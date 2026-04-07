"""
LLM service supporting Claude API and Ollama.
Streams text tokens from the language model.
"""
from typing import AsyncIterator

from app import config


async def stream_response(
    conversation_history: list[dict],
) -> AsyncIterator[str]:
    """
    Stream text tokens from the LLM given a conversation history.
    conversation_history: list of {"role": "user"|"assistant", "content": "..."}
    Yields text chunks as they arrive.
    """
    if config.LLM_PROVIDER == "anthropic":
        async for chunk in _stream_anthropic(conversation_history):
            yield chunk
    elif config.LLM_PROVIDER == "ollama":
        async for chunk in _stream_ollama(conversation_history):
            yield chunk
    else:
        raise ValueError(f"Unknown LLM_PROVIDER: {config.LLM_PROVIDER}")


async def _stream_anthropic(history: list[dict]) -> AsyncIterator[str]:
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)

    async with client.messages.stream(
        model="claude-haiku-4-5",
        max_tokens=config.LLM_MAX_TOKENS,
        temperature=config.LLM_TEMPERATURE,
        system=config.SYSTEM_PROMPT,
        messages=history,
    ) as stream:
        async for text in stream.text_stream:
            yield text


async def _stream_ollama(history: list[dict]) -> AsyncIterator[str]:
    import httpx

    messages = [{"role": "system", "content": config.SYSTEM_PROMPT}] + history

    async with httpx.AsyncClient(timeout=60) as client:
        async with client.stream(
            "POST",
            f"{config.OLLAMA_BASE_URL}/api/chat",
            json={
                "model": config.OLLAMA_MODEL,
                "messages": messages,
                "stream": True,
                "options": {
                    "temperature": config.LLM_TEMPERATURE,
                    "num_predict": config.LLM_MAX_TOKENS,
                    "top_p": 0.9,
                },
            },
        ) as response:
            import json

            async for line in response.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                content = data.get("message", {}).get("content", "")
                if content:
                    yield content
                if data.get("done"):
                    break
