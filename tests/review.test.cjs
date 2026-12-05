// review/review.js の画面に依存しない処理のテスト。
// 実行: node --test tests/review.test.cjs （pytest からも test_review_js.py 経由で実行される）
const test = require("node:test");
const assert = require("node:assert/strict");
const review = require("../review/review.js");

function candidate(overrides = {}) {
  const raw = Buffer.from([0x3c, 0x43, 0x41, 0x4c, 0x4c, 0x3a, 0x31, 0x3e, 0x41, 0x82, 0xa0, 0x3c, 0x45, 0x4f, 0x52, 0x3e]);
  return {
    inbox: { CALL: "JA2THEM", STATION_CALLSIGN: "JA1OWN", QSO_DATE: "20261125", TIME_ON: "1234",
      BAND: "20M", MODE: "FT8", SUBMODE: "", QSLMSG: "", QSLMSG_INTL: "", APP_EQSL_SWL: "" },
    classification: "ACCEPT",
    proposed_action: "CONFIRM",
    evidence: [],
    adif_record: { base64: raw.toString("base64"), text: "" },
    review: { reviewed: false, classification: "ACCEPT", export_adif: true, memo: "" },
    ...overrides,
  };
}

test("reviewed file names get one -reviewd suffix", () => {
  assert.equal(review.reviewedFileName("check-a-20261205T0000Z.json", ".json"), "check-a-20261205T0000Z-reviewd.json");
  assert.equal(review.reviewedFileName("check-a-reviewd.json", ".adi"), "check-a-reviewd.adi");
});

test("only schema 2 check results are accepted", () => {
  assert.equal(review.validateCheckResult({ schema_version: 2, candidates: [candidate()] }), null);
  assert.match(review.validateCheckResult({ schema_version: 1, candidates: [] }), /schema_version/);
  assert.match(review.validateCheckResult({ schema_version: 2 }), /candidates/);
});

test("ADIF keeps the original bytes and only exports approved ACCEPT records", () => {
  const accepted = candidate();
  const unchecked = candidate({ review: { reviewed: true, classification: "ACCEPT", export_adif: false, memo: "" } });
  const changedToReject = candidate({ review: { reviewed: true, classification: "REJECT", export_adif: true, memo: "" } });
  const noRecord = candidate({ adif_record: null });
  const bytes = review.buildAdif([accepted, unchecked, changedToReject, noRecord]);
  const expected = Buffer.concat([Buffer.from(accepted.adif_record.base64, "base64"), Buffer.from("\n")]);
  assert.deepEqual(Buffer.from(bytes), expected);
  assert.equal(review.buildAdif([unchecked]).length, 0);
});

test("saving requires every row to be reviewed", () => {
  const rows = [candidate(), candidate()];
  assert.equal(review.allReviewed(rows), false);
  rows.forEach((row) => (row.review.reviewed = true));
  assert.equal(review.allReviewed(rows), true);
});

test("prepareReviewed copies data, stamps time and clears impossible exports", () => {
  const data = { schema_version: 2, candidates: [candidate({ review: { reviewed: true, classification: "HOLD", export_adif: true, memo: "x" } })] };
  const saved = review.prepareReviewed(data, new Date("2026-12-05T01:02:03.456Z"));
  assert.equal(saved.reviewed_at, "2026-12-05T01:02:03Z");
  assert.equal(saved.candidates[0].review.export_adif, false);
  assert.equal(data.candidates[0].review.export_adif, true);
});

test("evidence lines mark exchange and RR73 rows", () => {
  const lines = review.evidenceLines(candidate({ evidence: [
    { type: "COMMUNICATION_LOG", file: "ALL.TXT", line_number: 3, raw_line: "a", exchange: true, rr73: true },
    { type: "COMMUNICATION_LOG", file: "ALL.TXT", line_number: 4, raw_line: "b", exchange: true, rr73: false },
    { type: "COMMUNICATION_LOG", file: "ALL.TXT", line_number: 5, raw_line: "c", exchange: false, rr73: false },
  ] }));
  assert.deepEqual(lines.map((line) => line[0]), ["★", "◎", "　"]);
});

test("SWL rows are detected", () => {
  assert.equal(review.isSwl(candidate({ inbox: { ...candidate().inbox, APP_EQSL_SWL: "Y" } })), true);
  assert.equal(review.isSwl(candidate()), false);
});
