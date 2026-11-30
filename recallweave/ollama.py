"""Bounded loopback-only client for the local planner and responder."""
from http.client import HTTPConnection, HTTPException
import json
import os
import re

DEFAULT_MODEL = "gemma4-e4b-8k"
HEADERS = {"Content-Type": "application/json", "X-Consumidor": "recallweave",
           "X-Frente": "desktop", "X-Amostra": "0"}


def model_name():
    model = os.environ.get("RECALLWEAVE_LOCAL_MODEL") or DEFAULT_MODEL
    if not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", model) or "cloud" in model.lower():
        raise ValueError("Select an installed on-device Ollama model in Settings.")
    return model


def connection():
    conn = HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        conn.connect()
    except OSError:
        raise ValueError("Ollama is unavailable at 127.0.0.1:11434. Check Settings → Connections.") from None
    return conn


def complete(conn, messages, task, *, structured=False, on_text=None):
    body = dict(model=model_name(), messages=messages, reasoning_effort="none", temperature=0,
                max_tokens=750 if structured else 1500, stream=bool(on_text))
    if structured:
        body["response_format"] = {"type": "json_object"}
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(body, ensure_ascii=False).encode(),
                     {**HEADERS, "X-Tarefa": task})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("The local model could not complete this request. Check the installed Ollama model.")
        if not on_text:
            raw = response.read(131073)
            if len(raw) > 131072:
                raise ValueError("Local model response exceeds the size limit.")
            choice = json.loads(raw)["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise ValueError("The local model returned an incomplete reply.")
            return choice["message"]["content"]
        chunks = []
        count = 0
        stopped = False
        while line := response.readline(65537):
            if len(line) > 65536:
                raise ValueError("Local model stream exceeded the size limit.")
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            for choice in json.loads(data).get("choices", []):
                fragment = choice.get("delta", {}).get("content", "")
                if fragment:
                    count += len(fragment)
                    if count > 65536:
                        raise ValueError("Local model reply exceeded the size limit.")
                    chunks.append(fragment)
                    on_text(fragment)
                stopped |= choice.get("finish_reason") == "stop"
        if not stopped or not chunks:
            raise ValueError("Local reply was interrupted.")
        return "".join(chunks)
    except (OSError, HTTPException, KeyError, TypeError, IndexError, json.JSONDecodeError):
        raise ValueError("Ollama returned an incomplete response. Check Settings → Connections.") from None
    finally:
        conn.close()
