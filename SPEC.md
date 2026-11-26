# QSL Triage 仕様

更新日: 2026-11-27
状態: `fetch`実装済み。`check`は未実装、`apply`は入口のみ。

この仕様は [`kickoff/todo-20261116.md`](kickoff/todo-20261116.md) をCLIの基準とし、`fetch`については後続の [`kickoff/todo-20261125.md`](kickoff/todo-20261125.md) を優先する。[`kickoff/eqsl-inbox-review-tool-design.md`](kickoff/eqsl-inbox-review-tool-design.md) と [`kickoff/eqsl-agent-handoff-notes.md`](kickoff/eqsl-agent-handoff-notes.md) は背景資料として参照する。これらには更新前の方針や未確認の入力候補が残るため、現在の入力先、`check`、レビュー支援、アプリ登録用ADIFに関する仕様は本書を優先する。

`check`とレビュー支援は未実装のため、ここに記す入出力や手順は現時点の設計案である。実装・実データでの検証中に、より安全で保守しやすい方法が見つかった場合は、既存ログを読み取り専用とすること、人の明示的な確認なしに外部状態を変更しないことを守ったうえで、仕様を見直してよい。

## 目的

eQSL.ccの未確認Inboxを取得し、WSJT-X/JTDXのADIFログや通信記録と照合する。人が確認できる候補一覧を作り、QSOの登録漏れ、Reject候補、判断保留を切り分ける。

対象は最初はeQSL.ccとする。ログ管理アプリへの取り込み、eQSLへのアップロードは従来の手順で行い、このツールからアップロードしない。ログは読み取り専用とし、人の確認なしにConfirmまたはRejectを送信しない。

## CLI

### `fetch`

- eQSL.ccの公式Inbox取得インターフェースから未確認項目を取得する。
- 入力情報はユーザー名、パスワード、任意のQTH nicknameと受信開始日とする。
- パスワードは端末上で非表示入力する。設定ファイル、引数、環境変数、ログへ保存しない。
- 取得項目には少なくともDate、Time、Callsign、Band、Mode、QSL Messageを保持する。
- 元ADIFをそのまま保存し、指定項目をUTF-8 BOM付きCSVに出力する。両ファイルはタイムスタンプ付きの名前で新規作成し、既存ファイルは上書きしない。
- 元ADIFの空欄は推測で補わない。`STATION_CALLSIGN`はヘッダーの`Received eQSLs for`に続くUserNameのみを使い、QTH nickname以降は出力しない。`QSLMSG_INTL`は元ADIFのバイト列を変更せず、厳密なUTF-8、次にShift_JISの順でデコードしてCSVに出力する。両方でデコードできない場合はUTF-8置換文字を出力し、レコード番号とフィールド名を警告する。置換文字または非表示文字を含む値も警告する。
- UTF-8とShift_JISの両方で有効なバイト列はUTF-8を優先する。バイト列のみから元文字コードを常に一意判定できるわけではないため、この規則は判定の保証ではなく固定の優先順位とする。

### `check`

- `fetch`の出力と、設定ファイルで指定したWSJT-X/JTDXログ保存先を入力する。ログ保存先にはローカルパスとリモートホスト上のパスの両方を指定できる。ローカルは直接読み取り、リモートは既存のOpenSSH設定と公開鍵認証を使って読み取り専用で参照する。
- eQSL項目をローカル記録と照合し、判定、理由、照合根拠などをバージョン情報付きJSONの候補ファイルに出力する。複数行にわたる根拠をそのまま扱いやすくし、CSVの改行・引用符のエスケープを人が意識せずに済むよう、候補形式にはJSONを用いる。
- 判定は`ACCEPT`、`REJECT`、`HOLD`の3分類とし、理由コードや提案アクションは別フィールドにする。分類だけで外部操作を行わない。
- SWLレポートを照合できた場合は、次の文をコピーできるフィールドに含める。交信相手が特定できない場合は`CQ`を使う。

  `Confirming your SWL report Worked with {交信相手のコールサインまたはCQ} TNX.`

- ログ管理アプリ用ADIFは必要な成果物とする。ただし、どの項目からいつ、どの方法で生成するか（既存ADIFレコードをそのまま使うか、通信記録から生成するかを含む）はデータ精査まで未決とする。必須フィールドを確認できない場合は推測して生成せず、HOLDとして報告する。

### レビュー支援

- HTML（CSS・JavaScriptを含む）は毎回生成せず、常置する。利用者がファイル選択で候補JSONを読み込む。
- 根拠などは表示専用とし、判定・状態、承認、メモを編集可能にする。将来の次アクション欄は追加候補とし、現時点の編集対象には含めない。
- 保存時は入力JSONを上書きせず、元ファイル名の拡張子前に`-reviewd`を付けたレビュー済みJSONを出力する。将来の`apply`はこのレビュー済みJSONを入力とする。
- HTMLレビュー自体はeQSLなど外部サービスへの操作を行わない。外部操作は人が明示的に承認した候補だけを対象とし、候補を一意に再特定できない場合は停止する。

### `apply`

- 人が確認したレビュー済みJSON（元ファイル名に`-reviewd`が付いたファイル）とeQSLログイン情報を入力に取る将来のコマンド。
- 今回は`apply`の入口のみ実装し、実行すると`Unimplemented`と表示する。候補の読み込みや外部操作は行わない。
- 将来実装する場合もレビュー済みJSONで明示的に承認された項目だけを1件ずつ特定・反映し、結果を確認して記録する。候補の再特定が一意でない場合は停止する。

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

次の表は確認済みのリモート入力パスであり、Macから公開鍵認証SSHで読み取った。設定ではこのほかローカルパスも指定できるが、表に未確認のローカル候補は記載しない。ADIFはシンボリックリンクをたどらない。

| Host | Path | 確認状況 |
|---|---|---|
| `m1p.local` | `/Users/shitoh/Library/Application Support/WSJT-X/` | 存在。ADIFと`ALL.TXT`あり。ADIFは通常ファイル |
| `m1p.local` | `/Users/shitoh/Library/Application Support/WS/` | 存在。ADIFは通常ファイル。`YYYY-MM-ALL.TXT`あり。WSJT-X派生版 |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX/` | 存在。`wsjtx_log.adi`は`../WSJT-X/wsjtx_log.adi`へのシンボリックリンクなのでADIF対象外 |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX - akigase/` | 存在。ADIFは通常ファイル、月次ALL.TXTあり |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX - kabasaka/` | 存在。ADIFは通常ファイル、月次ALL.TXTあり |
| `m1p.local` | `/Users/shitoh/Library/Application Support/JTDX - kawagoe/` | 存在。ADIFは通常ファイル、月次ALL.TXTあり |
| `w541u.local` | `/home/shitoh/.local/share/JTDX` | 存在。`wsjtx_log.adi`は`../WSJT-X/wsjtx_log.adi`へのシンボリックリンクなのでADIF対象外。月次ALL.TXTあり |
| `w541u.local` | `/home/shitoh/.local/share/WSJT-X` | 存在。ADIFと`ALL.TXT`あり。ADIFは通常ファイル |

元候補の`m1p.local:/Users/shitoh/Library/Application Support/WSJTX/`は存在せず、ハイフンを含む`WSJT-X`が実在する。`WS`は実在するが、以前の候補には余分な`Li/`が入っていた。WSはWSJT-X派生版で、確認した`2026-10-ALL.TXT`の送信行はWSJT-Xと同じ列構成だった。月次ファイル名は`YYYY-MM-ALL.TXT`として扱う。JTDX側のADIFリンク先は別に確認済みの`WSJT-X`ディレクトリにあるため、リンクをたどらずその通常ファイルを対象にする。

対象ファイルは`wsjtx_log.adi`、`ALL.TXT`、`YYYYMM_ALL.TXT`、`YYYY-MM-ALL.TXT`に限定する。別ファイルを対象に加える場合は設定で明示する。

### 実データで確認した形式

- 確認したADIFとALL.TXTはASCII。ADIFは`ADIF Export`、`<EOH>`、`<EOR>`を使い、1レコードが1物理行。フィールド名は小文字で出力される例があり、`<gridsquare:0>`のような長さ0の値もあるため、タグ名は大文字小文字を区別せず、宣言長に従って読む。
- Linux側WSJT-Xのサンプルは7,464行、`<EOR>`が7,458個、最大行長320バイト。Mac側のサンプルも同じ行数とレコード数だった。追加フィールドや非ASCII値の有無は別ファイルでも確認する。
- WSJT-X `ALL.TXT`の行は、`YYMMDD_HHMMSS`、周波数、`Rx`または`Tx`、Mode、SNR、DT、音声周波数、デコード文の順。両方向の例があり、TxとRxを分けて判定できる。
- WSJT-X派生版`WS`の`2026-10-ALL.TXT`では、`YYMMDD_HHMMSS`と周波数、`Tx`、Mode、SNR、DT、音声周波数、メッセージの列を確認した。ファイルが315バイトと小さく送信例のみのため、受信・RR73/RRR行の完全互換性は追加確認する。
- JTDXの月次ファイルでは`YYYYMMDD_HHMMSS`を確認した。送信行は`YYYYMMDD_HHMMSS.mmm(0) Transmitting {周波数} MHz + {音声周波数}Hz {Mode}: {送信文}`形式で、2026-01-19の行を確認した。受信デコード行はタイムスタンプ、SNR、DT、音声周波数、`~`、デコード文の形式。周波数・Mode・バージョン行や`partial loss of data`の状態行もあるため、行種別ごとに解析する。
- ADIFの`QSO_DATE`/`TIME_ON`とALL.TXT時刻をサンプル照合した。JTDXは同日の61件すべてで相手コールを含む行が10分以内にあり、最近接差は中央値0秒・最大14秒。WSJT-Xは最多日の63件すべてで同条件を満たし、最近接差は中央値0秒・最大270秒だった。UTC前提を支持するが、他の日・別バージョンも実装時に確認する。
- JTDX月次ログの一部には`partial loss of data`等、QSOデコード以外の行が含まれる。パーサーはデコード行として誤処理しない。

## `check`候補JSON

候補ファイルはバージョン情報を含むJSON形式とする。少なくとも次の情報を出力する。

- Inbox項目の一意キーと受信内容（コールサイン、当方コールサイン、日時、Band、Mode、QSL Message）
- 判定（ACCEPT/REJECT/HOLD）、提案アクション、理由コードと理由
- 根拠ファイル、場所、行またはADIFレコードの情報。通信記録の該当行など複数行にわたる根拠も保持する
- 人による確認・承認状態、メモ、将来のapply結果
- SWL向けコピー用文面（該当する場合）

JSONのスキーマとバージョン移行、一意キーの作り方、承認状態の内部表現、`-reviewd`ファイルを出力する具体的な保存方式は実装時に確定する。

## 設定・技術方針

- プロジェクトの実行環境と依存関係はuvで管理し、Python 3.15を使用する。
- ログ接続先や照合許容差の設定形式は`config.yaml`（YAML）とする。PyYAMLの`safe_load`で読み込み、読み込み後に必須キーと型を検証する。パスワード等の秘密情報は設定へ含めない。設定例は実ログの場所が確定してから作る。
- パスワードは`getpass`相当の非表示入力で毎回受け取る。コマンドライン引数や設定ファイルに含めない。
- SSHは既存の公開鍵・`~/.ssh/config`を利用するOpenSSHクライアントを呼び出す案。秘密鍵をアプリ設定へ複製しない。macOSのOpenSSH 9.0以降では`scp`が既定でSFTPプロトコルを使うため、旧SCPプロトコルやリモート`scp`実行を暗黙に前提としない。転送はSFTPまたはSSHストリームを使い、旧プロトコルが必要な場合だけ`scp -O`を明示して接続先で確認する。空白を含む実ログパスも実際のOpenSSHクライアントで検証する。
- eQSLの取得は公式DownloadInBoxインターフェースを使う。通信は標準ライブラリを優先し、取得内容とエラーを分けて扱う。
- ADIFは元レコードを忠実に保つ要件があるため、一般パーサーで再シリアライズせず、実例を見て必要最小限の境界・フィールド抽出を設計する。
- `fetch`出力のCSVと`check`候補のJSONは用途を分ける。CSV、JSON、日時、SQLiteなどPython標準ライブラリで足りる部分は追加依存を避ける。Playwrightはapplyを設計・実装する段階まで依存に追加しない。
- pytestをテストランナー、Ruffをlint/formatterとして使う。設定は`pyproject.toml`に置く。

## 開発フェーズ

1. **設計・環境**: README、仕様、選定記録、引き継ぎ、uv/pytest/Ruff設定を整備する。
2. **取得と基本照合**: fetchは実装済み。設定したローカル・リモートパスの読み取り、ADIF照合、JSON候補生成、レビュー支援HTML、ログ管理アプリ用ADIF生成は未実装。
3. **通信記録とSWL**: ALL.TXT解析、QSO成立判定、SWL候補とコピー用文面を追加する。ログ管理アプリ用ADIFは必要な成果物とし、生成時期・方法はデータ精査後に決定する。
4. **人の承認後の反映**: applyで承認済み候補のみを扱う。画面変更や一意特定失敗時は停止する。

## 未決事項

- ALL.TXTの時刻がUTCであることを別日・複数バージョンでも確認する。
- JTDXの別バージョンでも`Transmitting`行と受信デコード行が同じ形式か確認する。
- JTDXの状態行・部分データ行をどこまで候補根拠として使うか。
- 複数候補、Band不一致、サフィックス差の扱いと保留条件。
- eQSL DownloadInBoxの未確認限定結果の検証と候補の一意キー。
- `QSLMSG_INTL`の非UTF-8値の文字コードは常に一意とは限らないため、判定が曖昧な値があれば内容を確認する。
- 候補JSONのスキーマ・バージョン移行、一意キー、人による承認状態の内部表現。
- ログ管理アプリ用ADIFの生成時期・生成方法（元ADIFの直接利用か通信記録からの生成か）、必要なヘッダーと重複判定。
- レビュー済みJSONの具体的な保存方式と保存期間。

2026-11-16の通常権限コマンドでは`.local`名を解決できなかったが、SSHを昇格実行すると両ホストへ接続でき、限定したパス情報とログサンプルを読み取り確認した。未確認の形式差は推測で確定しない。

## 参照

- [eQSL.cc Logger Interface Info](https://www.eqsl.cc/qslcard/Programming.cfm)
- [eQSL.cc Inbox Download仕様](https://www.eqsl.cc/qslcard/DownloadInBox.txt)
- [eQSL.cc ADIF Content Specs](https://www.eqsl.cc/qslcard/ADIFContentSpecs.cfm)
- [Playwright Python](https://playwright.dev/python/docs/intro)
