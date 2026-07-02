"""
Gemini Image MCP Server — stdio 版（Gemini Enterprise Agent Platform + gcloud ADC 方式）

自分の Google Cloud プロジェクトに OAuth (ADC) でログインし、公式の
Gemini 画像モデル（Nano Banana 2 Lite / 2 / Pro）を Gemini Enterprise Agent Platform 経由で叩いて
画像を生成する MCP サーバー。非公式APIには依存しない。

前提:
  1. `gcloud auth application-default login` でログイン済み
  2. 対象プロジェクトで Gemini Enterprise Agent Platform（aiplatform）API を有効化済み
  3. プロジェクトを GOOGLE_CLOUD_PROJECT か GEMINI_IMAGE_PROJECT_ID で指定
     （未指定なら gcloud config のデフォルトを使用）

環境変数:
  GOOGLE_CLOUD_PROJECT / GEMINI_IMAGE_PROJECT_ID : 使用するGCPプロジェクトID
  GEMINI_IMAGE_MODEL       : モデル。既定 gemini-3.1-flash-lite-image (Nano Banana 2 Lite)
                            別名可: nano-banana-2-lite / nano-banana-2 / nano-banana-pro / nano-banana
  GEMINI_IMAGE_LOCATION    : ロケーション。既定 global
  GEMINI_IMAGE_ASPECT_RATIO: 既定アスペクト比。既定 1:1
  GEMINI_IMAGE_SIZE  : 既定解像度。既定 1K
  GEMINI_IMAGE_OUT_DIR     : out_path 省略時の出力先。既定 ~/gemini-images
  GEMINI_IMAGE_TIMEOUT     : API タイムアウト秒。既定 180

登録例:
  uvx --from . gemini-image-mcp
"""

import os
import logging
from pathlib import Path
from typing import Any, Optional

from mcp.server.fastmcp.server import FastMCP

from . import api as ag_api
from . import auth as ag_auth
from .constants import (
    DEFAULT_MODEL,
    DEFAULT_ASPECT_RATIO,
    DEFAULT_IMAGE_SIZE,
    DEFAULT_OUT_DIR,
    DEFAULT_TIMEOUT,
    LOCATION,
    VALID_ASPECT_RATIOS,
    VALID_IMAGE_SIZES,
    SUPPORTED_MODELS,
    MODEL_ALIASES,
    resolve_model,
)
from .image_saver import save_images

logger = logging.getLogger(__name__)


class Settings:
    def __init__(self) -> None:
        self.out_dir = Path(DEFAULT_OUT_DIR)
        self.timeout = DEFAULT_TIMEOUT
        self.location = LOCATION


def create_server(settings: Settings) -> FastMCP:
    app = FastMCP(
        name="Gemini Image MCP Server",
        instructions=(
            "自分の Google Cloud プロジェクトの Gemini Enterprise Agent Platform 経由で Gemini 画像モデル"
            "(Nano Banana 2 Lite / 2 / Pro) を使い画像を生成する MCP サーバー。"
            "認証は gcloud ADC。auth_status で準備状況を確認し、generate_image で生成する。"
        ),
    )

    @app.tool()
    async def auth_status() -> dict[str, Any]:
        """認証・プロジェクト・モデルの準備状況を確認する。

        Returns:
            ready: 画像生成の準備が整っているか
            adc_available: gcloud ADC が利用可能か
            project_id: 解決されたプロジェクトID
            model / location: 現在の既定モデルとロケーション
            available_models: 選択可能なモデル一覧
            message: 状態の説明と次のアクション
        """
        info: dict[str, Any] = {
            "model": DEFAULT_MODEL,
            "location": settings.location,
            "available_models": SUPPORTED_MODELS,
            "model_aliases": MODEL_ALIASES,
            "out_dir": str(settings.out_dir),
        }
        try:
            creds = ag_auth.load_credentials()
        except ag_auth.AuthError as e:
            info.update(
                adc_available=False,
                project_id=ag_auth.resolve_project_id(),
                ready=False,
                message=str(e),
            )
            return info

        project_id = ag_auth.resolve_project_id(adc_project=creds.adc_project)
        # トークンが実際に取れるか軽く確認
        token_ok = True
        token_err = None
        try:
            creds.get_access_token()
        except Exception as e:
            token_ok = False
            token_err = str(e)

        ready = bool(project_id) and token_ok
        if not project_id:
            msg = (
                "プロジェクトIDが解決できません。GOOGLE_CLOUD_PROJECT か "
                "GEMINI_IMAGE_PROJECT_ID を設定するか、`gcloud config set project <ID>` を実行してください。"
            )
        elif not token_ok:
            msg = f"アクセストークンの取得に失敗しました: {token_err}"
        else:
            msg = "準備完了。generate_image を実行できます。"

        info.update(
            adc_available=True,
            project_id=project_id,
            ready=ready,
            message=msg,
        )
        return info

    @app.tool()
    async def list_models() -> dict[str, Any]:
        """利用可能な画像生成モデルの一覧と別名を返す。"""
        return {
            "models": SUPPORTED_MODELS,
            "aliases": MODEL_ALIASES,
            "default": DEFAULT_MODEL,
            "note": (
                "generate_image の model 引数、または環境変数 GEMINI_IMAGE_MODEL で指定できます。"
                "別名（nano-banana-2-lite など）も使えます。"
            ),
        }

    @app.tool()
    async def generate_image(
        prompt: str,
        out_path: Optional[str] = None,
        model: Optional[str] = None,
        aspect_ratio: str = DEFAULT_ASPECT_RATIO,
        image_size: str = DEFAULT_IMAGE_SIZE,
        count: int = 1,
        input_image: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Gemini Enterprise Agent Platform で画像を生成する（Gemini 画像モデル）。

        Args:
            prompt: 生成したい画像の説明。input_image 指定時は編集指示。
            out_path: 出力先ファイルパス。省略時は GEMINI_IMAGE_OUT_DIR に自動命名で保存。
            model: 使用モデル。省略時は既定（GEMINI_IMAGE_MODEL / Nano Banana 2 Lite）。
                   別名 nano-banana-2-lite / nano-banana-2 / nano-banana-pro / nano-banana 可。
            aspect_ratio: アスペクト比（1:1, 16:9, 9:16, 4:3, 3:2, ... 21:9, 9:21 等）。
            image_size: 解像度（512 / 1K / 2K / 4K）。
            count: 生成枚数（1〜4）。
            input_image: 画像編集の入力元パス（任意）。指定すると編集モード。
            project_id: プロジェクトID上書き（任意）。

        Returns:
            success / images / out_path / count / model / project_id
        """
        # バリデーション
        if aspect_ratio not in VALID_ASPECT_RATIOS:
            raise ValueError(f"無効なアスペクト比: {aspect_ratio}。有効値: {VALID_ASPECT_RATIOS}")
        if image_size not in VALID_IMAGE_SIZES:
            raise ValueError(f"無効な解像度: {image_size}。有効値: {VALID_IMAGE_SIZES}")
        if not (1 <= count <= 4):
            raise ValueError("count は 1〜4 の範囲で指定してください。")

        resolved_model = resolve_model(model)

        # 認証
        try:
            creds = ag_auth.load_credentials()
        except ag_auth.AuthError as e:
            raise ValueError(str(e)) from None

        proj = ag_auth.resolve_project_id(explicit=project_id, adc_project=creds.adc_project)
        if not proj:
            raise ValueError(
                "プロジェクトIDが解決できません。GOOGLE_CLOUD_PROJECT か "
                "GEMINI_IMAGE_PROJECT_ID を設定してください。"
            )

        access_token = creds.get_access_token()

        # 入力画像（編集モード）
        input_part = ag_api.image_to_inline_data(input_image) if input_image else None
        contents = ag_api.build_contents(prompt, input_image=input_part)

        # 生成
        response = await ag_api.generate_images(
            access_token,
            proj,
            resolved_model,
            contents,
            aspect_ratio=aspect_ratio,
            image_size=image_size,
            count=count,
            location=settings.location,
            timeout=settings.timeout,
        )
        images = ag_api.extract_images(response)

        # 保存
        if out_path:
            out = Path(os.path.expanduser(out_path))
            out.parent.mkdir(parents=True, exist_ok=True)
            output_dir = str(out.parent)
            custom_name = out.stem
        else:
            settings.out_dir.mkdir(parents=True, exist_ok=True)
            output_dir = str(settings.out_dir)
            custom_name = None

        saved = save_images(images, prompt, output_dir, custom_name=custom_name)

        return {
            "success": True,
            "images": saved,
            "out_path": saved[0]["path"] if saved else None,
            "count": len(saved),
            "model": resolved_model,
            "project_id": proj,
        }

    return app


def main() -> None:
    """uvx / コンソールスクリプトのエントリポイント。"""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    mcp = create_server(settings)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
