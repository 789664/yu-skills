// Field extraction helpers + premium/period/license extractors.
// Split from extract.js (0.1.8) to keep every module <=300 lines.
import { parseDate, parsePeriod, parseMoney } from "./validate.js";
// Generic field-object factories (no private dictionary required).
// Shape: {value, source, confidence, label, candidates}.
export const field = (value, source, confidence, label, candidates) =>
  ({ value, source, confidence, label, candidates });
export const lowField = (label) => field(null, "extract", "low", label, 0);
export const highField = (value, label) => field(value, "extract", "high", label, 1);

export const norm = (s) => String(s || "").replace(/[\s　]/g, "");
export const byPos=(a,b)=>a.y-b.y||a.x-b.x;
export const byPagePos=(a,b)=>a.page-b.page||byPos(a,b);
export const pagesOf=(items)=>[...new Set(items.map((i)=>i.page))].sort((a,b)=>a-b);
// Printed form text, never a value: field labels plus checkbox options
// (□同被保險人 etc.). A checkbox label on a value row must break the
// cluster, or the label and the printed text after it leak into the
// value .
export const isLabelish = (s) => {
  const n = norm(s);
  return /[:：]$/.test(s.trim())
    || /^(被保險人|要保人|出生日期|性別|聯絡|地址|關係)/.test(n)
    || /^[□■✔✓☑☒√●⬛]/.test(n)
    || /同被保險人|同要保人/.test(n)
    || /^(負責|代表)人/.test(n)
    // Name-label fragment alone (姓名/ 姓名： 姓名/Name) is printed
    // label text, never a value (observed on a real device).
    || /^(中文)?姓名([（(]中文[）)])?([/／](Name|英文姓名|英文)?)?[:：]?$/.test(n)
    || /^(中文)?姓名Name[:：]?$/.test(n)
    || /^(被保險人|要保人)姓名[/／:：]?$/.test(n)
    // Role-label fragment alone (險人/保人/益人/保險人, split
    // heading tail) is printed label text, never a value
    // (observed in a demo form, generic for every pack).
    || /^(被保險人|要保人|受益人|保險人|險人|保人|益人|被保|要保|受益)[:：]?$/.test(n);
};

export function findLabel(items, re, { page = 1, yMin = -1e9, yMax = 1e9 } = {}) {
  return items.filter((i) => i.page === page && i.y >= yMin && i.y <= yMax && re.test(norm(i.str)))
    .sort(byPos)[0] || null;
}
// Value clusters on the anchor row, right of anchor, before xMax.
export function rowClusters(items, anchor, xMax = 590, yTol = 6) {
  const row = items.filter((i) => i.page === anchor.page && Math.abs(i.y - anchor.y) <= yTol
    && i.x >= anchor.x2 - 2 && i.x < xMax && norm(i.str))
    .sort((a, b) => a.x - b.x);
  const clusters = [];
  for (const it of row) {
    const last = clusters[clusters.length - 1];
    // A label cluster must never absorb the value after it
    // (<role label>: <name> / <id label>: <value> value was eaten).
    if (last && !last.label && it.x - last.x2 <= 24 && !isLabelish(it.str)) { last.parts.push(it); last.x2 = it.x2; }
    else if (!isLabelish(it.str)) clusters.push({ parts: [it], x: it.x, x2: it.x2 });
    else clusters.push({ parts: [], x: it.x, x2: it.x2, label: true });
  }
  return clusters.filter((c) => !c.label)
    .map((c) => ({ text: c.parts.map((p) => p.str.trim()).join(""), x: c.x, x2: c.x2 }));
}
export function textField(items, anchor, { xMax, valid }) {
  if (!anchor) return lowField("anchor-miss");
  const cs = rowClusters(items, anchor, xMax);
  if (!cs.length) return lowField(norm(anchor.str));
  const value = cs[0].text.replace(/[:：]$/, "").trim();
  const ok = valid ? valid(value) : value.length > 0;
  const conf = cs.length === 1 && ok ? "high" : "low";
  return field(value || null, "extract", conf, norm(anchor.str), cs.length);
}
export function patternField(items, anchor, { xMax, pattern, parse }) {
  if (!anchor) return lowField("anchor-miss");
  const cs = rowClusters(items, anchor, xMax);
  const joined = cs.map((c) => c.text).join(" ");
  const matches = [...joined.matchAll(pattern)];
  if (!matches.length) return lowField(norm(anchor.str));
  const value = parse(matches[0][0]);
  const conf = matches.length === 1 && value != null ? "high" : "low";
  return field(value, "extract", conf, norm(anchor.str), matches.length);
}

// Premium total (應繳總額) on p1 only; never 強制險實收保費, never the p3
// payment-slip 保費合計. The label-structure attachment shows no total label
// on p1 (only 簽單保費 column + 強制險實收保費), so accept the common total
// wordings, a value written inside the same text item as its label
// (保費合計：1,088), and a 合計/總計 row under the coverage table (rightmost
// number = 簽單保費 column total). No match => low + lock + manual fill,
// never a guessed sum of the column.
const PREMIUM_TOTAL_LABELS = [
  /應繳總保險費/, /應繳保險費總額/, /應繳總額/, /總保險費/, /保險費合計/,
  /保費合計/, /合計保費/, /保費總計/, /總計保費/, /總保費/, /應繳保費/,
];
function moneyInRowRightOf(items, anchor) {
  const row = items.filter((i) => i.page === anchor.page && Math.abs(i.y - anchor.y) <= 6
    && i.x >= anchor.x2 - 2 && norm(i.str)).sort((a, b) => a.x - b.x);
  for (const it of row) {
    const v = parseMoney(it.str);
    if (v != null && /\d/.test(it.str)) return v;
  }
  return null;
}
export function extractPremium(items, hdr, premHdr, appPage = 1) {
  // Generic calibration: 總保險費 label may sit on
  // page 2 with the value in the cell right-below it; 任意/強制 subtotals
  // sit left of the label and must never be taken as the total.
  const totalAnchors = items.filter((i) => i.page >= appPage
    && i.page <= appPage + 1 && /^總保險費[:：]?$/.test(norm(i.str)))
    .sort(byPagePos);
  for (const anchor of totalAnchors) {
    // Some layouts: total value sits in the cell above-right of the label.
    const zone = items.filter((i) => i.page === anchor.page
      && i.y >= anchor.y - 14 && i.y <= anchor.y + 24 && i.x >= anchor.x + 40
      && /^\d[\d,]*$/.test(norm(i.str))).sort((a, b) => b.x - a.x);
    if (zone.length) return highField(parseMoney(zone[0].str), "總保險費（右下格）");
  }
  // Total labels may sit on the page after the application (some layouts, later page);
  // never attachment/payment-slip pages beyond appPage+1 (decoy rule).
  const p1 = items.filter((i) => i.page >= appPage && i.page <= appPage + 1);
  for (const re of PREMIUM_TOTAL_LABELS) {
    const anchors = p1.filter((i) => re.test(norm(i.str)) && !/強制/.test(norm(i.str)))
      .sort(byPos);
    for (const anchor of anchors) {
      const inItem = parseMoney(norm(anchor.str).replace(re, ""));
      const v = inItem ?? moneyInRowRightOf(items, anchor);
      if (v != null) return field(v, "extract", "high", norm(anchor.str).slice(0, 20), 1);
    }
  }
  if (hdr) {
    const totalRows = items.filter((i) => i.page === hdr.page
      && /^(合計|總計)[:：]?$/.test(norm(i.str))
      && i.y > hdr.y + 8 && i.y < hdr.y + 220).sort((a, b) => a.y - b.y);
    for (const anchor of totalRows) {
      const row = items.filter((i) => i.page === anchor.page && Math.abs(i.y - anchor.y) <= 6 && i.x >= anchor.x2 - 2
        && /\d/.test(i.str)).sort((a, b) => a.x - b.x);
      const premCol = premHdr ? row.filter((i) => i.x >= premHdr.x - 20) : row;
      const pick = (premCol.length ? premCol : row).at(-1);
      const v = pick ? parseMoney(pick.str) : null;
      if (v != null) return field(v, "extract", "high", "合計列簽單保費", 1);
    }
  }
  return lowField("premium-total-label-unverified");
}
// Period. Calibrated 2026-12-18 against the de-identified p1 coordinate
// sample: the labels are 任意險保期: / 強制險保期:, and the value is two
// separate lines 自民國…中午12時起 / 至民國…中午12時止 in the column right
// of the label, the 起 line ABOVE the label row and the 至 line level with
// its lower half — so search a zone spanning above and below the label,
// bounded to that column. 任意 is primary; if 強制 disagrees, fill 任意 at
// low confidence (locks until the agent confirms). Older label variants
// (保險期間…) and a unique 起～訖 pair remain as fallbacks; clause mentions
// (保險期間屆滿前…) are not anchors.
const uniqPeriods = (pairs) => [...new Map(pairs.map((p) =>
  [`${p.start.iso}/${p.end.iso}`, p])).values()];
const periodField = (pairs, anchor) => {
  const uniq = uniqPeriods(pairs);
  if (!uniq.length) return null;
  const f = field(uniq[0], "extract", uniq.length === 1 ? "high" : "low",
    anchor, uniq.length === 1 ? pairs.length : uniq.length);
  if (uniq.length > 1) f.periodMismatch = [
    { label: "任意險保期", per: uniq[0] },
    { label: "強制險保期", per: uniq[1] }];
  return f;
};
export function extractPeriod(items, page = 1) {
  const p1 = items.filter((i) => i.page === page);
  const calibrated = [];
  for (const re of [/^(任意險保期|任意保險期間|任意險保險期間)[:：]?$/, /^(強制險保期|強制保險期間|強制險保險期間)[:：]?$/]) {
    const anchor = p1.filter((i) => re.test(norm(i.str)))
      .sort(byPos)[0];
    if (!anchor) continue;
    const zone = p1.filter((i) => i.y >= anchor.y - 16 && i.y <= anchor.y + 20
      && i.x >= anchor.x - 2 && i.x < anchor.x + 290)
      .sort(byPos);
    // A birth date can sit in the zone above the label (some layouts);
    // period dates are current-era (ROC >= 100), births are not.
    const zoneText = zone.map((i) => i.str).join(" ");
    const eraDates = [...zoneText.matchAll(/\d{2,4}\s*[/\-.年]\s*\d{1,2}\s*[/\-.月]\s*\d{1,2}/g)]
      .map((m) => parseDate(m[0])).filter((d) => d && d.roc >= 100);
    const per = eraDates.length >= 2 && eraDates[1].iso > eraDates[0].iso
      ? { start: eraDates[0], end: eraDates[1] }
      : parsePeriod(zoneText) || parsePeriod(zone.map((i) => i.str).join(""));
    if (per) calibrated.push({ per, label: /強制/.test(norm(anchor.str)) ? "強制險保期" : "任意險保期" });
  }
  if (calibrated.length) {
    const [first, second] = calibrated;
    const agree = !second || (second.per.start.iso === first.per.start.iso
      && second.per.end.iso === first.per.end.iso);
    const f = field(first.per, "extract", agree ? "high" : "low",
      first.label, calibrated.length);
    if (!agree) f.periodMismatch = calibrated.map(
      (c) => ({ label: c.label, per: c.per }));
    return f;
  }
  const anchors = p1.filter((i) => /保險期間|承保期間|有效期間/.test(norm(i.str))
    && !/屆滿|續保|通知|完成繳費/.test(norm(i.str)))
    .sort(byPos);
  for (const anchor of anchors) {
    // x-bound: a second period column (強制險) right of the first must
    // not leak its start date into the 任意 period (layout calibration).
    // Two passes: label row first; only if that fails widen upward
    // (some layouts put dates above the label) so a birth date above the label
    // is never taken as the period start.
    for (const yMin of [anchor.y - 6, anchor.y - 16]) {
      const zone = p1.filter((i) => i.y >= yMin && i.y <= anchor.y + 30
        && i.x >= anchor.x - 2 && i.x < anchor.x + 270)
        .sort(byPos);
      const per = parsePeriod(zone.map((i) => i.str).join(" "))
        || parsePeriod(zone.map((i) => i.str).join(""));
      if (per) return field(per, "extract", "high", norm(anchor.str).slice(0, 20), 1);
    }
  }
  // 自民國…起 / 至民國…止 as separate items, possibly duplicated in
  // 任意/強制 columns: unique agreeing start/end = high.
  // Some layouts: date itself is fragmented items right of 自民國/至民國
  // (### 年 ## 月 ## 日中午 ## 時起), so parse the row text right of
  // each anchor and pair start/end by column.
  const fragDate = (anchor) => parseDate(p1
    .filter((i) => Math.abs(i.y - anchor.y) <= 6 && i.x >= anchor.x)
    .sort((a, b) => a.x - b.x).map((i) => norm(i.str)).join(""));
  const fragOf = (re) => p1.filter((i) => re.test(norm(i.str)))
    .sort(byPos).map((i) => ({ x: i.x, d: fragDate(i) })).filter((s) => s.d);
  const fragStarts = fragOf(/^自民國$/), fragEnds = fragOf(/^至民國$/);
  if (fragStarts.length && fragEnds.length) {
    const pairs = fragStarts.map((s) => {
      const e = fragEnds.filter((e) => Math.abs(e.x - s.x) <= 80)
        .sort((a, b) => Math.abs(a.x - s.x) - Math.abs(b.x - s.x))[0];
      return e && e.d.iso > s.d.iso ? { start: s.d, end: e.d } : null;
    }).filter(Boolean);
    const pf = periodField(pairs, "自民國起／至民國止（碎片列）");
    if (pf) return pf;
  }
  const starts = p1.filter((i) => /自民國/.test(norm(i.str)))
    .map((i) => parseDate(i.str)).filter(Boolean);
  const ends = p1.filter((i) => /至民國/.test(norm(i.str)))
    .map((i) => parseDate(i.str)).filter(Boolean);
  const uniqDates = (ds) => [...new Map(ds.map((d) => [d.iso, d])).values()];
  const [us, ue] = [uniqDates(starts), uniqDates(ends)];
  if (us.length === 1 && ue.length === 1 && ue[0].iso > us[0].iso)
    return field({ start: us[0], end: ue[0] }, "extract", "high",
      "自民國起／至民國止", starts.length);
  const text = [...p1].sort(byPos).map((i) => i.str).join(" ");
  const dateSrc = String.raw`(\d{2,4}\s*[/\-.年]\s*\d{1,2}\s*[/\-.月]\s*\d{1,2}\s*日?)`;
  const pairs = [...text.matchAll(new RegExp(
    `${dateSrc}\\s*(?:中午\\d+時)?\\s*(?:起\\s*)?(?:至|到|～|~|－|-)\\s*(?:民國)?\\s*${dateSrc}`, "g"))]
    .map((m) => parsePeriod(m[0])).filter(Boolean);
  // Identical duplicated pairs (任意/強制 columns agree) are one
  // period, not ambiguity; differing pairs stay low for manual confirm.
  const pf = periodField(pairs, "全頁起訖日期");
  if (pf) return pf;
  return lowField("anchor-miss");
}

// Agent license (業務員登錄證號): Owner 2026-12-18 (0.1.7) - the value printed
// on the application wins; stored defaults are fallback / one-click switch
// only. Pages 1-2 only (attachments never read). Label variants seen on
// TW application forms; value = first non-label cluster right of the label
// on its row (or the tail of the label item itself). No format guess: a
// token with a digit/letter, 3-30 chars, not another label.
const LICENSE_LABEL = /(業務員)?(登錄證號|登錄字號|登錄證字號|登錄字|執業證照編號|證照編號)/;
export function extractAgentLicense(items) {
  const anchors = items.filter((i) => i.page <= 2 && (LICENSE_LABEL.test(norm(i.str))
    // Some layouts: label split as 登錄 + 證字號 items, value in cell below.
    || (norm(i.str) === "登錄" && items.some((j) => j.page === i.page
      && Math.abs(j.y - i.y) <= 6 && j.x > i.x && j.x < i.x + 50
      && /證字號|證號/.test(norm(j.str))))))
    .sort(byPagePos);
  for (const anchor of anchors) {
    const tail = norm(anchor.str).replace(/^.*?(登錄證號|登錄字號|登錄證字號|登錄字|執業證照編號|證照編號)[:：]?/, "");
    // Value cell can start before the label item's text-layer x2 (tight
    // columns), so search the row right of the label start, not x2.
    const rowVals = items.filter((i) => i.page === anchor.page
      && Math.abs(i.y - anchor.y) <= 6 && i.x > anchor.x + 10 && i !== anchor
      && norm(i.str) && !isLabelish(i.str))
      .sort((a, b) => a.x - b.x).map((i) => norm(i.str));
    const cands = [tail, ...rowVals]
      .map((s) => s.replace(/^[:：]/, "").trim()).filter(Boolean);
    const okLicense = (v) => v.length >= 3 && v.length <= 30
      && /[0-9A-Za-z]/.test(v) && !LICENSE_LABEL.test(v)
      && !/業務員|姓名|簽名|日期/.test(v);
    for (const v of cands)
      if (okLicense(v))
        return field(v, "extract", "high", norm(anchor.str).slice(0, 20), 1);
    // Generic calibration: label split across items
    // (招攬人員簽名及登錄字 + 號) with the value in the cell below it.
    const below = items.filter((i) => i.page === anchor.page && i !== anchor
      && i.y > anchor.y + 4 && i.y <= anchor.y + 24 && i.x >= anchor.x - 30
      && norm(i.str)).sort(byPos);
    for (const it of below) {
      const v = norm(it.str);
      if (okLicense(v) && !/[\u4e00-\u9fff]/.test(v))
        return field(v, "extract", "high", norm(anchor.str).slice(0, 20), 1);
    }
  }
  return lowField("anchor-miss");
}

// Generic calibration: birth label split across items
// (出生 + 日期) with ROC year/month/day as three separate numeric items
// right of the label. Only a unique, valid triple counts; else low.
export function extractBirthSplit(items, band) {
  if (!band) return null;
  const anchor = findLabel(items, /^出生(日期)?[:：]?$/, band);
  if (!anchor) return null;
  // Unit items 年/月/日 must sit in the row: without them the three
  // numbers are phone fragments (applicant date fragments read as
  // ROC 2/10/6, high-confidence wrong birth).
  const units = items.filter((i) => i.page === anchor.page
    && Math.abs(i.y - anchor.y) <= 8 && i.x > anchor.x
    && /^[年月日]$/.test(norm(i.str)));
  if (units.length < 2) return null;
  const nums = items.filter((i) => i.page === anchor.page
    && Math.abs(i.y - anchor.y) <= 8 && i.x > anchor.x + 20 && i.x < anchor.x + 130
    && /^\d{1,4}$/.test(norm(i.str))).sort((a, b) => a.x - b.x);
  if (nums.length < 3) return null;
  const parsed = parseDate(`${norm(nums[0].str)}/${norm(nums[1].str)}/${norm(nums[2].str)}`);
  if (!parsed) return null;
  return field(parsed.iso, "extract", nums.length === 3 ? "high" : "low",
    "出生日期（三段拼裝）", nums.length);
}
// Birth extraction (0.5.1, beta gap: a synthetic sample's
// applicant/insured birthdays were not captured). The old path needed
// an exact-label item with the date as one cluster right of it on the
// same row. This widens the search WITHOUT relaxing the gate:
// - label item may carry extra text (出生日期（民國）) or the date
//   itself (出生日期：80/5/6);
// - the value may sit right of the label OR in the cell below it;
// - the date may be split items (民國 80 年 5 月 6 日 / 80年 5月 6日),
//   full-width digits, or a compact ROC token (0800506).
// Still: a unique valid date in the label zone = high; several
// differing dates = low (locks, manual fill); none = null/low.
// Dates outside the role band / label zone are never taken, so a
// period date or the other person's birthday cannot leak in.
const BIRTH_LABEL = /出生日期|出生年月日|出生年月|生日|^出生[:：]?$/;
// Minimal correct (2026-12-24 freeze ec97, Owner/Coordinator): birthday
// speculation deleted (band fallback, nationality anchor, split-char
// label synthesis, Chinese numerals, digit boxes, AD/English/trailing
// shapes, left-of-label, glued compact). Masked birth stays empty.
// Guards are generic (2026-12-24 common-rules merge, previously layout-scoped):
// rowCap at next field label, barrier at next
// birth label / role heading, period-word exclusion, (?!\d)
// truncation guard — these prevent wrong grabs, never guess.
export function extractBirth(items, band, xMax = 590) {
  if (!band) return lowField("anchor-miss");
  const anchors = items.filter((i) => i.page === (band.page || 1)
    && i.y >= band.yMin && i.y <= band.yMax && BIRTH_LABEL.test(norm(i.str)))
    .sort(byPos);
  if (!anchors.length) return lowField("anchor-miss");
  let last = null;
  for (const anchor of anchors) {
    const r = birthAtAnchor(items, band, xMax, anchor);
    if (r.value && r.confidence === "high") return r;
    if (r.value && !last?.value) last = r;
    else last = last || r;
  }
  return last || lowField("anchor-miss");
}
function birthAtAnchor(items, band, xMax, anchor) {
  const nfkc = (s) => String(s || "").normalize("NFKC");
  const barrier = (dir) => Math.min(Infinity,
    ...items.filter((i) => i.page === anchor.page
      && (dir > 0 ? i.y > anchor.y + 4 : i.y < anchor.y - 4)
      && (/出生日期|出生年月日|出生年月|生日/.test(norm(i.str))
        || /^(被保險人|要保人)[:：]/.test(norm(i.str))))
      .map((i) => dir > 0 ? i.y - 5 : -(i.y + 5)));
  const belowCap = Math.min(anchor.y + 26, barrier(1));
  const aboveCap = Math.max(anchor.y - 26, -barrier(-1));
  const blocking = (i) => isLabelish(i.str)
    && !/國籍|本國|外國/.test(norm(i.str));
  const cell = (rows) => rows.some(blocking) ? [] : rows;
  const belowOk = cell(items.filter((i) => i.page === anchor.page
    && i.y > anchor.y + 4 && i.y <= belowCap && i.x >= anchor.x - 10
    && i.x < xMax && i.y <= band.yMax + 4));
  const aboveOk = cell(items.filter((i) =>
    i.page === anchor.page && i.y < anchor.y - 4 && i.y >= aboveCap
    && i.x >= anchor.x - 10 && i.x < xMax && i.y >= band.yMin));
  const rowCap = Math.min(xMax, ...items
    .filter((i) => i.page === anchor.page
      && Math.abs(i.y - anchor.y) <= 4 && i.x > anchor.x + 40
      && (/出生|生日/.test(norm(i.str))
        || (/[:：]$/.test(i.str.trim()) && isLabelish(i.str))
        || /^(續保迄日|續保到期|迄日|性別|國籍|婚姻|關係|代表人|電話|手機|地址|住)/.test(norm(i.str))))
    .map((i) => i.x), xMax);
  const zone = [...items.filter((i) => i.page === anchor.page
    && i.x < rowCap && Math.abs(i.y - anchor.y) <= 4
    && i.x >= anchor.x - 2),
    ...belowOk.filter((i) => i.x < rowCap)].sort(byPos);
  const zoneText0 = zone.map((i) => nfkc(i.str)).join(" ");
  if (aboveOk.length
    && !/\d{2,4}\s*[/\-.年]\s*\d{1,2}\s*[/\-.月]\s*\d{1,2}/.test(zoneText0))
    zone.push(...aboveOk);
  const text = zone
    .filter((i) => !/保險期間|生效|到期|起保|終保|起期|迄期|續保迄日|續保到期|迄日|簽單|投保日期|要保日期|申請日期|受理|製表|列印/.test(norm(i.str)))
    .map((i) => nfkc(i.str)).join(" ");
  const found = new Map();
  for (const m of text.matchAll(
    /\d{2,4}\s*[/\-.年]\s*\d{1,2}\s*[/\-.月]\s*\d{1,2}\s*日?(?!\d)/g)) {
    const d = parseDate(m[0]);
    if (d) found.set(d.iso, d);
  }
  if (!found.size) {
    const hasUnits = zone.filter((i) =>
      /^[年月日]$/.test(norm(i.str))).length >= 2;
    const nums = !hasUnits ? [] : zone.filter((i) => i !== anchor)
      .map((i) => nfkc(norm(i.str)).match(/^(\d{1,4})(年|月|日)?$/)?.[1])
      .filter(Boolean);
    if (nums.length >= 3) {
      const d = parseDate(`${nums[0]}/${nums[1]}/${nums[2]}`);
      if (d) found.set(d.iso, d);
    }
  }
  if (!found.size) {
    for (const i of zone) {
      const m = nfkc(norm(i.str))
        .match(/^(?:民國)?(0?\d{2})(\d{2})(\d{2})$/);
      const d = m && parseDate(`${m[1]}/${m[2]}/${m[3]}`);
      if (d) found.set(d.iso, d);
    }
  }
  const dates = [...found.values()];
  if (dates.length === 1)
    return highField(dates[0].iso, norm(anchor.str).slice(0, 20));
  if (dates.length > 1)
    return field(dates[0].iso, "extract", "low",
      norm(anchor.str).slice(0, 20), dates.length);
  return field(null, "extract", "low", norm(anchor.str).slice(0, 20), 0);
}
// Generic: relation value printed as a standalone word in the applicant
// band (label itself may be split across items). Exact words only.
export function extractRelationWord(items, band) {
  if (!band) return null;
  const hit = items.filter((i) => i.page === (band.page || 1) && i.y >= band.yMin && i.y <= band.yMax
    && /^(本人|配偶|父子|母子|父女|母女|兄弟|姊妹|其他)$/.test(norm(i.str)))
    .sort(byPos)[0];
  return hit ? field(norm(hit.str), "extract", "high", "與被保險人關係", 1) : null;
}
