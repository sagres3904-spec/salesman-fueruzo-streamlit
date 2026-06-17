# Streamlit版 初心者向け手順

## 1. ZIPを解凍

`スールスマンふえるぞう Streamlit版` のZIPをダウンロードして解凍します。

## 2. GitHubに置く

1. GitHubにログイン
2. New repository を押す
3. Repository name に `salesman-fueruzo-streamlit` と入れる
4. Private または Public を選ぶ
5. Create repository を押す
6. Add file → Upload files を押す
7. 解凍したフォルダの中身をアップロードする
8. Commit changes を押す

GitHub上で以下が見えていればOKです。

```text
streamlit_app.py
requirements.txt
README.md
.streamlit/
```

ZIPファイルだけを置くのはNGです。ZIPの中身をアップロードします。

## 3. Streamlit Community Cloudに接続

1. Streamlit Community Cloudにログイン
2. GitHubと接続
3. New app を押す
4. GitHubリポジトリを選ぶ
5. Branch は `main`
6. Main file path は `streamlit_app.py`
7. App URLは好きな文字列でOK
8. Deploy を押す

## 4. Secretsを設定

アプリの設定画面で Secrets に以下を貼ります。

```toml
EDINET_API_KEY = "あなたのEDINET APIキー"
JQUANTS_API_KEY = "あなたのJ-Quants APIキー"
CRAWL_USER_AGENT = "SalesmanFueruzoStreamlit/0.1 contact:あなたのメールアドレス"
```

貼り終わったら保存し、アプリを再起動または再デプロイします。

## 5. 初回利用

1. サイドバーで `today` を選ぶ
2. PDF本文も読む は最初はOFF
3. 取得件数上限は300
4. 「取得して判定する」を押す
5. スコア一覧を見る
6. 「スコアCSVを保存」を押す

## 6. 次回利用

1. 前回保存したCSVをアップロード
2. 「取得して判定する」を押す
3. `score_delta` が出たら、前回からスコアが上がった銘柄を確認
4. 新しいCSVを保存

## 7. 公式採用ページを見る場合

入力欄に以下の形式で貼ります。

```text
1234,https://example.com/recruit/jobs/
5678,https://example.co.jp/careers/
```

外部求人媒体より、まずは会社公式採用ページを使ってください。
