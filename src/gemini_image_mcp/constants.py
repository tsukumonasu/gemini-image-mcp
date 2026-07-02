"""
Gemini Enterprise Agent Platform の Gemini 画像モデル生成の定数。

認証は MCP 内蔵のブラウザ OAuth を使う（auth.py 参照）。非公式APIには依存しない。

出所（公式ドキュメント）:
  - https://ai.google.dev/gemini-api/docs/image-generation（モデルID）
  - https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-1-flash-image
    （アスペクト比・解像度・モデル仕様）
"""

import os

# --- Gemini Enterprise Agent Platform エンドポイント ---
# ホストは aiplatform.googleapis.com。
# publishers/google/models/{MODEL}:generateContent を projects/{PROJECT}/locations/{LOCATION} 下で叩く
VERTEX_API_HOST = os.environ.get(
    "GEMINI_IMAGE_API_HOST", "https://aiplatform.googleapis.com"
)
# 画像モデルは global エンドポイントで提供
LOCATION = os.environ.get("GEMINI_IMAGE_LOCATION", "global")


def build_generate_url(project_id: str, model: str, location: str = LOCATION) -> str:
    """generateContent の完全な URL を組み立てる。"""
    return (
        f"{VERTEX_API_HOST}/v1/projects/{project_id}/locations/{location}"
        f"/publishers/google/models/{model}:generateContent"
    )


# --- モデル（GEMINI_IMAGE_MODEL / MCP設定で切替可能）---
# 出所: ai.google.dev/gemini-api/docs/image-generation
MODEL_ALIASES = {
    # 分かりやすい別名 -> 実モデルID
    "nano-banana-2-lite": "gemini-3.1-flash-lite-image",
    "nano-banana-2": "gemini-3.1-flash-image",
    "nano-banana-pro": "gemini-3-pro-image",
    "nano-banana": "gemini-2.5-flash-image",
}
SUPPORTED_MODELS = [
    "gemini-3.1-flash-lite-image",  # Nano Banana 2 Lite（最速・最安）
    "gemini-3.1-flash-image",       # Nano Banana 2（万能・4K）
    "gemini-3-pro-image",           # Nano Banana Pro（最高品質）
    "gemini-2.5-flash-image",       # Nano Banana（旧）
]
# 既定は記事のモデル（Nano Banana 2 Lite）
_DEFAULT_MODEL_RAW = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image")
DEFAULT_MODEL = MODEL_ALIASES.get(_DEFAULT_MODEL_RAW, _DEFAULT_MODEL_RAW)


def resolve_model(model: str | None) -> str:
    """別名を実モデルIDに解決する。None なら既定。"""
    if not model:
        return DEFAULT_MODEL
    return MODEL_ALIASES.get(model, model)


# --- 画像パラメータ ---
# 出所: docs.cloud.google.com/.../gemini/3-1-flash-image
VALID_ASPECT_RATIOS = [
    "1:1", "3:2", "2:3", "3:4", "1:4", "4:1", "4:3", "4:5",
    "5:4", "1:8", "8:1", "9:16", "16:9", "21:9", "9:21",
]
DEFAULT_ASPECT_RATIO = os.environ.get("GEMINI_IMAGE_ASPECT_RATIO", "1:1")

VALID_IMAGE_SIZES = ["512", "1K", "2K", "4K"]
DEFAULT_IMAGE_SIZE = os.environ.get("GEMINI_IMAGE_SIZE", "1K")

# --- 出力先 ---
DEFAULT_OUT_DIR = os.environ.get(
    "GEMINI_IMAGE_OUT_DIR", os.path.expanduser("~/gemini-images")
)

# --- タイムアウト ---
DEFAULT_TIMEOUT = float(os.environ.get("GEMINI_IMAGE_TIMEOUT", "180"))
