# 次の担当者への引き継ぎ

更新日: 2026-11-25

## 変更・確認

- `QSLMSG_INTL`をCSVに追加。UTF-8優先、次にShift_JISでデコードし、両方で読めない場合や置換・非表示文字がある場合はレコード番号とフィールド名を警告する。元ADIFバイト列は変更しない。
- `README.md`、`SPEC.md`を新しい変換仕様と文字コード判定の曖昧さに合わせて更新。
- `uv run pytest -q`: 19件成功。`uv run ruff check .`、`uv run ruff format --check src/qsltriage tests`、`git diff --check`: 成功。
- 実取得ADIF 104件とCSVの全指定列は独立抽出結果と一致。`RST_RCVD`は全件長さ0。公式DownloadInBox仕様で`UnconfirmedOnly`と`Archive=0`の綴り・意味を確認。
- `ref/IJM1MLE108938.adi`は4,375件、`RST_RCVD`は全件長さ0。`QSLMSG_INTL`に値がある24件は全て`QSLMSG`が空で、4件が非UTF-8。現在の実装では2件をShift_JISで復元し、2件はどちらでも復元できず警告。非表示文字・置換文字の追加警告は0件。

## 残作業

- 非UTF-8の`QSLMSG_INTL`の文字コードは常に一意とは限らない。曖昧な値の復元結果を必要に応じて人が確認する。未確認限定の絞り込み結果は未検証。
- `check`の入力形式・候補CSV要件を確認してから実装する。
