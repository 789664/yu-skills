// Format validation + classification. Pure functions, unit-tested.
// Taiwan national ID: letter + 9 digits, checksum. ARC (foreigner): new = letter + [89] + 8 digits;
// old = 2 letters + 8 digits. Legal entity: 8 digits (統編, checksum not enforced: legacy rules vary).
const LETTER = { A:10,B:11,C:12,D:13,E:14,F:15,G:16,H:17,I:34,J:18,K:19,L:20,M:21,N:22,O:35,P:23,Q:24,R:25,S:26,T:27,U:28,V:29,W:32,X:30,Y:31,Z:33 };
export function classifyId(raw) {
  const id = String(raw || "").replace(/[\s-]/g, "").toUpperCase();
  if (!id) return { kind: "blank", id, valid: false };
  if (/^\d{8}$/.test(id)) return { kind: "legal", id, valid: true };
  if (/^[A-Z][89]\d{8}$/.test(id) || /^[A-Z]{2}\d{8}$/.test(id))
    return { kind: "foreigner", id, valid: true };
  if (/^[A-Z][12]\d{8}$/.test(id)) {
    const n = LETTER[id[0]];
    let sum = Math.floor(n / 10) + (n % 10) * 9;
    for (let i = 1; i < 9; i++) sum += Number(id[i]) * (9 - i);
    sum += Number(id[9]);
    return { kind: "person", id, valid: sum % 10 === 0, gender: id[1] === "1" ? "男" : "女" };
  }
  return { kind: "unknown", id, valid: false };
}
// Dates in source may be ROC (115/01/02, 115年1月2日) or AD (2026/01/02). Return {roc,ad,iso} or null.
export function parseDate(raw) {
  const s = String(raw || "").trim();
  const m = s.match(/(\d{2,4})\s*[/\-.年]\s*(\d{1,2})\s*[/\-.月]\s*(\d{1,2})/);
  if (!m) return null;
  let y = Number(m[1]); const mo = Number(m[2]), d = Number(m[3]);
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
  const ad = y < 1911 ? y + 1911 : y;
  const dt = new Date(Date.UTC(ad, mo - 1, d));
  if (dt.getUTCFullYear() !== ad || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
  return { roc: ad - 1911, ad, month: mo, day: d, iso: `${ad}-${String(mo).padStart(2,"0")}-${String(d).padStart(2,"0")}` };
}
export function parsePeriod(raw) {
  const s = String(raw || "");
  let dates = [...s.matchAll(/(\d{2,4})\s*[/\-.年]\s*(\d{1,2})\s*[/\-.月]\s*(\d{1,2})/g)]
    .map((m) => parseDate(m[0])).filter(Boolean);
  if (dates.length < 2) {
    // Compact ROC dates, e.g. 1151220至1161219 (only as a pair, never single).
    const compact = [...s.matchAll(/(?<!\d)(1\d{2})(\d{2})(\d{2})(?!\d)/g)]
      .map((m) => parseDate(`${m[1]}/${m[2]}/${m[3]}`)).filter(Boolean);
    if (compact.length >= 2) dates = compact;
  }
  if (dates.length < 2) return null;
  if (dates[1].iso <= dates[0].iso) return null;
  return { start: dates[0], end: dates[1] };
}
export function parseMoney(raw) {
  // Amount columns may write units: 20萬元 / 200萬 / 5千元. Taking only the
  // first number read "20萬元" as NT$20 .
  const s = String(raw || "").replace(/,/g, "")
    .replace(/[０-９]/g, (ch) => String(ch.charCodeAt(0) - 0xff10));
  const m = s.match(/(\d+(?:\.\d+)?)\s*(萬元|萬|千元|千)?/);
  if (!m) return null;
  const scale = m[2]?.startsWith("萬") ? 10000 : m[2]?.startsWith("千") ? 1000 : 1;
  const v = Number(m[1]) * scale;
  return Number.isFinite(v) && v > 0 ? v : null;
}
export function ageAt(birthIso, onIso) {
  const b = new Date(birthIso + "T00:00:00Z"), o = new Date(onIso + "T00:00:00Z");
  let age = o.getUTCFullYear() - b.getUTCFullYear();
  if (o.getUTCMonth() < b.getUTCMonth() || (o.getUTCMonth() === b.getUTCMonth() && o.getUTCDate() < b.getUTCDate())) age--;
  return age;
}
export function fmtMoney(v) { return Number(v).toLocaleString("en-US"); }
// "Today" is the Asia/Taipei calendar date (0.5.1 fix): comparing
// against the UTC date flagged every Taiwan 00:00-08:00 case date as
// "不是今天". Device timezone is not trusted either - the signing
// date on a TW application is a Taipei date.
export function todayIso(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Taipei", year: "numeric", month: "2-digit",
    day: "2-digit" }).formatToParts(now);
  const get = (t) => parts.find((p) => p.type === t)?.value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}
export function rocOf(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return { roc: y - 1911, month: m, day: d };
}
// Display layer only (0.1.8): dates show ROC year, storage stays AD ISO.
export function rocText(iso) {
  if (!iso) return "";
  const r = rocOf(iso);
  return `民國${r.roc}年${r.month}月${r.day}日`;
}
// Manual birth entry audit (0.1.8): strict YYYY-MM-DD, real calendar
// date, AD year. Anything else blocks applying the edit.
export function validBirthInput(raw) {
  const s = String(raw || "").trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return null;
  const d = parseDate(s);
  return d && d.iso === s ? s : null;
}
