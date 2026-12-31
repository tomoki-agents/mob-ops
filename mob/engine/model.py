"""Talks to the local model server. Starts it if needed, and stops only what it started."""
import contextlib
import json
import os
import shutil
import subprocess
import time
import urllib.request

SERVER = "http://127.0.0.1:11434"
MODEL = os.environ.get("MOB_MODEL", "gemma4:26b-a4b-it-q4_K_M")


class ModelError(Exception):
    """The model could not be reached. The message is shown to the user."""


def post(path, body=None, timeout=300):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(SERVER + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.load(reply)


def is_up():
    try:
        post("/api/version", timeout=2)
        return True
    except (OSError, ValueError):
        return False


@contextlib.contextmanager
def server():
    if is_up():
        yield
        return
    program = shutil.which("ollama")
    if not program:
        raise ModelError("Ollama isn't installed, so I can't start the local model.")
    settings = {**os.environ, "OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_NO_CLOUD": "1",
                "OLLAMA_MAX_LOADED_MODELS": "1", "OLLAMA_NUM_PARALLEL": "1"}
    process = subprocess.Popen([program, "serve"], env=settings, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=True)
    try:
        for _ in range(100):
            if is_up():
                break
            if process.poll() is not None:
                raise ModelError("The local model server didn't start.")
            time.sleep(0.1)
        else:
            raise ModelError("The local model server took too long to start.")
        yield
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def ask(prompt, form):
    """Return (reply text, tokens in, tokens out)."""
    try:
        reply = post("/api/chat", {
            "model": MODEL, "stream": False, "think": False, "format": form, "keep_alive": "5m",
            "options": {"temperature": 0, "seed": 1, "num_ctx": 8192, "num_predict": 900},
            "messages": [{"role": "user", "content": prompt}]})
        return reply["message"]["content"], reply.get("prompt_eval_count", 0), reply.get("eval_count", 0)
    except (OSError, ValueError, KeyError) as exc:
        raise ModelError(f"The local model didn't answer. Is {MODEL} downloaded?") from exc
