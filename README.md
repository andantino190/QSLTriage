# QSL Triage

eQSL.cc の未確認Inboxを取得し、WSJT-X/JTDXの記録と照合して、人が確認する候補を作るコマンドラインツールです。

## 現在の状態

2026-11-16時点では設計と開発環境の準備段階です。`fetch`、`check`、`apply`のコマンド仕様を整理し、Python環境と開発ツールを設定しています。`fetch`と`check`の処理は未実装です。`apply`には入口だけ用意し、実行すると`Unimplemented`と表示します。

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
uv run ruff format --check .
```

## 想定する使い方

以下は設計上のコマンド構成です。オプション名や出力先の既定値は実装時に確定します。

```text
qsltriage fetch   # 将来: eQSLの未確認Inboxを取得して保存
qsltriage check   # 将来: 取得データを設定済みログと照合し、CSV候補を作成
qsltriage apply   # 現在: Unimplementedと表示
```

ログ入力元などの設定には`config.yaml`を使う予定です。`fetch`ではユーザー名、Location nickなどを指定し、パスワードは端末上で非表示入力します。パスワードは設定ファイルやコマンド履歴に保存しません。取得データ、設定形式、照合規則の詳細は[仕様書](SPEC.md)を参照してください。

## 設計資料

- [AGENTS.md](AGENTS.md): エージェントの作業ルール
- [SPEC.md](SPEC.md): 要件、処理フロー、データの扱い、未決事項
- [DECISIONS.md](DECISIONS.md): 技術選定と代替案
- [HANDOFF.md](HANDOFF.md): 次の作業担当者向けの引き継ぎ
- [kickoff資料](kickoff/): これまでの検討経緯と元資料
