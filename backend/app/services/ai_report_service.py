"""AI features: NL report generation, assistant, summaries, anomaly narrative and recommendations.

Safety model
------------
* The LLM never sees physical table/column names and is never asked for SQL.
* It may only answer with a ReportConfig JSON document referencing catalog field keys.
* Every AI-produced config goes through the same validate_config() as user-built reports before
  it is shown, and is only executed after the user confirms it in the UI.
* If no LLM is configured (AI_PROVIDER=rules) or the LLM answer is invalid, the deterministic
  rule engine (nl_parser) is used instead.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pandas as pd
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import CurrentUser, Perm
from app.models.report import ReportAIHistory, ReportExecutionLog, ReportMaster
from app.schemas.report_config import AGG_LABELS, OPERATOR_LABELS, ReportConfig
from app.services import anomaly_service
from app.services.filter_service import DYNAMIC_TOKENS
from app.services.metadata_service import ModuleMeta, registry
from app.services.nl_parser import RuleParser, find_field_mentions, normalize
from app.services.query_builder import validate_config
from app.services.report_service import distinct_values, stream_report

log = logging.getLogger("clms.ai")
SUMMARY_ROW_LIMIT = 50000


# =========================================================================== LLM client
class LLMError(RuntimeError):
    pass


def llm_available() -> bool:
    return settings.ai_enabled


def llm_json(system: str, user: str, max_tokens: int = 1500) -> dict:
    """Call an OpenAI-compatible Chat Completions endpoint and return parsed JSON."""
    if not llm_available():
        raise LLMError("LLM provider is not configured")
    payload = {
        "model": settings.OPENAI_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    try:
        r = httpx.post(f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions", json=payload,
                       headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"}, timeout=settings.AI_TIMEOUT_SECONDS)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise LLMError(f"LLM request failed: {exc}") from exc
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.S)
        if not m:
            raise LLMError("LLM did not return JSON")
        return json.loads(m.group(0))


# =========================================================================== context helpers
def user_modules(db: Session, user: CurrentUser) -> dict[str, ModuleMeta]:
    """Modules with sensitive fields stripped for users lacking the permission."""
    out = {}
    for k, m in registry.load(db).items():
        if user.has(Perm.SENSITIVE_VIEW):
            out[k] = m
        else:
            out[k] = replace(m, fields={fk: f for fk, f in m.fields.items() if not f.sensitive})
    return out


def catalog(modules: dict[str, ModuleMeta], only: str | None = None) -> list[dict]:
    cat = []
    for m in modules.values():
        if only and m.key != only:
            continue
        cat.append({
            "module": m.key, "name": m.name, "description": m.description,
            "fields": [{"key": f.key, "name": f.display_name, "type": f.data_type, "operators": f.operators,
                        "groupable": f.groupable, "aggregations": f.aggregations,
                        **({"values": f.lookup["values"]} if f.lookup and f.lookup.get("type") == "static" else {})}
                       for f in m.fields.values()],
        })
    return cat


def make_lookup(db: Session, user: CurrentUser, modules: dict[str, ModuleMeta]):
    cache: dict[tuple[str, str], list] = {}

    def provider_for(module: ModuleMeta):
        def lookup(field_key: str) -> list[str]:
            f = module.fields.get(field_key)
            if f is None or (f.lookup or {}).get("type") != "distinct":
                return []
            key = (module.key, field_key)
            if key not in cache:
                try:
                    cache[key] = [v for v in distinct_values(db, module, field_key, user) if isinstance(v, str)][:300]
                except Exception:  # noqa: BLE001
                    cache[key] = []
            return cache[key]
        return lookup

    return provider_for


def record(db: Session, user: CurrentUser, action: str, prompt: str | None, response: Any, provider: str,
           status: str = "SUCCESS", error: str | None = None, started: float | None = None,
           report_id: int | None = None) -> None:
    try:
        db.add(ReportAIHistory(user_id=user.id, report_id=report_id, action=action, prompt=(prompt or "")[:4000],
                               response_json=json.loads(json.dumps(response, default=str)) if response is not None else None,
                               provider=provider, status=status, error_message=error,
                               duration_ms=int((time.perf_counter() - started) * 1000) if started else None,
                               created_by=user.id))
        db.commit()
    except Exception:  # noqa: BLE001 - history must never break the feature
        db.rollback()


CONFIG_SCHEMA_TEXT = """ReportConfig JSON:
{
 "module": "<module key>",
 "report_type": "TABULAR" | "GROUPED" | "SUMMARY",
 "columns": [{"field": "<field key>", "label": null}],            // detail columns (TABULAR/GROUPED)
 "filters": {"type":"group","logic":"AND"|"OR","conditions":[
     {"type":"condition","field":"<field key>","operator":"<operator>","value":<v>,"value2":<v2 for between>},
     {"type":"group","logic":"OR","conditions":[...]} ]},
 "group_by": ["<groupable field key>"],
 "sort": [{"field":"<field key or aggregate key>","direction":"asc"|"desc"}],
 "aggregations": [{"field":"<field key or * for COUNT>","function":"COUNT|COUNT_DISTINCT|SUM|AVG|MIN|MAX","label":null}],
 "having": [{"aggregate":"<function lower>__<field key or all>","operator":"gt|gte|lt|lte|eq|neq|between","value":5}],
 "options": {"show_subtotals": true, "show_grand_total": true},
 "chart": {"type":"none|bar|line|pie|kpi","x_field":null,"y_fields":[]}
}
Aggregate keys are "<function lower>__<field>" e.g. "count__all", "sum__net_salary".
Operators: """ + ", ".join(f"{k} ({v})" for k, v in OPERATOR_LABELS.items()) + """
Value for in/not_in is a JSON array. Date values are ISO "YYYY-MM-DD" or dynamic tokens: """ + ", ".join(DYNAMIC_TOKENS) + """
(tokens accept +N/-N day offsets e.g. "@today+45"). Month fields (YYYY-MM) accept "@current_month", "@prev_month"."""


def _sanitize(config: dict, module: ModuleMeta | None, user: CurrentUser) -> tuple[dict, list[str]]:
    """Drop elements that fail validation (rule-engine output only) and report what was dropped."""
    notes: list[str] = []
    for _ in range(3):
        try:
            cfg = ReportConfig.model_validate(config)
        except ValidationError as e:
            return config, [f"Configuration is not valid: {e.errors()[0]['msg']}"]
        errors, _w = validate_config(cfg, module, user)
        if not errors:
            return config, notes
        changed = False
        for err in errors:
            m = re.match(r"filters\.(\d+)$", err.path)
            if m and int(m.group(1)) < len(config["filters"]["conditions"]):
                config["filters"]["conditions"][int(m.group(1))] = None
                changed = True
                notes.append(f"Dropped filter: {err.message}")
            m = re.match(r"columns\[(\d+)\]", err.path)
            if m and int(m.group(1)) < len(config["columns"]):
                config["columns"][int(m.group(1))] = None
                changed = True
                notes.append(f"Dropped column: {err.message}")
        config["filters"]["conditions"] = [c for c in config["filters"]["conditions"] if c is not None]
        config["columns"] = [c for c in config["columns"] if c is not None]
        if not changed:
            return config, notes
    return config, notes


def _validated(config: dict, modules: dict[str, ModuleMeta], user: CurrentUser) -> tuple[dict | None, list[dict]]:
    try:
        cfg = ReportConfig.model_validate(config)
    except ValidationError as e:
        return None, [{"path": ".".join(str(x) for x in err["loc"]), "message": err["msg"]} for err in e.errors()[:10]]
    errors, _w = validate_config(cfg, modules.get(cfg.module), user)
    if errors:
        return None, [e.model_dump() for e in errors]
    return cfg.model_dump(mode="json"), []


# =========================================================================== FEATURE 1: generate
def generate_report(db: Session, user: CurrentUser, prompt: str, module_hint: str | None = None) -> dict:
    started = time.perf_counter()
    modules = user_modules(db, user)
    if module_hint and module_hint not in modules:
        module_hint = None
    provider = "rules"
    result: dict | None = None
    warnings: list[str] = []

    if llm_available():
        try:
            result = _llm_generate(prompt, modules, user, module_hint)
            provider = f"llm:{settings.OPENAI_MODEL}"
        except LLMError as exc:
            warnings.append(f"AI provider unavailable or returned an invalid configuration ({exc}); "
                            "the built-in rule engine was used instead.")
            result = None
    if result is None:
        lookup_for = make_lookup(db, user, modules)
        parser = RuleParser(modules, today=date.today())
        # detect module first so lookups are fetched for the right module only
        from app.services.nl_parser import detect_module

        mk = module_hint or detect_module(normalize(prompt), modules)[0] or "employee"
        parser.lookup = lookup_for(modules[mk])
        pr = parser.parse(prompt, module_hint=mk if module_hint else None)
        cfg, dropped = _sanitize(copy.deepcopy(pr.config), modules.get(pr.module), user)
        result = {"name": pr.name, "description": f"Generated from: \"{prompt.strip()}\"", "config": cfg,
                  "explanation": pr.explanation, "confidence": pr.confidence, "warnings": pr.warnings + dropped}
    final, errors = _validated(result["config"], modules, user)
    out = {
        "provider": provider, "name": result.get("name") or "AI generated report",
        "description": result.get("description"), "config": final or result["config"],
        "explanation": result.get("explanation", []), "confidence": result.get("confidence"),
        "warnings": warnings + result.get("warnings", []),
        "validation": {"valid": not errors, "errors": errors},
        "requires_confirmation": True,
    }
    record(db, user, "GENERATE", prompt, out, provider, "SUCCESS" if not errors else "INVALID", started=started)
    return out


def _llm_generate(prompt: str, modules: dict[str, ModuleMeta], user: CurrentUser, module_hint: str | None) -> dict:
    system = (
        "You are a reporting assistant for a Contract Labour Management System (CLMS). Convert the user's request into "
        "a report configuration. Rules: (1) Use ONLY the module keys, field keys, operators and aggregation functions in "
        "the catalog. (2) Never produce SQL or table names. (3) Prefer dynamic date tokens for relative dates. "
        "(4) Use SUMMARY with group_by + aggregations for counts/totals/strength; GROUPED for listings shown per group; "
        "TABULAR otherwise. (5) Use 'having' for conditions on aggregates (e.g. more than 5 violations per contractor). "
        f"Today is {date.today().isoformat()}.\n\n{CONFIG_SCHEMA_TEXT}\n\nCatalog:\n"
        + json.dumps(catalog(modules, module_hint), separators=(",", ":"))
        + '\n\nRespond with JSON: {"name": str, "description": str, "explanation": [str], "confidence": 0-1, "config": ReportConfig}'
    )
    data = llm_json(system, prompt)
    for attempt in range(2):
        cfg, errors = _validated(data.get("config") or {}, modules, user)
        if cfg is not None:
            data["config"] = cfg
            return data
        if attempt == 0:
            data = llm_json(system, f"{prompt}\n\nYour previous configuration was rejected by the validator:\n"
                                    f"{json.dumps(errors)}\nReturn a corrected JSON response.")
    raise LLMError("configuration failed validation twice")


# =========================================================================== FEATURE 6: NL filters
def parse_filters(db: Session, user: CurrentUser, module_key: str, prompt: str) -> dict:
    started = time.perf_counter()
    modules = user_modules(db, user)
    module = modules.get(module_key)
    if module is None:
        return {"filters": {"type": "group", "logic": "AND", "conditions": []}, "explanation": ["Unknown module"],
                "provider": "rules", "validation": {"valid": False, "errors": [{"path": "module", "message": "Unknown module"}]}}
    provider = "rules"
    filters = None
    explanation: list[str] = []
    if llm_available():
        try:
            data = llm_json(
                "Convert the request into a CLMS report filter group. Use ONLY these fields/operators. "
                f"Today is {date.today().isoformat()}.\n{CONFIG_SCHEMA_TEXT}\nCatalog:\n{json.dumps(catalog(modules, module_key))}\n"
                'Respond with JSON: {"filters": <filter group>, "explanation": [str]}', prompt)
            filters, explanation = data.get("filters"), data.get("explanation", [])
            provider = f"llm:{settings.OPENAI_MODEL}"
        except LLMError:
            filters = None
    if filters is None:
        parser = RuleParser(modules, lookup=make_lookup(db, user, modules)(module))
        conds, notes, _having = parser.parse_filters(normalize(prompt), module)
        logic = "OR" if re.search(r"\bor\b", prompt.lower()) and not re.search(r"\band\b", prompt.lower()) else "AND"
        filters = {"type": "group", "logic": logic, "conditions": conds}
        explanation = [f"Filter: {n}" for n in notes] or ["No filter conditions were recognised."]
    probe = {"module": module_key, "report_type": "TABULAR",
             "columns": [{"field": next(iter(module.fields))}], "filters": filters}
    cfg, errors = _validated(probe, modules, user)
    out = {"filters": cfg["filters"] if cfg else filters, "explanation": explanation, "provider": provider,
           "validation": {"valid": not errors, "errors": errors}}
    record(db, user, "FILTER", prompt, out, provider, started=started)
    return out


# =========================================================================== FEATURE 2: assistant / modify
QUESTION_RE = re.compile(r"^\s*(which|what|how|why|when|can you explain|explain|tell me|is there|should i|do i)\b", re.I)
MODIFY_RE = re.compile(r"\b(add|remove|delete|drop|hide|group|ungroup|sort|order|include|exclude|only|change|rename|"
                       r"filter|chart|graph|summari[sz]e|summary|count|sum|total|average|clear|make it|show as|show it)\b", re.I)
CREATE_RE = re.compile(r"^\s*(create|build|make|generate|show|list|give me|find|display|get)\b", re.I)


def modify_report(db: Session, user: CurrentUser, config: dict, instruction: str) -> dict:
    started = time.perf_counter()
    modules = user_modules(db, user)
    provider = "rules"
    result = None
    if llm_available():
        try:
            result = _llm_modify(config, instruction, modules, user)
            provider = f"llm:{settings.OPENAI_MODEL}"
        except LLMError:
            result = None
    if result is None:
        result = _rule_modify(db, user, modules, config, instruction)
    cfg, errors = _validated(result["config"], modules, user)
    out = {"provider": provider, "reply": result["reply"], "changes": result.get("changes", []),
           "config": cfg or result["config"], "validation": {"valid": not errors, "errors": errors},
           "requires_confirmation": True}
    record(db, user, "MODIFY", instruction, out, provider, started=started)
    return out


def _llm_modify(config: dict, instruction: str, modules: dict[str, ModuleMeta], user: CurrentUser) -> dict:
    mk = config.get("module")
    system = ("You edit CLMS report configurations. Apply the user's instruction to the current configuration and return "
              "the complete updated configuration. Use ONLY catalog field keys and operators; never SQL. "
              f"Today is {date.today().isoformat()}.\n{CONFIG_SCHEMA_TEXT}\nCatalog:\n{json.dumps(catalog(modules, mk))}\n"
              'Respond with JSON: {"reply": "<one paragraph describing what you changed>", "changes": [str], "config": ReportConfig}')
    data = llm_json(system, f"Current configuration:\n{json.dumps(config)}\n\nInstruction: {instruction}")
    cfg, errors = _validated(data.get("config") or {}, modules, user)
    if cfg is None:
        raise LLMError(f"invalid modification: {errors[:2]}")
    data["config"] = cfg
    return data


def _split_fields(text: str, module: ModuleMeta, predicate=lambda f: True) -> list:
    return [f for _p, f, _ph in find_field_mentions(normalize(text), module, predicate)]


def _rule_modify(db: Session, user: CurrentUser, modules: dict[str, ModuleMeta], config: dict, instruction: str) -> dict:
    cfg = copy.deepcopy(config)
    module = modules.get(cfg.get("module"))
    if module is None:
        return {"reply": "The current report has no valid module selected.", "changes": [], "config": cfg}
    text = normalize(instruction)
    changes: list[str] = []
    cfg.setdefault("filters", {"type": "group", "logic": "AND", "conditions": []})
    cfg.setdefault("columns", [])
    cfg.setdefault("group_by", [])
    cfg.setdefault("sort", [])
    cfg.setdefault("aggregations", [])
    name = lambda k: module.fields[k].display_name if k in module.fields else k  # noqa: E731

    handled = False
    if re.search(r"\b(clear|remove|delete) (all )?(the )?filters\b", text) and not re.search(r"filters? (on|for)", text):
        cfg["filters"] = {"type": "group", "logic": "AND", "conditions": []}
        changes.append("Removed all filters")
        handled = True
    elif m := re.search(r"\b(?:remove|delete|drop) (?:the )?filters? (?:on|for) (.+)", text):
        targets = {f.key for f in _split_fields(m.group(1), module)}
        before = len(cfg["filters"]["conditions"])
        cfg["filters"]["conditions"] = [c for c in cfg["filters"]["conditions"]
                                        if c.get("type") == "group" or c.get("field") not in targets]
        if len(cfg["filters"]["conditions"]) != before:
            changes.append("Removed filter(s) on " + ", ".join(name(t) for t in targets))
        handled = True

    if re.search(r"\b(un-?group|remove (the )?grouping|no grouping|without grouping)\b", text):
        cfg["group_by"] = []
        if cfg.get("report_type") == "GROUPED":
            cfg["report_type"] = "TABULAR"
        changes.append("Removed grouping")
        handled = True
    elif m := re.search(r"\b(?:group|grouped|summari[sz]e|break (?:it )?down)(?: (?:this|the|it))?(?: report)?(?: also)? by (.+)", text) \
            or re.search(r"\b([a-z]+)[- ]wise\b", text):
        fields = [f for f in _split_fields(m.group(1), module, lambda f: f.groupable)]
        if not fields:
            from app.services.nl_parser import RuleParser as _RP

            f = _RP(modules)._match_groupable(m.group(1).split(" and ")[0], module)
            fields = [f] if f else []
        if fields:
            keys = [f.key for f in fields]
            cfg["group_by"] = (cfg["group_by"] + [k for k in keys if k not in cfg["group_by"]]) if "also" in text else keys
            if re.search(r"summari[sz]e|count|total", text):
                cfg["report_type"] = "SUMMARY"
                if not cfg["aggregations"]:
                    cfg["aggregations"] = [{"field": "*", "function": "COUNT", "label": "Records"}]
            elif cfg.get("report_type") in (None, "TABULAR"):
                cfg["report_type"] = "GROUPED"
            cfg["columns"] = [c for c in cfg["columns"] if c["field"] not in cfg["group_by"]] or cfg["columns"]
            changes.append("Grouped by " + " > ".join(name(k) for k in cfg["group_by"]))
            handled = True

    if m := re.search(r"\b(?:sort|order)(?:ed)?(?: (?:this|it|the report|the results))? by (.+?)(?: (asc|ascending|desc|descending|highest first|lowest first|latest first|oldest first))?$", text):
        fs_ = _split_fields(m.group(1), module, lambda f: f.sortable)
        agg_keys = {f"{a['function'].lower()}__{'all' if a['field'] == '*' else a['field']}" for a in cfg["aggregations"]}
        direction = "desc" if (m.group(2) or "").startswith(("desc", "highest", "latest")) or "desc" in text else "asc"
        if fs_:
            key = fs_[0].key
            if cfg.get("report_type") == "SUMMARY" and key not in cfg["group_by"]:
                cand = next((k for k in agg_keys if k.endswith("__" + key)), None)
                key = cand or key
            cfg["sort"] = [{"field": key, "direction": direction}]
            changes.append(f"Sorted by {name(fs_[0].key)} ({direction})")
            handled = True
        elif re.search(r"count|records", m.group(1)) and "count__all" in agg_keys:
            cfg["sort"] = [{"field": "count__all", "direction": direction}]
            changes.append(f"Sorted by record count ({direction})")
            handled = True

    if m := re.search(r"\b(?:remove|hide|drop|delete) (?:the )?(?:columns?|fields?) (.+)|\b(?:remove|hide|drop) (.+?) columns?\b", text):
        targets = {f.key for f in _split_fields(m.group(1) or m.group(2), module)}
        if targets:
            cfg["columns"] = [c for c in cfg["columns"] if c["field"] not in targets]
            changes.append("Removed column(s): " + ", ".join(name(t) for t in targets))
            handled = True
    elif m := re.search(r"\b(?:add|include|show)(?: the)? (?:columns?|fields?) (.+)|\b(?:add|include) (.+?) (?:columns?|fields?)\b", text):
        new = [f for f in _split_fields(m.group(1) or m.group(2), module) if not any(c["field"] == f.key for c in cfg["columns"])]
        for f in new:
            cfg["columns"].append({"field": f.key})
        if new:
            changes.append("Added column(s): " + ", ".join(f.display_name for f in new))
            handled = True

    if m := re.search(r"\b(sum|total|average|avg|maximum|max|minimum|min|distinct count|count) of (.+)", text):
        fn = {"sum": "SUM", "total": "SUM", "average": "AVG", "avg": "AVG", "maximum": "MAX", "max": "MAX", "minimum": "MIN",
              "min": "MIN", "count": "COUNT", "distinct count": "COUNT_DISTINCT"}[m.group(1)]
        for f in _split_fields(m.group(2), module):
            if fn in f.aggregations:
                cfg["aggregations"].append({"field": f.key, "function": fn, "label": None})
                changes.append(f"Added {AGG_LABELS[fn]} of {f.display_name}")
                handled = True

    if re.search(r"\b(make it|convert (it )?to|as) a? ?summary\b", text) and cfg.get("report_type") != "SUMMARY":
        cfg["report_type"] = "SUMMARY"
        if not cfg["aggregations"]:
            cfg["aggregations"] = [{"field": "*", "function": "COUNT", "label": "Records"}]
        changes.append("Converted to a summary report")
        handled = True

    if m := re.search(r"\b(bar|line|pie|kpi)?\s*(chart|graph)\b", text):
        ctype = m.group(1) or "bar"
        x = cfg["group_by"][0] if cfg["group_by"] else None
        aggs = cfg["aggregations"]
        if x and aggs:
            a = aggs[0]
            cfg["chart"] = {"type": ctype, "x_field": x,
                            "y_fields": [f"{a['function'].lower()}__{'all' if a['field'] == '*' else a['field']}"]}
            if cfg.get("report_type") != "SUMMARY":
                cfg["report_type"] = "SUMMARY"
            changes.append(f"Added a {ctype} chart of {name(x)}")
        else:
            changes.append("A chart needs grouping and an aggregation - group the report first (e.g. 'group by unit').")
        handled = True

    if not handled or re.search(r"\b(add (a )?filter|filter|only|where|with|for|exclude|excluding|from)\b", text):
        parser = RuleParser(modules, lookup=make_lookup(db, user, modules)(module))
        conds, notes, having = parser.parse_filters(text, module)
        existing = {json.dumps(c, sort_keys=True) for c in cfg["filters"]["conditions"]}
        added = [c for c in conds if json.dumps(c, sort_keys=True) not in existing]
        if added:
            if re.search(r"\bor\b", text) and cfg["filters"]["conditions"]:
                cfg["filters"]["conditions"].append({"type": "group", "logic": "OR", "conditions": added})
            else:
                cfg["filters"]["conditions"].extend(added)
            changes.extend(f"Added filter: {n}" for n in notes)
            handled = True
        if having and cfg.get("report_type") == "SUMMARY":
            cfg.setdefault("having", []).extend(having)
            changes.append("Added aggregate condition")
            handled = True
    if not changes:
        reply = ("I could not map that instruction to this report. Try e.g. 'add a filter for active employees', "
                 "'group this report by contractor', 'sort by joining date descending', 'add column designation', "
                 "'show as a bar chart' or 'remove all filters'.")
    else:
        reply = "I updated the configuration: " + "; ".join(changes) + ". Review and apply the changes."
    return {"reply": reply, "changes": changes, "config": cfg}


def field_recommendations(module: ModuleMeta, topic: str) -> str:
    dims = [f.display_name for f in module.fields.values() if f.groupable][:6]
    measures = [f.display_name for f in module.fields.values() if f.aggregatable and f.data_type in ("integer", "decimal")][:6]
    defaults = [f.display_name for f in module.fields.values() if f.is_default][:8]
    lines = [f"For a {topic or module.name} report use the **{module.name}** module.",
             "Recommended columns: " + ", ".join(defaults) + "."]
    if dims:
        lines.append("Useful grouping fields: " + ", ".join(dims) + ".")
    if measures:
        lines.append("Measures to total/average: " + ", ".join(measures) + ".")
    return " ".join(lines)


def chat(db: Session, user: CurrentUser, message: str, config: dict | None = None) -> dict:
    """Conversational assistant: answers questions, generates or modifies report configurations."""
    started = time.perf_counter()
    modules = user_modules(db, user)
    text = normalize(message)
    has_cfg = bool(config and config.get("module") in modules)
    if re.search(r"\bexplain\b.*\b(result|report|output|data)\b|\bsummari[sz]e (the |this )?(result|report|data)", text) and has_cfg:
        try:
            s = summarize(db, user, ReportConfig.model_validate(config), {})
            return {"action": "answer", "reply": s["summary"], "highlights": s.get("highlights", []), "provider": s["provider"]}
        except Exception as exc:  # noqa: BLE001
            return {"action": "answer", "reply": f"I could not run the current report to explain it: {exc}", "provider": "rules"}
    if QUESTION_RE.search(text):
        if re.search(r"\b(which|what) (fields|columns)\b", text):
            from app.services.nl_parser import detect_module

            mk = detect_module(text, modules)[0] or (config or {}).get("module") or "employee"
            if "performance" in text and "contractor" in text:
                mk = "violation"
            topic = re.sub(r"^.*?\bfor (an? )?", "", text).strip(" ?") if " for " in text else ""
            reply = field_recommendations(modules[mk], topic)
            if "performance" in text and "contractor" in text:
                reply += (" Contractor performance is best measured as a summary grouped by Contractor with Count of "
                          "violations, Sum of Violation Points and Average Days Open; combine with the Pending Compliance "
                          "and Contractor-wise Wage Summary templates for a complete view.")
            gen = generate_report(db, user, message if mk != "violation" else "contractor-wise violation summary")
            out = {"action": "answer", "reply": reply, "config": gen["config"], "provider": gen["provider"],
                   "explanation": gen["explanation"]}
            record(db, user, "CHAT", message, out, out["provider"], started=started)
            return out
        gen = generate_report(db, user, re.sub(r"^\s*(how (can|do|should) i|what is the best way to)\s+", "", message, flags=re.I))
        mod = modules[gen["config"]["module"]]
        steps = [f"1. Choose the **{mod.name}** module."]
        filt = [e.replace("Filter: ", "") for e in gen["explanation"] if e.startswith("Filter:")]
        if filt:
            steps.append("2. Add filters: " + "; ".join(filt) + ".")
        grp = [e for e in gen["explanation"] if e.startswith("Grouping:")]
        if grp:
            steps.append(f"{len(steps) + 1}. {grp[0]}.")
        steps.append(f"{len(steps) + 1}. Preview, then save the report or schedule it.")
        reply = "Here is how you can do it:\n" + "\n".join(steps) + "\nI've prepared this configuration - click Apply to load it."
        out = {"action": "generate", "reply": reply, "config": gen["config"], "provider": gen["provider"],
               "explanation": gen["explanation"], "validation": gen["validation"]}
        record(db, user, "CHAT", message, out, out["provider"], started=started)
        return out
    if has_cfg and MODIFY_RE.search(text) and not re.search(r"^\s*(create|build|generate) (a |an )?(new )?report", text):
        res = modify_report(db, user, config, message)
        if res["changes"]:
            return {"action": "modify", **res}
    gen = generate_report(db, user, message)
    reply = (f"I created a **{modules[gen['config']['module']].name}** report: " + "; ".join(gen["explanation"][1:]) +
             ". Review the configuration and click Apply.")
    return {"action": "generate", "reply": reply, "config": gen["config"], "provider": gen["provider"],
            "explanation": gen["explanation"], "validation": gen["validation"], "name": gen["name"]}


# =========================================================================== FEATURE 3: summary
def _fmt_num(v: float, fmt: str | None) -> str:
    if fmt == "currency":
        return f"₹{v:,.0f}" if abs(v) >= 100 else f"₹{v:,.2f}"
    if float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.2f}"


def compute_facts(db: Session, user: CurrentUser, config: ReportConfig, params: dict | None) -> dict:
    payload = stream_report(db, config, user, params=params, chunk_size=settings.EXPORT_CHUNK_SIZE)
    rows = []
    for d in payload.items:
        if d.kind == "data" and d.row is not None:
            rows.append(d.row)
            if len(rows) >= SUMMARY_ROW_LIMIT:
                break
    module = payload.module
    cols = {c.key: c for c in payload.columns}
    facts: dict[str, Any] = {"report_module": module.name, "total_rows": payload.total_rows,
                             "rows_analysed": len(rows), "filters": payload.applied_filters,
                             "summary_mode": payload.summary_mode, "grand_total": payload.grand_total or {},
                             "columns": [c.label for c in payload.columns], "measures": [], "dimensions": [], "dates": []}
    if not rows:
        return facts
    df = pd.DataFrame(rows)
    label = lambda k: cols[k].label if k in cols else (module.fields[k].display_name if k in module.fields else k)  # noqa: E731
    dim_keys = list(config.group_by) if payload.summary_mode else [k for k in df.columns if k in module.fields and
                                                                    module.fields[k].data_type == "string"]
    num_keys = [c.key for c in payload.columns if c.data_type in ("integer", "decimal") and c.key in df.columns]
    for k in num_keys:
        s = pd.to_numeric(df[k], errors="coerce").dropna()
        if s.empty:
            continue
        m = {"key": k, "label": label(k), "format": cols[k].format, "sum": float(s.sum()), "avg": float(s.mean()),
             "max": float(s.max()), "min": float(s.min())}
        if dim_keys:
            idx = s.idxmax()
            m["max_at"] = {label(d): df.loc[idx, d] for d in dim_keys[:2] if d in df.columns}
        facts["measures"].append(m)
    for k in dim_keys[:6]:
        if k not in df.columns:
            continue
        vc = df[k].fillna("(blank)").astype(str).value_counts()
        entry = {"key": k, "label": label(k), "distinct": int(vc.size)}
        if payload.summary_mode and num_keys:
            primary = num_keys[0]
            top = df.sort_values(primary, ascending=False).head(3)
            entry["top_by"] = label(primary)
            entry["top"] = [{"value": str(r[k]), "amount": float(r[primary] or 0)} for _, r in top.iterrows()]
        elif vc.size <= 40:
            entry["top"] = [{"value": v, "count": int(n), "share": round(100 * n / len(df), 1)} for v, n in vc.head(4).items()]
        facts["dimensions"].append(entry)
    for c in payload.columns:
        if c.data_type in ("date", "datetime") and c.key in df.columns:
            s = df[c.key].dropna()
            if not s.empty:
                facts["dates"].append({"label": c.label, "min": str(s.min())[:10], "max": str(s.max())[:10]})
    return facts


def facts_to_text(facts: dict, report_name: str | None) -> tuple[str, list[str]]:
    hl: list[str] = []
    title = f"'{report_name}'" if report_name else "This report"
    n = facts["total_rows"]
    if n == 0:
        return f"{title} returned no records for the selected criteria.", []
    unit = "groups" if facts["summary_mode"] else "records"
    first = f"{title} returned {n:,} {unit} from {facts['report_module']}"
    if facts["filters"]:
        first += f" (filters: {facts['filters'][0]})"
    first += "."
    sentences = [first]
    gt = facts.get("grand_total") or {}
    if facts["summary_mode"] and gt.get("_rows"):
        sentences.append(f"These groups cover {int(gt['_rows']):,} underlying records.")
    for d in facts["dimensions"][:3]:
        if d.get("top_by") and d.get("top"):
            t = d["top"][0]
            others = ", ".join(x["value"] for x in d["top"][1:])
            sentences.append(f"Highest {d['top_by']}: {t['value']} ({_fmt_num(t['amount'], None)})" +
                             (f", followed by {others}." if others else "."))
            hl.append(f"Top {d['label']}: {t['value']}")
        elif d.get("top"):
            if d["distinct"] == 1:
                sentences.append(f"All records have {d['label']} = {d['top'][0]['value']}.")
                continue
            parts = ", ".join(f"{x['value']} {x['count']:,} ({x['share']}%)" for x in d["top"][:3])
            sentences.append(f"{d['distinct']} distinct {d['label']} values; most frequent: {parts}.")
            hl.append(f"{d['distinct']} {d['label']} values")
    for m in facts["measures"][:3]:
        fmt = m.get("format")
        s = f"{m['label']}: total {_fmt_num(m['sum'], fmt)}, average {_fmt_num(m['avg'], fmt)}, maximum {_fmt_num(m['max'], fmt)}"
        if m.get("max_at"):
            s += " (" + ", ".join(f"{k} {v}" for k, v in m["max_at"].items()) + ")"
        sentences.append(s + ".")
        hl.append(f"Total {m['label']}: {_fmt_num(m['sum'], fmt)}")
    for d in facts["dates"][:2]:
        sentences.append(f"{d['label']} ranges from {d['min']} to {d['max']}.")
    if facts["rows_analysed"] < facts["total_rows"]:
        sentences.append(f"(Statistics are based on the first {facts['rows_analysed']:,} records.)")
    return " ".join(sentences), hl


def summarize(db: Session, user: CurrentUser, config: ReportConfig, params: dict | None, report_name: str | None = None,
              report_id: int | None = None) -> dict:
    started = time.perf_counter()
    facts = compute_facts(db, user, config, params)
    text, highlights = facts_to_text(facts, report_name)
    provider = "rules"
    if llm_available() and facts["total_rows"]:
        try:
            data = llm_json(
                "You write concise business summaries (3-5 sentences) of CLMS report results for managers. Use ONLY the "
                "numbers and names in the provided facts - never invent figures, names or causes. Mention notable "
                "concentrations or outliers. Respond with JSON: {\"summary\": str, \"highlights\": [str]}",
                json.dumps({"report": report_name, "facts": facts}, default=str), max_tokens=600)
            if isinstance(data.get("summary"), str) and data["summary"].strip():
                text = data["summary"].strip()
                highlights = [str(h) for h in data.get("highlights", [])][:6] or highlights
                provider = f"llm:{settings.OPENAI_MODEL}"
        except LLMError:
            pass
    out = {"summary": text, "highlights": highlights, "facts": facts, "provider": provider,
           "generated_at": datetime.now().isoformat(timespec="seconds")}
    record(db, user, "SUMMARIZE", report_name or config.module, {"summary": text, "highlights": highlights}, provider,
           started=started, report_id=report_id)
    return out


# =========================================================================== FEATURE 4: anomalies
def detect_anomalies(db: Session, user: CurrentUser, module: str | None) -> dict:
    started = time.perf_counter()
    res = anomaly_service.detect(db, user, module)
    provider = "rules"
    lines = [f"{a['title']}: {a['count']} item(s) - {a['reason']}" for a in res["anomalies"][:6]]
    narrative = ("No anomalies were detected in your authorised data." if not lines else
                 f"{len(res['anomalies'])} potential issue type(s) found. Highest priority: " + lines[0])
    if llm_available() and res["anomalies"]:
        try:
            brief = [{k: a[k] for k in ("title", "severity", "count", "reason")} for a in res["anomalies"]]
            data = llm_json("Write a short (max 4 sentences) prioritised review note for a CLMS compliance officer based "
                            "ONLY on these automated findings. Call them review suggestions, not confirmed violations. "
                            'Respond with JSON {"narrative": str}', json.dumps(brief), max_tokens=400)
            narrative = data.get("narrative") or narrative
            provider = f"llm:{settings.OPENAI_MODEL}"
        except LLMError:
            pass
    res["narrative"] = narrative
    res["provider"] = provider
    record(db, user, "ANOMALY", module or "all", {"total_findings": res["total_findings"], "types": len(res["anomalies"])},
           provider, started=started)
    return res


# =========================================================================== FEATURE 5: recommendations
MODULE_PROMPTS = {
    "employee": ["Show unit-wise employee strength", "Show all active employees contractor-wise",
                 "Show department-wise employee count", "Show employees who joined in the last 30 days"],
    "contractor": ["Show active contractors with licence expiry date", "Show contractors with expired licences"],
    "contractor_licence": ["Show contractors whose licences expire within 30 days", "Show expired licences with renewal status"],
    "work_order": ["Show work orders expiring within the next 60 days", "Show contractor-wise work order value summary"],
    "attendance": ["Show monthly attendance summary for this month", "Show employees with overtime greater than 20 hours",
                   "Show daily attendance summary for the last 7 days"],
    "payroll": ["Show contractor-wise wage summary for last month", "Show pending wage payments by contractor"],
    "compliance": ["Show pending statutory compliance by contractor", "Show compliance type-wise pending count"],
    "violation": ["Show contractors having more than 5 open violations", "Show open violations by severity"],
}
ROLE_FOCUS = {
    "ADMIN": ["compliance", "contractor_licence", "violation", "employee"],
    "REPORT_DESIGNER": ["employee", "attendance", "payroll", "work_order"],
    "MANAGER": ["attendance", "employee", "compliance", "work_order"],
    "VIEWER": ["compliance", "violation", "contractor_licence"],
}


def recommendations(db: Session, user: CurrentUser, module: str | None = None, limit: int = 8) -> dict:
    from app.services.report_service import visible_reports_query

    since = datetime.now() - timedelta(days=90)
    visible = {r.id: r for r in db.scalars(visible_reports_query(user))}
    usage_all = dict(db.execute(select(ReportExecutionLog.report_id, func.count()).where(
        ReportExecutionLog.started_at >= since, ReportExecutionLog.report_id.is_not(None),
        ReportExecutionLog.status == "SUCCESS").group_by(ReportExecutionLog.report_id)).all())
    usage_me = dict(db.execute(select(ReportExecutionLog.report_id, func.count()).where(
        ReportExecutionLog.started_at >= since, ReportExecutionLog.user_id == user.id,
        ReportExecutionLog.report_id.is_not(None)).group_by(ReportExecutionLog.report_id)).all())
    out: list[dict] = []

    def mod_ok(r: ReportMaster) -> bool:
        return module is None or r.module.module_key == module

    for rid, n in sorted(usage_me.items(), key=lambda x: -x[1])[:3]:
        r = visible.get(rid)
        if r and mod_ok(r):
            out.append({"type": "recent", "title": r.name, "report_id": r.id, "module": r.module.module_key,
                        "reason": f"You ran this {n} time(s) in the last 90 days"})
    for rid, n in sorted(usage_all.items(), key=lambda x: -x[1]):
        r = visible.get(rid)
        if r and mod_ok(r) and rid not in usage_me and len(out) < limit // 2 + 2:
            out.append({"type": "popular", "title": r.name, "report_id": r.id, "module": r.module.module_key,
                        "reason": f"Popular in your organisation ({n} runs in 90 days)"})
    focus = [module] if module else ROLE_FOCUS.get(user.role, list(MODULE_PROMPTS))
    for r in visible.values():
        if r.is_template and mod_ok(r) and r.module.module_key in focus and r.id not in usage_me and \
                not any(o.get("report_id") == r.id for o in out):
            out.append({"type": "template", "title": r.name, "report_id": r.id, "module": r.module.module_key,
                        "reason": "Template relevant to your role that you have not used yet"})
    for mk in focus:
        for p in MODULE_PROMPTS.get(mk, [])[:2]:
            out.append({"type": "prompt", "title": p, "prompt": p, "module": mk,
                        "reason": f"Suggested {mk.replace('_', ' ')} analysis for {user.role.replace('_', ' ').title()} users"})
    seen, uniq = set(), []
    for o in out:
        k = (o["type"], o.get("report_id"), o.get("prompt"))
        if k not in seen:
            seen.add(k)
            uniq.append(o)
    return {"suggestions": uniq[:limit], "role": user.role, "module": module}
