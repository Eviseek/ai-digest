import httpx


def make_client() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": "ai-digest/0.1"})
