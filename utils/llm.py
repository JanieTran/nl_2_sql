import json
import requests
from config import get_logger

logger = get_logger()

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def call_llm(
    messages: list,
    config: dict,
    response_format: dict | None = None,
    plugins: list | None = None,
) -> str:
    """
    Call the OpenRouter chat completion API.

    Parameters
    ----------
    messages : list[dict]
        Chat messages in OpenAI format.
    config : dict
        Must contain: api_key, model, temperature, max_tokens.
    response_format : dict, optional
        Structured output spec, e.g. ``{"type": "json_schema", ...}``.
    plugins : list, optional
        OpenRouter plugins, e.g. ``[{"id": "response-healing"}]``.

    Returns
    -------
    str
        The raw text content from the model.

    Raises
    ------
    RuntimeError
        On any API failure (timeout, rate limit, network, etc.).
    """
    headers = {
        "Authorization": "Bearer {}".format(config["api_key"]),
        "Content-Type": "application/json",
    }

    payload = {
        "model": config["model"],
        "messages": messages,
        "temperature": config["temperature"],
        "max_tokens": config["max_tokens"],
    }

    if response_format is not None:
        payload["response_format"] = response_format

    if plugins is not None:
        payload["plugins"] = plugins

    try:
        response = requests.post(
            OPENROUTER_URL,
            headers=headers,
            json=payload,
            timeout=15,
        )
        response.raise_for_status()
    except requests.exceptions.Timeout as exc:
        raise RuntimeError("LLM request timed out: {}".format(exc)) from exc
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError("LLM connection error: {}".format(exc)) from exc
    except requests.exceptions.HTTPError as exc:
        raise RuntimeError("LLM HTTP error: {}".format(exc)) from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError("LLM request failed: {}".format(exc)) from exc

    try:
        data = response.json()
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, json.JSONDecodeError) as exc:
        raise RuntimeError("Malformed LLM response: {}".format(exc)) from exc
