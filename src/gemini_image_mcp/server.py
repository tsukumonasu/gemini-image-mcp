"""
Gemini Image MCP Server — stdio 版（MCP 内蔵ブラウザ OAuth 方式）

自分の Google Cloud プロジェクトの OAuth クライアント（デスクトップアプリ型）で
ブラウザログインし、Gemini 画像モデル（Nano Banana 2 Lite / 2 / Pro）を
Gemini Enterprise Agent Platform 経由で叩いて画像を生成する MCP サーバー。
gcloud / google-auth には依存しない。トークンは MCP 自身が保存・自動更新する。

前提:
  1. Google Cloud Console で OAuth クライアント（デスクトップアプリ型）を作成
  2. CLIENT_ID / CLIENT_SECRET を環境変数で渡す
  3. 対象プロジェクトで Gemini Enterprise Agent Platform（aiplatform）API を有効化
  4. 初回 generate_image / reauthorize 時にブラウザが開きログイン → トークン保存

環境変数:
  GEMINI_IMAGE_CLIENT_ID     : OAuth クライアントID（必須）
  GEMINI_IMAGE_CLIENT_SECRET=[REDACTED_PASSWORD] クライアントシークレット（必須）
  GEMINI_IMAGE_REDIRECT_PORT : 初回認可のローカルポート（未指定なら空きポートを自動選択）
  GOOGLE_CLOUD_PROJECT / GEMINI_IMAGE_PROJECT_ID : 使用するGCPプロジェクトID
  GEMINI_IMAGE_MODEL         : モデル。既定 gemini-3.1-flash-lite-image (Nano Banana 2 Lite)
                               別名: nano-banana-2-lite / nano-banana-2 / nano-banana-pro / nano-banana
  GEMINI_IMAGE_LOCATION      : ロケーション。既定 global
  GEMINI_IMAGE_ASPECT_RATIO  : 既定アスペクト比。既定 1:1
  GEMINI_IMAGE_SIZE          : 既定解像度。既定 1K
  GEMINI_IMAGE_OUT_DIR       : out_path 省略時の出力先。既定 ~/gemini-images
  GEMINI_IMAGE_TIMEOUT       : API タイムアウト秒。既定 180

登録例:
  uvx --from git+https://github.com/tsukumonasu/gemini-image-mcp gemini-image-mcp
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
    MODEL_IMAGE_SIZES,
    MODEL_FORCED,
    resolve_model,
    clamp_image_size,
    supported_image_sizes,
)
from .image_saver import save_images

logger = logging.getLogger(__name__)


class Settings:
    def __init__(self) -> None:
        self.out_dir = Path(DEFAULT_OUT_DIR)
        self.timeout = DEFAULT_TIMEOUT
        self.location = LOCATION


def create_server(settings: Settings, tokens: ag_auth.TokenManager) -> FastMCP:
    app = FastMCP(
        name="Gemini Image MCP Server",
        instructions=(
            "自分の Google Cloud プロジェクトの Gemini Enterprise Agent Platform 経由で "
            "Gemini 画像モデル(Nano Banana 2 Lite / 2 / Pro)を使い画像を生成する MCP サーバー。"
            "認証は MCP 内蔵のブラウザ OAuth。auth_status で準備状況を確認し、"
            "generate_image で生成する。認証エラー時は reauthorize を実行する。"
        ),
    )

    @app.tool()
    async def auth_status() -> dict[str, Any]:
        """認証・プロジェクト・モデルの準備状況を確認する。

        Returns:
            ready: 画像生成の準備が整っているか
            auth: 認証状態（valid / expired / needs_reauth）
            client_configured: OAuthクライアント(ID/SECRET)が設定済みか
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
        client_configured = bool(
            tokens.settings.client_id and tokens.settings.client_secret
        )
        project_id = ag_auth.resolve_project_id()
        auth_state = tokens.status()

        ready = client_configured and bool(project_id) and auth_state in ("valid", "expired")
        if not client_configured:
            msg = (
                "OAuth クライアントが未設定です。Google Cloud Console でデスクトップアプリ型の "
                "OAuth クライアントを作成し、GEMINI_IMAGE_CLIENT_ID / GEMINI_IMAGE_CLIENT_SECRET "
                "を設定してください。"
            )
        elif not project_id:
            msg = (
                "プロジェクトIDが未設定です。GOOGLE_CLOUD_PROJECT か GEMINI_IMAGE_PROJECT_ID を設定してください。"
            )
        elif auth_state == "needs_reauth":
            msg = "未認証です。generate_image を実行するとブラウザが開きます（または reauthorize を実行）。"
        else:
            msg = "準備完了。generate_image を実行できます。"

        info.update(
            client_configured=client_configured,
            project_id=project_id,
            auth=auth_state,
            ready=ready,
            message=msg,
        )
        return info

    @app.tool()
    async def reauthorize() -> dict[str, Any]:
        """ブラウザで Google に再ログインしてトークンを取り直す。

        ブラウザが自動で開き、Google のログイン画面が表示されます。
        認可を完了すると新しいトークンが保存されます。
        認証エラー（401等）や Refresh Token 失効時に実行してください。
        """
        try:
            await tokens.reauthorize_async()
        except ag_auth.AuthError as e:
            raise ValueError(str(e)) from None
        return {"status": "ok", "message": "再認証が完了し、トークンを更新しました。"}

    @app.tool()
    async def list_models() -> dict[str, Any]:
        """利用可能な画像生成モデルの一覧と別名を返す。"""
        return {
            "models": SUPPORTED_MODELS,
            "aliases": MODEL_ALIASES,
            "default": DEFAULT_MODEL,
            "image_sizes_by_model": MODEL_IMAGE_SIZES,
            "note": (
                "generate_image の model 引数、または環境変数 GEMINI_IMAGE_MODEL で指定できます。"
                "別名（nano-banana-2-lite など）も使えます。"
                "対応解像度はモデルごとに異なります（image_sizes_by_model を参照）。"
                "高解像度(2K/4K)が必要なら nano-banana-2 / nano-banana-pro を指定してください。"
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
            model: 使用モデル。別名 nano-banana-2-lite / nano-banana-2 / nano-banana-pro / nano-banana 可。
                   ただし環境変数 GEMINI_IMAGE_MODEL が設定されている場合は、この引数は無視され
                   常に GEMINI_IMAGE_MODEL のモデルを使用する。未設定時のみこの引数（無ければ既定）を使う。
            aspect_ratio: アスペクト比（1:1, 16:9, 9:16, 4:3, 3:2, ... 21:9, 9:21 等）。
            image_size: 解像度（512 / 1K / 2K / 4K）。ただし対応値はモデル依存:
                        Nano Banana 2 Lite(既定)/旧 Nano Banana は 1K のみ、
                        Nano Banana 2 は 512/1K/2K/4K、Pro は 1K/2K/4K。
                        非対応値を指定した場合は自動で対応範囲に丸めて生成する。
            count: 生成枚数（1〜4）。
            input_image: 画像編集の入力元パス（任意）。指定すると編集モード。
            project_id: プロジェクトID上書き（任意）。

        Returns:
            success / images / out_path / count / model / project_id
        """
        if aspect_ratio not in VALID_ASPECT_RATIOS:
            raise ValueError(f"無効なアスペクト比: {aspect_ratio}。有効値: {VALID_ASPECT_RATIOS}")
        if image_size not in VALID_IMAGE_SIZES:
            raise ValueError(f"無効な解像度: {image_size}。有効値: {VALID_IMAGE_SIZES}")
        if not (1 <= count <= 4):
            raise ValueError("count は 1〜4 の範囲で指定してください。")

        resolved_model = resolve_model(model)

        # GEMINI_IMAGE_MODEL 指定時は環境変数のモデルを強制。引数 model は無視される。
        model_note = None
        if MODEL_FORCED and model and MODEL_ALIASES.get(model, model) != resolved_model:
            model_note = (
                f"model={model} が指定されましたが、環境変数 GEMINI_IMAGE_MODEL の "
                f"{resolved_model} を使用します。"
            )
            logger.info(model_note)

        # モデルごとに対応解像度が異なる（例: Nano Banana 2 Lite は 1K のみ）。
        # 非対応サイズは API が 400 を返すため、対応範囲へ丸めて確実に成功させる。
        effective_image_size = clamp_image_size(resolved_model, image_size)
        size_note = None
        if effective_image_size != image_size:
            size_note = (
                f"モデル {resolved_model} は image_size={image_size} に非対応のため "
                f"{effective_image_size} に調整しました（対応: "
                f"{'/'.join(supported_image_sizes(resolved_model))}）。"
            )
            logger.info(size_note)

        proj = ag_auth.resolve_project_id(explicit=project_id)
        if not proj:
            raise ValueError(
                "プロジェクトIDが解決できません。GOOGLE_CLOUD_PROJECT か "
                "GEMINI_IMAGE_PROJECT_ID を設定してください。"
            )

        # アクセストークン取得（期限切れは自動更新、失効時は再認可を促す）
        try:
            access_token = await tokens.get_token()
        except ag_auth.ReauthorizationRequired as e:
            raise ValueError(
                f"{e} 認証が必要です。reauthorize ツールを実行してブラウザでログインしてください。"
            ) from None
        except ag_auth.AuthError as e:
            raise ValueError(str(e)) from None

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
            image_size=effective_image_size,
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

        result: dict[str, Any] = {
            "success": True,
            "images": saved,
            "out_path": saved[0]["path"] if saved else None,
            "count": len(saved),
            "model": resolved_model,
            "image_size": effective_image_size,
            "project_id": proj,
        }
        notes = [n for n in (model_note, size_note) if n]
        if notes:
            result["note"] = " ".join(notes)
        return result

    return app


def main() -> None:
    """uvx / コンソールスクリプトのエントリポイント。"""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    auth_settings = ag_auth.Settings()
    tokens = ag_auth.TokenManager(auth_settings)
    mcp = create_server(settings, tokens)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
