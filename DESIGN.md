# IntelliClaim — design and limitations

## Architecture and tools

A bounded Chat Completions loop lets the LLM investigate before answering. There
is no question classifier or answer cache. Each invocation creates a new tool
router and result ledger; database path, endpoint, model and credentials come
from environment variables. The reporting reference date is a CLI parameter.

The tools are `get_catalogue` (safe schema and grains), `run_sql` (flexible guarded
aggregate SELECT), `report_claims` (deterministic claims analytics),
`provider_inventory` (dimension inventory), `diagnosis_ranking` (distinct claim
memberships), and `final_answer` (validated delivery). Semantic tools reduce the
LLM's responsibility for joins, currency conversion and aggregation; custom SQL
remains available for questions they do not cover.

## Rules and wrong-but-plausible answers

EDA established that keys and intended relationships are not enforced.
`docs/business_rules.md` separates assignment rules, approved defaults and open
questions. Concise prompt guidance and deterministic semantic SQL implement these
rules; no retrieval framework is needed for this small, stable rule set.

Ordinary reports select the latest claim version across supplied loads before
filters. Approval requires approval timestamp presence and no void; rejection
does not negate approval. Visit-date windows use the supplied reference date.
Net SGD amounts divide `claim_amt` by each claim's stored positive rate. Safe
left joins preserve Unknown dimensions; typed lookups are normalized/deduplicated
with conflict checks. Child aggregation/EXISTS avoids fan-out. Repeated drug
lines remain; diagnosis memberships overlap and are explicitly non-additive.

Executed results enter a ledger with immutable tables, SQL, assumptions and typed
metric/scope metadata. Final calls select actual result IDs and cell descriptors;
code renders facts and checks numerical/date assertions. Missing cells, wrong
units/scopes and unsupported dates fail validation. A no-tool completion gets
named finalization and at most one corrective request; three invalid finals stop
the call. No prose or last-result fallback bypasses validation.

## Security and operational limits

Both CLI SQL and agent SQL use the same read-only DuckDB connection and parsed
SELECT guard. Safe source projections and function/source restrictions prevent
direct and indirect `diagnosis_note` access, external reads and writes. User,
database and tool content remain untrusted; prompting is supplementary protection.
Errors expose only bounded allowlisted metadata. Credentials and private model
reasoning are never placed in trace output.

Implemented limits include 500 result rows / 128 KB, 10 seconds per SQL execution,
12 model steps and a 110-second overall deadline by default. HTTP body limits,
no redirects, bounded retries and a POSIX watchdog supplement these limits.
Production would additionally isolate execution and enforce CPU/RSS quotas; these
in-process controls are not a complete sandbox. Providers receive questions,
safe schema and aggregate results under their own retention policies.

## Evaluation, assumptions and another week

`evaluation/oracles.sql` and `expected_answers.json` provide independent ground
truth for five questions. A human Cloudflare rerun on 7 Dec 2026 delivered two
correct answers out of five; three delivery failures remain. Original saved
artifacts were checked offline against SQL, with a persistent public aggregate
report. Default evaluation replays this recorded run without API calls; explicit
live/replay modes evaluate CLI output. The earlier separate ten-case run remains
unavailable. Offline mocks test implementation, not live model quality. See
`evaluation/README.md` for failures and reproduction.

Ask the owner about historical load snapshots, the intended rejection population,
missing references and overlapping diagnoses. Working defaults are latest supplied
loads, rejection timestamp presence, preserved Unknowns and disclosed overlapping
rankings. Custom SQL may satisfy safety while violating business semantics;
conservative prose validation can also reject correct wording. Native final-tool
adherence and non-answer delivery remain unreliable. Another week would focus on
held-out variations, clearer evidence-bound completion and policy outcomes, plus
production isolation—not increasing limits to conceal failures.

## Models and AI usage

Human live testing used Cloudflare Workers AI `@cf/openai/gpt-oss-120b`; earlier
testing used Groq `openai/gpt-oss-120b`. These offered accessible hosted native
function calling. The provider/model are configurable. Prompts carry rules and
untrusted-data boundaries; temperature is omitted unless configured. No model
judge is used: SQL and explicit checks establish expectations. OpenAI Codex
assisted EDA, rule reconciliation, implementation, tests, debugging and writing;
the exact coding-assistant model was not recorded. The human supplied decisions,
approvals and live tests, including the final five-case rerun. The coding agent
verified that rerun offline without additional authenticated API calls.
