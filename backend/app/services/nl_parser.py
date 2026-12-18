"""Deterministic natural-language -> ReportConfig parser.

Used when no LLM is configured and as a fallback when an LLM answer fails validation.
It only ever emits field keys / operators from the metadata registry, so its output goes through
exactly the same validation as anything a user builds by hand.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from app.services.metadata_service import FieldMeta, ModuleMeta

LookupProvider = Callable[[str], list[str]]

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45,
    "fifty": 50, "sixty": 60, "ninety": 90, "hundred": 100,
}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTHS["sept"] = 9
MONTH_RE = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)"

# (pattern, weight); order of the dict = tie-break priority (more specific first)
MODULE_KEYWORDS: dict[str, list[tuple[str, int]]] = {
    "violation": [(r"violations?", 7), (r"penalt", 3), (r"severity", 3)],
    "compliance": [(r"compliance|statutory|submissions?|filings?|returns? filed", 6)],
    "payroll": [(r"payroll|wages?|salary|salaries|net pay|gross pay|payslip", 6), (r"\bpf\b|\besi\b", 3)],
    "attendance": [(r"attendance", 6), (r"overtime|\bot\b", 4), (r"\bshifts?\b", 3), (r"punch", 4),
                   (r"\bpresent\b|\babsent\b", 3), (r"man-?days", 4), (r"working hours", 4)],
    "work_order": [(r"work\s*orders?", 6), (r"\bwos?\b", 3)],
    "contractor_licence": [(r"licen[cs]es?", 5), (r"renewal", 4)],
    "employee": [(r"employees?|workers?|workforce|manpower|headcount|strength|joined|joining|joiners|staff", 4),
                 (r"gender|designation", 2)],
    "contractor": [(r"contractors?|vendors?|agenc(?:y|ies)", 3), (r"\bpan\b|gstin", 3)],
    "organization": [(r"legal entit|organi[sz]ation|hierarchy", 5)],
}

SUMMARY_RE = re.compile(r"\b(summary|summari[sz]e|strength|count|how many|number of|total|totals|headcount|statistics|"
                        r"distribution|breakdown)\b")
CHART_RE = re.compile(r"\b(chart|graph|visuali[sz]e|plot|pie|trend)\b")
ENTITY_NOUNS = r"(violations?|employees?|workers?|records?|items?|contractors?|licen[cs]es?|work orders?|submissions?|absences?)"

# fields whose distinct values may be matched by a distinctive single word (e.g. "Trichy" -> "Trichy Plant")
TOKEN_MATCH_FIELDS = {"unit_name", "contractor_name", "legal_entity_name", "group_name"}
STOP_TOKENS = {"plant", "unit", "services", "service", "enterprises", "ltd", "pvt", "private", "limited", "the", "and",
               "labour", "contractors", "contractor", "manpower", "agency", "works", "solutions", "industrial",
               "technical", "facility", "staffing", "logistics", "security", "housekeeping", "engineering", "sri"}
NEGATIONS = re.compile(r"(?:\bnot|\bnon|\bexcluding|\bexcept|\bother than|\bwithout)\W+(?:\w+\W+){0,1}$")
SKIP_VALUES = {"none", "other", "a", "b", "c", "g"}

MONTH_FIELDS = {"attendance": "attendance_month", "payroll": "payroll_month", "compliance": "compliance_period"}


@dataclass
class ParseResult:
    module: str
    config: dict
    name: str
    explanation: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    confidence: float = 0.5


def normalize(text: str) -> str:
    t = text.lower().strip()
    t = t.replace("license", "licence").replace("’", "'")
    t = re.sub(r"\b(" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + r")\b",
               lambda m: str(NUMBER_WORDS[m.group(1)]), t)
    t = re.sub(r"\s+", " ", t)
    return t


def detect_module(text: str, modules: dict[str, ModuleMeta]) -> tuple[str | None, float, str]:
    scores: list[tuple[int, int, str, str]] = []
    for prio, (key, pats) in enumerate(MODULE_KEYWORDS.items()):
        if key not in modules:
            continue
        score, hit = 0, ""
        for pat, w in pats:
            m = re.search(pat, text)
            if m:
                score += w
                hit = hit or m.group(0)
        if score:
            scores.append((score, -prio, key, hit))
    if not scores:
        return None, 0.0, ""
    scores.sort(reverse=True)
    best = scores[0]
    conf = min(1.0, best[0] / 8)
    return best[2], conf, best[3]


class _Spans:
    def __init__(self):
        self.taken: list[tuple[int, int]] = []

    def free(self, a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in self.taken)

    def take(self, a: int, b: int) -> None:
        self.taken.append((a, b))


def _phrases(f: FieldMeta) -> list[str]:
    out = {f.display_name.lower(), f.key.replace("_", " ")}
    out.update(f.synonyms)
    return sorted((p for p in out if p), key=len, reverse=True)


def find_field_mentions(text: str, module: ModuleMeta, predicate=lambda f: True) -> list[tuple[int, FieldMeta, str]]:
    found: list[tuple[int, FieldMeta, str]] = []
    spans = _Spans()
    cands = []
    for f in module.fields.values():
        if not predicate(f):
            continue
        for p in _phrases(f):
            for m in re.finditer(r"\b" + re.escape(p) + r"\b", text):
                cands.append((m.end() - m.start(), m.start(), m.end(), f, p))
    for _len, a, b, f, p in sorted(cands, key=lambda c: (-c[0], c[1])):
        if spans.free(a, b):
            spans.take(a, b)
            found.append((a, f, p))
    return sorted(found, key=lambda x: x[0])


def _cond(fieldk, op, value=None, value2=None):
    return {"type": "condition", "field": fieldk, "operator": op, "value": value, "value2": value2}


def _month_range(y: int, m: int) -> tuple[str, str]:
    return date(y, m, 1).isoformat(), date(y, m, calendar.monthrange(y, m)[1]).isoformat()


class RuleParser:
    def __init__(self, modules: dict[str, ModuleMeta], lookup: LookupProvider | None = None, today: date | None = None):
        self.modules = modules
        self.lookup = lookup or (lambda _k: [])
        self.today = today or date.today()

    # ------------------------------------------------------------------ helpers
    def _date_field(self, text: str, module: ModuleMeta, near: int | None = None) -> FieldMeta | None:
        dates = [f for f in module.fields.values() if f.data_type in ("date", "datetime") and f.filterable]
        if not dates:
            return None
        hints = [("expir", ("expire", "expiry", "expiring", "end date")), ("join", ("joined", "joining", "doj")),
                 ("identified", ("identified",)), ("raised", ("identified",)), ("due", ("due",)),
                 ("submitted", ("submitted",)), ("submission", ("submitted",)), ("registered", ("registered",)),
                 ("birth", ("dob", "birth")), ("issued", ("issue",)), ("renew", ("renewal",))]
        window = text if near is None else text[max(0, near - 60): near + 20]
        for needle, syns in hints:
            if needle in window:
                for f in dates:
                    blob = " ".join(f.synonyms) + " " + f.display_name.lower()
                    if any(s in blob for s in syns):
                        return f
        for needle, syns in hints:
            if needle in text:
                for f in dates:
                    blob = " ".join(f.synonyms) + " " + f.display_name.lower()
                    if any(s in blob for s in syns):
                        return f
        defaults = [f for f in dates if f.is_default and f.data_type == "date"]
        return (defaults or dates)[0]

    def _numeric_field(self, text: str, module: ModuleMeta, pos: int, unit_word: str | None) -> FieldMeta | None:
        nums = [f for f in module.fields.values() if f.data_type in ("integer", "decimal") and f.filterable]
        before = text[max(0, pos - 50):pos]
        best = None
        for f in nums:
            for p in _phrases(f):
                idx = before.rfind(p)
                if idx >= 0 and (best is None or idx > best[0]):
                    best = (idx, f)
        if best:
            return best[1]
        after = text[pos: pos + 60]
        for f in nums:
            for p in _phrases(f):
                if re.search(r"\b" + re.escape(p) + r"\b", after):
                    return f
        if unit_word:
            if unit_word.startswith("hour"):
                return module.fields.get("overtime_hours") if "overtime" in text or " ot " in f" {text} " else module.fields.get("working_hours")
            if unit_word.startswith("year"):
                return module.fields.get("age")
            if unit_word.startswith("point"):
                return module.fields.get("violation_points")
            if unit_word.startswith("day"):
                return next((f for f in nums if "days" in f.key), None)
        return None

    def _entity_group(self, text: str, module: ModuleMeta) -> str | None:
        for key, pat in (("contractor_name", r"contractors?"), ("unit_name", r"\bunits?\b"),
                         ("employee_code", r"employees?|workers?"), ("department_name", r"departments?")):
            f = module.fields.get(key)
            if f and f.groupable and re.search(pat, text):
                return key
        return None

    # ------------------------------------------------------------------ filters
    def parse_filters(self, text: str, module: ModuleMeta, spans: _Spans | None = None) -> tuple[list[dict], list[str], list[dict]]:
        spans = spans or _Spans()
        conds: list[dict] = []
        notes: list[str] = []
        having: list[dict] = []
        t = text

        def add(c: dict, note: str, a: int, b: int):
            conds.append(c)
            notes.append(note)
            spans.take(a, b)

        # relative ranges ------------------------------------------------
        for m in re.finditer(r"(?:within|in|over)\s+(?:the\s+)?(?:next\s+)?(\d+)\s+days?|next\s+(\d+)\s+days?", t):
            if not spans.free(m.start(), m.end()):
                continue
            n = int(m.group(1) or m.group(2))
            f = self._date_field(t, module, m.start())
            if not f:
                continue
            past = re.search(r"\bexpired\b", t) and not re.search(r"expir(?:e|es|ing)\b", t)
            if past:
                add(_cond(f.key, "between", f"@today-{n}", "@today"), f"{f.display_name} in the last {n} days", m.start(), m.end())
            else:
                add(_cond(f.key, "between", "@today", f"@today+{n}"), f"{f.display_name} between today and {n} days from today",
                    m.start(), m.end())
        for m in re.finditer(r"(?:last|past|previous)\s+(\d+)\s+days?", t):
            if not spans.free(m.start(), m.end()):
                continue
            n = int(m.group(1))
            f = self._date_field(t, module, m.start())
            if f:
                add(_cond(f.key, "between", f"@today-{n}", "@today"), f"{f.display_name} in the last {n} days", m.start(), m.end())
        for pat, a_tok, b_tok, label in ((r"\bthis month\b", "@month_start", "@month_end", "this month"),
                                         (r"\b(?:last|previous) month\b", "@prev_month_start", "@prev_month_end", "previous month"),
                                         (r"\bthis year\b", "@year_start", "@year_end", "this year")):
            for m in re.finditer(pat, t):
                if not spans.free(m.start(), m.end()):
                    continue
                mf = MONTH_FIELDS.get(module.key)
                if mf and "month" in label and module.fields.get(mf) and module.key != "attendance":
                    tok = "@current_month" if label == "this month" else "@prev_month"
                    add(_cond(mf, "eq", tok), f"{module.fields[mf].display_name} = {label}", m.start(), m.end())
                    continue
                f = self._date_field(t, module, m.start())
                if f:
                    add(_cond(f.key, "between", a_tok, b_tok), f"{f.display_name} in {label}", m.start(), m.end())
        for pat, tok, label in ((r"\btoday\b", "@today", "today"), (r"\byesterday\b", "@today-1", "yesterday")):
            for m in re.finditer(pat, t):
                if spans.free(m.start(), m.end()):
                    f = self._date_field(t, module, m.start())
                    if f:
                        add(_cond(f.key, "eq", tok), f"{f.display_name} = {label}", m.start(), m.end())

        # explicit dates: "after 15 january 2026", "before 2026-03-01"
        date_pat = (rf"(?:\b(after|since|from|before|until|till|on|by)\s+)?(?:\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{MONTH_RE}\b\s*,?\s*(\d{{4}})"
                    r"|\b(\d{4})-(\d{2})-(\d{2})\b)")
        for m in re.finditer(date_pat, t):
            if not spans.free(m.start(), m.end()):
                continue
            prep = m.group(1) or "on"
            if m.group(2):
                d = date(int(m.group(4)), MONTHS[m.group(3)], int(m.group(2)))
            else:
                d = date(int(m.group(5)), int(m.group(6)), int(m.group(7)))
            f = self._date_field(t, module, m.start())
            if not f:
                continue
            op = {"after": "gt", "since": "gte", "from": "gte", "before": "lt", "until": "lte", "till": "lte", "by": "lte"}.get(prep, "eq")
            add(_cond(f.key, op, d.isoformat()), f"{f.display_name} {op} {d:%d-%b-%Y}", m.start(), m.end())
        # month + year: "for december 2026", "after january 2026"
        for m in re.finditer(rf"(?:\b(after|since|from|before|until|for|in|during|of)\s+)?\b{MONTH_RE}\b\s*,?\s*(\d{{4}})", t):
            if not spans.free(m.start(), m.end()):
                continue
            prep = m.group(1) or "for"
            y, mo = int(m.group(3)), MONTHS[m.group(2)]
            first, last = _month_range(y, mo)
            mf = MONTH_FIELDS.get(module.key)
            if prep in ("for", "in", "during", "of") and mf and module.fields.get(mf) and module.key != "attendance":
                add(_cond(mf, "eq", f"{y}-{mo:02d}"), f"{module.fields[mf].display_name} = {y}-{mo:02d}", m.start(), m.end())
                continue
            f = self._date_field(t, module, m.start())
            if not f:
                continue
            label = f"{calendar.month_name[mo]} {y}"
            if prep in ("after",):
                add(_cond(f.key, "gt", last), f"{f.display_name} after {label} (i.e. after {date.fromisoformat(last):%d-%b-%Y})",
                    m.start(), m.end())
            elif prep in ("since", "from"):
                add(_cond(f.key, "gte", first), f"{f.display_name} on or after 01-{calendar.month_abbr[mo]}-{y}", m.start(), m.end())
            elif prep in ("before",):
                add(_cond(f.key, "lt", first), f"{f.display_name} before {label}", m.start(), m.end())
            elif prep in ("until",):
                add(_cond(f.key, "lte", last), f"{f.display_name} up to end of {label}", m.start(), m.end())
            else:
                add(_cond(f.key, "between", first, last), f"{f.display_name} in {label}", m.start(), m.end())
        # bare year: "in 2026"
        for m in re.finditer(r"\b(in|during|for|since|after|before)\s+(20\d{2})\b", t):
            if not spans.free(m.start(), m.end()):
                continue
            y = int(m.group(2))
            f = self._date_field(t, module, m.start())
            if not f:
                continue
            p = m.group(1)
            if p in ("since",):
                add(_cond(f.key, "gte", f"{y}-01-01"), f"{f.display_name} since {y}", m.start(), m.end())
            elif p == "after":
                add(_cond(f.key, "gt", f"{y}-12-31"), f"{f.display_name} after {y}", m.start(), m.end())
            elif p == "before":
                add(_cond(f.key, "lt", f"{y}-01-01"), f"{f.display_name} before {y}", m.start(), m.end())
            else:
                add(_cond(f.key, "between", f"{y}-01-01", f"{y}-12-31"), f"{f.display_name} in {y}", m.start(), m.end())

        # numeric comparisons ---------------------------------------------
        cmp_pat = (r"(more than|greater than|higher than|above|over|exceeding|at least|minimum of|less than|fewer than|"
                   r"below|under|at most|maximum of|>=|<=|>|<|between)\s+(\d+(?:\.\d+)?)(?:\s*(?:and|to|-)\s*(\d+(?:\.\d+)?))?"
                   r"((?:\s+[a-z-]+){0,3})")
        for m in re.finditer(cmp_pat, t):
            if not spans.free(m.start(), m.end()):
                continue
            word, v1 = m.group(1), float(m.group(2))
            v2 = float(m.group(3)) if m.group(3) else None
            tail = (m.group(4) or "").strip()
            op = {"more than": "gt", "greater than": "gt", "higher than": "gt", "above": "gt", "over": "gt",
                  "exceeding": "gt", ">": "gt", "at least": "gte", "minimum of": "gte", ">=": "gte", "less than": "lt",
                  "fewer than": "lt", "below": "lt", "under": "lt", "<": "lt", "at most": "lte", "maximum of": "lte",
                  "<=": "lte", "between": "between"}[word]
            if op == "between" and v2 is None:
                continue
            ent = re.search(r"\b" + ENTITY_NOUNS + r"\b", tail)
            unit_word = tail.split()[0] if tail else None
            pre = t[max(0, m.start() - 25):m.start()]
            if ent is not None or "having" in pre:
                having.append({"aggregate": "count__all", "operator": op, "value": v1, "value2": v2})
                notes.append(f"Number of records {word} {m.group(2)}" + (f" and {m.group(3)}" if v2 else ""))
                # only consume "more than 5" - statuses in the tail ("open violations") still need matching
                spans.take(m.start(), m.start() + len(m.group(1)) + 1 + len(m.group(2)))
                continue
            f = self._numeric_field(t, module, m.start(), unit_word)
            if f is None:
                continue
            num = int(v1) if f.data_type == "integer" else v1
            if module.key == "attendance" and f.key in ("overtime_hours", "working_hours") and op in ("gt", "gte") and v1 > 16:
                # nobody works > 16 hours in one shift -> the user means a period total per employee
                having.append({"aggregate": f"sum__{f.key}", "operator": op, "value": v1, "value2": v2})
                notes.append(f"Total {f.display_name} per employee {word} {m.group(2)} (single shifts cannot exceed 16 hours)")
                spans.take(m.start(), m.end())
                continue
            if op == "between":
                add(_cond(f.key, "between", num, int(v2) if f.data_type == "integer" else v2),
                    f"{f.display_name} between {m.group(2)} and {m.group(3)}", m.start(), m.end())
            else:
                add(_cond(f.key, op, num), f"{f.display_name} {word} {m.group(2)}", m.start(), m.end())

        # lookup values ----------------------------------------------------
        cands = []
        for f in module.fields.values():
            if not f.filterable or not f.lookup:
                continue
            values = (f.lookup.get("values") or []) if f.lookup.get("type") == "static" else self.lookup(f.key)
            for v in values:
                if not isinstance(v, str) or v.lower() in SKIP_VALUES or len(v) < 3:
                    continue
                for mm in re.finditer(r"\b" + re.escape(v.lower()) + r"\b", t):
                    cands.append((len(v), mm.start(), mm.end(), f, v, True))
                if f.key in TOKEN_MATCH_FIELDS:
                    for tok in re.findall(r"[a-z]+", v.lower()):
                        if len(tok) >= 4 and tok not in STOP_TOKENS:
                            for mm in re.finditer(r"\b" + re.escape(tok) + r"\b", t):
                                cands.append((len(tok) - 0.5, mm.start(), mm.end(), f, v, False))
        chosen: dict[str, dict] = {}
        neg: dict[str, bool] = {}
        for _l, a, b, f, v, _exact in sorted(cands, key=lambda c: (-c[0], -int(c[3].is_default), c[3].display_order)):
            if not spans.free(a, b):
                continue
            spans.take(a, b)
            chosen.setdefault(f.key, {"field": f, "values": []})
            if v not in chosen[f.key]["values"]:
                chosen[f.key]["values"].append(v)
            if NEGATIONS.search(t[max(0, a - 25):a]):
                neg[f.key] = True
        for key, info in chosen.items():
            f, vals = info["field"], info["values"]
            if key == "compliance_status" and vals == ["Pending"]:
                vals = ["Pending", "Overdue"]
                notes.append("'Pending' compliance includes items that are already overdue")
            if key == "closure_status" and vals == ["Open"]:
                vals = ["Open", "In Progress"]
                notes.append("'Open' violations include those in progress")
            negative = neg.get(key, False)
            if len(vals) == 1:
                conds.append(_cond(key, "neq" if negative else "eq", vals[0]))
                notes.append(f"{f.display_name} {'Not Equals' if negative else 'Equals'} {vals[0]}")
            else:
                conds.append(_cond(key, "not_in" if negative else "in", vals))
                notes.append(f"{f.display_name} {'NOT IN' if negative else 'IN'} ({', '.join(vals)})")
        return conds, notes, having

    # ------------------------------------------------------------------ main entry
    def parse(self, prompt: str, module_hint: str | None = None) -> ParseResult:
        text = normalize(prompt)
        module_key, conf, hit = (module_hint, 1.0, "context") if module_hint else detect_module(text, self.modules)
        if module_key is None:
            module_key, conf = "employee", 0.2
        module = self.modules[module_key]
        expl = [f"Module: {module.name}" + (f" (matched '{hit}')" if hit and hit != "context" else "")]
        warnings: list[str] = []
        spans = _Spans()

        # grouping --------------------------------------------------------
        group_by: list[str] = []
        grp_patterns = [r"([a-z]+(?: [a-z]+)?)[- ]wise", r"\b(?:group(?:ed)? by|by|per|for each|each)\s+([a-z]+(?: [a-z]+)?)"]
        for pat in grp_patterns:
            for m in re.finditer(pat, text):
                if re.search(r"sort(?:ed)?\s*$|order(?:ed)?\s*$", text[:m.start()]):
                    continue
                phrase = m.group(1)
                f = self._match_groupable(phrase, module)
                if f and f.key not in group_by:
                    group_by.append(f.key)
                    spans.take(m.start(), m.end())
        if re.search(r"\bmonthly\b|\bmonth[- ]wise\b|\bper month\b|\bby month\b", text):
            mf = MONTH_FIELDS.get(module.key)
            if mf and mf in module.fields and mf not in group_by:
                group_by.insert(0, mf)
        if re.search(r"\bdaily\b|\bday[- ]wise\b|\bper day\b|\bby date\b", text) and "shift_date" in module.fields:
            if "shift_date" not in group_by:
                group_by.insert(0, "shift_date")

        conds, notes, having = self.parse_filters(text, module, spans)
        used = {c["field"] for c in conds}
        if module.key == "contractor_licence" and "is_current" not in used and "historic" not in text:
            conds.append(_cond("is_current", "eq", True))
            notes.append("Current licences only")
        if module.key == "employee" and "employee_status" not in used and re.search(r"strength|headcount|manpower", text):
            conds.append(_cond("employee_status", "eq", "Active"))
            notes.append("Employee strength counts Active employees")
        is_summary = bool(SUMMARY_RE.search(text)) or bool(having)
        if re.search(r"\b(list|details?|all)\b", text) and not re.search(r"\bsummary|strength|count|how many|total\b", text) and not having:
            is_summary = False
        if having and not group_by:
            ent = self._entity_group(text, module)
            if any(h["aggregate"].startswith("sum__") for h in having):
                ent = "employee_code" if "employee_code" in module.fields else ent
            if ent:
                group_by = [ent]
                if ent == "employee_code" and "employee_name" in module.fields:
                    group_by.append("employee_name")
        if is_summary and not group_by:
            ent = self._entity_group(text, module)
            if ent and re.search(r"\b(by|per|wise|each)\b", text):
                group_by = [ent]

        # aggregations ----------------------------------------------------
        aggregations: list[dict] = []
        mentioned = find_field_mentions(text, module)
        if is_summary:
            aggregations.append({"field": "*", "function": "COUNT", "label": "Records"})
            extra = {
                "attendance": [("employee_code", "COUNT_DISTINCT", "Employees"), ("working_hours", "SUM", None),
                               ("overtime_hours", "SUM", None)],
                "payroll": [("employee_code", "COUNT_DISTINCT", "Employees"), ("gross_salary", "SUM", None),
                            ("net_salary", "SUM", None)],
                "violation": [("violation_points", "SUM", None)],
                "work_order": [("approved_manpower", "SUM", None), ("work_order_value", "SUM", None)],
                "employee": [("contractor_name", "COUNT_DISTINCT", "Contractors")] if "unit_name" in group_by else [],
            }.get(module.key, [])
            for fk, fn, label in extra:
                if fk in module.fields and fk not in group_by:
                    aggregations.append({"field": fk, "function": fn, "label": label})
            for _pos, f, _p in mentioned:
                if f.aggregatable and f.data_type in ("integer", "decimal") and f.key not in group_by and \
                        not any(a["field"] == f.key and a["function"] == "SUM" for a in aggregations):
                    aggregations.append({"field": f.key, "function": "SUM", "label": None})
            for h in having:
                fk = h["aggregate"].split("__", 1)[1]
                if h["aggregate"].startswith("sum__") and not any(a["field"] == fk and a["function"] == "SUM" for a in aggregations):
                    aggregations.append({"field": fk, "function": "SUM", "label": None})
            if module.key == "employee" and "count" not in text and re.search(r"strength|headcount", text):
                aggregations[0]["label"] = "Employees"
        elif group_by:
            aggregations.append({"field": "*", "function": "COUNT", "label": "Records"})
            for _pos, f, _p in mentioned:
                if f.aggregatable and f.data_type == "decimal":
                    aggregations.append({"field": f.key, "function": "SUM", "label": None})

        # columns -----------------------------------------------------------
        cols: list[str] = []
        if not is_summary:
            for f in sorted(module.fields.values(), key=lambda x: x.display_order):
                if f.is_default and not f.sensitive and f.key not in group_by:
                    cols.append(f.key)
            for _pos, f, _p in mentioned:
                if f.key not in cols and f.key not in group_by and not f.sensitive:
                    cols.append(f.key)
            for c in conds:
                f = module.fields[c["field"]]
                if c["field"] not in cols and c["field"] not in group_by and not f.sensitive:
                    cols.append(c["field"])

        # sorting -----------------------------------------------------------
        sort: list[dict] = []
        date_conds = [c for c in conds if module.fields[c["field"]].data_type in ("date", "datetime")]
        if is_summary:
            if having:
                sort.append({"field": having[0]["aggregate"], "direction": "desc"})
            elif aggregations and not any(module.fields[g].data_type == "date" or g.endswith("month") or g.endswith("period")
                                          for g in group_by):
                sort.append({"field": "count__all", "direction": "desc"})
        else:
            m = re.search(r"(?:sort(?:ed)?|order(?:ed)?) by ([a-z ]+?)(?: (asc|ascending|desc|descending))?(?:$|[,.])", text)
            if m:
                f = self._match_any(m.group(1), module)
                if f and f.sortable:
                    sort.append({"field": f.key, "direction": "desc" if (m.group(2) or "").startswith("desc") else "asc"})
            if not sort and re.search(r"\b(highest|top|most|maximum|largest)\b", text):
                num = next((f for _p, f, _ in mentioned if f.data_type in ("integer", "decimal")), None)
                if num:
                    sort.append({"field": num.key, "direction": "desc"})
            if not sort and date_conds:
                sort.append({"field": date_conds[0]["field"], "direction": "asc"})
            if not sort and re.search(r"\b(latest|recent|newest)\b", text):
                df = self._date_field(text, module)
                if df:
                    sort.append({"field": df.key, "direction": "desc"})

        # chart -------------------------------------------------------------
        chart = {"type": "none", "x_field": None, "y_fields": []}
        if CHART_RE.search(text) and is_summary and group_by:
            ctype = "pie" if "pie" in text else ("line" if re.search(r"trend|line", text) else "bar")
            y = [a for a in aggregations]
            chart = {"type": ctype, "x_field": group_by[0],
                     "y_fields": [f"{y[0]['function'].lower()}__{'all' if y[0]['field'] == '*' else y[0]['field']}"] if y else []}

        report_type = "SUMMARY" if is_summary else ("GROUPED" if group_by else "TABULAR")
        config = {
            "module": module.key, "report_type": report_type,
            "columns": [{"field": c} for c in cols],
            "filters": {"type": "group", "logic": "AND", "conditions": conds},
            "group_by": group_by, "sort": sort, "aggregations": aggregations, "having": having,
            "options": {"show_subtotals": not (report_type == "SUMMARY" and "employee_code" in group_by), "show_grand_total": True},
            "chart": chart,
        }
        expl.append(f"Report type: {report_type.title()}")
        if group_by:
            expl.append("Grouping: " + " > ".join(module.fields[g].display_name for g in group_by))
        for n in notes:
            expl.append(f"Filter: {n}")
        if aggregations:
            expl.append("Aggregations: " + ", ".join(
                f"{a['function']}({'*' if a['field'] == '*' else module.fields[a['field']].display_name})" for a in aggregations))
        if sort:
            expl.append("Sort: " + ", ".join(f"{s['field']} {s['direction']}" for s in sort))
        if not conds and not having and len(text.split()) > 4:
            warnings.append("No filter conditions were recognised - review the generated configuration.")
        conf = round(min(1.0, conf * 0.6 + 0.1 * min(4, len(conds) + len(group_by) + len(having))), 2)
        name = re.sub(r"^(show|list|get|give me|display|create|generate|find)\s+(me\s+)?(a\s+|an\s+|the\s+)?", "", prompt.strip(), flags=re.I)
        name = (name[:1].upper() + name[1:]).rstrip(".?!")[:120] if name else module.name
        return ParseResult(module=module.key, config=config, name=name, explanation=expl, warnings=warnings, confidence=conf)

    def _match_groupable(self, phrase: str, module: ModuleMeta) -> FieldMeta | None:
        phrase = phrase.strip()
        best = None
        for f in module.fields.values():
            if not f.groupable:
                continue
            for p in _phrases(f):
                p_clean = p.replace("-wise", "")
                if phrase == p_clean or phrase.endswith(" " + p_clean) or phrase.startswith(p_clean + " ") or \
                        (len(p_clean) > 3 and phrase.rstrip("s") == p_clean.rstrip("s")):
                    score = (len(p_clean), int(f.is_default))
                    if best is None or score > best[0]:
                        best = (score, f)
        return best[1] if best else None

    def _match_any(self, phrase: str, module: ModuleMeta) -> FieldMeta | None:
        phrase = phrase.strip()
        for f in module.fields.values():
            for p in _phrases(f):
                if phrase == p or phrase.startswith(p) or p.startswith(phrase):
                    return f
        return None
