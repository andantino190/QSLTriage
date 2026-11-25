# 次の担当者への引き継ぎ

更新日: 2026-11-25

## 状態

- `fetch`を実装済み。eQSL未確認Inboxを取得し、`output/`へ元ADIFとUTF-8 BOM付きCSVを新規作成する。既存ファイルは上書きしない。
- `check`は未実装。`apply`は`Unimplemented`を表示する入口のみ。
- `config.yaml`と`output/`は既存の`.gitignore`で対象外になっているため、今回`.gitignore`は変更していない。

## 実装と確認

- CLI: `uv run qsltriage fetch USERNAME [--qth-nickname NAME] [--received-since YYYYMMDD] [--output-dir PATH]`。パスワードは非表示入力で、コマンド引数等へ保存しない。
- `fetch.py`は未確認限定・Archive除外のPOST、許可されたeQSL ADIFリンクだけへの認証なしGET、リダイレクト拒否、応答サイズ制限を実施する。ADIF元バイト列を保持し、指定列CSVを出力する。
- `uv run pytest`: 15件成功。`uv run ruff check .`: 成功。`uv run ruff format --check src/qsltriage tests`: 成功。`uv run qsltriage fetch --help`: 成功。
- `uv run ruff format --check .`は既存の`skills/system/run-workflow/SKILL.md`の未整形コード例で失敗するため、そのファイルは変更していない。

## 残っている確認

- 実サービスへの認証取得は未実施。todoのPOST項目名は`UnconfiremedOnly`と綴られているが、実装では意図したフラグとして`UnconfirmedOnly=1`を使用している。次の承認済み実サービス確認で受理されるか確認する。
- 指定ADIFサンプル`ref/IJM1MLE108938.adi`と`ref/unconfirmed.adi`の存在は確認済みだが、実サンプルを使った検証は未実施。実データの文字コード・フィールド長の挙動は未確認で、現在はバイト長で抽出しUTF-8不正列を置換文字と警告で扱う。
- 次フェーズは`check`の入力形式・候補CSV要件を確認してから進める。外部状態の変更は今回の範囲外。
