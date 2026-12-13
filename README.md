# chanpro-Scraping

`public.users.program_urls` に番組 URL が登録されているユーザーを対象に、閲覧数といいね数を取得します。URL と同じ順序で `program_views` と `program_likes` を更新します。取得できない URL があるユーザーや、実行中に URL 配列が変更されたユーザーは更新をスキップします。スキップ件数はログに出力し、DBエラーが発生した場合はワークフローを失敗扱いにします。

## GitHub Actions

毎日 12:00 JST（03:00 UTC）に実行します。リポジトリの **Settings → Secrets and variables → Actions** に `DATABASE_URL` を登録してください。接続先には GitHub Actions のランナーから到達でき、対象列の読み取りと更新が可能な PostgreSQL 接続文字列を指定します。初回は **Actions → Update program counts → Run workflow** から手動実行できます。

## 確認用 URL

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python scrape.py --url https://chanpro.jp/00-program-profile/1724731678594x659718187856833700
```

このコマンドは取得した値を表示します。ローカルで DB 更新を実行する場合は、環境変数 `DATABASE_URL` を設定して `python scrape.py` を実行します。
