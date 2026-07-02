# gemini-image-mcp

自分の **Google Cloud プロジェクト**に OAuth（gcloud ADC）でログインし、公式の
**Gemini Enterprise Agent Platform**（旧 Vertex AI）経由で Gemini 画像モデル
（**Nano Banana 2 Lite / 2 / Pro**）を叩いて画像を生成する **stdio な MCP サーバー**。
`FastMCP` + stdio 構成、`uvx` 対応。

> 認証は `gcloud auth application-default login`、API は自分のプロジェクトの公式
> Gemini Enterprise Agent Platform のエンドポイント（`aiplatform.googleapis.com`）を使います。非公式APIには依存しません。

## 仕組み

```
MCP クライアント (Amazon Quick / Claude Desktop 等)
        │  stdio (MCP)
        ▼
gemini-image-mcp
        │  ① google.auth.default() で ADC トークン取得（自動更新）
        │  ② :generateContent へ POST
        ▼
https://aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/global
        /publishers/google/models/{MODEL}:generateContent
        │
        ▼
   画像 (base64) ──▶ ファイル保存
```

## 前提（セットアップ）

```bash
# 1. 自分の Google アカウントで OAuth ログイン（ADC を作成）
gcloud auth application-default login

# 2. 使うプロジェクトを指定（どちらでも可）
gcloud config set project <YOUR_PROJECT_ID>
#   または環境変数: export GOOGLE_CLOUD_PROJECT=<YOUR_PROJECT_ID>

# 3. そのプロジェクトで Gemini Enterprise Agent Platform（aiplatform）API を有効化
gcloud services enable aiplatform.googleapis.com
```

## モデル

`GEMINI_IMAGE_MODEL` 環境変数、または `generate_image` の `model` 引数で切替。
別名も使えます。

| 別名 | モデルID | 説明 |
|------|----------|------|
| `nano-banana-2-lite` | `gemini-3.1-flash-lite-image` | **既定**。最速・最安（Nano Banana 2 Lite） |
| `nano-banana-2` | `gemini-3.1-flash-image` | 万能・4K対応（Nano Banana 2） |
| `nano-banana-pro` | `gemini-3-pro-image` | 最高品質（Nano Banana Pro） |
| `nano-banana` | `gemini-2.5-flash-image` | 旧世代 |

## ツール

| ツール | 説明 |
|--------|------|
| `auth_status()` | ADC・プロジェクト・モデルの準備状況を確認する |
| `list_models()` | 選択可能なモデルと別名の一覧 |
| `generate_image(prompt, out_path?, model?, aspect_ratio?, image_size?, count?, input_image?, project_id?)` | 画像を生成し保存先を返す |

### `generate_image` の引数

| 引数 | 既定 | 説明 |
|------|------|------|
| `prompt` | (必須) | 生成したい画像の説明。`input_image` 指定時は編集指示 |
| `out_path` | (なし) | 出力先パス。省略時は `GEMINI_IMAGE_OUT_DIR` に自動命名で保存 |
| `model` | 既定モデル | 使用モデル（別名可） |
| `aspect_ratio` | `1:1` | `1:1/3:2/2:3/3:4/1:4/4:1/4:3/4:5/5:4/1:8/8:1/9:16/16:9/21:9/9:21` |
| `image_size` | `1K` | `512/1K/2K/4K` |
| `count` | `1` | 生成枚数（1〜4） |
| `input_image` | (なし) | 画像編集の入力元パス。指定すると編集モード |
| `project_id` | (なし) | プロジェクトID上書き |

## 環境変数

| 変数 | 既定値 | 説明 |
|------|--------|------|
| `GOOGLE_CLOUD_PROJECT` / `GEMINI_IMAGE_PROJECT_ID` | (ADCのデフォルト) | 使用するGCPプロジェクトID |
| `GEMINI_IMAGE_MODEL` | `gemini-3.1-flash-lite-image` | モデル（別名可） |
| `GEMINI_IMAGE_LOCATION` | `global` | ロケーション |
| `GEMINI_IMAGE_ASPECT_RATIO` | `1:1` | 既定アスペクト比 |
| `GEMINI_IMAGE_SIZE` | `1K` | 既定解像度 |
| `GEMINI_IMAGE_OUT_DIR` | `~/gemini-images` | `out_path` 省略時の出力先 |
| `GEMINI_IMAGE_TIMEOUT` | `180` | API タイムアウト秒 |

## 起動

```bash
# GitHub から直接（公開後）
uvx --from git+https://github.com/tsukumonasu/gemini-image-mcp gemini-image-mcp

# ローカルのクローンから
uvx --from . gemini-image-mcp

# または
python -m gemini_image_mcp
```

まず `auth_status` を呼び `ready: true` を確認してから `generate_image` を実行してください。

## MCP クライアント登録例（Amazon Quick / Claude Desktop）

```json
{
  "mcpServers": {
    "gemini-image": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tsukumonasu/gemini-image-mcp", "gemini-image-mcp"],
      "env": {
        "GOOGLE_CLOUD_PROJECT": "<YOUR_PROJECT_ID>",
        "GEMINI_IMAGE_MODEL": "gemini-3.1-flash-lite-image"
      }
    }
  }
}
```

ローカルのクローンを使う場合は `"args"` の git URL をクローン先の絶対パスに置き換えてください。

## 注意

- 画像生成は課金対象です。料金は Gemini Enterprise Agent Platform のpricingを参照。
- モデルの提供リージョンは `global`。将来変わる場合は `GEMINI_IMAGE_LOCATION` で調整。
- 生成画像には SynthID 透かしと C2PA コンテンツクレデンシャルが付与されます。

## ライセンス

MIT License. 詳細は [LICENSE](LICENSE) を参照。
