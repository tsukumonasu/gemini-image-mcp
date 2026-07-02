"""
Gemini Enterprise Agent Platform の Gemini 画像モデル API クライアント。

素の generateContent を叩く（非公式の wrapped body は使わない）。
認証は auth.py の OAuth access token を使用。

リクエスト形式（generateContent）:
  {
    "contents": [{"role":"user","parts":[{"text": "..."}]}],
    "generationConfig": {
      "responseModalities": ["IMAGE"],
      "imageConfig": {"aspectRatio": "1:1", "imageSize": "1K"}
    }
  }
レスポンス: candidates[].content.parts[].inlineData.{mimeType,data(base64)}
"""

import base64
import logging
import mimetypes
import os
from typing import Any, Optional

import httpx

from .constants import build_generate_url, LOCATION

logger = logging.getLogger(__name__)


class RateLimitError(Exception):
    def __init__(self, message: str, retry_after_ms: int = 60000) -> None:
        super().__init__(message)
        self.retry_after_ms = retry_after_ms


class CapacityError(Exception):
    def __init__(self, message: str, retry_after_ms: int = 60000) -> None:
        super().__init__(message)
        self.retry_after_ms = retry_after_ms


def image_to_inline_data(image_path: str) -> dict[str, Any]:
    """入力画像を inlineData パートに変換する（画像編集用）。"""
    abs_path = os.path.abspath(os.path.expanduser(image_path))
    if not os.path.exists(abs_path):
        raise ValueError(f"入力画像が見つかりません: {abs_path}")
    with open(abs_path, "rb") as f:
        raw = f.read()
    mime = mimetypes.guess_type(abs_path)[0] or "image/png"
    return {"inlineData": {"mimeType": mime, "data": base64.b64encode(raw).decode()}}


def build_contents(
    prompt: str,
    input_image: Optional[dict[str, Any]] = None,
    session_history: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    """会話 contents を構築する。"""
    contents: list[dict[str, Any]] = []
    if session_history:
        contents.extend(session_history)
    user_parts: list[dict[str, Any]] = []
    if input_image:
        user_parts.append(input_image)
    user_parts.append({"text": prompt})
    contents.append({"role": "user", "parts": user_parts})
    return contents


def _build_request_body(
    contents: list[dict[str, Any]],
    aspect_ratio: str,
    image_size: str,
    count: int,
) -> dict[str, Any]:
    """公式 generateContent のリクエストボディを構築する。"""
    return {
        "contents": contents,
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {
                "aspectRatio": aspect_ratio,
                "imageSize": image_size,
            },
            "candidateCount": count,
        },
    }


async def generate_images(
    access_token: str,
    project_id: str,
    model: str,
    contents: list[dict[str, Any]],
    *,
    aspect_ratio: str,
    image_size: str,
    count: int = 1,
    location: str = LOCATION,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Gemini Enterprise Agent Platform で画像を生成する。"""
    url = build_generate_url(project_id, model, location)
    body = _build_request_body(contents, aspect_ratio, image_size, count)
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {access_token}",
    }

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            resp = await client.post(url, headers=headers, json=body)
        except httpx.HTTPError as e:
            raise ValueError(f"API への接続に失敗しました: {e}") from e

    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        retry_ms = int(retry_after) * 1000 if retry_after else 60 * 1000
        raise RateLimitError(
            f"レート制限を超過しました。約 {max(1, retry_ms // 1000)} 秒後に再試行してください。",
            retry_ms,
        )

    if resp.status_code == 503:
        raise CapacityError(f"モデル容量が不足しています（503）: {resp.text[:500]}")

    if resp.status_code == 401 or resp.status_code == 403:
        raise ValueError(
            f"認証/権限エラー ({resp.status_code}): {resp.text[:500]}\n"
            "OAuth ログイン状態（必要なら reauthorize）、プロジェクトの Gemini Enterprise Agent Platform（aiplatform）API 有効化、"
            "および該当モデルへのアクセス権を確認してください。"
        )

    if resp.status_code != 200:
        raise ValueError(f"API リクエストに失敗しました ({resp.status_code}): {resp.text[:800]}")

    return resp.json()


def extract_images(response: dict[str, Any]) -> list[dict[str, str]]:
    """レスポンスから画像(base64)を取り出す。"""
    if response.get("error"):
        raise ValueError(f"API エラー: {response['error'].get('message')}")

    pf = response.get("promptFeedback") or {}
    if pf.get("blockReason"):
        raise ValueError(f"安全フィルタによりブロックされました: {pf['blockReason']}")

    candidates = response.get("candidates") or []
    if not candidates:
        raise ValueError("画像が生成されませんでした（空のレスポンス）")

    images: list[dict[str, str]] = []
    for cand in candidates:
        if cand.get("finishReason") == "SAFETY":
            logger.warning("安全フィルタによりブロックされた候補をスキップ")
            continue
        parts = (cand.get("content") or {}).get("parts") or []
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                images.append(
                    {
                        "mimeType": inline.get("mimeType") or inline.get("mime_type", "image/png"),
                        "data": inline["data"],
                    }
                )

    if not images:
        raise ValueError("レスポンスに画像データが含まれていませんでした")
    return images
