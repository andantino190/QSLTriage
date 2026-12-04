# 次の担当者への引き継ぎ

更新日: 2026-12-05

## 変更・確認

- 2026-12-05: `SPEC_RR73_SUFFIX.md` を追加し、RR73と相手局suffixの判定を決定表として仕様化した。評価順序はRR73を最後に固定し（バンド・コールサイン・suffixの判定を上書きしない）、RR73は自局と相手局の交換の中で確認できたものだけを数える。相手局側のsuffix違いは `OUTBOX_FIX` のHOLD候補、自局側の不一致はREJECT方向（鏡像ルール）。オーナーの手作業検証セット111件と照合済み（HOLD 10件はすべて「RR73なし」、Outbox修正31件はすべて「サフィックス違い」）。既存の照合条件（±10分、`STATION_CALLSIGN` が権威、判定3分類ほか）は変更していない。実装はまだ行っていない。
- `config.yaml`（Git管理対象外）と`config.yaml.example`は従来どおりローカルJTDX 1件・リモート8パス。`check.py`は各設定ディレクトリからADIFと対象ALL.TXT系を列挙し、一度のcheckで検索する。単独の`wsjtx_log.adi`指定はADIFのみ。
- `src/qsltriage/alltxt.py`を追加し、確認済みWSJT-X Rx/Tx、JTDX送信・受信デコード形式を解析。完全一致コールサインとUTC許容時刻内の行をJSON根拠に追加する。JTDX受信行の未記録Mode/周波数は空のまま、通信記録だけではHOLD、ADIF新規生成なし。
- 不正行は行番号付き警告で継続、状態・未知形式行は無視、対象ファイルのsymlinkは追跡しない。通信記録は100 MiB上限、UTF-8不正バイトは置換して警告。WSJT-X 2桁年は暫定的に2000年代として扱う。
- `tests/test_alltxt.py`と`tests/test_check.py`で形式解析、日付境界、CALL完全一致、全対象ファイル名、ローカル/模擬リモート列挙、symlink、読込失敗、ADIF挙動維持を確認。`uv run pytest -q`: 44 passed。`uv run ruff check src/qsltriage tests`、`uv run ruff format --check src/qsltriage tests`、対象の追跡ファイルに対する`git diff --check`も成功。
- `README.md`、`SPEC.md`、`DECISIONS.md`、この引き継ぎを実装に整合。通信記録の実ホスト試験は未実施。
- `config.yaml.example`の9項目は維持しつつ、SSH alias・アカウント名・個別プロファイル名を一般的な例示値に置換。READMEに全`host`/`path`の書き換え、SSH alias設定、不要項目の削除を明記し、SPECの実データ確認表は匿名化してテンプレート値が実接続先ではないと説明。
- 検証: `uv run python -c 'import yaml; s=yaml.safe_load(open("config.yaml.example"))["log_sources"]; assert len(s) == 9 and sum("host" in x for x in s) == 8'`で9件（ローカル1・リモート8）を確認。`git diff --check -- README.md SPEC.md HANDOFF.md`と`uv run python -c 'from pathlib import Path; assert all(x == x.rstrip() for x in Path("config.yaml.example").read_text().splitlines())'`も成功。文書・設定例のみのためアプリテストは未実施。

## 残作業

- `SPEC_RR73_SUFFIX.md` の決定表（RR73の分岐、相手局suffixの候補束ねと `OUTBOX_FIX` 判定）は未実装。通信記録だけのQSO成立判定はこの仕様に従って実装する。
- 今回追加した通信記録の列挙・読み込みは実ホストで未確認。実データの別日/複数バージョンで時刻と行形式を照合し、2桁年の暫定解釈を再検討する。
- SWL、レビューHTML/`-reviewd`、アプリ用ADIFヘッダーとアプリ内重複確認は未実装・未検証。
- 元ログ、`output/`の既存fetchファイル、既存の`kickoff/todo-20261127.md`変更と未追跡`.DS_Store`は変更していない。
