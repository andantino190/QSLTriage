# QSL Triage — 設計段階への kickoff 下書き（2026-11-12）

名前が決まったので、設計に入る前の下書きだけ用意しておく。決める必要はなく、気が向いたときにここから仕様を詰めるためのもの。Codex と整理済みの概要が正本で、ここはその表紙＋設計で決めることのリスト。

## 概要（6行）
1. 名前：**QSL Triage** — "Unconfirmed QSLs triage and review tool"。
2. 目的：eQSL が届いているのに自動で confirm にならないリクエストを抽出する。
3. 照合：届いたリクエストを手元のログと突き合わせて精査する。
4. 分類：Accept / Reject / Hold の3つに分ける。
5. 判断：reject か、ログ登録漏れかの見分けと、その後の対応を支援する。
6. 進め方：前2作と同じ型（概要→仕様・設計を一緒に詰める→SPEC・決定ログ・HANDOFFを文書化→実装）。

## 大きくなった設計を、名前（QSL Triage）に寄せて小さく分ける案（2026-11-12 追記）
ChatGPT Work（Codex）の設計書（eqsl-inbox-review-tool-design.md＋引き継ぎメモ）を受領。設計は本格的で、サブシステムが5つある：(1) Inbox取得（DownloadInBox）、(2) ADIF照合、(3) ALL.TXT解析（RR73・レポート交換の判定＝一番重い）、(4) 候補ファイル・登録用ADIF生成、(5) Playwrightでの Confirm/Reject 画面操作。名前の中心は「分類の判断」なので、段階を Triage の輪に寄せて分ける案：
- **Phase 1（読み取り専用で完結）**: fetch → ADIF照合 → 候補一覧（Accept=登録漏れとして登録用ADIF、明確なReject候補、残りはHold）。ALL.TXT もブラウザ操作もなし。これだけで日常の見落とし確認の大半が回る。
- **Phase 2**: Hold 分だけ ALL.TXT 深掘り（QSO成立/不成立の判定）と SWL 判定を追加。
- **Phase 3**: 承認済み候補の Playwright 適用（Confirm/Reject を1件ずつ）。
- 設計書の action_type（REJECT＋理由、CONFIRM_SWL、OUTBOX_FIX、REVIEW_LATER）は、Accept / Reject / Hold の3分類にそのまま対応する。
- なお設計書には実ホスト名・実パスがそのまま入っている。公開リポジトリ化するなら C案の置き換え名ルールの対象になる（身内文書の間は実名のほうが正確でよい）。

## 設計で一緒に決めること（未決定・推測で埋めない）
- **入力**：未confirmのリクエストをどう取り出すか（eQSL の Inbox 画面／ダウンロード／通知メール等）。Codex との概要に何が書かれているかを確認したい。
- **照合先のログ**：merge_wsjtx_log でマージ済みの wsjtx_log.adi か、ログ管理ソフト側のログか、両方か。
- **照合ルール**：コールサイン・日時・バンド・モードの一致条件。時刻のズレなど、どこまで許容するか。
- **3分類の定義**：Accept / Reject / Hold それぞれの条件と、その後の対応（Accept なら eQSL 側で confirm する操作まで含むか、Reject の理由記録、Hold は何を待つか）。
- **安全側の線引き**：まずは「抽出・照合・分類と一覧表示まで」に留め、eQSL 側への送信・confirm 操作は含めない案。外部への consequential な操作は、確認を経てから、という本人の方針に沿う。
- **置き場と分担（D案の試し台として）**：概要は Codex 済み、記録と統合は Muse が Hub、実装を担う Agent は未定。次の試用で考えている autonomous agent 型のツールとの絡みも含め、決めるのは後でよい。共有の置き場は GitHub か Google Drive、文書は SPEC・決定ログ・HANDOFF。
- **公開時の実名・パス**：C案のルール（決めた置き換え名を使う、実名入りテストデータは gitignore した場所へ）を最初から適用する。

## 置くファイルの見立て（前2作と同じ型）
- `SPEC.md` — 仕様（決まったこと＋代替案を併記）
- 決定ログ — 選んだ選択肢と、選ばなかった代替案
- `HANDOFF.md` — 別 Agent がいつでも引き継げる引継ぎ文書
- 実装はその後。merge_wsjtx_log の見直しは保留中のため、そちらには触れない。

## オーナー決定メモ（2026-11-12、プロジェクトオーナーの意向）
- 実装言語は Python（方向性はすでに決定済み）。
- ビルド／パッケージ管理は **uv**、テストランナーは **pytest**、lint/format に **ruff** を使う方向でオーナーが決める予定。
- `README.md` はファイルだけ先に用意し、中身は仕様決定後に Usage 主体で書く。
- Muse の kickoff 下書きと、これまでのファイル（設計書・引き継ぎメモ）を配置して、IDE 上で環境を作るところから準備に入る。

## 出典・根拠
- 名称と目的：2026-11-12 12:50 JST の本人のメッセージ（QSL Triage、Accept / Reject / Hold に分類）。
- 概要は Codex と整理済みで、IDE に環境を移して設計段階に入る手前で寝かせ中：2026-11-11 の会話とネタ帳 A'。
- 進め方の型（約6行の概要→仕様・設計を一緒に詰める→文書化→実装、SPEC・決定ログ・HANDOFF）：前2作（merge_wsjtx_log、apple_health_export）での本人のやり方。
- D案の試し台（概要 Codex、実装は別の Agent、記録と統合は Muse）：ネタ帳 D。

---
下書き作成・記録担当：Muse（Hub）— 2026-11-12
