# 次の担当者への引き継ぎ

更新日: 2026-12-05

## 変更・確認

- 2026-12-05: `SPEC_RR73_SUFFIX.md` の決定表を実装した（オーナー確認事項は `DECISIONS.md` 2026-12-05）。評価順は自局コールサイン（違えば即REJECT）→Mode/Band違いREJECT→相手局suffix違い `OUTBOX_FIX`（HOLD、提案`FIX_OUTBOX`）→ADIF不一致時のALL.TXT判定。ALL.TXTは自局・相手局のベースコールで交換の行を抽出し、RR73/RRRを向き問わず数える：あり→HOLD・提案`REGISTER_LOG`（`COMMUNICATION_LOG_RR73_CONFIRMED`、相手局suffix違いは`notes`に`PARTNER_SUFFIX_DIFFERS`）、痕跡のみ→`COMMUNICATION_LOG_RR73_NOT_FOUND`のHOLD、その時刻を含むALL.TXTにも痕跡なし→`NO_LOG_RECORD`のREJECT、時刻を含むALL.TXTがない→`COMMUNICATION_LOG_NOT_COVERED`のHOLD。別の保存先にある同じADIF本文は1件扱い。JTDX `Retransmitting`行・`+2450Hz`表記に対応。候補JSONに`notes`、通信根拠に`exchange`/`rr73`を追加。
- 変更: `src/qsltriage/alltxt.py`（`base_call`、`same_station`、時刻範囲）、`src/qsltriage/check.py`（`Decision`、`_classify`、`_classify_communication`）、`tests/test_rr73_suffix.py`（新規、合成コールサインのみ）、`tests/test_check.py`（理由コード1件更新）、`SPEC.md`、`SPEC_RR73_SUFFIX.md`、`README.md`、`DECISIONS.md`。
- `config.yaml`（Git管理対象外）と`config.yaml.example`は従来どおりローカルJTDX 1件・リモート8パス。`check.py`は各設定ディレクトリからADIFと対象ALL.TXT系を列挙し、一度のcheckで検索する。単独の`wsjtx_log.adi`指定はADIFのみ。
- `src/qsltriage/alltxt.py`を追加し、確認済みWSJT-X Rx/Tx、JTDX送信・受信デコード形式を解析。完全一致コールサインとUTC許容時刻内の行をJSON根拠に追加する。JTDX受信行の未記録Mode/周波数は空のまま、通信記録だけではHOLD、ADIF新規生成なし。
- 不正行は行番号付き警告で継続、状態・未知形式行は無視、対象ファイルのsymlinkは追跡しない。通信記録は100 MiB上限、UTF-8不正バイトは置換して警告。WSJT-X 2桁年は暫定的に2000年代として扱う。
- `tests/test_alltxt.py`と`tests/test_check.py`で形式解析、日付境界、CALL完全一致、全対象ファイル名、ローカル/模擬リモート列挙、symlink、読込失敗、ADIF挙動維持を確認。`uv run pytest -q`: 44 passed。`uv run ruff check src/qsltriage tests`、`uv run ruff format --check src/qsltriage tests`、対象の追跡ファイルに対する`git diff --check`も成功。
- `README.md`、`SPEC.md`、`DECISIONS.md`、この引き継ぎを実装に整合。通信記録の実ホスト試験は未実施。
- `config.yaml.example`の9項目は維持しつつ、SSH alias・アカウント名・個別プロファイル名を一般的な例示値に置換。READMEに全`host`/`path`の書き換え、SSH alias設定、不要項目の削除を明記し、SPECの実データ確認表は匿名化してテンプレート値が実接続先ではないと説明。
- 検証: `uv run python -c 'import yaml; s=yaml.safe_load(open("config.yaml.example"))["log_sources"]; assert len(s) == 9 and sum("host" in x for x in s) == 8'`で9件（ローカル1・リモート8）を確認。`git diff --check -- README.md SPEC.md HANDOFF.md`と`uv run python -c 'from pathlib import Path; assert all(x == x.rstrip() for x in Path("config.yaml.example").read_text().splitlines())'`も成功。文書・設定例のみのためアプリテストは未実施。

## 残作業

- 2026-12-05 実データ検証（未コミット分を含む）: `output/`の取得済みInbox 4件で`uv run qsltriage check ... --config config.yaml --output-dir output`を実行（各約2分、実ホストSSH読み取りのみ）。通信記録フィルタの性能問題（行×コール数のsuffix比較で10分以上）を`_mentions_any`と`base_call`のキャッシュで修正。オーナー確認により、当方との交換の行が1行もない（第三局との交換・CQだけ）場合を`NO_LOG_RECORD`のREJECTに変更。手作業検証セット111件と照合し105件がラベルと一致。不一致6件（suffix以外のコールサイン違い→REJECT、応答なし3件→REJECT、応答を含む交換が途中まで→HOLD、時刻を含むALL.TXTなし→HOLD）はオーナー確認済みの方針どおりで、ラベルの側が誤り。`uv run pytest -q`: 78 passed（匿名化後の`config.yaml.example`に合わせ、設定例テストの期待値を更新）。ruff check/format成功。
- 同日追加: 当方が呼んだだけで相手局から当方宛ての行が1行もない場合を`COMMUNICATION_LOG_NO_REPLY`のREJECTに変更（オーナー確認）。テストのSSHホスト名を例示値（`mac-logs`/`linux-logs`）に置換。
- 今回追加した通信記録の列挙・読み込みは実ホストで未確認。実データの別日/複数バージョンで時刻と行形式を照合し、2桁年の暫定解釈を再検討する。
- SWL、レビューHTML/`-reviewd`、アプリ用ADIFヘッダーとアプリ内重複確認は未実装・未検証。
- 2026-12-05: `kickoff/`と`agent_notes/`を整理した（DECISIONS.md参照）。調査資料は`docs/reference/`、手作業検証セットは`local/for_debug.md`（Git管理対象外）。削除した資料はローカルタグ`archive/kickoff-20261205`から参照できる（リモートには未push）。実データでの照合スクリプトはリポジトリ外の一時ファイルで、保存していない。
- 元ログ、`output/`の既存fetchファイル、未追跡`.DS_Store`は変更していない。
