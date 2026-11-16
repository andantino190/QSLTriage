# 次の担当者への引き継ぎ

2026-11-16時点で完了したのは設計文書と開発環境の整備、および`apply`の最小スタブです。`apply`は`Unimplemented`と表示するだけです。fetch/checkや外部操作は未実装です。今回のスコープはユーザー確認済みで、最新TODOの`fetch / check / apply`を採用し、fetchのパスワードは毎回非表示プロンプトで受け取る方針です。

## 先に読む資料

1. [README.md](README.md) — 状態と開発コマンド
2. [SPEC.md](SPEC.md) — 要件、判定案、入力ログ、未決事項
3. [DECISIONS.md](DECISIONS.md) — 技術選定と代替案
4. [kickoff/todo-20261126.md](kickoff/todo-20261126.md) — 最新TODO
5. [kickoff/eqsl-inbox-review-tool-design.md](kickoff/eqsl-inbox-review-tool-design.md) と [kickoff/eqsl-agent-handoff-notes.md](kickoff/eqsl-agent-handoff-notes.md) — 詳細な旧設計と引き継ぎ

## 環境

- Python 3.15をuvで管理。`.python-version`は`3.15`。
- 依存関係とCLIエントリーポイントは`pyproject.toml`、ロックは`uv.lock`。
- 入力設定はオーナー指定でYAMLを採用。PyYAMLを実行時依存にし、`safe_load`で読む。
- pytestとRuffはdev依存。Ruffのlint/format、pytestの基本設定は`pyproject.toml`に記載。
- 既存の`.venv`にはpytest 9.2.0とRuff 0.17.5が入っており、uvのロック確認は通過した。
- READMEに記載したコマンドは開発用の手順。今回はテスト・lintの実行や機能確認はしていない。

## 実装前に必要な確認

通常権限のコマンドでは`.local`ホスト名を解決できませんでしたが、SSHコマンドを昇格実行すると両ホストに接続できました。次回も全体のネットワーク設定を広げず、対象SSHコマンド単位で許可してください。

対象パス、ADIFの基本構造、WSJT-X/JTDXのサンプル形式は確認済みです。実装前に追加確認する点は次のとおりです。

- 別日・複数バージョンでもALL.TXTとADIFのUTC時刻が合うこと
- JTDXの別バージョンで`Transmitting`行・受信デコード行・部分データ行の形式がどう変わるか
- 非ASCII ADIF値と、候補外プロファイルのデータ形式
- `WS`派生版の`YYYY-MM-ALL.TXT`について、受信・RR73/RRR行もWSJT-X形式と同じか

ログには個人の交信記録が含まれます。確認は対象ファイルの必要な数行に絞り、ログ全体を成果物や引き継ぎに貼り付けないでください。元ログは変更しません。

## 実装の順序

1. 設定ファイルの確定とOpenSSH経由の読み取り専用ソース列挙
2. eQSL未確認Inboxの取得とスナップショット保存
3. ADIF照合、判定根拠付きCSV、必要に応じたADIF出力
4. 実ログを基にALL.TXT/SWL判定を追加
5. 人が承認した項目に限るapply。行が一意に見つからない場合は停止

判定ルールがログサンプルと食い違った場合は推測で変換せず、サンプルを最小限にして影響を整理し、ユーザーに確認してください。
