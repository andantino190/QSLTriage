# QSL Triage

eQSL.cc の未確認Inboxを取得し、WSJT-X/JTDXの記録と照合して、人が確認する候補を作るコマンドラインツールです。

> **English summary**: QSL Triage downloads unconfirmed eQSL.cc Inbox items, matches them with your WSJT-X/JTDX logs (`wsjtx_log.adi` and `ALL.TXT`), and lets you review the results in a plain local HTML page. Approved matches are exported as ADIF records copied byte for byte from `wsjtx_log.adi`, so you can register QSOs that never reached your logging software. Nothing is sent to eQSL.cc without your review. Documentation is in Japanese. MIT License.

このリポジトリは、AIエージェントと一緒に小さなツールを作り始めた事例でもあります。仕様が途中で揺れたことや、実データに合わせて方針を直していった経緯も、[DECISIONS.md](DECISIONS.md)とGitの履歴にそのまま残しています。AIと作業するときの約束ごとは[AGENTS.md](AGENTS.md)にあります。

## ご注意

- 本ツールはeQSL.ccとは関係のない個人のツールです。eQSL.ccの利用規約は利用者が守ってください。取得は必要なときだけ行い、サーバーに負荷をかけないでください。
- ログファイルは読み取り専用で扱いますが、無保証です（[LICENSE](LICENSE)）。判定は候補であり、ConfirmやRejectを決めるのは利用者です。

## 現在の状態

2026-12-05時点で`fetch`、ADIFおよび対応するALL.TXT系を検索する`check`、check結果を人が確認するレビュー画面（`review/review.html`）を実装しています。`check`は候補JSONを作成し、レビュー画面で確認・保存すると、レビュー済みJSONと登録用ADIFができます。通信記録は根拠として表示します。ADIFがなく交換にRR73/RRRがある候補は`REGISTER_LOG`（登録を促す）の`HOLD`、痕跡がなければ`REJECT`で、通信記録だけで`ACCEPT`にはしません。`apply`は未実装で、入口だけ用意し、実行すると`Unimplemented`と表示します。

外部サービスへの反映は候補を人が確認した後に限ります。ログファイルは読み取り専用で扱い、eQSLへのQSOアップロードや自動確認は行いません。

## インストール

Pythonのバージョンと依存関係は[uv](https://docs.astral.sh/uv/)で管理します。uvを入れれば、必要なPythonも自動で用意されます。

1. uvをインストールする（macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`。Windowsなどは[uvの説明](https://docs.astral.sh/uv/getting-started/installation/)を参照）
2. このリポジトリを取得する（`git clone`またはZIPダウンロード）
3. フォルダに移動して依存関係を入れる

```sh
uv sync
uv run qsltriage --help
```

4. `config.yaml.example`を`config.yaml`にコピーし、ログのある場所に合わせて書き換える（下の[`check`](#check-初版)を参照）

## 開発環境

テストはpytest、lintとformatはRuffを使います。

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check src/qsltriage tests
```

## 想定する使い方

`fetch`を実行するとパスワードの入力を非表示で求めます。ユーザー名は位置引数、QTHプロフィールと受信開始日は任意のオプションです。

```text
uv run qsltriage fetch JA1TEST
uv run qsltriage fetch JA1TEST --qth-nickname Home --received-since 20261101
uv run qsltriage fetch JA1TEST --output-dir output
```

`--received-since`は`YYYYMMDD`形式です。成功すると`output/`（または指定した出力先）に、タイムスタンプ付きの`.adi`と`.csv`を新規作成します。既存ファイルは上書きしません。ADIFは取得したバイト列をそのまま保存し、CSVはUTF-8 BOM付きです。対象がない場合は成功扱いで、ファイルは作成しません。

パスワードは設定ファイル、引数、環境変数、ログへ保存しません。eQSLの認証POSTはリダイレクトを追わず、ADIFダウンロード先はeQSLの許可されたパスに限定します。実サービスからの取得は確認済みですが、未確認限定の絞り込み結果は別途確認が必要です。取得データ、設定形式、照合規則の詳細は[仕様書](SPEC.md)を参照してください。

CSVの`RST_RCVD`は元ADIFが空なら空のままです。`STATION_CALLSIGN`はADIFヘッダーの`Received eQSLs for`に続くUserNameのみを使い、後続のQTH nicknameは含めません。`QSLMSG_INTL`は元ADIFを変更せず、値を厳密なUTF-8として読み、失敗した場合はShift_JISで読み直してCSVへ出力します。どちらでも読めない値はUTF-8置換文字を使って警告し、置換文字や非表示文字を含む値も警告します。両方の文字コードとして読める場合はUTF-8を優先しますが、バイト列だけで文字コードを一意に判定できるわけではありません。

## `check` 初版

[`config.yaml.example`](config.yaml.example)は設定形式を示すテンプレートで、記載されたホスト名・ユーザー名・パスは実在の接続先ではありません。`cp config.yaml.example config.yaml`で実行用設定を作り、すべての`host`と`path`を自分の環境に合わせて書き換えてください。`host`には`~/.ssh/config`に登録済みのSSH alias、リモートの`path`にはそのホスト上の絶対パスを指定します。使わない保存先の項目は削除してください。設定した保存先のどれかを確認・読み込みできない場合は、部分結果を出さず終了します。

`log_sources`はディレクトリまたは`wsjtx_log.adi`そのものを指定でき、一度の`check`ですべての設定項目を順に調べます。ディレクトリ指定では`wsjtx_log.adi`、`ALL.TXT`、`YYYYMM_ALL.TXT`、`YYYY-MM-ALL.TXT`を探索し、シンボリックリンクは追跡しません。

設定はPyYAMLの`safe_load`で読み、型とキーを検証します。ログは読み取り専用で、対象ADIF/通信記録ファイルのシンボリックリンクは追跡しません。通信記録は確認済みのWSJT-X/JTDX行形式だけを抽出し、未知のヘッダー・状態行は無視、解析対象らしい不正行は警告して後続行を処理します。

```text
uv run qsltriage check output/eqsl-inbox-example.adi --config config.yaml --output-dir output
```

各実行で`check-<入力名>-<UTC時刻>.json`を新規作成し、設定されたすべての保存先からADIFと対応する通信記録を読みます。ADIFから相手局・UTC時刻・当方局・Mode/Submode・Bandが一意に一致する元レコードを取り出せた場合は、その本文を変えずにJSONへ入れます（ADIFファイルはレビュー画面で作ります）。複数一致と情報不足は`HOLD`、SWLは報告時刻の当方の送信相手かCQがメッセージ欄にあれば返信文付きの`ACCEPT`、当方コールサイン違い・Mode/Band差は`REJECT`、相手局suffix違いは`OUTBOX_FIX`の`HOLD`にします。通信記録は当方・相手局のコールサイン（ベースコール一致を含む）とUTC時刻±設定許容差で関連行を検索し、方向・時刻・モード等・行番号・原文をJSON根拠へ記録します。ADIF一致がない場合は、交換にRR73/RRRがあれば登録を促す`HOLD`、当方が呼んだだけで応答がなければ`REJECT`、応答を含む交換が途中までなら`HOLD`、当方との交換の行が1行もなければ`REJECT`（その時刻を含む通信記録がなければ`HOLD`）です。判定表は[SPEC_RR73_SUFFIX.md](SPEC_RR73_SUFFIX.md)を参照してください。壊れた行は警告して後続行の解析を続けます。暫定判断と未検証事項は[仕様書](SPEC.md)と[決定ログ](DECISIONS.md)を参照してください。

## レビュー画面

`review/review.html`をブラウザ（Chrome、Edge、Safari、Firefoxなど）で開き、「ファイルを選択」でcheckが出力した`output/check-*.json`を選びます。インストールや通信は不要です。

1. 各行で、eQSLの入力内容、checkの判定・理由・証跡（「証跡」を開くと表示。◎は自局と相手局の交換、★はその中のRR73/RRR）を確認します。黄色の行はSWLレポートで、返信文をコピーできます。
2. 必要なら判定（ACCEPT/REJECT/HOLD）を変え、メモを書きます。
3. 登録用ADIFの「出力する」は、ログに元のレコードがあるACCEPTの行だけに付いていて、最初はチェック済みです。登録しない行はチェックを外します。
4. すべての行の「確認済み」にチェックすると、「レビュー済みとして保存」を押せます。押すと、ブラウザのダウンロード先に`<元の名前>-reviewd.json`と`<元の名前>-reviewd.adi`（出力する行がある場合）が保存されます。ブラウザが複数ファイルのダウンロードの許可を求めたら許可してください。

`-reviewd.adi`は`wsjtx_log.adi`のレコードをそのまま並べたヘッダーなしのADIFで、ログ管理ソフトに取り込めます。ADIFがなくALL.TXTだけで交信が分かる候補のADIF作成は、人が行います。保存したファイルの保管や削除は利用者が管理してください。画面の処理は`review/review.js`にあり、`node --test tests/review.test.cjs`（`uv run pytest`からも実行）でテストできます。

## ライセンス

[MIT License](LICENSE)。自由に使用・改変・再配布できます。再配布するときは著作権表示とライセンス文を残してください。`docs/reference/`の資料は、GPLのソフトウェアのソースを読んで書式を文章でまとめたもので、ソースコードは含みません。

## 設計資料

- [AGENTS.md](AGENTS.md): エージェントの作業ルール
- [SPEC.md](SPEC.md): 要件、処理フロー、データの扱い、未決事項
- [DECISIONS.md](DECISIONS.md): 技術選定と代替案
- [HANDOFF.md](HANDOFF.md): 次の作業担当者向けの引き継ぎ
- [参考資料](docs/reference/): eQSL.ccの通信とALL.TXT系書式の調査メモ
- 初期の依頼メモと設計書: 削除済み。`git show archive/kickoff-20261205:kickoff/<ファイル名>`で過去の版を参照できる
