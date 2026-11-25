# QSL Triage

eQSL.cc の未確認Inboxを取得し、WSJT-X/JTDXの記録と照合して、人が確認する候補を作るコマンドラインツールです。

## 現在の状態

2026-11-25時点で`fetch`を実装しています。eQSL.ccの未確認Inboxを取得し、元のADIFと指定項目のCSVを保存します。`check`は未実装で、`apply`は入口だけ用意し、実行すると`Unimplemented`と表示します。

外部サービスへの反映は候補を人が確認した後に限ります。ログファイルは読み取り専用で扱い、eQSLへのQSOアップロードや自動確認は行いません。

## 開発環境

Pythonのバージョンと依存関係はuvで管理します。

```sh
uv sync
uv run python --version
```

テストはpytest、lintとformatはRuffを使います。

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check src/qsltriage tests
```

## 想定する使い方

`fetch`を実行するとパスワードの入力を非表示で求めます。ユーザー名は位置引数、QTHプロフィールと受信開始日は任意のオプションです。

```text
uv run qsltriage fetch JA1TEST
uv run qsltriage fetch JA1TEST --qth-nickname Home --received-since 20261101
uv run qsltriage fetch JA1TEST --output-dir output
```

`--received-since`は`YYYYMMDD`形式です。成功すると`output/`（または指定した出力先）に、タイムスタンプ付きの`.adi`と`.csv`を新規作成します。既存ファイルは上書きしません。ADIFは取得したバイト列をそのまま保存し、CSVはUTF-8 BOM付きです。対象がない場合は成功扱いで、ファイルは作成しません。

パスワードは設定ファイル、引数、環境変数、ログへ保存しません。eQSLの認証POSTはリダイレクトを追わず、ADIFダウンロード先はeQSLの許可されたパスに限定します。実サービスからの取得は確認済みですが、未確認限定の絞り込み結果は別途確認が必要です。取得データ、設定形式、照合規則の詳細は[仕様書](SPEC.md)を参照してください。

CSVの`RST_RCVD`は元ADIFが空なら空のままです。`STATION_CALLSIGN`はADIFヘッダーの`Received eQSLs for`に続くUserNameのみを使い、後続のQTH nicknameは含めません。`QSLMSG_INTL`は元ADIFを変更せず、値を厳密なUTF-8として読み、失敗した場合はShift_JISで読み直してCSVへ出力します。どちらでも読めない値はUTF-8置換文字を使って警告し、置換文字や非表示文字を含む値も警告します。両方の文字コードとして読める場合はUTF-8を優先しますが、バイト列だけで文字コードを一意に判定できるわけではありません。

## 設計資料

- [AGENTS.md](AGENTS.md): エージェントの作業ルール
- [SPEC.md](SPEC.md): 要件、処理フロー、データの扱い、未決事項
- [DECISIONS.md](DECISIONS.md): 技術選定と代替案
- [HANDOFF.md](HANDOFF.md): 次の作業担当者向けの引き継ぎ
- [kickoff資料](kickoff/): これまでの検討経緯と元資料
