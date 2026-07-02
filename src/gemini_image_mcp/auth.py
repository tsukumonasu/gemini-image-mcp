"""
Google Cloud 認証（Application Default Credentials / ADC）。

`gcloud auth application-default login` で一度ログインすれば、
google-auth ライブラリが自動でトークンを取得・更新する。
refresh token の手動管理は不要。

プロジェクトIDの解決順:
  1. 環境変数 GOOGLE_CLOUD_PROJECT / GOOGLE_CLOUD_QUOTA_PROJECT
  2. 環境変数 GEMINI_IMAGE_PROJECT_ID（このMCP独自の上書き）
  3. ADC が返すデフォルトプロジェクト（gcloud config set project 等）
"""

import os
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Gemini Enterprise Agent Platform (aiplatform) を叩くのに必要なスコープ
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


class AuthError(Exception):
    """ADC が未設定・取得失敗のときに送出。"""


def _import_google_auth():
    try:
        import google.auth  # noqa: F401
        import google.auth.transport.requests  # noqa: F401
        return google.auth
    except ImportError as e:
        raise AuthError(
            "google-auth がインストールされていません。"
            "`pip install google-auth` もしくは本パッケージの依存を入れてください。"
        ) from e


def resolve_project_id(explicit: Optional[str] = None,
                       adc_project: Optional[str] = None) -> Optional[str]:
    """使用するプロジェクトIDを解決する。"""
    return (
        explicit
        or os.environ.get("GEMINI_IMAGE_PROJECT_ID")
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or os.environ.get("GOOGLE_CLOUD_QUOTA_PROJECT")
        or adc_project
    )


class Credentials:
    """ADC 資格情報のラッパー。access token を都度更新して返す。"""

    def __init__(self) -> None:
        self._google_auth = _import_google_auth()
        try:
            creds, adc_project = self._google_auth.default(scopes=SCOPES)
        except Exception as e:  # DefaultCredentialsError 等
            raise AuthError(
                "Application Default Credentials が見つかりません。"
                "先に `gcloud auth application-default login` を実行してください。"
                f" 詳細: {e}"
            ) from e
        self._creds = creds
        self.adc_project = adc_project

    def get_access_token(self) -> str:
        """有効な access token を返す（必要なら自動更新）。"""
        import google.auth.transport.requests as gart
        if not self._creds.valid:
            self._creds.refresh(gart.Request())
        token = getattr(self._creds, "token", None)
        if not token:
            # サービスアカウント等で token 属性が空なら refresh を強制
            self._creds.refresh(gart.Request())
            token = self._creds.token
        if not token:
            raise AuthError("access token の取得に失敗しました。")
        return token


def load_credentials() -> Credentials:
    """ADC 資格情報をロードする。失敗時は AuthError。"""
    return Credentials()
