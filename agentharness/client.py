"""Minimal client for OpenAI-compatible chat endpoints (Ollama, llama.cpp server, vLLM, LM Studio)."""
import json, os, urllib.request


def chat(base_url, model, messages, tools=None, timeout=120, api_key=None, temperature=0.0):
    body = {"model": model, "messages": messages, "temperature": temperature, "stream": False}
    if tools:
        body["tools"] = tools
    headers = {"Content-Type": "application/json", "User-Agent": "local-agent-harness"}
    key = api_key or os.environ.get("OPENAI_API_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    return data["choices"][0]["message"]
