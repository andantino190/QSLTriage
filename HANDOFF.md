# 次の担当者への引き継ぎ

更新日: 2026-11-16

## 状態

- 最新コミットは`77aede6`（YAML設定とログ形式の記録）。その後、AGENTS.mdを新規作成し、AGENTS.md、HANDOFF.md、README.md、SPEC.md、DECISIONS.mdを更新した。これらの文書変更は未コミット。`.DS_Store`は既存の未追跡ファイルで対象外。
- 設計・環境整備は完了。`fetch`と`check`は未実装。`apply`は`Unimplemented`を表示するだけの入口。
- CLIは`fetch / check / apply`。設定は`config.yaml`、PyYAMLの`safe_load`を使う。eQSLパスワードは毎回非表示プロンプトで入力し、設定やログに残さない。

## 先に読む資料

1. [AGENTS.md](AGENTS.md) — 作業ルールとデータ取り扱い
2. [SPEC.md](SPEC.md) — 要件、実ログ形式、未決事項
3. [DECISIONS.md](DECISIONS.md) — 技術選定と確認結果
4. [kickoff/todo-20261126.md](kickoff/todo-20261126.md) — 最新TODO
5. [kickoff/eqsl-inbox-review-tool-design.md](kickoff/eqsl-inbox-review-tool-design.md) と [kickoff/eqsl-agent-handoff-notes.md](kickoff/eqsl-agent-handoff-notes.md) — 元設計と引き継ぎ

## 環境と確認結果

- Python 3.15をuvで管理。PyYAML 6.0.3は実行時依存、pytest 9.2.0とRuff 0.17.5は開発依存。
- `UV_CACHE_DIR=/private/tmp/qsltriage-uv-cache uv lock --check --offline`は通過。`git diff --check`も通過。
- テストとRuffは今回実行していない。
- 通常権限のコマンドでは`.local`ホスト名を解決できないが、対象SSHコマンドの昇格実行で`m1p.local`と`w541u.local`に接続できる。ネットワーク権限はコマンド単位で許可し、全体設定を広げない。
- 実在パス、ADIFとWSJT-X/JTDX/WSのサンプル形式は[SPEC.md](SPEC.md)に記録済み。元ログは読み取り専用で扱う。
- macOS OpenSSH 10.5p1の`man scp`で、OpenSSH 9.0以降はSFTPが既定、`-O`で旧SCPプロトコルを選べることを確認。実ホストへのSFTP転送自体は未確認。

## 残っている確認

- 別日・別バージョンでもALL.TXTとADIFの時刻がUTCで合うこと。
- JTDXの`Transmitting`行、受信デコード行、状態行のバージョン差。
- WS派生版で受信・RR73/RRR行も同じ形式か。
- 非ASCII ADIF値、同じ時間窓に候補が複数ある場合、Band不一致やコールサインサフィックス差の扱い。

## 次の作業

実ログの未確認点を解消してから、OpenSSH経由の読み取り専用ソース列挙、eQSL Inbox取得、ADIF照合とCSV出力の順に実装する。外部操作は候補を人が承認した場合だけ行い、一意に再特定できない場合は停止する。
