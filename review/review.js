// QSL Triage レビュー画面の処理。
// review.html から読み込まれる。外部ライブラリは使わない。
// 前半の関数は画面に依存しないので、Node.js でもテストできる（tests/review.test.mjs）。

"use strict";

// この画面が読み込める check 結果の版。check.py の SCHEMA_VERSION と合わせる。
const SCHEMA_VERSION = 2;
const CLASSIFICATIONS = ["ACCEPT", "REJECT", "HOLD"];
const REVIEWED_SUFFIX = "-reviewd";

// 保存するファイル名を作る。例: check-a.json -> check-a-reviewd.json / .adi
// すでに -reviewd が付いたファイルを読み直した場合は、二重に付けない。
function reviewedFileName(inputName, extension) {
  let stem = inputName.replace(/\.json$/i, "");
  if (stem.endsWith(REVIEWED_SUFFIX)) {
    stem = stem.slice(0, -REVIEWED_SUFFIX.length);
  }
  return stem + REVIEWED_SUFFIX + extension;
}

// 読み込んだ JSON が check の結果として扱えるか確かめる。問題があれば説明文を返す。
function validateCheckResult(data) {
  if (data === null || typeof data !== "object") {
    return "JSON の形式が違います。";
  }
  if (data.schema_version !== SCHEMA_VERSION) {
    return `この画面は schema_version ${SCHEMA_VERSION} の check 結果を読み込みます` +
      `（読み込んだファイルは ${data.schema_version}）。check をやり直してください。`;
  }
  if (!Array.isArray(data.candidates)) {
    return "candidates がありません。";
  }
  for (const candidate of data.candidates) {
    if (!candidate.review || !CLASSIFICATIONS.includes(candidate.review.classification)) {
      return "review 欄が壊れている候補があります。";
    }
  }
  return null;
}

function isSwl(candidate) {
  return String(candidate.inbox.APP_EQSL_SWL || "").toUpperCase() === "Y";
}

// 登録用 ADIF に出せるのは、元の ADIF レコードがあり、人の判定が ACCEPT の候補だけ。
function canExportAdif(candidate) {
  return Boolean(candidate.adif_record) && candidate.review.classification === "ACCEPT";
}

function allReviewed(candidates) {
  return candidates.every((candidate) => candidate.review.reviewed === true);
}

function decodeBase64(text) {
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

// 登録用 ADIF を作る。wsjtx_log.adi のレコードを1バイトも変えずに、1件1行で並べる。
// ヘッダーは付けない（ヘッダーなしで登録できることを確認済み）。
function buildAdif(candidates) {
  const parts = [];
  for (const candidate of candidates) {
    if (candidate.review.export_adif && canExportAdif(candidate)) {
      parts.push(decodeBase64(candidate.adif_record.base64));
      parts.push(new Uint8Array([0x0a])); // 改行
    }
  }
  const total = parts.reduce((sum, part) => sum + part.length, 0);
  const result = new Uint8Array(total);
  let offset = 0;
  for (const part of parts) {
    result.set(part, offset);
    offset += part.length;
  }
  return result;
}

// 保存用の JSON を作る。元のデータは変えずにコピーする。
function prepareReviewed(data, now) {
  const copy = JSON.parse(JSON.stringify(data));
  copy.reviewed_at = now.toISOString().replace(/\.\d{3}Z$/, "Z");
  for (const candidate of copy.candidates) {
    if (!canExportAdif(candidate)) {
      candidate.review.export_adif = false;
    }
  }
  return copy;
}

// 証跡を人が読む行に直す。
function evidenceLines(candidate) {
  const lines = [];
  for (const item of candidate.evidence || []) {
    if (item.type === "ADIF") {
      const fields = Object.entries(item.fields || {})
        .map(([name, value]) => `${name}=${value}`)
        .join(" ");
      lines.push(`[ADIF] ${item.file} #${item.record_number}: ${fields}`);
    } else if (item.type === "COMMUNICATION_LOG") {
      // ◎ = 自局と相手局の交換の行、★ = その中の RR73/RRR の行
      const mark = item.rr73 ? "★" : item.exchange ? "◎" : "　";
      lines.push(`${mark} ${item.file}:${item.line_number}  ${item.raw_line}`);
    }
  }
  return lines;
}

function inboxText(candidate) {
  const inbox = candidate.inbox;
  const mode = inbox.SUBMODE ? `${inbox.MODE}/${inbox.SUBMODE}` : inbox.MODE;
  return [
    `相手局: ${inbox.CALL}`,
    `自局: ${inbox.STATION_CALLSIGN}`,
    `日時(UTC): ${inbox.QSO_DATE} ${inbox.TIME_ON}`,
    `Band: ${inbox.BAND}  Mode: ${mode}`,
    `メッセージ: ${inbox.QSLMSG_INTL || inbox.QSLMSG || ""}`,
  ].join("\n");
}

if (typeof module !== "undefined") {
  module.exports = {
    SCHEMA_VERSION,
    reviewedFileName,
    validateCheckResult,
    isSwl,
    canExportAdif,
    allReviewed,
    buildAdif,
    prepareReviewed,
    evidenceLines,
    inboxText,
  };
}

// ---- ここから下は画面の処理（ブラウザでだけ動く） ----

if (typeof document !== "undefined") {
  let loaded = null; // { name, data }

  const $ = (id) => document.getElementById(id);

  function element(tag, attributes = {}, text = "") {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) {
      node.setAttribute(name, value);
    }
    if (text) {
      node.textContent = text;
    }
    return node;
  }

  function copyButton(getText) {
    const button = element("button", { type: "button" }, "コピー");
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(getText());
        button.textContent = "コピーしました";
      } catch {
        button.textContent = "コピーできません（選択してコピーしてください）";
      }
      setTimeout(() => (button.textContent = "コピー"), 1500);
    });
    return button;
  }

  function updateStatus() {
    const candidates = loaded.data.candidates;
    const done = candidates.filter((c) => c.review.reviewed).length;
    const adif = candidates.filter((c) => c.review.export_adif && canExportAdif(c)).length;
    $("status").textContent =
      `確認済み ${done} / ${candidates.length} 件、登録用ADIFに出力 ${adif} 件`;
    const ready = allReviewed(candidates);
    $("save").disabled = !ready;
    $("save-note").textContent = ready
      ? ""
      : `すべての行の「確認済み」にチェックすると保存できます（残り ${candidates.length - done} 件）。`;
  }

  function applyFilter() {
    const onlyOpen = $("only-open").checked;
    for (const row of document.querySelectorAll("#rows tr")) {
      const candidate = loaded.data.candidates[Number(row.dataset.index)];
      row.hidden = onlyOpen && candidate.review.reviewed;
    }
  }

  function renderRow(candidate, index) {
    const row = element("tr", { "data-index": String(index) });
    if (isSwl(candidate)) {
      row.className = "swl";
    }

    row.append(element("td", {}, String(index + 1)));

    // 入力内容（表示のみ。選択してコピーできる）
    const inboxCell = element("td");
    const inboxPre = element("pre", { class: "copyable" }, inboxText(candidate));
    inboxCell.append(inboxPre, copyButton(() => inboxText(candidate)));
    row.append(inboxCell);

    // check の判定・理由・証跡（表示のみ）
    const checkCell = element("td");
    checkCell.append(
      element("div", { class: "verdict" }, `${candidate.classification}（${candidate.proposed_action}）`),
      element("div", { class: "code" }, candidate.reason_code),
      element("div", {}, candidate.reason),
    );
    if (candidate.notes && candidate.notes.length) {
      checkCell.append(element("div", { class: "code" }, candidate.notes.join(", ")));
    }
    const lines = evidenceLines(candidate);
    const details = element("details");
    details.append(element("summary", {}, `証跡 ${lines.length} 件`));
    details.append(element("pre", { class: "copyable" }, lines.join("\n") || "（なし）"));
    if (candidate.adif_record) {
      details.append(element("div", {}, "登録用ADIFに出力するレコード:"));
      details.append(element("pre", { class: "copyable" }, candidate.adif_record.text));
    }
    checkCell.append(details);
    if (candidate.swl_message) {
      const swl = element("div", { class: "swl-message" });
      swl.append(element("div", {}, "SWLへの返信文:"));
      swl.append(element("pre", { class: "copyable" }, candidate.swl_message));
      swl.append(copyButton(() => candidate.swl_message));
      checkCell.append(swl);
    }
    row.append(checkCell);

    // 人の判定
    const judgeCell = element("td");
    const select = element("select", { "aria-label": "判定" });
    for (const value of CLASSIFICATIONS) {
      const option = element("option", { value }, value);
      option.selected = candidate.review.classification === value;
      select.append(option);
    }
    const changed = element("div", { class: "changed" });
    judgeCell.append(select, changed);
    row.append(judgeCell);

    // 登録用ADIF に出すか
    const adifCell = element("td");
    const adifLabel = element("label");
    const adifBox = element("input", { type: "checkbox" });
    adifLabel.append(adifBox, " 出力する");
    adifCell.append(adifLabel);
    row.append(adifCell);

    // メモ
    const memoCell = element("td");
    const memo = element("textarea", { rows: "3", "aria-label": "メモ" });
    memo.value = candidate.review.memo || "";
    memo.addEventListener("input", () => (candidate.review.memo = memo.value));
    memoCell.append(memo);
    row.append(memoCell);

    // 確認済み
    const doneCell = element("td");
    const doneLabel = element("label");
    const doneBox = element("input", { type: "checkbox" });
    doneBox.checked = candidate.review.reviewed === true;
    doneLabel.append(doneBox, " 確認済み");
    doneCell.append(doneLabel);
    row.append(doneCell);

    function refreshAdif() {
      const allowed = canExportAdif(candidate);
      adifBox.disabled = !allowed;
      adifBox.checked = allowed && candidate.review.export_adif === true;
      adifLabel.title = allowed ? "" : "元のADIFレコードがあり、判定がACCEPTの候補だけ出力できます";
      changed.textContent =
        candidate.review.classification !== candidate.classification ? "check から変更" : "";
    }
    select.addEventListener("change", () => {
      candidate.review.classification = select.value;
      // ACCEPT に戻したときは、出力する状態に戻す
      candidate.review.export_adif = canExportAdif(candidate);
      refreshAdif();
      updateStatus();
    });
    adifBox.addEventListener("change", () => {
      candidate.review.export_adif = adifBox.checked;
      updateStatus();
    });
    doneBox.addEventListener("change", () => {
      candidate.review.reviewed = doneBox.checked;
      updateStatus();
      applyFilter();
    });
    refreshAdif();
    return row;
  }

  function render() {
    const { name, data } = loaded;
    $("file-info").textContent =
      `${name}（入力: ${data.input_file}、check 実行: ${data.generated_at}` +
      (data.reviewed_at ? `、前回の保存: ${data.reviewed_at}` : "") + "）";
    const warnings = $("warnings");
    warnings.replaceChildren();
    if (data.warnings && data.warnings.length) {
      const details = element("details");
      details.append(element("summary", {}, `check の警告 ${data.warnings.length} 件`));
      details.append(element("pre", {}, data.warnings.join("\n")));
      warnings.append(details);
    }
    const rows = $("rows");
    rows.replaceChildren(...data.candidates.map(renderRow));
    $("workspace").hidden = false;
    updateStatus();
    applyFilter();
  }

  function download(name, content, type) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = element("a", { href: url, download: name });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  $("file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) {
      return;
    }
    let data;
    try {
      data = JSON.parse(await file.text());
    } catch {
      alert("JSON として読み込めませんでした。");
      return;
    }
    const problem = validateCheckResult(data);
    if (problem) {
      alert(problem);
      return;
    }
    loaded = { name: file.name, data };
    render();
  });

  $("only-open").addEventListener("change", applyFilter);

  $("save").addEventListener("click", () => {
    const reviewed = prepareReviewed(loaded.data, new Date());
    const jsonName = reviewedFileName(loaded.name, ".json");
    download(jsonName, JSON.stringify(reviewed, null, 2) + "\n", "application/json");
    const adif = buildAdif(reviewed.candidates);
    const saved = [jsonName];
    if (adif.length) {
      const adifName = reviewedFileName(loaded.name, ".adi");
      // 2つ目のダウンロードは少し間を空ける（ブラウザに止められにくくするため）
      setTimeout(() => download(adifName, adif, "application/octet-stream"), 500);
      saved.push(adifName);
    }
    $("save-note").textContent =
      `保存しました: ${saved.join("、")}（ブラウザのダウンロード先フォルダ）` +
      (adif.length ? "" : "。登録用ADIFに出力する候補はありませんでした。");
  });
}
