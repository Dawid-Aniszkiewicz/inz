from django.conf import settings
from google import genai
from functools import lru_cache

@lru_cache(maxsize=1)
def _client():
    return genai.Client(api_key=settings.GEMINI_API_KEY)

def suggest_reply(text ,template_text):
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("Brak klucza GEMINI API")
    prompt =template_text.replace("{tekst}",text)
    response =_client().models.generate_content(model=settings.GEMINI_MODEL_NAME,contents=prompt)
    return response.text.strip()