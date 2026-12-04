"""Check the Gemini setup:  python -m shpa.check_llm"""

from .config import settings
from .agent.llm import GeminiClient


def main() -> None:
    if not settings.gemini_api_key:
        print("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key "
              "(https://aistudio.google.com/apikey). The demo runs in offline playbook mode until then.")
        return
    from google import genai
    client = genai.Client(api_key=settings.gemini_api_key)
    names = [m.name for m in client.models.list() if "gemini" in m.name and "generateContent" in (m.supported_actions or [])]
    print(f"{len(names)} Gemini models available to this key, e.g.:")
    for n in [n for n in names if "flash" in n][:8]:
        print("  ", n)
    llm = GeminiClient()
    data, lat = llm.generate_json("Reply with JSON only.", 'Return {"ok": true, "model": "<your model name>"}')
    print(f"configured model {settings.gemini_model!r} responded in {lat:.2f}s: {data}")


if __name__ == "__main__":
    main()


