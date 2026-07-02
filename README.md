# gemini-image-mcp

自分の **Google Cloud プロジェクト**の OAuth クライアントで**ブラウザログイン**し、
**Gemini Enterprise Agent Platform**（旧 Vertex AI）経由で Gemini 画像モデル
（**Nano Banana 2 Lite / 2 / Pro**）を叩いて画像を生成する **stdio な MCP サーバー**。
`FastMCP` + stdio 構成、`uvx` 対応。

> 認証は **MCP 内蔵のブラウザ OAuth フロー**です。gcloud や google-auth には依存しません。
> 初回利用時にブラウザが開き、自分の Google アカウントでログイン → トークンを
> MCP 自身が保存・自動更新します。API は
> Gemini Enterprise Agent Platform のエンドポイント（`aiplatform.googleapis.com`）を使います。

## 仕組み

```
MCP クライアント (Amazon Quick / Claude Desktop 等)
        │  stdio (MCP)
        ▼
gemini-image-mcp
        │  ① 初回: ブラウザOAuthログイン → access/refresh token を保存
        │  ② 以降: refresh token で access token を自動更新
        │  ③ :generateContent へ POST
        ▼
https://aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/global
        /publishers/google/models/{MODEL}:generateContent
        │
        ▼
   画像 (base64) ──▶ ファイル保存
```

## 前提（セットアップ）

### 1. OAuth 同意画面の設定（初回のみ）

[Google Cloud Console](https://console.cloud.google.com/) で:

1. 画面上部のプロジェクト選択で対象プロジェクトを選ぶ
2. 「**APIとサービス**」→「**OAuth同意画面**」
3. User Type を選択:
   - Google Workspace 組織内なら「**内部**」（テストユーザー登録が不要）
   - 個人 Gmail 等なら「**外部**」
4. アプリ名・ユーザーサポートメール・デベロッパー連絡先を入力
5. スコープはここでは追加不要（そのまま進む）
6. 「**外部**」を選んだ場合は「**テストユーザー**」に自分の Google アカウントを追加
   （これが無いとログイン時に「アクセスをブロック」されます）

### 2. OAuth クライアントIDを作成（デスクトップアプリ型）

1. 「**APIとサービス**」→「**認証情報**」
2. 上部「**+ 認証情報を作成**」→「**OAuth クライアント ID**」
3. アプリケーションの種類：「**デスクトップアプリ**」を選択（← 重要）
4. 名前（例: `gemini-image-mcp-desktop`）を入力して「作成」
5. 表示される **クライアントID** と **クライアントシークレット** を控える
   （後から「認証情報」画面でも確認・再ダウンロード可能）

> **なぜ「デスクトップアプリ」型か**: この種類だけが `http://127.0.0.1:ポート/...` への
> ループバックリダイレクトを標準で許可します。本 MCP は初回認可時に空きポートを自動選択して
> コールバックを受けるため、デスクトップアプリ型が必須です（ウェブアプリ型は
> リダイレクトURIの手動登録が必要になり非推奨）。

### 3. Gemini Enterprise Agent Platform（aiplatform）API を有効化

1. 「**APIとサービス**」→「**ライブラリ**」
2. 「**Vertex AI API**」（＝ `aiplatform.googleapis.com`）を検索して有効化
   - これが Gemini 画像モデル（Nano Banana）を叩く API です

### 4. 環境変数を設定

| 変数 | 説明 |
|------|------|
| `GEMINI_IMAGE_CLIENT_ID` | 手順2で作成した OAuth クライアントID（必須） |
| `GEMINI_IMAGE_CLIENT_SECRET` | 手順2のクライアントシークレット（必須） |
| `GOOGLE_CLOUD_PROJECT` または `GEMINI_IMAGE_PROJECT_ID` | 使用するプロジェクトID（必須） |

### 5. 初回認証

登録後に `generate_image`（または `reauthorize`）を実行すると **ブラウザが自動で開き**、
Google ログイン画面が表示されます。自分のアカウントでログイン・許可すると、トークンが
`~/.gemini_image_mcp_token.json` に保存され、以降は refresh token で自動更新されます。

### つまずきポイント

| 症状 | 原因・対処 |
|------|-----------|
| ログイン時「アクセスをブロック」 | OAuth同意画面が「外部」でテストユーザー未登録 → 手順1-6で自分を追加 |
| `redirect_uri_mismatch` | クライアントが「デスクトップアプリ」型でない → 手順2で作り直す |
| `403 PERMISSION_DENIED` | Vertex AI API 未有効化 → 手順3を実施 |
| ブラウザに「Unauthorized」等が出て認可が進まない | 既定では空きポートを自動選択するため通常は発生しません。`GEMINI_IMAGE_REDIRECT_PORT` を明示指定していて他プロセスと衝突している場合は、その指定を外して自動割り当てに戻してください |

## モデル

`GEMINI_IMAGE_MODEL` 環境変数、または `generate_image` の `model` 引数で切替。別名も使えます。

| 別名 | モデルID | 説明 | 対応解像度 |
|------|----------|------|-----------|
| `nano-banana-2-lite` | `gemini-3.1-flash-lite-image` | **既定**。最速・最安（Nano Banana 2 Lite） | `1K` のみ |
| `nano-banana-2` | `gemini-3.1-flash-image` | 万能・4K対応（Nano Banana 2） | `512/1K/2K/4K` |
| `nano-banana-pro` | `gemini-3-pro-image` | 最高品質（Nano Banana Pro） | `1K/2K/4K` |
| `nano-banana` | `gemini-2.5-flash-image` | 旧世代 | `1K` のみ |

> **解像度はモデル依存**: 既定の Nano Banana 2 Lite は **1K のみ**対応です。2K/4K を指定しても
> 自動で対応範囲（1K）に丸めて生成します。高解像度が必要な場合は `nano-banana-2`（〜4K）や
> `nano-banana-pro`（〜4K）を指定してください。

## ツール

| ツール | 説明 |
|--------|------|
| `auth_status()` | 認証・プロジェクト・モデルの準備状況を確認する |
| `reauthorize()` | ブラウザで再ログインしてトークンを取り直す（認証エラー時） |
| `list_models()` | 選択可能なモデルと別名の一覧 |
| `generate_image(prompt, out_path?, model?, aspect_ratio?, image_size?, count?, input_image?, project_id?)` | 画像を生成し保存先を返す |

### `generate_image` の引数

| 引数 | 既定 | 説明 |
|------|------|------|
| `prompt` | (必須) | 生成したい画像の説明。`input_image` 指定時は編集指示 |
| `out_path` | (なし) | 出力先パス。省略時は `GEMINI_IMAGE_OUT_DIR` に自動命名で保存 |
| `model` | 既定モデル | 使用モデル（別名可） |
| `aspect_ratio` | `1:1` | `1:1/3:2/2:3/3:4/1:4/4:1/4:3/4:5/5:4/1:8/8:1/9:16/16:9/21:9/9:21` |
| `image_size` | `1K` | `512/1K/2K/4K`（対応値はモデル依存。非対応値は自動で丸める） |
| `count` | `1` | 生成枚数（1〜4） |
| `input_image` | (なし) | 画像編集の入力元パス。指定すると編集モード |
| `project_id` | (なし) | プロジェクトID上書き |

## 環境変数

| 変数 | 既定値 | 説明 |
|------|--------|------|
| `GEMINI_IMAGE_CLIENT_ID` | (なし・**必須**) | OAuth クライアントID |
| `GEMINI_IMAGE_CLIENT_SECRET` | (なし・**必須**) | OAuth クライアントシークレット |
| `GOOGLE_CLOUD_PROJECT` / `GEMINI_IMAGE_PROJECT_ID` | (なし・**必須**) | 使用するGCPプロジェクトID |
| `GEMINI_IMAGE_REDIRECT_PORT` | (自動) | 初回認可で使うローカルポート。未指定なら空きポートを自動選択 |
| `GEMINI_IMAGE_MODEL` | `gemini-3.1-flash-lite-image` | モデル（別名可） |
| `GEMINI_IMAGE_LOCATION` | `global` | ロケーション |
| `GEMINI_IMAGE_ASPECT_RATIO` | `1:1` | 既定アスペクト比 |
| `GEMINI_IMAGE_SIZE` | `1K` | 既定解像度 |
| `GEMINI_IMAGE_OUT_DIR` | `~/gemini-images` | `out_path` 省略時の出力先 |
| `GEMINI_IMAGE_TIMEOUT` | `180` | API タイムアウト秒 |

## 起動

```bash
# GitHub から直接
uvx --from git+https://github.com/tsukumonasu/gemini-image-mcp gemini-image-mcp

# ローカルのクローンから
uvx --from . gemini-image-mcp

# または
python -m gemini_image_mcp
```

まず `auth_status` を呼び状態を確認し、未認証なら `generate_image`（初回はブラウザが開く）
または `reauthorize` で認証を通してください。

## MCP クライアント登録例（Amazon Quick / Claude Desktop）

```json
{
  "mcpServers": {
    "gemini-image": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/tsukumonasu/gemini-image-mcp",
        "gemini-image-mcp"
      ],
      "env": {
        "GEMINI_IMAGE_CLIENT_ID": "<YOUR_OAUTH_CLIENT_ID>",
        "GEMINI_IMAGE_CLIENT_SECRET": "<YOUR_OAUTH_CLIENT_SECRET>",
        "GOOGLE_CLOUD_PROJECT": "<YOUR_PROJECT_ID>",
        "GEMINI_IMAGE_MODEL": "gemini-3.1-flash-lite-image"
      }
    }
  }
}
```

## 注意

- 画像生成は課金対象です。料金は Gemini Enterprise Agent Platform のpricingを参照。
- モデルの提供リージョンは `global`。将来変わる場合は `GEMINI_IMAGE_LOCATION` で調整。
- 生成画像には SynthID 透かしと C2PA コンテンツクレデンシャルが付与されます。
- OAuth クライアントシークレット・トークンは機密情報です。リポジトリにコミットしないでください。

## ライセンス

MIT License. 詳細は [LICENSE](LICENSE) を参照。
