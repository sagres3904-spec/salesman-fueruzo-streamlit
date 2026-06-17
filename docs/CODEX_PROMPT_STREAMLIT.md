# Codexに貼る指示文

以下をCodexにそのまま貼ってください。

```text
あなたはPython/Streamlitに詳しいエンジニアです。
このリポジトリを、Streamlit Community Cloudで動く無料運用向けアプリとして整備してください。

目的:
上場企業の営業人員・営業体制の急拡大シグナルを、無料API中心でスクリーニングする。

前提:
- ユーザーはプログラムが分からない。
- Streamlit Community Cloudで使う。
- 有料クラウドDBは使わない。
- 永続DBには依存せず、結果CSVをダウンロードし、次回アップロードして差分を見る設計にする。
- APIキーはStreamlit Secretsで管理する。

使うデータ:
- Yanoshin TDnet API: 認証不要。today / yesterday / recent / YYYYmmdd / YYYYmmdd-YYYYmmdd を指定できる。
- EDINET API v2: EDINET_API_KEYをSecretsから読む。
- J-Quants API v2: JQUANTS_API_KEYをSecretsから読む。ライトプラン想定。
- 公式採用ページ: ユーザーが `証券コード,URL` 形式で入力する。

必須仕様:
1. メインファイルは `streamlit_app.py`。
2. `requirements.txt` を用意する。
3. Streamlit UIは日本語。
4. 起動時に現在時刻をJSTで表示する。
5. Yanoshinから適時開示を取得できる。
6. 任意でPDF本文を読むチェックボックスを用意する。
7. EDINET書類一覧取得は任意。キー未設定なら警告してスキップする。
8. J-Quants銘柄マスタ取得は任意。キー未設定なら警告してスキップする。
9. 営業関連キーワード、増員・拡充キーワード、組織拡大キーワードを使ってスコアリングする。
10. 営業利益、営業外、営業日、営業時間などはノイズとして除外する。
11. 結果を表で表示する。
12. CSVダウンロードボタンを置く。
13. 前回CSVをアップロードしたら、前回からのスコア差分 `score_delta` を出す。
14. 公式採用ページURL欄を用意し、営業系求人ワードを検出してスコアに加える。
15. ローカルSQLiteやPostgreSQLなどの永続DBには依存しない。
16. 例外時には、初心者にも分かる日本語エラーを表示する。

出力:
- 修正したファイル一覧
- Streamlit Community Cloudでの設定手順
- Secretsに貼るテンプレート
- 初回の使い方
```
