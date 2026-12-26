"""Turning text into vectors, so that texts with a similar meaning are close to each other."""

import httpx2
from pydantic import JsonValue, SecretStr

from twiggy.domain.llm import BadAnswerError
from twiggy.domain.memory import DIMENSIONS
from twiggy.services.llm.provider import Wire, post

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"


class Embedding(Wire):
    values: list[float]


class Answer(Wire):
    embedding: Embedding


class GeminiEmbedder:
    """Uses the formats that Google asks for with gemini-embedding-2, for texts and for questions.

    Vectors of different models cannot be compared, so a new model means new vectors for all rows.
    """

    def __init__(self, http: httpx2.AsyncClient, key: SecretStr, model: str) -> None:
        self.http = http
        self.key = key
        self.model = model

    async def document(self, text: str) -> list[float]:
        return await self._embed(f"title: none | text: {text}")

    async def query(self, text: str) -> list[float]:
        return await self._embed(f"task: search result | query: {text}")

    async def _embed(self, text: str) -> list[float]:
        body: dict[str, JsonValue] = {
            "content": {"parts": [{"text": text}]},
            "outputDimensionality": DIMENSIONS,
        }
        headers = {"x-goog-api-key": self.key.get_secret_value()}
        answer = await post(self.http, URL.format(model=self.model), headers, body, Answer)
        if len(answer.embedding.values) != DIMENSIONS:
            raise BadAnswerError("wrong size")
        return answer.embedding.values
