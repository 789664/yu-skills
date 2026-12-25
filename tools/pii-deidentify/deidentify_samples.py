#!/usr/bin/env python3
"""De-identify calibration samples by fake-value replacement.

Input/output JSON: {"items":[{"str","x","y","x2","y2","page"}]}

PII values (name, ID, plate, phone, address, birthday, policy no.,
email, card/bank/engine/chassis numbers) are replaced with same-format
fake values so the PWA can still parse/run on the fixture:
- name    -> fake name, same character count (假名甲/假名乙...)
- TW ID   -> checksum-valid fake ID, gender digit kept (Z1.......c)
- plate   -> ZZZ-0001 style, same letter/digit/separator shape
- phone   -> 0900-000-001 style, separators kept
- address -> structural suffixes (市區路號...) kept, other CJK -> 假,
             digits -> fake digits, same length
- birthday-> same digit-count/separators, fake date; >=65 age bracket
             preserved (1950s vs 1980s) so age logic still exercises
- policy/other alnum -> same length, letter->Z digit->9 + sequence

Consistency: the same original value always maps to the same fake
within a run; name/ID/birthday under the same role label
(要保人/被保險人) share one person sequence. Fakes are allocated by
first-appearance order only -- never derived from the true value, and
the mapping table is never written out.

Every item string is NFKC-normalised on entry (fullwidth digits
fold to ASCII) before any matching. Untouched: labels, amounts,
insurance period / signature dates,
checkbox option text, company/document anchors, and all coordinates.
Checkbox items are NOT exempt from PII patterns: every standalone
pattern (email/ID/card/phone/plate) is faked inside □ items too,
only the surrounding option text stays. Person-role labels
(受益人/緊急聯絡人/要保人/被保險人/法定代理人/監護人/持卡人/
負責人/戶名/帳戶名稱/車主/駕駛人/聯絡人) anchor name values,
English names fake whole (every token, not just the first), and
address variants 住所/通訊處/戶籍地/住址 anchor like 地址,
and bare 戶籍： anchors too. Person-role anchoring is a general
rule, not a list: any label ending in 人 (申請人/投保人/被保人/
領款人/收款人/代理人/繼承人/同意人/經辦人/見證人...) anchors a
name value, plus 配偶/業務員/乘客; 保險人/本人/法人/自然人/
第三人 are excluded. A parenthetical qualifier after a label
(姓名（英文）：John Michael Smith) is consumed with the label so
the English name fakes whole, tail included, and a bare
姓名（英文）/英文姓名 label fakes its same-row English value
whole (Auditor FIX: tail / whole string leaked verbatim). A bare
compound label resolves by longest VALUE_LABELS suffix (護照英文
姓名/拼音姓名/申請人姓名/配偶姓名/被保險人護照號碼/現住地址
same-row values leaked verbatim; no passport-specific label is
added -- the suffix rule covers it), and address compounds
戶籍所在/遷入地/遷出地/居住地/現居地/現住地 anchor like 地址.
所在地 is a general address suffix, not an enumeration: any
*所在地 label (公司營業所在地/公司所在地/營業所在地, inline,
checkbox and bare same-row forms) anchors its address value
(Auditor FIX: 現住地 and 公司營業所在地 leaked verbatim).
地點/處所/坐落 are likewise general address suffixes: any
*地點 (停放地點/車輛停放地點), *處所 (營業處所/保管處所) or
*坐落 (標的物坐落/建築物坐落) label anchors its address value
in inline, checkbox, bare same-row and no-separator attached
forms; compounds ending in a longer suffix (保險標的物坐落地點/
標的物坐落處所/坐落地址) resolve by that suffix. The SEP separator family
(space-padded included) feeds card/ID/plate patterns as well as
phone; bare 13-19 digit card runs fake whole. Inline label values
that are SEP-joined alnum segments (policy/bank/engine/plate/ID/
card) are eaten whole, tail included, inside checkbox items too
when a label anchors them. Private samples stay in
private area, never shared storage.
Known limit: a bare name with no label cannot be recognised by rule;
true samples need a manual item-by-item check before entering.
"""
import json, re, sys, unicodedata

# (label, category) -- longest labels first so 要保人姓名 wins over 姓名.
VALUE_LABELS = [
    ("要保人身分證號碼", "id"), ("被保險人身分證號碼", "id"),
    ("要保人身分證字號", "id"), ("被保險人身分證字號", "id"),
    ("緊急聯絡人身分證字號", "id"), ("受益人身分證字號", "id"),
    ("法定代理人身分證字號", "id"), ("監護人身分證字號", "id"),
    ("持卡人身分證字號", "id"), ("負責人身分證字號", "id"),
    ("車主身分證字號", "id"), ("駕駛人身分證字號", "id"),
    ("聯絡人身分證字號", "id"),
    ("身分證字號", "id"), ("身份證字號", "id"), ("身分證號碼", "id"),
    ("統一編號", "taxid"), ("統編", "taxid"),
    ("要保人姓名", "name"), ("被保險人姓名", "name"),
    ("緊急聯絡人姓名", "name"), ("受益人姓名", "name"),
    ("法定代理人姓名", "name"), ("監護人姓名", "name"),
    ("持卡人姓名", "name"), ("負責人姓名", "name"),
    ("車主姓名", "name"), ("駕駛人姓名", "name"),
    ("聯絡人姓名", "name"), ("英文姓名", "name"),
    ("姓名", "name"),
    ("要保人出生日期", "birth"), ("被保險人出生日期", "birth"),
    ("緊急聯絡人出生日期", "birth"), ("受益人出生日期", "birth"),
    ("法定代理人出生日期", "birth"), ("監護人出生日期", "birth"),
    ("出生年月日", "birth"), ("出生日期", "birth"), ("生日", "birth"),
    ("聯絡電話", "phone"), ("行動電話", "phone"), ("市話", "phone"),
    ("電話", "phone"), ("手機", "phone"),
    ("電子郵件", "email"), ("E-mail", "email"), ("Email", "email"),
    ("通訊地址", "address"), ("戶籍地址", "address"),
    ("戶籍所在地", "address"), ("住所地", "address"),
    # Address compounds whose tail is not 地址 (Auditor FIX: bare
    # and inline forms leaked verbatim). X地址 compounds need no
    # entry: inline anchors via 地址, bare via suffix matching.
    # 所在地 likewise needs no per-compound entry: as a listed
    # suffix it anchors every *所在地 compound (公司營業所在地/
    # 公司所在地/營業所在地) inline via substring find and bare
    # via longest-suffix matching. 現住地 is listed explicitly
    # (Auditor FIX: leaked verbatim in every form).
    ("戶籍所在", "address"), ("遷入地", "address"),
    ("遷出地", "address"), ("居住地", "address"),
    ("現居地", "address"), ("現住地", "address"),
    ("所在地", "address"),
    # General address suffixes (Auditor FIX: 停放地點/營業處所/
    # 標的物坐落 leaked verbatim in every form). Listed once as
    # suffixes, they anchor every compound ending in them --
    # inline via substring find, bare via longest-suffix matching
    # -- so unseen compounds (倉儲地點/保管處所/建築物坐落)
    # anchor too, no per-compound enumeration. A compound ending
    # in a longer address suffix (保險標的物坐落地點/標的物坐落
    # 處所/坐落地址) resolves by that suffix: the buried 坐落
    # candidate is skipped by the compound-head guard below.
    ("地點", "address"), ("處所", "address"), ("坐落", "address"),
    ("住所", "address"), ("通訊處", "address"), ("戶籍地", "address"),
    ("戶籍", "address"),
    ("住址", "address"), ("地址", "address"),
    ("車牌號碼", "plate"), ("牌照號碼", "plate"), ("車牌", "plate"),
    ("牌照", "plate"),
    ("引擎號碼", "alnum"), ("車身號碼", "alnum"),
    ("引擎號", "alnum"), ("車身號", "alnum"),
    ("保單號碼", "policy"), ("要保書號碼", "policy"), ("保單號", "policy"),
    ("信用卡卡號", "card"), ("信用卡號", "card"), ("卡號", "card"),
    ("銀行帳號", "alnum"), ("銀行帳戶", "alnum"), ("帳號", "alnum"),
    ("護照號碼", "alnum"), ("駕照號碼", "alnum"), ("證件號碼", "alnum"),
    ("居留證號碼", "alnum"), ("居留證號", "alnum"), ("護照號", "alnum"),
    ("駕照號", "alnum"), ("證件號", "alnum"), ("護照", "alnum"),
    # Bare person-role labels anchor name values (Auditor FIX: all
    # leaked verbatim). They sit AFTER every compound label that
    # starts with the role (要保人姓名/要保人身分證字號/被保險人
    # 姓名...) so a bare role never hijacks a compound label's
    # value; 帳戶名稱 before 帳戶 (alnum) for the same reason.
    ("緊急聯絡人", "name"), ("法定代理人", "name"),
    ("被保險人", "name"), ("要保人", "name"), ("受益人", "name"),
    ("監護人", "name"), ("持卡人", "name"), ("負責人", "name"),
    ("帳戶名稱", "name"), ("戶名", "name"), ("車主", "name"),
    ("駕駛人", "name"), ("聯絡人", "name"),
    # Auditor FIX round: these roles leaked verbatim. Listed for
    # exactness, but anchoring is the general tail-人 rule below
    # (generic_role), so unseen roles (見證人/保證人) anchor too.
    ("申請人", "name"), ("投保人", "name"), ("被保人", "name"),
    ("領款人", "name"), ("收款人", "name"), ("代理人", "name"),
    ("繼承人", "name"), ("同意人", "name"), ("經辦人", "name"),
    ("配偶", "name"), ("業務員", "name"), ("業務人員", "name"),
    ("經辦人員", "name"), ("乘客", "name"),
    ("帳戶", "alnum"), ("身分證", "id"), ("身份證", "id"),
]
KEEP_DATE_LABELS = ["保險期間", "簽名日期", "簽署日期", "填寫日期",
                    "招攬日期", "生效日期", "到期日"]
COMPANY_ANCHORS = ["明台產物", "富邦產物", "國泰產物", "台灣產物", "臺灣產物",
                   "新安東京海上", "安達產物", "汽車保險要保書",
                   "機車保險要保書", "旅行平安綜合保險"]
# Longest first: 緊急聯絡人 must win over 聯絡人 in role_of.
ROLES = ["緊急聯絡人", "法定代理人", "被保險人", "要保人", "受益人",
         "監護人", "持卡人", "負責人", "帳戶名稱", "戶名", "車主",
         "駕駛人", "聯絡人", "申請人", "投保人", "被保人", "領款人",
         "收款人", "代理人", "繼承人", "同意人", "經辦人", "配偶",
         "業務員", "業務人員", "經辦人員", "乘客"]
# General person-role rule (Auditor FIX): a label ending in 人
# anchors a name value -- enumerating roles leaked every round.
# Excluded: insurer / generic legal terms that never head a
# personal-name field.
ROLE_EXCLUDE = {"保險人", "本人", "法人", "自然人", "第三人",
                "他人", "任何人", "外國人", "本國人"}
GENERIC_ROLE_RE = re.compile(r"(?<![一-鿿])([一-鿿]{1,5}人)")

def generic_role(text):
    """Whole-string generic role label, or None."""
    if text in ROLE_EXCLUDE:
        return None
    return text if re.fullmatch(r"[一-鿿]{1,5}人", text) else None
ADDR_KEEP = set("市區鄉鎮村里路街巷弄號樓室段之")
NAME_SEQ = "甲乙丙丁戊己庚辛壬癸"
ID_LETTER = {c: v for c, v in zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    [10,11,12,13,14,15,16,17,34,18,19,20,21,22,35,23,24,25,26,27,28,29,32,30,31,33])}

class Faker:
    def __init__(self):
        self.registry = {}      # (category, original) -> fake
        self.seq_by_norm = {}   # (category, normalized) -> seq
        self.counters = {}      # category -> next seq
        self.role_seq = {}      # role -> person seq (name/id/birth)
        self.role_values = {}   # (role, category) -> norm seen
        self.person_next = 1
        self.seq_categories = {}  # person seq -> categories already faked
        self.last_person = None
        self.fakes = set()      # emitted fakes: never re-fake a fake

    def _seq(self, category, original, role=None):
        if category in ("name", "id", "birth"):
            if role:
                # Same role, same category, different value = a
                # different person under that role (second
                # beneficiary): new sequence, role now points at
                # them; their other categories follow.
                norm = self._norm(category, original)
                seen = self.role_values.get((role, category))
                if role in self.role_seq and seen in (None, norm):
                    seq = self.role_seq[role]
                else:
                    seq = self.person_next
                    self.person_next += 1
                    self.role_seq[role] = seq
                    if seen is not None and seen != norm:
                        for k in [k for k in self.role_values
                                  if k[0] == role]:
                            del self.role_values[k]
                self.role_values[(role, category)] = norm
            elif not role and self.last_person is not None and \
                    category not in self.seq_categories.get(self.last_person, set()):
                seq = self.last_person  # unlabelled field: same person
            else:
                seq = self.person_next
                self.person_next += 1
                if role:
                    self.role_seq[role] = seq
            self.seq_categories.setdefault(seq, set()).add(category)
            self.last_person = seq
            return seq
        seq = self.counters.get(category, 1)
        self.counters[category] = seq + 1
        return seq

    @staticmethod
    def _norm(category, s):
        # Same value in another shape (+886 vs 09, hyphen ID, ABC1234
        # vs ABC-1234, 民國45年 vs 45/03/04) shares one sequence; the
        # fake still follows each occurrence's own shape.
        if category in ("id", "plate", "card", "alnum", "policy"):
            # Same value under any separator shape (ABC-1234 /
            # ABC - 1234 / ABC1234, card grouped vs bare) shares
            # one sequence; fake follows each occurrence's shape.
            return re.sub(r"[^A-Za-z0-9]", "", s).upper()
        if category == "phone":
            d = re.sub(r"\D", "", s)
            if d.startswith("886") and len(d) >= 11:
                rest = d[3:]
                return rest if rest.startswith("0") else "0" + rest
            return d
        if category == "email":
            return s.lower()
        if category == "name" and re.search(r"[A-Za-z]", s):
            # John Smith / JOHN SMITH / john  smith: one person.
            return re.sub(r"\s+", " ", s.strip().lower())
        if category == "birth":
            body = s.strip().removeprefix("民國")
            m = re.fullmatch(r"(\d{2,4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})日?", body) \
                or re.fullmatch(r"(\d{2,4})(\d{2})(\d{2})", body)
            if m:
                y = int(m.group(1))
                ad = y + 1911 if y < 1911 else y
                return f"{ad}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return s

    def fake(self, category, original, role=None):
        key = (category, original)
        if key in self.registry:
            return self.registry[key]
        norm = (category, self._norm(category, original))
        if norm in self.seq_by_norm:
            seq = self.seq_by_norm[norm]
        else:
            seq = self._seq(category, original, role)
            self.seq_by_norm[norm] = seq
        fake = self._make(category, original, seq)
        if fake == original:            # never emit the true value
            fake = self._make(category, original, seq + 100)
        self.registry[key] = fake
        self.fakes.add(fake)
        return fake

    def _make(self, category, s, seq):
        if category == "name":
            if re.search(r"[A-Za-z]", s) and not re.search(r"[一-鿿]", s):
                # English name, whole string: token lengths, spaces,
                # hyphens/apostrophes and case pattern kept, letters
                # -> Z/z, final letter carries the person sequence
                # (John Smith -> Zzzz Zzzza for seq 1).
                out = ["Z" if ch.isupper() else "z" if ch.islower()
                       else ch for ch in s]
                alpha = [i for i, ch in enumerate(s) if ch.isalpha()]
                if alpha:
                    pos = alpha[-1]
                    letter = chr(97 + (seq - 1) % 26)
                    out[pos] = letter.upper() if s[pos].isupper() else letter
                return "".join(out)
            tag = NAME_SEQ[(seq - 1) % len(NAME_SEQ)]
            if len(s) <= 1:
                return "假"
            if len(s) == 2:
                return "假" + tag
            return ("假名" + tag + "某" * len(s))[:len(s)]
        if category == "id":
            # Separator-joined IDs (A123456-789 / A123456 - 789 /
            # A123 - 456 - 789) fake the same way, separators
            # reinserted at their original positions.
            compact = re.sub(r"[^A-Za-z0-9]", "", s.strip())
            m = re.fullmatch(r"([A-Za-z])([12])(\d{8})", compact)
            if m:  # person ID: checksum-valid fake, gender digit kept
                body = f"Z{m.group(2)}{seq:07d}"
                n = ID_LETTER[body[0]]
                total = n // 10 + (n % 10) * 9 + sum(
                    int(body[i]) * (9 - i) for i in range(1, 9))
                body += str((10 - total % 10) % 10)
                out, bi = [], 0
                for ch in s.strip():
                    if ch.isalnum():
                        out.append(body[bi]); bi += 1
                    else:
                        out.append(ch)
                return "".join(out)
            return self._alnum(s, seq)  # ARC / other shapes
        if category == "taxid":
            return f"9{seq:07d}"[:len(s)] if s.isdigit() else self._alnum(s, seq)
        if category == "plate":
            return self._alnum(s, seq, letter="Z")
        if category == "phone":
            digits = re.sub(r"\D", "", s)
            if digits.startswith("886") and len(digits) >= 11:
                # +886 international form: country code kept, the
                # subscriber part faked at the same digit count.
                rest = digits[3:]
                if rest.startswith("09"):
                    fake_rest = f"0900{seq:06d}"
                elif rest.startswith("9"):
                    fake_rest = f"900{seq:06d}"
                else:
                    fake_rest = "0" + f"{seq:09d}"
                fake_digits = "886" + (fake_rest + "0" * len(rest))[:len(rest)]
            elif digits.startswith("09"):
                fake_digits = f"0900{seq:06d}"
            else:
                fake_digits = "0" + f"{seq:09d}"
            fake_digits = (fake_digits + "0" * len(digits))[:len(digits)]
            # Sequence goes in the TAIL digits: truncating a 10-digit
            # fake to a 9-digit number (037-123-456) used to cut the
            # sequence off entirely, so distinct numbers collided on
            # 000-000-000 (Auditor NOTE).
            seq_str = str(seq)[-len(digits):]
            fake_digits = fake_digits[:len(digits) - len(seq_str)] + seq_str
            out, di = [], 0
            for ch in s:
                if ch.isdigit():
                    out.append(fake_digits[di]); di += 1
                else:
                    out.append(ch)
            return "".join(out)
        if category == "address":
            out = []
            for ch in s:
                if ch in ADDR_KEEP or ch in "：: 　-":
                    out.append(ch)
                elif ch.isdigit():
                    out.append(str(seq % 10))
                elif "一" <= ch <= "鿿":
                    out.append("假")
                elif ch.isalpha():
                    out.append("Z")
                else:
                    out.append(ch)
            return "".join(out)
        if category == "birth":
            # ROC forms: 民國45年3月4日 / 045/03/04 / compact 0450304
            # or 450304; AD forms keep working. Prefix/separators/widths
            # preserved, >=65 bracket preserved as before.
            prefix = ""
            body = s.strip()
            if body.startswith("民國"):
                prefix, body = "民國", body[2:]
            m = re.fullmatch(r"(\d{2,4})(\s*[-/.年]\s*)(\d{1,2})(\s*[-/.月]\s*)(\d{1,2})(日?)", body)
            if m:
                y = int(m.group(1))
                ad = y + 1911 if y < 1911 else y
                fake_ad = 1950 + (seq % 10) if ad <= 1961 else 1980 + (seq % 10)
                fake_y = fake_ad - 1911 if y < 1911 else fake_ad
                return (prefix + f"{fake_y:0{len(m.group(1))}d}{m.group(2)}"
                        f"{1:0{len(m.group(3))}d}{m.group(4)}"
                        f"{seq % 28 + 1:0{len(m.group(5))}d}{m.group(6)}")
            m = re.fullmatch(r"(\d{2,4})(\d{2})(\d{2})", body)
            if m and len(body) in (6, 7, 8):
                y = int(m.group(1))
                ad = y + 1911 if y < 1911 else y
                fake_ad = 1950 + (seq % 10) if ad <= 1961 else 1980 + (seq % 10)
                fake_y = fake_ad - 1911 if y < 1911 else fake_ad
                return (prefix + f"{fake_y:0{len(m.group(1))}d}"
                        f"01{seq % 28 + 1:02d}")
            return self._alnum(s, seq)
        if category == "email":
            return f"fake{seq}@example.invalid"
        return self._alnum(s, seq)  # policy / alnum

    @staticmethod
    def _alnum(s, seq, letter="Z"):
        # Same length/shape: letter->Z, digit->9, separators kept;
        # trailing digits carry the sequence so distinct values differ.
        out = [letter if ch.isalpha() else "0" if ch.isdigit() else ch
               for ch in s]
        digits = [i for i, ch in enumerate(s) if ch.isdigit()]
        seq_str = str(seq)
        for k, pos in enumerate(digits[-len(seq_str):]):
            out[pos] = seq_str[k]
        return "".join(out)

# Separator family for phone numbers: hyphen, dot, slash, fullwidth
# slash, fullwidth hyphen, and the dash family (‐ ‑ ‒ – — ― −),
# each optionally padded with spaces/tabs, OR whitespace alone.
# Auditor FIX: 02.1234.5678 / 02－1234－5678 / 02–1234–5678 /
# 02—1234—5678 / 02　1234　5678 leaked verbatim in checkbox items
# when only [- ] was recognised; then 02/1234/5678, 02／1234／5678
# and tab-separated forms leaked the same way; then space-padded
# separators (02 - 1234 - 5678 / 0912 - 345 - 678 / 02 / 1234 / 5678)
# leaked because SEP was a single character. One SEP definition
# feeds every phone pattern (mobile / landline / +886). Fake keeps
# each occurrence's own separator shape (post-NFKC).
SEP = r"(?:[ \t　]*[-./／－‐‑‒–—―−][ \t　]*|[ \t　]+)"
# Standalone PII patterns (category, regex). Dates are NOT standalone:
# a bare date is period/signature evidence unless a birth label says so.
PATTERNS = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    # ID with optional separators from the whole SEP family,
    # space-padded included (A123456-789 / A123456 - 789 /
    # A123 - 456 - 789). Auditor FIX: [- ] only leaked the padded
    # forms verbatim in checkbox items.
    ("id",    re.compile(r"(?<![A-Za-z0-9])[A-Za-z]" + SEP + r"?[12](?:" + SEP + r"?\d){8}(?!\d)")),
    # Card, grouped under the whole SEP family (1234 - 5678 -
    # 9012 - 3456 / dot / slash forms), Amex 4-6-5 and Diners
    # 4-6-4 included; bare 13-19 digit card run (Auditor FIX:
    # bare card leaked wholly, padded grouped leaked wholly in
    # checkbox/remark and tail-only under an inline label).
    ("card",  re.compile(r"(?<!\d)\d{4}" + SEP + r"\d{4}" + SEP + r"\d{4}" + SEP + r"\d{4}(?!\d)")),
    ("card",  re.compile(r"(?<!\d)\d{4}" + SEP + r"\d{6}" + SEP + r"\d{4,5}(?!\d)")),
    ("card",  re.compile(r"(?<!\d)(?<!\+)\d{13,19}(?!\d)")),
    # Bare 12-digit run: bank-account / numeric policy shape.
    # 886-prefixed 12-digit run is the +886 phone form, handled
    # by the phone patterns below, not here.
    ("alnum", re.compile(r"(?<!\d)(?<!\+)(?!886\d{9}(?!\d))\d{12}(?!\d)")),
    # +886 international mobile/landline, separators optional.
    ("phone", re.compile(r"(?<!\d)\+?886" + SEP + r"?9\d{2}" + SEP + r"?\d{3}" + SEP + r"?\d{3}(?!\d)")),
    # +886 landline: area without trunk 0 is 1-3 digits (2 / 37 /
    # 836 for 0836 Matsu), subscriber 5-8 digits single-segment
    # (+886-836-12345) or split (+886-37-123-456), separators
    # optional (+886212345678).
    ("phone", re.compile(r"(?<!\d)\+886" + SEP + r"?[\(（]?\d{1,3}[\)）]?" + SEP + r"?(?:\d{5,8}|\d{2,4}" + SEP + r"\d{2,4})(?!\d)")),
    ("phone", re.compile(r"09\d{2}" + SEP + r"?\d{3}" + SEP + r"?\d{3}")),
    # Landline, every separator variant: 02-1234-5678 / (02)1234-5678 /
    # 02 1234 5678 / 037-123-4567, plus single-separator 02-12345678.
    # (Auditor FIX: the old pattern ate only one separator, so the
    # two-separator and parenthesised forms leaked verbatim.)
    # Final segment is \d{3,4}, NOT fixed 4: 3-digit area codes take a
    # 6-digit subscriber number, 037-123-456 (3+3) leaked (Auditor FIX).
    # Area code is 2-4 digits: 02-08, 037, and the 4-digit Kinmen /
    # Matsu codes (0823 / 0836) whose subscriber number is only
    # 5 digits, 0836-12345 / (0836)12345 (Auditor FIX: area capped
    # at 3 digits leaked both forms in checkbox items). 00 is our
    # own fake prefix and must not be re-faked by a later pattern.
    # 4-digit area + 5-digit subscriber split 2+3 / 3+2 first
    # (0836-12-345 / (0836)123-45): the general patterns below
    # require \d{3,4} segments and would miss the short side.
    ("phone", re.compile(r"(?<!\d)(?:[\(（]0[2-8]\d{2}[\)）]|0[2-8]\d{2})" + SEP + r"?\d{2,3}" + SEP + r"\d{2,3}(?!\d)")),
    ("phone", re.compile(r"(?<!\d)(?:[\(（]0[2-8]\d{0,2}[\)）]|0[2-8]\d{0,2})" + SEP + r"?\d{3,4}" + SEP + r"\d{3,4}(?!\d)")),
    # Paren area may also carry a (space-padded) separator before a
    # bare subscriber number: (0836) - 12345 / (02) 12345678.
    ("phone", re.compile(r"(?<!\d)(?:[\(（]0[2-8]\d{0,2}[\)）]" + SEP + r"?|0[2-8]\d{0,2}" + SEP + r")\d{5,8}(?!\d)")),
    # Separator-less landline: area+subscriber run together,
    # 0212345678 (02+8) / 037123456 (037+6) / 031234567 (03+7).
    # 09 mobile is handled above; 01 is not an area code.
    ("phone", re.compile(r"(?<!\d)0[2-8]\d{7,8}(?!\d)")),
    # Plate under the whole SEP family, space-padded included
    # (ABC - 1234 / 123 - ABC / dot / slash forms). Auditor FIX:
    # [- ] only leaked the padded forms in checkbox items and
    # the tail under an inline label.
    ("plate", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2,3}" + SEP + r"\d{3,4}(?![A-Za-z0-9])")),
    ("plate", re.compile(r"(?<![A-Za-z0-9])\d{3,4}" + SEP + r"[A-Za-z]{2,3}(?![A-Za-z0-9])")),
    # Separator-less plates (ABC1234 / 123ABC). Not when a SEP
    # segment follows (ABC123 - 456789 is an engine/policy shape):
    # the generic pattern below must eat that whole, otherwise
    # the plate head fakes first and the same value gets a
    # different sequence than under its label.
    ("plate", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2,3}\d{3,4}(?![A-Za-z0-9])(?!" + SEP + r"[A-Za-z0-9]{2,})")),
    ("plate", re.compile(r"(?<![A-Za-z0-9])\d{3,4}[A-Za-z]{2,3}(?![A-Za-z0-9])(?!" + SEP + r"[A-Za-z0-9]{2,})")),
    # Generic SEP-joined alnum segments (policy / bank / engine /
    # chassis shapes with no label anchor: P123 - 456 - 789,
    # 123 - 456 - 789012, ABC123 - 456789). Guarded in
    # _generic_ok: >=10 alnum chars, contains a digit, and
    # letter-bearing or 3+ segments, so dates (2026 - 12 - 23)
    # and amount ranges stay untouched.
    # (?<!\+): the +886 phone fake (+886 - 900 - 000 - 002) must
    # not be re-faked here as 886 - 900 - 000 - 002 minus the +.
    ("alnum", re.compile(r"(?<![A-Za-z0-9+])[A-Za-z0-9]{2,}(?:" + SEP + r"[A-Za-z0-9]{2,})+(?![A-Za-z0-9])")),
]
# Inside checkbox items the option text stays untouched, but NO
# pattern is exempt: embedded email/ID/card/phone/plate are all
# still PII and get faked in one full sweep (Auditor FIX x2 --
# email/ID first, then phone/plate found leaking the same way).
CHECKBOX_PATTERNS = PATTERNS
DATE_RE = re.compile(r"\d{2,4}[-/年]\d{1,2}[-/月]\d{1,2}日?")
# Value token after an inline label: stop at whitespace/next label/□.
# Address is the exception (may contain spaces): take the rest.
TOKEN_END = re.compile(r"[\s　□]")

def role_of(label):
    for r in ROLES:
        if label.startswith(r):
            return r
    return generic_role(label)

QUALIFIER_RE = re.compile(r"\s*[（(][^）)0-9]{1,16}[）)]")

def bare_label(text):
    """Bare label item text -> (label, category) or None.

    Strips a trailing colon and a parenthetical qualifier, so
    姓名（英文） / 英文姓名 / 戶籍： resolve like 姓名 / 地址,
    and any tail-人 role resolves as a name label (Auditor FIX:
    bare 姓名（英文） same-row English name leaked whole).
    A compound bare label resolves by LONGEST VALUE_LABELS
    suffix (Auditor FIX: 護照英文姓名/被保險人要保人英文姓名/
    拼音姓名/護照姓名/申請人姓名/配偶姓名/被保險人護照號碼/
    現住地址 same-row values leaked verbatim -- exact match
    only knew the listed compounds). Longest suffix wins, so
    英文姓名 beats 姓名 and 護照號碼 beats 護照/號碼-side labels;
    the full compound text is returned as the label so role_of
    still sees the role prefix (申請人/配偶/被保險人). No
    passport-specific label is added: 護照姓名/護照號碼 compounds
    are covered by this suffix rule alone. Checkbox option
    items never resolve (□同意寄送地址 is an option, not a
    bare label), and the compound must be label-shaped (CJK /
    Latin / hyphen, no digits, colon or spaces) so value items
    ending in a label word do not anchor."""
    bare = text.rstrip("：: ").strip()
    bare = QUALIFIER_RE.sub("", bare).rstrip("：: ").strip() \
        if bare.endswith(("）", ")")) else bare
    if not bare or "□" in bare:
        return None
    hit = next(((l, c) for l, c in VALUE_LABELS if bare == l), None)
    if hit:
        return hit
    if re.fullmatch(r"[一-鿿A-Za-z-]{2,20}", bare):
        suffix = [(len(l), l, c) for l, c in VALUE_LABELS
                  if len(l) >= 2 and bare.endswith(l)]
        if suffix:
            suffix.sort(key=lambda t: -t[0])
            return (bare, suffix[0][2])
    if generic_role(bare):
        return (bare, "name")
    return None

def is_label_start(text):
    """True if an item starts a new field (pass-1 stop condition),
    generic tail-人 roles and compound suffix labels included
    (拼音姓名 / 拼音姓名：John... must stop the previous label's
    same-row sweep, or the label itself gets faked as a value)."""
    v = text.strip()
    if any(v.startswith(l) for l, _ in VALUE_LABELS):
        return True
    head = re.split(r"[：:\s　]", v, maxsplit=1)[0]
    if bare_label(head):
        return True
    m = GENERIC_ROLE_RE.match(v)
    return bool(m and generic_role(m.group(1)))

SEP_RE = re.compile(SEP)
# Categories whose inline value is SEP-joined alnum segments and
# must be eaten whole: the plain token cut at the first space
# faked only the head segment and leaked the tail verbatim
# (保單號碼:P123 - 456 - 789 / 銀行帳號:123 - 456 - 789012 /
# 引擎號碼:ABC123 - 456789 / 車牌號碼:ABC - 1234, Auditor FIX).
SEGMENT_CATEGORIES = {"id", "plate", "policy", "alnum", "card", "taxid"}
SEGMENT_VALUE_RE = re.compile(r"[A-Za-z0-9_]+(?:" + SEP + r"[A-Za-z0-9_]+)*")

def _generic_ok(text):
    segments = SEP_RE.split(text)
    alnum = re.sub(r"[^A-Za-z0-9]", "", text)
    if len(alnum) < 10 or not any(c.isdigit() for c in alnum):
        return False
    if not any(c.isalpha() for c in alnum) and len(segments) < 3:
        return False            # amount range 100000 - 200000
    if all(seg.isdigit() for seg in segments) \
            and len(segments[0]) in (3, 4) \
            and all(len(seg) <= 2 for seg in segments[1:]):
        return False            # date / datetime segments
    return True

def _apply_patterns(s, faker):
    for category, pat in PATTERNS:
        def repl(m, category=category):
            text = m.group(0)
            if text in faker.fakes:
                return text
            if pat is PATTERNS[-1][1] and not _generic_ok(text):
                return text
            return faker.fake(category, text)
        s = pat.sub(repl, s)
    return s

def deidentify(items):
    faker = Faker()
    # NFKC first (Auditor FIX): fullwidth digits/letters (０２-１２３４,
    # ０９１２ mobile, fullwidth ID/plate/email) matched no pattern
    # and leaked verbatim. Normalising on entry folds them to ASCII
    # so every pattern/label sees one shape; fullwidth separators
    # and parens likewise fold (－ -> -, ／ -> /, （） -> ()).
    out = [dict(it, str=unicodedata.normalize("NFKC", it.get("str", "")))
           for it in items]
    # Pass 1: bare label -> fake every value item to its right on the
    # same row until the next label/checkbox/company anchor (v1 masked
    # only the nearest; a second same-row value leaked).
    for i, it in enumerate(out):
        hit = bare_label(it.get("str", ""))
        if not hit:
            continue
        label, category = hit
        cands = [j for j, o in enumerate(out) if j != i
                 and o.get("page") == it.get("page")
                 and abs(o.get("y", 0) - it.get("y", 0)) <= 8
                 and o.get("x", 0) > it.get("x", 0)]
        for j in sorted(cands, key=lambda k: out[k]["x"]):
            v = out[j].get("str", "")
            if is_label_start(v) \
                    or any(l in v for l in KEEP_DATE_LABELS) \
                    or "□" in v or any(a in v for a in COMPANY_ANCHORS):
                break
            if v.strip():
                out[j]["str"] = faker.fake(category, v.strip(), role_of(label))
    # Pass 2: inline label:value and standalone patterns. Checkbox
    # items get the same treatment: option text stays, but a label
    # inside the item (□保單號碼 P123 - 456 - 789) anchors its value
    # just like a non-checkbox inline label, and no standalone
    # pattern is exempt.
    for it in out:
        s = it.get("str", "")
        if s.strip() in faker.fakes:
            continue            # pass-1 whole-item fake, don't re-fake
        checkbox = "□" in s
        protected = []          # inline fakes, placeholder-shielded
        # Label candidates: known labels plus any generic tail-人
        # role (見證人/保證人...), earliest first, longest at the
        # same position first so compound labels win over their
        # bare-role prefix.
        candidates = []
        for label, category in VALUE_LABELS:
            idx = s.find(label)
            if idx >= 0:
                candidates.append((idx, -len(label), label, category))
        for gm in GENERIC_ROLE_RE.finditer(s):
            role = gm.group(1)
            if generic_role(role) and not any(
                    c[0] == gm.start() and c[2] == role
                    for c in candidates):
                candidates.append((gm.start(), -len(role), role, "name"))
        candidates.sort()
        full_head = re.split(r"[：:\s　]", s.strip(), maxsplit=1)[0]
        full_head = QUALIFIER_RE.sub("", full_head) \
            if full_head.endswith(("）", ")")) else full_head
        for idx, _neglen, label, category in candidates:
            if bare_label(full_head.lstrip("□☑✔")) \
                    and idx < len(full_head) \
                    and not full_head.endswith(label):
                # Candidate buried inside a compound label head but
                # not its defining suffix (生日 inside bare
                # 被保險人出生日期, rest 期): faking it corrupts
                # the label. The suffix candidate handles the value.
                continue
            rest = s[idx + len(label):]
            # Optional parenthetical qualifier between label and
            # separator: 姓名（英文）：John Michael Smith -- without
            # consuming it the value token cut at the first space
            # and the English tail leaked (Auditor FIX).
            if re.fullmatch(r"\s*[（(][^）)0-9]{1,16}[）)][：:\s]*", rest):
                continue        # label + qualifier only, no value
            m = re.match(r"^(\s*[（(][^）)0-9]{1,16}[）)])?([：:\s]*)(.+)$",
                         rest)
            if not m or not m.group(3).strip("：: \t　"):
                continue        # empty value (姓名： alone): the colon
                                # itself must not be faked as a value
            qualifier, sep, value = m.group(1) or "", m.group(2), m.group(3)
            head = re.split(r"[：:\s　]", s[idx:], maxsplit=1)[0]
            head_label = bare_label(head)
            if not sep and (any(
                    l != label and (label + value).startswith(l)
                    for l, _ in VALUE_LABELS)
                    or any(value.startswith(l) for l, _ in VALUE_LABELS)
                    or (head_label and head_label[0] != label)):
                # Bare role/address prefix of a compound label item
                # (被保險人身分證號碼 / 受益人姓名 / 戶籍地址 alone,
                # generic 申請人姓名 / 配偶姓名): the rest completes
                # a longer label, it is not a value -- never fake
                # the label itself; the suffix label handles it.
                # head_label also covers overlap compounds where
                # the candidate shares a character with the suffix
                # label (居住地 in 居住地址, 遷入地 in 遷入地址:
                # rest is just 址, which faked as a 1-char address
                # and corrupted the label).
                continue
            if category == "name" and not sep and value.startswith(
                    ("已", "與", "關係", "告知", "招攬", "說明", "聲明",
                     "須知", "注意", "權益", "簽名", "簽章")):
                continue        # 業務員告知書 / 要保人與被保險人關係: not a name
            if category == "address" and not sep and (
                    value.startswith(("已", "證明", "文件", "謄本",
                                      "確認", "核對"))
                    or (label.endswith("地")
                        and value.startswith("址"))):
                # 現住地已確認 / 公司營業所在地證明已附 / 居住地址
                # 證明 (居住地 candidate, rest 址證明): a noun
                # phrase or option text, not an address value --
                # never fake the label's tail. An address attached
                # with no separator (現住地台北市...) still fakes.
                continue
            if label == "戶籍" and not sep and not qualifier:
                continue        # 戶籍謄本已附 is a noun phrase, not 戶籍：addr
            if category in SEGMENT_CATEGORIES or category in ("phone", "email"):
                # Value must start alnum/+/( -- Chinese option text
                # after a label word (□卡號已核對 / 電話已確認) is
                # not a value and stays untouched.
                if not re.match(r"[A-Za-z0-9+(（]", value):
                    continue
            elif checkbox and not sep and not qualifier:
                continue        # name/address/birth need a separator
            if category == "phone":
                # Space-separated landline (02 1234 5678) is one
                # value; the plain token cut would fake only the
                # area code and leak the subscriber part.
                pm = re.match(r"\+?[\(（]?\d[\d()（）\- ./／\t－‐‑‒–—―−　]*\d", value)
                if pm:
                    value = pm.group(0)
                else:
                    cut = TOKEN_END.search(value)
                    if cut:
                        value = value[:cut.start()]
            elif category in SEGMENT_CATEGORIES:
                # Eat the whole SEP-joined segment string, tail
                # included; stop before trailing option text.
                value = SEGMENT_VALUE_RE.match(value).group(0)
            elif category == "name" and re.match(r"[A-Za-z]", value):
                # English name fakes WHOLE (Auditor FIX: token cut
                # masked only the first token, Smith/Ann Lee leaked).
                # After a colon the whole Latin token run is the
                # name; after a bare space (checkbox anchor) only
                # capitalised tokens continue it, so trailing
                # option words stay. Chinese text always stops it.
                if "：" in sep or ":" in sep or "英文" in label \
                        or "英文" in qualifier or "nglish" in qualifier:
                    vm = re.match(
                        r"[A-Za-z][A-Za-z.'-]*(?:[ \t]+[A-Za-z][A-Za-z.'-]*)*",
                        value)
                else:
                    vm = re.match(
                        r"[A-Za-z][A-Za-z.'-]*"
                        r"(?:[ \t]+(?:[A-Z][A-Za-z.'-]*"
                        r"|(?:(?:van|von|de|der|den|la|le|di)[ \t]+)+"
                        r"[A-Z][A-Za-z.'-]*))*", value)
                value = vm.group(0)
            elif category == "birth" and re.match(r"\d", value):
                vm = re.match(r"\d+(?:" + SEP + r"\d+)*", value)
                value = vm.group(0)
            elif category == "address" and checkbox:
                # □居住地 台北市...路1號 已確認: address may contain
                # spaces, but trailing option text is not address.
                cut = re.search(r"\s+(?=□|已確認|已核對|已說明)", value)
                if cut:
                    value = value[:cut.start()]
            elif category != "address":
                cut = TOKEN_END.search(value)
                if cut:
                    value = value[:cut.start()]
            if value.strip() and value.strip() not in faker.fakes:
                a = idx + len(label) + len(qualifier) + len(sep)
                # Compound inline label (申請人姓名：/配偶姓名：/
                # 申請人身分證字號：): the suffix label anchors the
                # value, the role prefix before it owns the person
                # sequence, so name/ID/birth of one role stay one
                # person. Checkbox marker before the prefix is not
                # part of the role.
                prefix = s[:idx].strip("□☑✔ \t　")
                role = role_of(label) or role_of(prefix)
                fake = faker.fake(category, value.strip(), role)
                # Shield the fake from the pattern sweep: a plate
                # pattern would otherwise re-fake the head segment
                # of an engine fake (ZZZ000 - 000001).
                protected.append(fake)
                s = (s[:a] + f"\ue000{len(protected) - 1}\ue001"
                     + s[a + len(value):])
            break
        s = _apply_patterns(s, faker)
        for i, fake in enumerate(protected):
            s = s.replace(f"\ue000{i}\ue001", fake)
        it["str"] = s
    return out

if __name__ == "__main__":
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    items = data["items"] if isinstance(data, dict) else data
    result = {"items": deidentify(items)}
    json.dump(result, open(sys.argv[2], "w", encoding="utf-8"),
              ensure_ascii=False)
    print(f"items={len(items)}")
