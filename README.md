# セールスマンふえるぞう Streamlit版

営業人員・営業体制の急拡大シグナルを、無料API中心でチェックするStreamlitアプリです。

## できること

- Yanoshin TDnet APIから適時開示を取得
- 任意でTDnet PDF本文を抽出
- EDINET書類一覧を取得
- J-Quants銘柄マスタで会社名補正
- 公式採用ページから営業系求人ワードを検出
- 営業拡大シグナルをスコア化
- CSVで保存し、次回アップロードして差分確認

## 重要な制約

Streamlit Community Cloudの無料運用では、サーバー側のデータ永続保存を前提にしません。
毎回「取得→スコア表示→CSV保存」を行い、次回は前回CSVをアップロードして差分を見る設計です。

## 必要ファイル

GitHubのリポジトリ直下に以下が見えていればOKです。

```text
streamlit_app.py
requirements.txt
.streamlit/config.toml
README.md
```

## Secretsに入力するもの

Streamlit Community Cloudのアプリ設定画面で、Secretsに以下を貼ります。

```toml
EDINET_API_KEY = "あなたのEDINET APIキー"
JQUANTS_API_KEY = "あなたのJ-Quants APIキー"
CRAWL_USER_AGENT = "SalesmanFueruzoStreamlit/0.1 contact:あなたのメールアドレス"
```

EDINETだけ、またはJ-Quantsだけ未設定でも動きます。未設定のAPIはスキップされます。

## 起動ファイル

Streamlit Community Cloudで指定するメインファイルは以下です。

```text
streamlit_app.py
```

## 使い方

1. 取得条件を選ぶ
2. 「取得して判定する」を押す
3. 必要に応じて公式採用ページURLを入力して「採用ページを確認してスコアに加える」を押す
4. スコア一覧を見る
5. CSVを保存する
6. 次回は前回CSVをアップロードして差分を見る
