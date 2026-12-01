"""Only executed result references can populate final numerical tables and SQL."""

from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
import math
import re

from contract import to_json


class AnswerError(ValueError):
    pass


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
    def __init__(self):
        self.results = {}

    def add(self, result, money_columns=()):
        identifier = f"r{len(self.results)+1}"
        entry = {"table": display_table(result, money_columns), "sql": list(result["sql"]),
                 "assumptions": list(result.get("assumptions", []))}
        if money_columns:
            entry["assumptions"].append("Money is rounded to two decimal places for display after SQL aggregation; displayed group rounding may differ from a rounded total.")
        self.results[identifier] = deepcopy(entry)
        return {"result_id": identifier, **deepcopy(entry["table"]),
                "sql": entry["sql"], "assumptions": entry["assumptions"]}

    def finalize(self, arguments):
        expected = {"status", "answer", "result_ids", "assumptions"}
        if set(arguments) != expected:
            raise AnswerError("final_answer requires only status, answer, result_ids and assumptions; tables and SQL are supplied by the ledger.")
        status, answer = arguments["status"], arguments["answer"]
        ids, assumptions = arguments["result_ids"], arguments["assumptions"]
        if status not in {"answered", "clarify", "declined", "unanswerable"}:
            raise AnswerError("Invalid final status.")
        if not isinstance(answer, str) or not answer.strip() or len(answer) > 4000:
            raise AnswerError("A concise, nonempty answer is required.")
        if not isinstance(ids, list) or any(not isinstance(x, str) for x in ids) or len(set(ids)) != len(ids):
            raise AnswerError("result_ids must be a unique list of executed result identifiers.")
        if not isinstance(assumptions, list) or any(not isinstance(x, str) or len(x)>2000 for x in assumptions) or len(assumptions)>20:
            raise AnswerError("assumptions must be a short list of strings.")
        if status != "answered":
            if ids:
                raise AnswerError("Non-answer statuses must not attach numerical results.")
            if any(NUMBER.search(text) or NUMBER_WORDS.search(text) for text in [answer, *assumptions]):
                raise AnswerError("Non-answer statuses must not report numerical figures; clarify or decline without unsupported quantities.")
            return {"status": status, "answer": answer, "tables": [], "sql": [], "assumptions": assumptions}
        if not ids or any(identifier not in self.results for identifier in ids):
            raise AnswerError("An answered response requires existing executed result identifiers.")
        entries = [self.results[identifier] for identifier in ids]
        def substitute(match):
            identifier, row_index, column = match.groups()
            if identifier not in ids:
                raise AnswerError("Answer references must use attached result identifiers.")
            table = self.results[identifier]["table"]
            try:
                return str(table["rows"][int(row_index)][table["columns"].index(column)])
            except (IndexError, ValueError):
                raise AnswerError("Answer reference does not name an executed cell.") from None
        answer = REFERENCE.sub(substitute, answer)
        if "{{" in answer or "}}" in answer:
            raise AnswerError("Malformed answer cell reference.")
        tables = [deepcopy(entry["table"]) for entry in entries]
        available_numbers, labels = set(), []
        for table in tables:
            for row in table["rows"]:
                for cell in row:
                    if _number(cell):
                        available_numbers.add(_decimal(cell))
                    elif isinstance(cell, str):
                        labels.append(cell)
                        available_numbers.update(_decimal(x.group()) for x in NUMBER.finditer(cell))
        for text in [answer, *assumptions]:
            if any(_decimal(match.group()) not in available_numbers for match in NUMBER.finditer(text)):
                raise AnswerError("Every numerical figure must match an attached executed table cell; use cell references or query the missing figure.")
            # Discourage bypass via spelled-out English quantities. This is not a semantic proof of prose.
            without_labels = text
            for label in sorted(set(labels), key=len, reverse=True):
                if label:
                    without_labels = without_labels.replace(label, "")
            if NUMBER_WORDS.search(without_labels):
                raise AnswerError("Use grounded digits/cell references for quantities, not spelled-out numbers.")
        sql, combined = [], []
        for entry in entries:
            sql.extend(statement for statement in entry["sql"] if statement not in sql)
            combined.extend(value for value in entry["assumptions"] if value not in combined)
        combined.extend(value for value in assumptions if value not in combined)
        final = {"status": status, "answer": answer, "tables": tables, "sql": sql, "assumptions": combined}
        # Enforce a serializable contract object; no caller-supplied tables/SQL can replace provenance.
        to_json(final)
        return final
