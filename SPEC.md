# QSL Triage 仕様

更新日: 2026-11-16
状態: 設計・環境整備中。実装コードはまだない。

この仕様は、最新の [`kickoff/todo-20261126.md`](kickoff/todo-20261126.md) をCLIと今回の作業範囲の基準とし、設計の詳細と既決要件は [`kickoff/eqsl-inbox-review-tool-design.md`](kickoff/eqsl-inbox-review-tool-design.md) および [`kickoff/eqsl-agent-handoff-notes.md`](kickoff/eqsl-agent-handoff-notes.md) から引き継ぐ。食い違いがあるときは、最新TODOにある `fetch / check / apply` を優先する。

## 目的

eQSL.ccの未確認Inboxを取得し、WSJT-X/JTDXのADIFログや通信記録と照合する。人が確認できる候補一覧を作り、QSOの登録漏れ、Reject候補、判断保留を切り分ける。

対象は最初はeQSL.ccとする。ログ管理アプリへの取り込み、eQSLへのアップロードは従来の手順で行い、このツールからアップロードしない。ログは読み取り専用とし、人の確認なしにConfirmまたはRejectを送信しない。

## CLI

### `fetch`

- eQSL.ccの公式Inbox取得インターフェースから未確認項目を取得する。
- 入力情報はユーザー名、パスワード、Location nick、任意のLast eQSL（取得開始位置）とする。
- パスワードは端末上で非表示入力する。設定ファイル、引数、環境変数、ログへ保存しない。
- 取得項目には少なくともDate、Time、Callsign、Band、Mode、QSL Messageを保持する。
- 取得元の応答は再照合できるスナップショットとして保存する。ファイル形式・命名・保持期間は実装前に確定する。

### `check`

- `fetch`の出力と、設定ファイルで指定したWSJT-X/JTDXログ保存先を入力する。
- eQSL項目をローカル記録と照合し、少なくとも判定、理由、照合根拠をCSVに出力する。CSVは表計算ソフトで開けるUTF-8形式とする。Excelでの文字化けを避けるBOM付きUTF-8を初期案とする。
- 判定は`ACCEPT`、`REJECT`、`HOLD`の3分類とし、理由コードや提案アクションは別列にする。分類だけで外部操作を行わない。
- SWLレポートを照合できた場合は、次の文をコピーできる列に含める。交信相手が特定できない場合は`CQ`を使う。

  `Confirming your SWL report Worked with {交信相手のコールサインまたはCQ} TNX.`

- 通信記録からQSO成立を確認してログ管理アプリ用ADIFを生成する案は後続フェーズに含める。必須フィールドを確認できない場合は推測して生成せず、HOLDとして報告する。

### `apply`

- 人が確認した候補ファイルとeQSLログイン情報を入力に取る将来のコマンド。
- 今回は`apply`の入口のみ実装し、実行すると`Unimplemented`と表示する。候補の読み込みや外部操作は行わない。
- 将来実装する場合も承認済み項目を1件ずつ特定・反映し、結果を確認して記録する。候補の再特定が一意でない場合は停止する。

## 判定ルール

### 共通

- 日時はUTCとして比較し、初期許容差は前後10分。
- eQSLの相手局コールサインと当方コールサイン、ローカルADIFの`CALL`と`STATION_CALLSIGN`を比較する。
- 相手局のサフィックス有無を検出するためベースコールを比較してよいが、ベースコール一致だけで自動的にQSO一致としない。元の完全なコールサインと根拠を候補に残す。
- `wsjtx_log.adi`がシンボリックリンクの場合は対象外とする。該当レコードをログ管理アプリ用に出力する場合、元ADIFレコード本文を再構成・正規化せず保持する。
- Bandは入力・出力に保持する。ADIF照合でBandが不一致のときの扱いは実データ確認後に決定する。

### 通常のQSO

| 条件 | 判定案 | 理由・扱い |
|---|---|---|
| 相手局コールサイン、UTC時刻、Modeが一致 | ACCEPT候補 | ローカルADIFに記録あり。自動Confirmはしない |
| 相手局コールサインと時刻が一致するがModeが違う | REJECT候補 | `MODE_MISMATCH`。ADIFの値と根拠を示す |
| 相手局側の`/P`等だけが異なり、当方コールサインは`STATION_CALLSIGN`と一致 | HOLD候補 | `OUTBOX_FIX`として記録し、Rejectしない |
| 当方コールサインがローカルADIFの`STATION_CALLSIGN`と異なる | REJECT候補 | `MY_CALLSIGN_MISMATCH` |
| ADIFに一致がない | HOLD候補 | 通信記録検索の対象。検索が実装されるまでは未確定として扱う |

複数のログ候補が同じ許容時間内にある場合や、複数条件が食い違う場合は自動確定せずHOLDとする。詳細な優先順位は実ログの例を確認して決める。

### 通信記録とSWL

`ALL.TXT`、`YYYYMM_ALL.TXT`の判定は、実ファイルの書式と送受信の識別方法を確認してから実装する。現時点の設計案は次のとおり。

- 当方または相手局のRR73/RRRを記録で確認できる、またはシグナルレポートの送受信を両方確認できる場合はQSO成立候補とする。
- 対象時刻前後に相手局の信号を受信しているが成立条件を確認できない場合は`QSO_INCOMPLETE`のREJECT候補とし、該当行を根拠に添える。
- 該当通信記録がない場合は`NO_LOG_RECORD`候補とする。
- SWLは通常QSOと分けて判定する。日時・Modeが一致するADIF QSOと、通信記録上の交信相手の一致を確認できればConfirm候補とし、コピー用文面を作る。通信記録がない場合のReject候補を含め、それ以外はHOLDとする。

判定には元ファイル名、行番号または該当行、関連時刻を根拠として記録する。文面に入れる交信相手の特定方法と`CQ`を選ぶ条件は、通信記録サンプルを確認して確定する。

## 入力ログ

候補パスは次のとおり。Macから公開鍵認証SSHで読み取り、シンボリックリンクはたどらない。

| Host | Path |
|---|---|
| `m1p.local` | `/Users/shitoh/Library/Application Support/WSJTX/` |
| `m1p.local` | `/Users/shitoh/Li/Users/shitoh/Library/Application Support/WS/`（実在要確認） |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX/` |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX - akigase/` |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX - kabasaka/` |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX - kawagoe/` |
| `w541u.local` | `/home/shitoh/.local/share/JTDX` |
| `w541u.local` | `/home/shitoh/.local/share/WSJT-X` |

対象ファイルは`wsjtx_log.adi`、`ALL.TXT`、`YYYYMM_ALL.TXT`に限定する。別ファイルを対象に加える場合は設定で明示する。

## 候補CSV

少なくとも次の情報を出力する。

- Inbox項目の一意キーと受信内容（コールサイン、当方コールサイン、日時、Band、Mode、QSL Message）
- 判定（ACCEPT/REJECT/HOLD）、提案アクション、理由コード
- 根拠ファイル、場所、行またはADIFレコードの情報
- 人による確認・承認状態、将来のapply結果
- SWL向けコピー用文面（該当する場合）

候補の列名、一意キーの作り方、承認欄の表現は、eQSL応答の実例を確認して確定する。

## 設定・技術方針

- プロジェクトの実行環境と依存関係はuvで管理し、Python 3.15を使用する。
- ログ接続先や照合許容差の設定形式はTOMLを採用する案。Python標準の`tomllib`で読み込め、今回の項目数には十分で、YAMLライブラリを追加しなくてよい。設定例は認証情報を含めず、実ログの場所が確認できてから作る。
- パスワードは`getpass`相当の非表示入力で毎回受け取る。コマンドライン引数や設定ファイルに含めない。
- SSHは既存の公開鍵・`~/.ssh/config`を利用するOpenSSHクライアントを呼び出す案。秘密鍵をアプリ設定へ複製しない。
- eQSLの取得は公式DownloadInBoxインターフェースを使う。通信は標準ライブラリを優先し、取得内容とエラーを分けて扱う。
- ADIFは元レコードを忠実に保つ要件があるため、一般パーサーで再シリアライズせず、実例を見て必要最小限の境界・フィールド抽出を設計する。
- CSV、JSON、日時、SQLiteなどPython標準ライブラリで足りる部分は追加依存を避ける。Playwrightはapplyを設計・実装する段階まで依存に追加しない。
- pytestをテストランナー、Ruffをlint/formatterとして使う。設定は`pyproject.toml`に置く。

## 開発フェーズ

1. **設計・環境（今回）**: README、仕様、選定記録、引き継ぎ、uv/pytest/Ruff設定を整備する。実装は行わない。
2. **取得と基本照合**: fetch、対象パス列挙、ADIF照合、CSV候補生成を実装する。実データで文字コード・ADIFのレコード境界を確認する。
3. **通信記録とSWL**: ALL.TXT解析、QSO成立判定、SWL候補とコピー用文面、必要に応じたログ管理アプリ用ADIF生成を追加する。
4. **人の承認後の反映**: applyで承認済み候補のみを扱う。画面変更や一意特定失敗時は停止する。

## 未決事項

- SSH先2台と候補パスの実在、特に`m1p.local`の`/Users/shitoh/Li/...`。
- ADIFの文字コード、ヘッダー、レコード境界、`wsjtx_log.adi`のシンボリックリンク有無。
- ALL.TXT各バージョンの日時、メッセージ、送受信の識別規則とRR73/RRR・レポート交換の実例。
- 複数候補、Band不一致、サフィックス差の扱いと保留条件。
- eQSL DownloadInBoxの実応答、Last eQSLの日時形式と一意キー。
- 候補CSVの最終列と人による承認欄、生成物の命名・保存期間。
- ログ管理アプリ用ADIFを取り込む際に必要なヘッダーと重複判定。

2026-11-16の作業環境からは`m1p.local`と`w541u.local`を名前解決できず、リモートの実データ確認は未実施。上記の実データ依存の規則は推測で確定しない。

## 参照

- [eQSL.cc Logger Interface Info](https://www.eqsl.cc/qslcard/Programming.cfm)
- [eQSL.cc Inbox Download仕様](https://www.eqsl.cc/qslcard/DownloadInBox.txt)
- [eQSL.cc ADIF Content Specs](https://www.eqsl.cc/qslcard/ADIFContentSpecs.cfm)
- [Playwright Python](https://playwright.dev/python/docs/intro)
