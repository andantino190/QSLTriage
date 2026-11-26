# eQSL Inbox照合・候補作成ツール — 概要と実装方針

## 目的と背景

FT8などのデジタルモードでは、通信エラーなどでWSJT-X/JTDXのログにQSOが残らないことがある。また、相手局が`/P`や`/1`などの運用サフィックスを付けてeQSLを発行するかどうかは局ごとに異なる。このため、eQSL.ccのInboxに未確認のeQSLが残りやすい。SWLレポートが届く場合もある。

本ツールは、主にWSJT-X/JTDXのADIFログと`ALL.TXT`系の通信記録を照合し、次の成果物を作る。

- 手元のログにあるQSOをログ管理アプリへ登録するためのADIF
- eQSL上のReject候補と理由・根拠
- eQSL Outboxの修正候補

デジタルモード以外のQSOは、通常使用しているログ管理ソフトで検索する運用を前提とし、本ツールの主対象にはしない。生成したQSO ADIFのログ管理アプリへの取り込みとeQSLへの登録は、既存の通常業務フローで行う。本ツールからeQSLへQSOをアップロードしたり、利用者の承認なしにconfirmしたりはしない。

## 基本方針

- Pythonで実装し、ファイル検索・照合・ADIF生成・ブラウザ操作をまとめる。
- `m1p.local`と`w541u.local`へは公開鍵認証SSHで接続する。現在のシェルから接続可能な状態を前提にする。
- eQSL.ccの公式Inbox取得インターフェースで未確認分を取得する。
- まず指定された`wsjtx_log.adi`を調べ、一致しない場合に通信記録を検索する。
- UTCを基準に、初期設定の日時許容差は前後10分とする。
- 当方コールサインは該当QSOのADIFにある`station_callsign`を正とする。
- QSO成立と不成立根拠を分類し、判定理由と根拠を候補ファイルに残す。
- RejectとSWLのConfirmは、人が候補を確認・承認した後、PlaywrightでeQSL.ccの画面から1件ずつ実行する。
- 元ログは読み取り専用とし、成果物を入力ファイルに上書きしない。

## 処理フロー

```mermaid
flowchart TD
  A[eQSLの未確認Inboxを取得] --> S{SWLレポートか}
  S -->|はい| S1[時刻±10分のADIF QSOを検索]
  S1 --> S2{モード一致 かつ<br/>通信記録の相手局一致か}
  S2 -->|はい| S3[Confirm候補を作成<br/>action_type=CONFIRM_SWL]
  S2 -->|通信記録なし| J[Reject候補：記録なし]
  S2 -->|その他・曖昧| S4[保留・後日判定]
  S -->|いいえ| B[Mac/Linux上の指定WSJT-X/JTDXログを検索]
  B -->|ADIFにQSOあり| C[登録漏れとしてアプリ登録用ADIFを作成]
  B -->|ADIFに直接一致なし| D[コールサイン・時刻を考慮して照合]
  D -->|相手局サフィックス違い<br/>当方station_callsign一致| E[Outbox修正候補を記録]
  D -->|当方コールサイン違い| F[Reject候補：別コールサインで発行済み]
  D -->|一致なし| G[ALL.TXT系通信記録を検索]
  G -->|RR73またはRRR送受信 または レポート交換確認| H[QSO成立としてADIFレコード作成]
  G -->|相手信号は受信、QSO成立条件なし| I[Reject候補：QSO不成立<br/>受信信号の根拠を記録]
  G -->|該当通信記録なし| J
  C --> K[ログ管理アプリの通常業務フロー]
  H --> K
  E --> L[候補ファイルを人が確認]
  F --> L
  I --> L
  J --> L
  S3 --> L
  L -->|承認済みReject| M[PlaywrightでeQSL画面からReject（計画中）]
  L -->|承認済みConfirm| P[PlaywrightでeQSL画面からConfirm（計画中）]
  L -->|Outbox修正| N[通常のeQSL画面で修正（計画中）]
  M --> O[処理結果を確認・記録（計画中）]
  P --> O
```

SWLレポートは通常QSOの判定と分ける。時刻±10分のADIF QSOがあり、モードが一致し、通信記録上の相手局（メッセージ欄に相手局が含まれているはず）も一致する場合はConfirm候補にする。通信記録がない場合は「記録なし」のReject候補にする。それ以外の条件は保留し、後日判定ルールを詰める。

## 調査対象

### フォルダ

次のフォルダを設定可能な入力元として登録する。パスはローカルのパスまたは、外部ホストのパスである。外部ホストの場合、公開鍵認証SSHで接続し、ADIFとテキストログを読み取り専用で参照する。シェルからSSH接続できる既存設定を利用する。

| パス |
|---|
| `m1p.local:/Users/shitoh/Library/Application Support/WSJTX/` |
| `m1p.local:/Users/shitoh/Li/Users/shitoh/Library/Application Support/WS/` |
| `m1p.local:/Users/shitoh/Library/Application Support/JTDX/` |
| `m1p.local:/Users/shitoh/Library/Application Support/JTDX - akigase/` |
| `m1p.local:/Users/shitoh/Library/Application Support/JTDX - kabasaka/` |
| `m1p.local:/Users/shitoh/Library/Application Support/JTDX - kawagoe/` |
| `w541u.local:/home/shitoh/.local/share/JTDX` |
| `w541u.local: `/home/shitoh/.local/share/WSJT-X` |
 | `/Users/shitoh/Library/Application Support/JTDX`|

### 対象ファイル

- ADIF：`wsjtx_log.adi`のみ。シンボリックリンクの場合は除外し、リンク先を追跡しない。
- 通信記録：`ALL.TXT`および`YYYYMM_ALL.TXT`形式のファイル。
- 上記以外のファイル名・形式は、設定で追加するまでは調査対象にしない。

## 判定ロジック

### 1. Inbox項目の取り込み

公式の`DownloadInBox`仕様に従い、`UnconfirmedOnly`で未確認分、`Archive=0`で現在のInboxを取得する。取得結果はInbox上の受信記録として扱い、手元のQSOログと混同しない。

`APP_EQSL_SWL=Y`等でSWLレポートを識別する。SWL項目は通常のQSO判定から分離して確認対象にする。

### 2. ADIF照合

対象ADIF内のコールサインとUTC時刻を使い、前後10分以内の候補を検索する。`station_callsign`は当方がそのQSOで実際に名乗ったコールサインとして扱う。運用サフィックスは照合用に比較できるが、元データと判定根拠には完全なコールサインを保持する。

| 条件 | 判定・出力 |
|---|---|
| 相手コールサインが完全一致し、時刻が一致し、モードも一致 | 手元ADIFに記録あり。該当する元ADIFレコードを変更せずアプリ登録用ADIFに出力 |
| 相手コールサインが完全一致し時刻も一致するが、モードが違う | Reject候補。理由は「モード違い」。手元ADIFのモードを正とする |
| 相手局コールサインの`/P`等の有無だけが異なり、当方コールサインが`station_callsign`と一致 | Rejectではなく、Outbox修正候補として同じ候補ファイルに記録 |
| 当方コールサインの`/P`等が`station_callsign`と異なる | Reject候補。理由は「当方の別コールサインで発行済み」 |
| 上記に一致しない | 通信記録テキストの調査へ進む |

比較ではサフィックス違いを検出するためのベースコール比較を行うが、コールサインを単純に削って一致扱いにはしない。候補にはInbox側とADIF側の両方の値を残す。

### 3. 通信記録テキストとの照合

ADIFに該当QSOがない場合、Inbox項目の相手局コールサイン、当方`station_callsign`、日時を使って対象時間帯の`ALL.TXT`／`YYYYMM_ALL.TXT`を検索する。コールサインの扱いはADIF照合と同じルールにする。

| 通信記録で確認できた内容 | 判定・出力 |
|---|---|
| 当方がRR73を送信、または相手からRR73を受信 | QSO成立。該当するQSOがWSJT-X/JTDX ADIFにないため、通信記録から得られる値でADIFレコードを作成 |
| 相手のシグナルレポートを受信し、当方がシグナルレポートを送信したことを確認 | QSO成立。通信記録から得られる値でADIFレコードを作成 |
| 対象時刻前後に相手局の信号は受信したが、上記の成立条件を確認できない | Reject候補。理由は「QSO不成立」。受信した相手信号の記録・時刻を根拠として添付 |
| 該当する通信記録が見つからない | Reject候補。理由は「ログに記録なし」 |

テキストログのメッセージ表記や、相手局からの信号と判定する条件はWSJT-X/JTDXの実データを見て実装する。候補には元ファイル名、行番号または該当行、関連時刻を記録する。

## 出力

### アプリ登録用ADIF

- 対象：手元ADIFでQSOが確認できた登録漏れ、および通信記録からQSO成立を確認できた項目。
- 手元ADIFで見つかったQSOは、`wsjtx_log.adi`内の元レコード（行）をそのまま出力する。フィールドの再構成や正規化はしない。
- ログ管理アプリへの取り込みに使用する。eQSLへのアップロードは通常業務フローで行う。
- 通信記録から作る場合、QSO日付・開始時刻・相手コールサイン・当方`station_callsign`・バンド・モード・サブモード、シグナルレポートなど、確認できた値をADIFレコードとして生成する。この際、入力ファイルのRSTではなく通信記録で交換したシグナルを生成する
- 必須値が不足するレコードは自動生成せず、要確認として報告する。

### 候補ファイル

Reject候補、SWL Confirm候補、Outbox修正候補は同じCSV等に記録し、`action_type`で区別する。最低限、次の項目を含める。

- Inbox項目の一意キー、相手局コールサイン、当方コールサイン、日時、バンド、モード
- アクションと判定理由（例：`REJECT` + `MODE_MISMATCH`、`REJECT` + `MY_CALLSIGN_MISMATCH`、`REJECT` + `QSO_INCOMPLETE`、`REJECT` + `NO_LOG_RECORD`、`CONFIRM_SWL`、`OUTBOX_FIX`、`REVIEW_LATER`）
- 根拠のファイル名・場所・該当行（対象時刻の2分前後程度）
- ADIFレコード情報（通信記録からAFIFレコードを生成した場合）
- 人による確認・承認状態、Playwright操作後の結果（空欄）

候補ファイルのファイル形式はJSON形式にしたい。プログラムから読み 書きしやすく、人間が読めても直接触りたくはなくなる形式が好ましい。JSONファイル処理部分の仕様変更の可能性を考慮し、バージョン情報等を含めること。


## Confirm／Rejectのブラウザ操作（計画中）

- Python版Playwrightで、専用の永続ブラウザプロファイルを使用する。
- 初回ログインは利用者がブラウザ上で行い、アカウントパスワードをソースコードや処理ログに保存しない。
- 初期版はConfirm候補・Reject候補の確認と承認を必須にする。`NO_LOG_RECORD`も判定方針に従ってReject候補にするが、候補一覧で理由を明示し、無人でRejectしない。
- 操作直前に画面行をコールサイン・時刻・バンド・モードで再特定し、一意に一致しない場合は停止する。
- Confirm／Rejectは候補の`action_type`に従って一件ずつ行い、Inbox上の状態変化を確認して記録する。並列操作や固定座標クリックはしない。
- eQSL.ccの公開連携仕様には受信QSLのConfirm／Reject用APIが記載されていないため、画面操作を使う。画面変更や想定外の確認ダイアログがあれば、安全側で停止する。
- Outbox修正候補は候補ファイルに記録する。初期版ではOutboxの自動修正は行わない。

## 推奨する構成（案）

```text
eqsl_review/
  config.toml             # 入力ホスト・フォルダ、時刻許容差等
  src/
    inbox.py               # eQSL未確認Inbox取得
    sources.py             # SSH公開鍵認証によるリモート読み取り元の列挙
    adif.py                 # wsjtx_log.adi読込・検証・出力
    alltxt.py               # ALL.TXT系の検索・メッセージ解析
    match.py                # コールサイン・日時・モード照合と判定
    report.py               # ADIFと候補ファイルの生成
    inbox_ui.py             # Playwrightで承認済みConfirm／Rejectを操作
  state/                    # 重複処理防止の状態DB、ブラウザプロファイル
  output/
    import_*.adi            # ログ管理アプリ取り込み用
    candidates_*.csv        # Reject、Outbox修正、SWL確認候補
```
ソースファイル構成については、実装中により保守性の良い形に変えていって良い。ただし、テストコードも追従させること。
必要であれば、初期版ではSQLite等にInbox項目の処理状態を保存し、同じ項目を繰り返し処理したり、Reject済み項目を再操作したりしないようにする。
指定されたパスから取得したファイルは読み取り専用とする。

### 運用コマンドのイメージ

1. `fetch`：未確認Inboxを取得する。（現在実装済み）
2. `check`：指定ADIFと通信記録を検索し、登録用ADIFと候補ファイルを作る。
3. `review`：これは人間の作業とするが、作業支援のため、候補ファイルを読み、閲覧、承認欄を入力し、それを反映した状態で書き換えることを支援するためのHTML (CSS,JavaScript含むを)ファイルを用意するものとする
4. `apply`：（計画中）明示的に承認したConfirm／Reject項目だけPlaywrightで処理する。

取得・解析・Rejectを一括実行せず、各段階を分離して再実行・確認できるようにする。

## 実装順
1. 設定ファイル作成(パス指定はローカル、リモート両方ありうる)
1. ローカルパスの場合は直接、またはリモートの場合はSSH公開鍵認証で各ホストに接続し、設定したフォルダとファイルを読み取れるようにする。シンボリックリンク除外も実装する。
2. `wsjtx_log.adi`の照合、10分許容、モード差、コールサインサフィックス判定、元ADIFレコードのコピー、候補出力を実装する。
3. WSJT-X/JTDXの`ALL.TXT`形式を解析し、通常QSOのRR73またはRRR・レポート交換・信号受信判定を実装する。
4. SWLについて時刻・モード・通信相手の一致によるConfirm候補と、通信記録なしのReject候補を実装する。その他のSWL条件は保留する。
5. （計画中）アプリ登録用ADIFを作り、ログ管理アプリで取り込める形式を確認する。
6. （計画中）PlaywrightでInbox項目を特定するところまで実装する。
7. （計画中）承認済みConfirm／Rejectの一件ずつの実行、結果確認、履歴記録を追加する。

## 実装前に確認する点

- SSH接続で利用するユーザー名・鍵の選択が、既存のシェル設定で意図したホストに解決されること。
- 時折開発環境からHOST名の解決ができないことがあるが、これはIDEの再起動で解決できる可能性が高いため、一旦作業を中断し、ユーザーに再起動させたのち再度検証する）
- 実際のWSJT-X/JTDX `ALL.TXT`サンプルと、使用バージョンごとの書式差。（現在調査できている分は参照理療にあるが、実データを捜査してパースが中断してしまうことがないようにすること）
- デジタルモードのレポート交換を判定する具体的な行パターン、RR73またはRRR表記のバリエーション。
- 通信記録からADIFに入れるバンド・モード・時刻・レポート等の取得方法。必須値が不明な場合の保留ルール。
- SWLで「時刻・モード・通信相手一致」または「通信記録なし」以外となった場合の判定規則。

## 参照資料
- [ALL_TXT_COMPARISON.md（現在把握できているWSJT-X及び派生版の書式差）](ALL_TXT_COMPARISON.md)

## 以下はfetch機能実装済み、applyは計画中で今回は不要
- [eQSL.cc Logger Interface Info（利用可能な連携機能）](https://www.eqsl.cc/qslcard/Programming.cfm)
- [eQSL.cc Inbox Download仕様](https://www.eqsl.cc/qslcard/DownloadInBox.txt)
- [eQSL.cc ADIF Content Specs](https://www.eqsl.cc/qslcard/ADIFContentSpecs.cfm)
- [eQSL.cc FAQ：自動一致とConfirm/Rejectボタン](https://www.eqsl.cc/qslcard/FAQDisplay.cfm?Topic=1004)
- [Playwright Python](https://playwright.dev/python/docs/intro)
- [Playwright Python：永続ブラウザプロファイル](https://playwright.dev/python/docs/api/class-browsertype#browser-type-launch-persistent-context)
