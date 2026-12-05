# QSL Triage 仕様

更新日: 2026-12-05
状態: `fetch`実装済み。`check`はADIF照合、相手局suffix判定、ALL.TXT系のRR73判定、SWL照合を実装済み。レビュー画面（`review/review.html`）実装済み、`apply`は入口のみ。

本書がQSL Triageの仕様の正本である。RR73と相手局suffixの判定表は[SPEC_RR73_SUFFIX.md](SPEC_RR73_SUFFIX.md)、判断の経緯は[DECISIONS.md](DECISIONS.md)に置く。外部仕様の調査資料は[docs/reference/](docs/reference/)にある。初期の依頼メモと設計書は2026-12-05に削除し、Gitタグ`archive/kickoff-20261205`からのみ参照できる（過去の版であり、本書と食い違う場合は本書を優先する）。

`check`はADIF照合に加え、WSJT-X/JTDXの対応する通信記録を検索して候補JSONに根拠を出力する。ADIFに記録がなく通信記録の当方との交換にRR73/RRRがある場合は登録を促す候補にするが、通信記録からADIFを新規生成はしない。外部操作（apply）は未実装であり、未確定事項はHOLDと警告にする。既存ログを読み取り専用とし、人の明示的な確認なしに外部状態を変更しない範囲で、実データによる検証後に仕様を見直してよい。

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

- `qsltriage check <fetch出力ADIF> [--config config.yaml] [--output-dir output]`で実行する。YAMLの`log_sources`は`path`必須、`host`任意とし、`path`はログディレクトリまたは`wsjtx_log.adi`を指定する。一度の実行ですべての設定項目を順に探索する。ディレクトリ指定では直下の`wsjtx_log.adi`、`ALL.TXT`、`YYYYMM_ALL.TXT`、`YYYY-MM-ALL.TXT`を検索する。単独ファイル指定は従来どおり`wsjtx_log.adi`のみを対象とする。ローカルパスを直接読み、リモートは既存OpenSSH設定のホストaliasと公開鍵認証を使う。設定はPyYAMLの`safe_load`で読み、トップレベルのキー、必須値、値の型を検証する。
- 対象ADIF/通信記録ファイルがシンボリックリンクなら除外し、リンク先を追跡しない。読めない入力や設定を空ログ扱いにせず、利用者向けエラーとして終了する。各通信記録ファイルは100 MiBを上限とし、上限超過時は不完全な結果を出さず終了する。
- ADIFは長さ指定フィールドをバイト単位で読み、完全なレコード本文を保持する。フィールド長・タグ不正などの壊れたレコードはレコード番号付き警告を出し、次の`<EOR>`以降の解析を続ける。Inbox文書に`<EOH>`がない場合、サイズ上限超過、読み取り失敗は安全にエラー終了する。ログ側の`<EOH>`欠落など文書全体の形式不正は該当ログを警告付きで除外し、他のログとInbox処理は続行する。
- eQSL項目をローカル記録と照合し、判定、理由、照合根拠などをバージョン情報付きJSONの候補ファイルに出力する。複数行にわたる根拠をそのまま扱いやすくし、CSVの改行・引用符のエスケープを人が意識せずに済むよう、候補形式にはJSONを用いる。
- 判定は`ACCEPT`、`REJECT`、`HOLD`の3分類とし、理由コードや提案アクションは別フィールドにする。分類だけで外部操作を行わない。
- 相手局コールサイン（完全一致、または末尾suffixだけが違うもの）とUTC時刻±設定許容差でログ候補を探し、[判定ルール](#判定ルール)の順で分類する。`ACCEPT`のときだけ、一致した元ADIFレコードを候補JSONの`adif_record`に本文無改変で持たせる（登録用ADIFはレビュー画面で作る）。同じローカルADIFレコードが複数Inbox項目に割り当たる場合は、重複登録を避けるため該当候補をすべて`HOLD`とする。
- `check`は候補JSONだけを出力し、ADIFファイルは出力しない。通信記録からADIFを新規生成しない（登録を促す候補や途中までの交換のADIF作成は人の作業とする）。
- ADIF一致がない項目は通信記録で判定する（[判定ルール](#判定ルール)の順4）。通信記録の行は方向、時刻、モード等、周波数、行番号、原文を根拠に追加する。利用可能なADIFがない場合は通信記録の内容によらず`NO_ADIF_LOGS_AVAILABLE`などの`HOLD`とする。SWLは[通信記録とSWL](#通信記録とswl)の規則で判定する。
- 登録用ADIFは`wsjtx_log.adi`の一致レコードをそのまま使う。ログ管理ソフトへはUDPで送られているが、中継ソフトの不具合などで欠落し、登録されずeQSLにも転送されなかったものが多いため。ヘッダーなしのレコードだけのファイルで登録できることと、重複確認を登録先ソフトが行うことはオーナーの環境で確認済みで、他のソフトや形式は考慮しない。

### レビュー支援

- 常置する`review/review.html`（CSSを含む）と`review/review.js`で行う。ブラウザでHTMLを開き、利用者がファイル選択でcheck結果のJSON（または保存済みの`-reviewd.json`）を読み込む。外部ライブラリ・ビルド・通信は使わない。入門者が自分の環境に合わせて変更できるよう、装飾を最小限にし日本語のコメントを付ける。
- 入力内容（eQSLの値）、checkの判定・提案アクション・理由・証跡は表示のみ（選択・コピーは可）。SWLレポートの行は背景色で区別し、返信文にはコピーボタンを付ける。
- 人が編集できるのは、判定（ACCEPT/REJECT/HOLD）、登録用ADIFに出力するか、メモ、確認済みの4つ。checkの判定は上書きせず、人の判定は`review.classification`に保存する。
- 登録用ADIFの「出力する」は、元のADIFレコードがあり人の判定がACCEPTの候補だけで選べ、初期状態はチェック済み。判定をACCEPT以外にすると選べなくなる。
- 全行の「確認済み」にチェックが付くと保存できる。保存すると、元ファイル名の拡張子前に`-reviewd`を付けたレビュー済みJSONと、「出力する」の候補だけを並べた登録用ADIF（`-reviewd.adi`、ヘッダーなし、元レコードをバイト単位で無改変、1件1行）をブラウザのダウンロードとして出力する。入力JSONは上書きしない。将来の`apply`はこのレビュー済みJSONを入力とする。
- check結果、レビュー済みファイルとも永続化や保管期限の管理はせず、人の責任で管理する。
- HTMLレビュー自体はeQSLなど外部サービスへの操作を行わない。外部操作は人が明示的に承認した候補だけを対象とし、候補を一意に再特定できない場合は停止する。

### `apply`

- 人が確認したレビュー済みJSON（元ファイル名に`-reviewd`が付いたファイル）とeQSLログイン情報を入力に取る将来のコマンド。
- 今回は`apply`の入口のみ実装し、実行すると`Unimplemented`と表示する。候補の読み込みや外部操作は行わない。
- 将来実装する場合もレビュー済みJSONで明示的に承認された項目だけを1件ずつ特定・反映し、結果を確認して記録する。候補の再特定が一意でない場合は停止する。
- eQSL.ccの公開連携仕様には受信QSLのConfirm/Reject用APIがないため、Python版Playwrightで画面を操作する計画とする。専用の永続ブラウザプロファイルを使い、初回ログインは利用者がブラウザ上で行う。パスワードをソースコードや処理ログに保存しない。
- 操作直前に画面の行をコールサイン・時刻・バンド・モードで再特定し、一意に一致しない場合は停止する。並列操作や固定座標のクリックはしない。画面の変更や想定外の確認ダイアログがあれば安全側で停止し、操作後はInbox上の状態変化を確認して記録する。
- Outbox修正候補（`FIX_OUTBOX`）は候補として記録するだけで、初期版では自動修正しない。
- 同じ項目を繰り返し処理したりReject済みの項目を再操作したりしないよう、必要ならSQLite等で処理状態を保存する。
- 取得（fetch）・照合（check）・レビュー・反映（apply）は一括実行せず、各段階を分けて途中から安全に再実行・確認できるようにする。

## 判定ルール

### 共通

- 日時はUTCとして比較し、初期許容差は前後10分。
- eQSLの相手局コールサインと当方コールサイン、ローカルADIFの`CALL`と`STATION_CALLSIGN`を比較する。
- 相手局のサフィックス有無を検出するためベースコール（末尾の`/P`、`/QRP`、`/M`、`/MM`、`/AM`、1桁のエリア番号を除いた部分）を比較するが、ベースコール一致だけで自動的にQSO一致としない。元の完全なコールサインと根拠を候補に残す。前置形（`KH6/JA1XXX`等）や未知のsuffixはベースコールを作らず、完全一致だけで照合する。RR73とsuffixの判定順序・決定表は[SPEC_RR73_SUFFIX.md](SPEC_RR73_SUFFIX.md)に従う。
- `wsjtx_log.adi`と対象通信記録がシンボリックリンクの場合は対象外とする。該当ADIFレコードをログ管理アプリ用に出力する場合、元ADIFレコード本文を再構成・正規化せず保持する。
- Bandは入力・出力に保持する。Band不一致は相手局からの再送が必要なためREJECT、ローカルBand欠落はHOLDとする。
- 同じADIFレコード本文が別の保存先にもある場合は1件として扱う（複数箇所の同一レコードは正常）。同じファイル内の重複は曖昧としてHOLDのまま。

### 通常のQSO

| 条件 | 判定案 | 理由・扱い |
|---|---|---|
評価は次の順で行い、先に決まった判定を後の条件で上書きしない。

| 順 | 条件 | 判定案 | 理由コード・提案アクション |
|---|---|---|---|
| 1 | 一意の候補で当方局が`STATION_CALLSIGN`と違う（他の項目は見ない） | REJECT候補 | `MY_CALLSIGN_MISMATCH` / `REJECT` |
| 2 | Mode/SubmodeまたはBandが違う（相手局のsuffix違いがあっても） | REJECT候補 | `MODE_MISMATCH`・`BAND_MISMATCH`・`MODE_AND_BAND_MISMATCH` / `REJECT` |
| 3 | 相手局側のsuffixだけが異なる | HOLD候補 | `OUTBOX_FIX` / `FIX_OUTBOX`。Rejectしない |
| 3 | すべて一致 | ACCEPT候補 | `ADIF_MATCH` / `CONFIRM`。一意一致の元ADIF本文を保持。自動Confirmはしない |
| 4 | ADIFに一致がなく、通信記録の当方・相手局の交換にRR73/RRRがある | HOLD候補 | `COMMUNICATION_LOG_RR73_CONFIRMED` / `REGISTER_LOG`。ADIF登録を促す |
| 4 | 同上だがRR73/RRRが別の当方コールサインで交わされている | REJECT候補 | `MY_CALLSIGN_MISMATCH` / `REJECT` |
| 4 | ADIFに一致がなく、当方が呼んだ行だけで相手局から当方宛ての行が1行もない | REJECT候補 | `COMMUNICATION_LOG_NO_REPLY` / `REJECT`。レポート交換が始まっていない |
| 4 | ADIFに一致がなく、相手局から当方宛ての行を含む交換はあるがRR73/RRRがない | HOLD候補 | `COMMUNICATION_LOG_RR73_NOT_FOUND` / `REVIEW_LATER`。レポート交換の確認は人が行う |
| 4 | ADIFに一致がなく、通信記録に当方との交換の行が1行もない（相手局のCQや第三局との交換だけ、または痕跡なし） | REJECT候補 | `NO_LOG_RECORD` / `REJECT`。通信記録が検出の最終手段のため |
| 4 | ADIFに一致がなく、その時刻を含む通信記録がない | HOLD候補 | `COMMUNICATION_LOG_NOT_COVERED` / `REVIEW_LATER` |

複数のログ候補（完全一致とsuffix違いを束ねたもの）が同じ許容時間内にある場合、ローカルのModeやBandが欠けている場合、または複数Inbox項目が同じADIFレコードを指す場合は自動確定せずHOLDとする。ADIFログ自体が使えない場合も、通信記録の内容によらずHOLDとする。候補JSONの`notes`には、相手局suffix違いを示す`PARTNER_SUFFIX_DIFFERS`などの補足を入れる。

### 通信記録とSWL

`check`は次の通信記録行を解析し、受信Inboxの相手局コールサインとUTC時刻±設定許容差で関連する行を検索する。

- WSJT-X形式は`YYMMDD_HHMMSS`、周波数、`Rx`/`Tx`、Mode、SNR、DT、音声周波数、デコード文の列を解析する。
- JTDX形式は`YYYYMMDD_HHMMSS`の送信`Transmitting ... MHz + ...Hz Mode: ...`行と、SNR・DT・音声周波数・`~`・デコード文の受信行を解析する。受信行に記録されないMode/周波数は推測せず空値とする。
- 解析した方向・日時・Mode/周波数・SNR/DT/音声周波数・ファイル名・場所・行番号・原文をJSONの`COMMUNICATION_LOG`根拠に保存する。相手局・当方局はトークン完全一致かベースコール一致で抽出し（どちらがsuffixを違えたかを検出するため）、部分一致は使わない。根拠には当方・相手局の交換の行かどうか（`exchange`）とRR73/RRRの行かどうか（`rr73`）を付け、交換の行（後続の73を含む）を先に並べる。JTDXの`Retransmitting`行と`+2450Hz`のような空白なし表記も送信行として読む。
- 不正な通信行は行番号付き警告としてスキップし、後続行の解析を続ける。認識しないヘッダー・状態行は無視する。UTF-8として不正なバイトは置換文字で読み、警告する。警告数は上限を設ける。
- SWLレポート（`APP_EQSL_SWL=Y`）は通常QSOと分けて判定する。報告時刻の前後（設定許容差）に当方の送信行があり、その送信の相手局（ベースコール一致を含む）か当方のCQが、SWLレポートのメッセージ欄（`QSLMSG`/`QSLMSG_INTL`）に含まれていれば、`ACCEPT`・`CONFIRM_SWL`とし、`swl_message`にコピー用の返信文を入れる。返信文は相手局なら`TNX for your SWL report. Confirmed QSO with {相手局}. 73`、CQなら`TNX for your SWL report. Confirmed, I was calling CQ. 73`（`check.py`の`SWL_MESSAGE_QSO`/`SWL_MESSAGE_CQ`で変更できる）。メッセージ欄に当方の交信相手が複数あれば`SWL_MULTIPLE_MATCHES`、当方の送信行がなければ`SWL_NO_OWN_TRANSMISSION`、一致しなければ`SWL_NOT_MATCHED`の`HOLD`とする。サンプルが少ないため、ADIFやModeは条件に使わない。
- 交換の行は、デコード文の先頭2語が当方と相手局（順不同、ベースコール一致を含む）である行とする。3語目が`RR73`または`RRR`なら、向き（受信・送信）を問わずRR73確認とする。第三局同士の交換やCQは数えない。通信記録だけでACCEPTにはせず、登録を促すHOLDに留める。通信記録からADIFは生成しない。

## 入力ログ

次の表は特定環境で確認した入力先の構成を、アカウント名・ホスト名・個別プロファイル名を伏せて示した履歴である。`mac-logs`、`linux-logs`、`<mac-user>`、`<linux-user>`は説明用の置き換えで、実際の接続先やそのまま使える設定値ではない。ローカルJTDXディレクトリは確認時に存在したが、直下に`wsjtx_log.adi`はなかった。ADIF/通信記録のシンボリックリンクはたどらない。

| Source / SSH alias example | Example path (anonymized) | Previous check |
|---|---|---|
| Local | `~/Library/Application Support/JTDX/` | ディレクトリ存在。`wsjtx_log.adi`なし |
| `mac-logs` | `/Users/<mac-user>/Library/Application Support/WSJT-X/` | 存在。ADIFと`ALL.TXT`あり。ADIFは通常ファイル |
| `mac-logs` | `/Users/<mac-user>/Library/Application Support/WS/` | 存在。ADIFは通常ファイル。`YYYY-MM-ALL.TXT`あり。WSJT-X派生版 |
| `mac-logs` | `/Users/<mac-user>/Library/Application Support/JTDX/` | 存在。`wsjtx_log.adi`は`../WSJT-X/wsjtx_log.adi`へのシンボリックリンクなのでADIF対象外 |
| `mac-logs` | `/Users/<mac-user>/Library/Application Support/JTDX - profile-a/` | 存在。ADIFは通常ファイル、月次ALL.TXTあり |
| `mac-logs` | `/Users/<mac-user>/Library/Application Support/JTDX - profile-b/` | 存在。ADIFは通常ファイル、月次ALL.TXTあり |
| `mac-logs` | `/Users/<mac-user>/Library/Application Support/JTDX - profile-c/` | 存在。ADIFは通常ファイル、月次ALL.TXTあり |
| `linux-logs` | `/home/<linux-user>/.local/share/JTDX` | 存在。`wsjtx_log.adi`は`../WSJT-X/wsjtx_log.adi`へのシンボリックリンクなのでADIF対象外。月次ALL.TXTあり |
| `linux-logs` | `/home/<linux-user>/.local/share/WSJT-X` | 存在。ADIFと`ALL.TXT`あり。ADIFは通常ファイル |

確認時に候補パスと実際のディレクトリ名に差があり、`WSJT-X`のようにハイフンを含む名前や、複数のJTDXプロファイルが存在した。`WS`はWSJT-X派生版で、確認した月次ALL.TXTの送信行はWSJT-Xと同じ列構成だった。月次ファイル名は`YYYY-MM-ALL.TXT`として扱う。JTDX側のADIFリンク先は別に確認した`WSJT-X`ディレクトリにあるため、リンクをたどらずその通常ファイルを対象にする。表のパスは匿名化された確認記録であり、現在の利用者がそのまま設定に流用できる保証はない。

一度のcheckで調べる場所は[`config.yaml.example`](config.yaml.example)の9項目（ローカル1、リモート8）をひな型としている。実行前に各`host`と`path`を利用者の環境に合わせて置き換え、不要な項目を削除する。各ディレクトリから`wsjtx_log.adi`と対象名の通信記録を読み取り、通信記録は最大100 MiBまでとする。別のADIF/通信記録保存場所は設定へ明示する。単独の`wsjtx_log.adi`ファイルを指定した場合、その親ディレクトリの通信記録は探索しない。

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

- 暫定候補IDと受信内容（コールサイン、当方コールサイン、日時、Band、Mode、QSL Message）
- 判定（ACCEPT/REJECT/HOLD）、提案アクション、理由コードと理由
- 根拠ファイル、場所、行またはADIFレコードの情報。通信記録の該当行など複数行にわたる根拠も保持する
- 人による確認状態、人の判定、登録用ADIFに出力するか、メモ、将来のapply結果
- SWL向けコピー用文面（該当する場合）

候補JSONは`schema_version: 2`（2026-12-05にv1から変更、v1はレビュー画面で読めない）。各候補は`id`、`inbox`、`classification`、`proposed_action`、`reason_code`、`reason`、`notes`、`swl_message`（SWL一致時の返信文、ほかは`null`）、`evidence`、`adif_record`（ACCEPTの一致レコード。元のバイト列の`base64`、表示用の`text`、`file`、`location`、`record_number`。ほかは`null`）、`review`（`reviewed`、`classification`、`export_adif`、`memo`）を持つ。レビュー済みJSONは同じ形に`reviewed_at`を加える。候補IDは入力ファイル名・レコード番号・元レコード本文から作るSHA-256で、入力を改名または並べ替えると変化する暫定キーである。長期のInbox一意キーとスキーマ移行は未決。

## 設定・技術方針

- プロジェクトの実行環境と依存関係はuvで管理し、Python 3.15を使用する。
- ログ接続先や照合許容差の設定形式は`config.yaml`（YAML）とする。PyYAMLの`safe_load`で読み込み、読み込み後に必須キーと型を検証する。パスワード等の秘密情報は設定へ含めない。`config.yaml.example`は形式を示す匿名化済みテンプレートで、ホストaliasとパスは実行前に利用者の環境に合わせて置き換える。
- パスワードは`getpass`相当の非表示入力で毎回受け取る。コマンドライン引数や設定ファイルに含めない。
- SSHは既存の公開鍵・`~/.ssh/config`を利用するOpenSSHクライアントで接続する。リモートでは小さなPython処理で通常ファイルのADIF/通信記録を列挙・読み込みし、SSH標準出力経由で受け取る。秘密鍵をアプリ設定へ複製せず、`scp`には依存しない。通信記録の列挙・読み込みは2026-12-05に実ホストで確認した。
- eQSLの取得は公式DownloadInBoxインターフェースを使う。通信は標準ライブラリを優先し、取得内容とエラーを分けて扱う。
- ADIFは元レコードを忠実に保つ要件があるため、一般パーサーで再シリアライズせず、実例を見て必要最小限の境界・フィールド抽出を設計する。
- `fetch`出力のCSVと`check`候補のJSONは用途を分ける。CSV、JSON、日時、SQLiteなどPython標準ライブラリで足りる部分は追加依存を避ける。Playwrightはapplyを設計・実装する段階まで依存に追加しない。
- pytestをテストランナー、Ruffをlint/formatterとして使う。設定は`pyproject.toml`に置く。

## 開発フェーズ

1. **設計・環境**: README、仕様、選定記録、引き継ぎ、uv/pytest/Ruff設定を整備する。
2. **取得と基本照合**: fetchとADIF check（ローカル/SSH読込、壊れたレコードの警告・継続、JSON候補、一致レコードの保持）とレビュー画面を実装済み。
3. **通信記録とSWL**: 対応ALL.TXT系の探索・形式解析、候補根拠出力、RR73/RRRによる判定を実装し、手作業検証セットで実データ確認済み。SWL照合とコピー用文面を実装済み。通信記録からのADIF作成は人の作業とする。
4. **人の承認後の反映**: applyで承認済み候補のみを扱う。画面変更や一意特定失敗時は停止する。

## 未決事項

- ALL.TXTの時刻がUTCであることを別日・複数バージョンでも確認する。WSJT-Xの2桁年は暫定的に2000年代として扱うため、対象期間が広がる場合は年の解釈を再検討する。
- JTDXの別バージョンでも`Transmitting`行と受信デコード行が同じ形式か確認する。
- JTDXの状態行・部分データ行を今後候補根拠として使う必要があるか（現状は無視し、デコード行としては扱わない）。
- eQSL DownloadInBoxの未確認限定結果の検証と候補の一意キー。
- `QSLMSG_INTL`の非UTF-8値の文字コードは常に一意とは限らないため、判定が曖昧な値があれば内容を確認する。
- 候補JSON v1からの移行、入力名やレコード順変更に耐えるInbox一意キー、人による承認状態の永続化。
- SWLのサンプルが増えたときの判定条件の見直し（現在は当方の送信行とメッセージ欄の一致だけ）。
- レビュー済みJSONの具体的な保存方式と保存期間。

2026-11-16の通常権限コマンドでは`.local`名を解決できなかったが、SSHを昇格実行すると両ホストへ接続でき、限定したパス情報とログサンプルを読み取り確認した。未確認の形式差は推測で確定しない。

## 参照

- [eQSL.cc Logger Interface Info](https://www.eqsl.cc/qslcard/Programming.cfm)
- [eQSL.cc Inbox Download仕様](https://www.eqsl.cc/qslcard/DownloadInBox.txt)
- [eQSL.cc ADIF Content Specs](https://www.eqsl.cc/qslcard/ADIFContentSpecs.cfm)
- [eQSL.cc FAQ：自動一致とConfirm/Rejectボタン](https://www.eqsl.cc/qslcard/FAQDisplay.cfm?Topic=1004)
- [Playwright Python](https://playwright.dev/python/docs/intro)
- [Playwright Python：永続ブラウザプロファイル](https://playwright.dev/python/docs/api/class-browsertype#browser-type-launch-persistent-context)
- [eQSL.ccサービスプロトコルの調査メモ](docs/reference/eqsl-service-protocol.md)
- [ALL.TXT系の書式比較](docs/reference/ALL_TXT_COMPARISON.md)
