"""Typed evidence and factual rendering over immutable executed-result provenance."""

from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime
import math
import re

from contract import to_json
from business_rules import reference_date, reporting_window
from evidence_dates import DATE_SPAN, normalize_date, normalize_month, temporal_context


class AnswerError(ValueError):
    def __init__(self, message, *, code="invalid_final_answer", path="answer", expected=None):
        super().__init__(message)
        self.issue = {"code": code, "path": path}
        if expected:
            self.issue["expected"] = expected


MONEY_COLUMNS = {"net_amount", "average_claim_size", "drug_cost"}
NUMBER = re.compile(r"(?<![\w])[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w])")
REFERENCE = re.compile(r"\{\{(r\d+):(\d+):([a-zA-Z_][\w]*)\}\}")
NUMBER_WORDS = re.compile(r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                          r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
                          r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|trillion)\b", re.I)


def _number(value):
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def _decimal(token):
    return Decimal(str(token).replace(",", ""))


def display_table(result, money_columns=()):
    table = {"columns": deepcopy(result["columns"]), "rows": []}
    if any(name not in table["columns"] for name in money_columns):
        raise AnswerError("A money column must exist in the executed result.")
    for raw in result["rows"]:
        row = []
        for column, value in zip(table["columns"], raw):
            if _number(value):
                if not math.isfinite(value):
                    raise AnswerError("Final tables cannot contain non-finite numbers.")
                if column in money_columns:
                    value = float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                elif isinstance(value, Decimal):
                    value = float(value)
            elif value is not None and not isinstance(value, (str, bool)):
                if not hasattr(value, "isoformat"):
                    raise AnswerError("Compound cells are not supported; return scalar aggregate columns.")
                value = value.isoformat()
            row.append(value)
        table["rows"].append(row)
    return table


class ResultLedger:
    def __init__(self, as_of):
        self.as_of = reference_date(as_of)
        self.context = temporal_context(self.as_of)
        self._results = {}

    @property
    def results(self):
        return deepcopy(self._results)

    def add(self, result, money_columns=()):
        identifier = f"r{len(self._results)+1}"
        entry = {"table": display_table(result, money_columns), "sql": list(result["sql"]),
                 "assumptions": list(result.get("assumptions", [])),
                 "model_assumptions": list(result.get("model_assumptions", [])),
                 "evidence": deepcopy(result.get("evidence", {}))}
        # Python SQL cell types establish dates, not domain metric semantics.
        entry["dates"] = {(i, column) for i, row in enumerate(result["rows"])
                          for column, value in zip(result["columns"], row)
                          if isinstance(value, (date, datetime))}
        for _, column in entry["dates"]:
            entry["evidence"].setdefault("columns", {}).setdefault(column, {"kind": "date", "date_role": "query_date"})
        if money_columns:
            entry["assumptions"].append("Money is rounded to two decimal places for display after SQL aggregation; displayed group rounding may differ from a rounded total.")
        self._results[identifier] = deepcopy(entry)
        return {"result_id": identifier, **deepcopy(entry["table"]),
                "evidence": deepcopy(entry["evidence"])}

    def provenance(self, identifier):
        entry = self._results[identifier]
        return {"result_id": identifier, **deepcopy(entry["table"]),
                "sql": deepcopy(entry["sql"]), "assumptions": deepcopy(entry["assumptions"])}

    def _cells(self, ids):
        cells = []
        for identifier in ids:
            entry = self._results[identifier]
            metadata = entry["evidence"]
            for row_index, row in enumerate(entry["table"]["rows"]):
                group = {name: value for name, value in zip(entry["table"]["columns"], row)
                         if name in metadata.get("groups", [])}
                for column, value in zip(entry["table"]["columns"], row):
                    definition = metadata.get("columns", {}).get(column, {})
                    kind = definition.get("kind", "number" if _number(value) else "label")
                    if column in group:
                        kind = "identifier" if _number(value) else "month" if column == "month" else "label"
                    if (row_index, column) in entry["dates"]:
                        kind = "date"
                    cells.append({"result_id": identifier, "row": row_index, "column": column,
                                  "value": value, "kind": kind, **definition,
                                  "group": group, "scope": metadata.get("scope", {}),
                                  "date_role": "query_date" if kind == "date" else None})
        return cells

    def _references(self, text, cells):
        """Resolve values and keep their origin spans, including metric/date roles."""
        origins, chunks, cursor, length = [], [], 0, 0
        pattern = re.compile(r"\{\{([^{}]+)\}\}")
        for match in pattern.finditer(text):
            prefix = text[cursor:match.start()]
            chunks.append(prefix); length += len(prefix)
            key = match[1]
            if key.startswith("context:"):
                field = key.split(":", 1)[1]
                if field not in self.context:
                    raise AnswerError("Unknown context reference.", code="unknown_reference")
                cell = {"kind": "date", "value": self.context[field].isoformat(), "date_role": field}
            else:
                ref = REFERENCE.fullmatch(match[0])
                cell = next((c for c in cells if ref and (c["result_id"], str(c["row"]), c["column"]) == ref.groups()), None)
                if cell is None:
                    raise AnswerError("Answer reference does not name an attached executed cell.", code="unknown_reference")
            value = str(cell["value"])
            chunks.append(value)
            origins.append((length, length+len(value), cell))
            length += len(value); cursor = match.end()
        chunks.append(text[cursor:])
        rendered = "".join(chunks)
        if "{{" in rendered or "}}" in rendered:
            raise AnswerError("Malformed answer cell reference.", code="unknown_reference")
        return rendered, origins

    def _dates(self, text, cells, origins, ids, *, analytical):
        masked = list(text)
        allowed_ids = set(ids)
        entries = {i: self._results[i]["evidence"].get("scope", {}) for i in allowed_ids}
        for match in DATE_SPAN.finditer(text):
            prefix = text[max(0, match.start()-140):match.start()].lower()
            raw = match[0]
            try:
                is_month = bool(re.fullmatch(r"\d{4}-\d{2}", raw) or
                                re.fullmatch(r"[a-z.]+\s+\d{4}", raw, re.I))
                value = normalize_month(raw) if is_month else normalize_date(raw, self.as_of)
            except ValueError:
                raise AnswerError("Use a valid complete date with a year.", code="invalid_date") from None
            origin = next((c for a, b, c in origins if a == match.start() and b == match.end()), None)
            role, target, matches = None, None, set()
            if re.search(r"(?:as of|reference date(?: is|:)?|today(?: is| means|:)?)\s*$", prefix):
                role, target = "reference_date", self.as_of
            elif re.search(r"yesterday(?: was| is| means|:)?\s*$", prefix):
                role, target = "yesterday", self.context["yesterday"]
            elif re.search(r"(?:starts? on|start date(?: is)?|from)\s*$", prefix):
                role = "start"
            elif re.search(r"(?:ends? before|before|exclusive end(?: is)?)\s*$", prefix):
                role = "end_exclusive"
            elif re.search(r"(?:ends? on|through|inclusive end(?: is)?)\s*$", prefix):
                role = "end_inclusive"
            elif is_month and re.search(r"last month(?: was| is| means|:)\s*$", prefix):
                role, target = "last_month_start", self.context["last_month_start"]
            elif origin and origin.get("date_role") in self.context:
                if prefix.strip():
                    raise AnswerError("Context date needs its supported role caption.", code="unsupported_date_role")
                role, target = origin["date_role"], self.context[origin["date_role"]]
            if target is not None:
                valid = value == target and not (is_month and role in {"reference_date", "yesterday"})
                if origin and origin.get("date_role") not in {role, "today" if role == "reference_date" else role}:
                    valid = False
            elif role:
                matches = {i for i, scope in entries.items() if scope.get(role) == value.isoformat()}
                valid = bool(matches) and not is_month
                if origin:
                    valid = False  # SQL dates cannot impersonate window boundaries.
            else:
                # Explicit query-date captions and actual monthly group labels only.
                matches = {c["result_id"] for c in cells if
                           ((c["kind"] == "date" and str(c["value"])[:10] == value.isoformat()
                             and c["column"].replace("_", " ").lower() in prefix
                             and (not origin or all(c.get(k) == origin.get(k) for k in ("result_id", "row", "column"))))
                            or (is_month and c["kind"] == "month" and c["value"] == raw))}
                valid = bool(matches)
            if not valid:
                raise AnswerError("Date does not match its authoritative role; use a context reference or structured fact.",
                                  code="unsupported_date_role", expected=role or "query_date_caption")
            if matches:
                allowed_ids &= matches
            masked[match.start():match.end()] = " " * (match.end()-match.start())
        masked_text = "".join(masked)
        # A period's N belongs to executed window metadata, not a numeric month label.
        for match in re.finditer(r"\blast (\d+) (?:complete )?months\b", text, re.I):
            if not analytical:
                try:
                    if not 1 <= int(match[1]) <= 1200:
                        raise ValueError
                    reporting_window(self.as_of, "last_n_months", int(match[1]))
                except ValueError:
                    raise AnswerError("Unsupported contextual reporting period.", code="wrong_period") from None
                masked[match.start():match.end()] = " " * (match.end()-match.start())
                continue
            matches = {i for i, scope in entries.items() if scope.get("period") == "last_n_months"
                       and scope.get("months") == int(match[1])}
            if not matches:
                raise AnswerError("Reporting period differs from executed window metadata.", code="wrong_period")
            allowed_ids &= matches
            masked[match.start():match.end()] = " " * (match.end()-match.start())
        for match in re.finditer(r"\blast (month|quarter)\b", masked_text, re.I):
            # Plain contextual calendar statements were already validated above.
            if not analytical or re.match(r"\s+(?:was|is|means|:)\s", text[match.end():], re.I):
                continue
            matches = {i for i, scope in entries.items() if scope.get("period") == "last_"+match[1].lower()}
            if not matches:
                raise AnswerError("Relative report period differs from executed scope.", code="wrong_period")
            allowed_ids &= matches
        if ids and not allowed_ids:
            raise AnswerError("Context combines incompatible result scopes; use separate structured facts.", code="conflicting_scope")
        return "".join(masked), allowed_ids

    def _assumption(self, text, ids, path, *, analytical=True):
        try:
            return self._validate_text(text, ids, analytical=analytical)
        except AnswerError as error:
            error.issue["path"] = path
            raise

    def _validate_text(self, text, ids, *, analytical=True):
        cells = self._cells(ids)
        text, origins = self._references(text, cells)
        owned = [a for i in ids for a in self._results[i]["assumptions"]]
        if text in owned:
            return text
        working = text
        if ids and all("latest_version" in self._results[i]["evidence"].get("methods", []) for i in ids):
            for method in ("One latest version is selected per claim.",
                           "One latest claim version across all supplied loads is selected before reporting filters."):
                working = re.sub(re.escape(method), lambda m: " "*len(m[0]), working, flags=re.I)
        masked, allowed_ids = self._dates(working, cells, origins, ids, analytical=analytical)
        unchecked = list(masked)
        for match in NUMBER.finditer(masked):
            if not analytical:
                raise AnswerError("Non-answer statuses must not report numerical figures.", code="unsupported_quantity")
            value = _decimal(match[0])
            candidates = [c for c in cells if c["result_id"] in allowed_ids and _number(c["value"])
                          and _decimal(c["value"]) == value]
            origin = next((c for a, b, c in origins if a <= match.start() < b), None)
            if origin:
                candidates = [c for c in candidates if (c["result_id"], c["row"], c["column"]) ==
                              (origin.get("result_id"), origin.get("row"), origin.get("column"))]
            # Conservative phrase support, not a general natural-language parser.
            left = re.split(r"[.!?;\n]\s*", masked[:match.start()])[-1].lower()
            right = masked[match.end():].lower()
            sentence = left + match[0] + re.split(r"[.!?;\n](?:\s|$)", right)[0]
            metric = unit = None
            issue_code = "unsupported_quantity"
            if re.search(r"\bprovider\s*$", left):
                candidates = [c for c in candidates if c["kind"] == "identifier" and c["column"] in {"provider_id", "provider_key"}]
            else:
                if re.search(r"\b(?:net(?: claim)? amount|net(?: SGD| MYR| IDR)?:)\b", left, re.I) or re.search(r"\bnet\s+(?:sgd|myr|idr)\s*:\s*$", left):
                    metric = "net_amount"
                elif "average claim size" in left:
                    metric = "average_claim_size"
                elif "drug cost" in left:
                    metric = "drug_cost"
                elif re.match(r"\s*(?:(?:approved|rejected|voided)\s+)?(?:claims?|visits?)\b", right) or re.search(r"\b(?:claim count|(?:approved |rejected |voided )?claims)\s*(?:is|:)\s*$", left):
                    metric, unit = "claim_count", "claims"
                elif re.search(r"\bdrug count\s*:\s*$", left) or re.match(r"\s*drugs?\b", right):
                    metric, unit = "drug_rows", "drugs"
                elif re.search(r"\bprovider count\s*:\s*$", left) or re.match(r"\s*providers?\b", right):
                    metric, unit = "providers", "providers"
                if metric in {"net_amount", "average_claim_size", "drug_cost"}:
                    original_left = re.split(r"[.!?;\n]\s*", text[:match.start()])[-1]
                    units = re.findall(r"\b[A-Z]{3}\b", original_left)
                    unit = units[-1] if units else "SGD"
                    suffix = re.match(r"\s*([A-Z]{3})\b", text[match.end():])
                    if suffix:
                        if units and suffix[1] != unit:
                            raise AnswerError("Currency declarations conflict; use a typed fact.", code="wrong_unit")
                        unit = suffix[1]
                    if re.match(r"\s*dollars?\b", right):
                        raise AnswerError("Name the executed currency explicitly.", code="wrong_unit")
                elif re.match(r"\s*[A-Z]{3}\b", text[match.end():]) or re.match(r"\s*dollars?\b", right):
                    raise AnswerError("A count cannot use a monetary unit.", code="wrong_unit")
                if candidates:
                    issue_code = "wrong_measure_kind"
                candidates = [c for c in candidates if metric is not None and c.get("metric") == metric and c.get("unit") == unit]
                if candidates:
                    issue_code = "wrong_scope"
                for status in ("approved", "rejected", "voided"):
                    if re.search(r"\b"+status+r"\s+claims?\b", sentence):
                        candidates = [c for c in candidates if c["scope"].get("status") == status]
                if candidates:
                    issue_code = "wrong_group"
                def group_matches(cell):
                    groups = {}
                    for key, v in cell["group"].items():
                        if not key.endswith("_unknown"):
                            base = key.removesuffix("_key")
                            groups.setdefault(base, []).append(v)
                    # Each dimension must be identified, not just one label from
                    # a composite group. Rich/ambiguous groups use fact descriptors.
                    return all(any(v is not None and re.search(r"(?<!\w)"+re.escape(str(v).lower())+r"(?!\w)", sentence)
                                   for v in values) for values in groups.values())
                candidates = [c for c in candidates if group_matches(c)]
                # A named group cannot borrow an ungrouped total or another group.
                qualifier = re.search(r"(?:^|\s)([\w -]+?)\s+has\s*$", left)
                if qualifier:
                    label = qualifier[1].strip()
                    if label.startswith("provider "):
                        label = label[len("provider "):]
                    candidates = [c for c in candidates if any(str(v).lower() == label for v in c["group"].values())]
            if not candidates:
                raise AnswerError("Every numerical assertion needs matching metric, unit, group and scope evidence; use structured facts.",
                                  code=issue_code, expected=metric or "typed_fact_or_matching_cell")
            bindings = {(c["result_id"], c["row"], c.get("metric")) for c in candidates}
            if len(bindings) > 1:
                raise AnswerError("Figure has ambiguous evidence; select a structured fact.", code="ambiguous_evidence")
            unchecked[match.start():match.end()] = " " * (match.end()-match.start())
        if re.search(r"\d", "".join(unchecked)):
            raise AnswerError("Unsupported numerical spelling; use a structured fact.", code="unsupported_quantity")
        if NUMBER_WORDS.search(masked):
            raise AnswerError("Use structured facts for quantities; only executed methodology may use number words.", code="unsupported_quantity")
        return text

    def _fact(self, descriptor, ids):
        if (not isinstance(descriptor, dict) or set(descriptor) != {"result_id", "row", "column"}
                or type(descriptor["row"]) is not int or descriptor["row"] < 0):
            raise AnswerError("Facts require result_id, nonnegative row and column only.", code="invalid_fact", path="facts")
        cell = next((c for c in self._cells(ids) if all(c[k] == descriptor[k] for k in descriptor)), None)
        if cell is None:
            raise AnswerError("Fact does not name an attached executed cell.", code="unknown_reference", path="facts")
        label = cell.get("label") or 'SQL column ' + to_json(cell["column"])
        value = "undefined" if cell["value"] is None else str(cell["value"])
        if cell["kind"] == "count" and type(cell["value"]) is int:
            value = f"{cell['value']:,}"
        elif cell["kind"] == "money" and _number(cell["value"]):
            value = f"{cell['value']:,.2f}"
        elif isinstance(cell["value"], (str, bool)):
            value = to_json(cell["value"])
        unit_value = cell.get("unit")
        if cell["kind"] == "money" and unit_value and not re.fullmatch(r"[A-Z]{3}", unit_value):
            unit_value = to_json(unit_value)
        unit = f" {unit_value}" if unit_value else " (business meaning unverified)"
        group = ", ".join(f"{k.removesuffix('_key').replace('_', ' ')}{' ID' if k.endswith('_key') else ''}={to_json(v)}"
                          for k, v in cell["group"].items() if not k.endswith("_unknown"))
        scope = cell["scope"]
        context = "; " + {"approved": "approved claims", "rejected": "rejected claims", "voided": "voided claims",
                            "all": "all statuses"}.get(scope.get("status"), "custom query scope")
        if scope.get("temporal_scope") == "inventory":
            context += "; all stored visit dates" if scope.get("grain") == "latest claim" else "; database inventory"
        elif scope.get("start"):
            context += f"; visits from {scope['start']} through {scope['end_inclusive']}"
        elif scope.get("end_inclusive"):
            context += f"; visits through {scope['end_inclusive']}"
        return f"{label}: {value}{unit}" + (f"; group: {group}" if group else "") + context + "."

    def finalize(self, arguments):
        expected = {"status", "answer", "result_ids", "assumptions"}
        if not expected <= set(arguments) or set(arguments)-expected-{"facts"}:
            raise AnswerError("final_answer requires status, answer, result_ids, assumptions and optional facts; tables and SQL are supplied by the ledger.")
        status, answer = arguments["status"], arguments["answer"]
        ids, assumptions = arguments["result_ids"], arguments["assumptions"]
        facts = arguments.get("facts", [])
        if not isinstance(facts, list) or len(facts) > 20:
            raise AnswerError("Use at most twenty structured facts.", path="facts")
        if status not in {"answered", "clarify", "declined", "unanswerable"}:
            raise AnswerError("Invalid final status.")
        if not isinstance(answer, str) or not answer.strip() or len(answer) > 4000:
            raise AnswerError("A concise, nonempty answer is required.")
        if not isinstance(ids, list) or any(not isinstance(x, str) for x in ids) or len(set(ids)) != len(ids):
            raise AnswerError("result_ids must be a unique list of executed result identifiers.")
        if not isinstance(assumptions, list) or any(not isinstance(x, str) or len(x)>2000 for x in assumptions) or len(assumptions)>20:
            raise AnswerError("assumptions must be a short list of strings.")
        if status != "answered":
            if ids or facts:
                raise AnswerError("Non-answer statuses must not attach numerical results.")
            answer = self._validate_text(answer, [], analytical=False)
            assumptions = [self._assumption(a, [], f"assumptions[{i}]", analytical=False) for i, a in enumerate(assumptions)]
            return {"status": status, "answer": answer, "tables": [], "sql": [], "assumptions": assumptions}
        if not ids or any(identifier not in self._results for identifier in ids):
            raise AnswerError("An answered response requires existing executed result identifiers.")
        entries = [self._results[identifier] for identifier in ids]
        answer = self._validate_text(answer, ids)
        assumptions = [self._assumption(a, ids, f"assumptions[{i}]") for i, a in enumerate(assumptions)]
        clauses = [self._fact(fact, ids) for fact in facts]
        if clauses:
            answer += "\n" + "\n".join(clauses)
        if len(answer) > 4000:
            raise AnswerError("Rendered answer is too long; select fewer facts.")
        tables = [deepcopy(entry["table"]) for entry in entries]
        sql, combined = [], []
        for identifier, entry in zip(ids, entries):
            sql.extend(statement for statement in entry["sql"] if statement not in sql)
            combined.extend(value for value in entry["assumptions"] if value not in combined)
            combined.extend(self._assumption(a, [identifier], f"{identifier}.assumptions[{i}]")
                            for i, a in enumerate(entry["model_assumptions"]) if a not in combined)
        combined.extend(value for value in assumptions if value not in combined)
        final = {"status": status, "answer": answer, "tables": tables, "sql": sql, "assumptions": combined}
        # Enforce a serializable contract object; no caller-supplied tables/SQL can replace provenance.
        to_json(final)
        return final
