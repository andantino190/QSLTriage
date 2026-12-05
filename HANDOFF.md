# 次の担当者への引き継ぎ

更新日: 2026-12-05

## 現在の状態

- `fetch`、`check`、レビュー画面（`review/review.html`＋`review/review.js`）が実装済み。`apply`は入口のみ。仕様の正本は`SPEC.md`、RR73/suffixの判定表は`SPEC_RR73_SUFFIX.md`、判断の経緯は`DECISIONS.md`。
- `check`の判定順は、自局コールサイン→Mode/Band→相手局suffix（`OUTBOX_FIX`）→ADIF不一致時のALL.TXT（RR73/RRR、応答なし、交換なし、時刻を含む記録なし）。SWLは報告時刻の当方の送信相手かCQがメッセージ欄にあれば`CONFIRM_SWL`と返信文。
- `check`は候補JSON（`schema_version: 2`）だけを出力する。ACCEPTの一致レコードは`adif_record.base64`に元のバイト列で入る。登録用ADIF（ヘッダーなし、無改変）はレビュー画面の保存時に、人が承認したACCEPTだけから作る。
- レビュー画面は全行の「確認済み」が揃うと保存でき、`<元の名前>-reviewd.json`と`-reviewd.adi`をブラウザのダウンロードとして出す。

## 2026-12-05の確認

- `uv run pytest -q`: 88 passed（`tests/test_review_js.py`がNode.jsで`tests/review.test.cjs`を実行。Nodeがなければskip）。`uv run ruff check src/qsltriage tests`、`uv run ruff format --check src/qsltriage tests`、`git diff --check`成功。
- 実データ: `output/`の取得済みInbox 4件で`uv run qsltriage check ... --config config.yaml --output-dir output`を実行（各約2分、実ホストSSH読み取りのみ）。手作業検証セット`local/for_debug.md`（Git管理対象外）111件と照合し105件一致。不一致6件はオーナー確認済みの方針どおりで、ラベルの側が誤り（suffix以外のコールサイン違い1、応答なし3→REJECT、応答を含む途中までの交換1、時刻を含むALL.TXTなし1→HOLD）。SWL 1件は返信文付きで一致。
- レビュー画面: 実データのcheck結果（104件）をヘッドレスChromeで読み込ませ、表示件数、SWL行の色、ADIF出力欄（ACCEPT 7件のみ・初期チェック）、判定変更時の無効化、全件確認までの保存不可、保存2ファイル、ADIFが元レコードとバイト一致することを確認。確認用ページと照合スクリプトはリポジトリ外の一時ファイルで、保存していない。

## 残作業

- 公開の準備（2026-12-05）: `LICENSE`（MIT、andantino190）、`pyproject.toml`の`license`と作者名、READMEの英語の概要・注意・インストール・ライセンス欄、参考資料の出典の明記、現在のファイルの他局コールサインとホスト名・パスの伏せ字、無関係な`skills/`の削除。履歴は書き換えない方針（DECISIONS.md）。GitHubでの公開への切り替えは、別のAIエージェントの確認を経てオーナーが行う。
- レビュー画面をオーナーが実際のブラウザで操作して確認する（複数ファイルのダウンロード許可の挙動を含む）。
- `apply`（Playwrightで承認済みConfirm/Rejectを1件ずつ）は未実装。SPEC.mdの`apply`節に安全条件がある。
- ALL.TXTの時刻・行形式を別バージョンでも確認し、WSJT-Xの2桁年（暫定で2000年代）の解釈を再検討する。
- SWLのサンプルが増えたら判定条件を見直す。
- 削除した初期資料はタグ`archive/kickoff-20261205`（origin push済み）から参照できる。
- 2026-12-05: 履歴からeQSLのページHTMLを除去し、`main`とタグをforce pushした（DECISIONS.md）。全コミットのSHAが変わったので、ほかの場所にある古いクローンは作り直すこと。書き換え前のバックアップ`../QSLTriage-backup-before-html-removal-20261205.git`と`.bundle`にはHTMLが残るので、公開・共有しないこと（不要になれば削除してよい）。
