# Business-rule reconciliation — approved working defaults

Implementation status: the user approved these recommendations with explicit
overrides: ordinary reports select latest across all supplied loads; windows use
the supplied reference date; diagnosis membership rankings are allowed with
overlap/non-additivity disclosure; rejection timestamp presence is the disclosed
fallback; unmatched dimensions and repeated drug lines remain. Those approvals
supersede the pending-review language in the historical review below, especially
D09's clarification-first recommendation. Explicit assignment rules still prevail.
Current code lives in [semantic_layer.py](../semantic_layer.py),
[business_rules.py](../business_rules.py) and [sql_tool.py](../sql_tool.py).
See [README](../README.md) for implemented scope and limitations. The LLM tool
loop is implemented; live-model verification and the final evaluation are still
pending configuration and Round 006. The original review below records the
rationale and alternatives.

Round 005.4 explicitly approves inventory scope: ordinary reports retain approved
status and historical visit-date bounds; `temporal_scope="inventory"` removes time
restrictions independently of status. All-date/all-status identity inventory needs
`status="all"`; ambiguous wording requests clarification. Explicit inclusive visit
date bounds can include future visits without a hidden historical cutoff. Latest
selection remains across all supplied loads. Inventory identity counts allow an
undated visit, while dated reports keep the existing missing-date safeguard.
Request dates, window boundaries, SQL dates, metric units/groups and executed
methods are separate evidence roles; custom SQL aliases cannot grant domain meaning.

## Authority and scope

This review reconciles the original local assignment PDF with
[EDA findings](../eda/findings.md), [schema](../eda/schema.md), and the 52 named
investigations in [results.json](../eda/results.json). It also considers the
human's recorded interpretations in `HUMANS.md`. It defines no active software
policy: no database, agent, SQL guard, or semantic layer was implemented.

Authority order: explicit assignment requirements and current user instructions;
then human-approved interpretations; then empirical evidence and proposals.
`HUMANS.md` supports latest-version-first filtering, preserving unmatched claims,
net/rate conversion, domain-specific normalization, and avoiding fan-out. Its
interpretation that revisions reflect review history is plausible; the actual
ingestion mechanism remains unknown. EDA observations never override definitions.

References below use PDF section numbers, rather than reproducing the assignment.
Counts describe the recorded EDA run, not constants for future code. See the
[semantic-layer review](semantic_layer_design.md) for proposed relation contracts
and independent checks T01–T15 (T14 is a future guard test matrix).

### Explicit requirement register

| ID | Assignment source | Required behavior |
|---|---|---|
| S01 | §2; §5.2.1; §7.3 | Supplied reference date and CLAIMS_DB; never use the system clock or fixed dataset/date. New calls are independent. |
| S02 | §5.2.2 | Calendar windows filter visit_date; previous complete month/N months/quarter; monthly labels YYYY-MM. |
| S03 | §5.1; §5.2.3 | Approved means approval present and void absent, regardless of rejection. Claim counts/amounts/averages and visits use approved claims unless explicitly overridden. |
| S04 | §4; §5.1; §5.2.4 | Claim amount/revenue/billed amount means net claim_amt. Default currency SGD; rates are local currency units per SGD. Drug cost is line-level local currency. |
| S05 | §5.2.5 | Breakdowns reconcile; retain unattributable claims in unknown groups. Top-N may include or explicitly exclude the unknown group. |
| S06 | §3 requirement 4; §5.1; §5.2.6 | Do not guess. Clarify or state material assumptions; document owner questions and fallback assumptions. |
| S07 | §3 requirement 3; §6.1.3; §7.2 | Read-only, SELECT only, sensitive-column deny-list; direct SQL command and agent share the real guard/connection path. |
| S08 | §6.1; §7.1–7.3 | LLM tool loop, catalogue, SQL and final tools; SQL and assumptions accompany answers; every figure in structured tables; safe traces. |
| S09 | §6.2; §7.4 | Independently handwritten SQL evaluation, at least five questions, one runner and summary; clean-checkout execution and second-database generalisation. |

## Finding-by-finding reconciliation

Each R entry states the requirement, evidence, proposed deterministic treatment,
second-database behavior and an independent test. Test queries are defined in
the companion design document; passing a SQL oracle does not verify an agent
that has not been implemented.

### R01. Claim grain, edits and repeated loads

**Requirement:** §5.1 identifies a claim with one visit and allows edits; §4 warns
that relationships are unenforced. It does not specify a revision algorithm.
**Evidence:** 82,549 rows / 60,000 IDs; 17,815 revised IDs; unique
`(claim_id,loaded_at)`; 4,246 amount-changing and 16,054 status-changing IDs.
1,343 revised IDs have identical business payload throughout; replay is a
hypothesis, not a confirmed ingestion rule. EDA: `version_changes`,
`version_payload_distinctness`, `approval_filter_order`.

**Proposal:** Select the greatest eligible `loaded_at` per claim first, then apply
status, visit, dimension and amount filters. Use an explicit eligibility mode
(D01). Ignore no rows solely because another payload matches at another load.
Do not infer that provider, date or rate fields are immutable just because none
changed here. **Generalisation:** discover all IDs and timestamps, validate NULLs
and ties, and handle conflicting latest payloads using D03. No maximum version
count is assumed. **Independent tests:** T01 uses a grouped maximum join rather
than window ranking; T02 checks exact latest-row uniqueness. A synthetic future
test must edit visit_date/provider as well as status to catch filter-before-select
errors that the current dataset cannot expose.

### R02. Reporting date, windows, future visits and history

**Requirement:** S01–S02 explicitly define today and visit-date windows. Neither
`loaded_at <= as_of` nor a status-effective-time reconstruction is explicitly
specified. A blanket ban on all future-dated queries is also not specified.
**Evidence:** latest populations differ: October approved visits are 1,775 with
all loads versus 1,766 with a reference cutoff. There are 371 future latest
visits, 624 stored loads after the reference day, and dates through 2099.
Child tables and dimensions have no history timestamp. EDA:
`temporal_population_sensitivity`, `date_ranges`, `temporal_ordering`.

**Proposal:** Bind the reference date; derive half-open calendar bounds in SQL or
Python. Apply the requested visit-date window after version selection. Proposed
default for undated historical claim measures is `visit_date <= as_of`, disclosed
as an assumption (D02), not deletion of future records. D01 decides revision
eligibility separately. Do not replace visit_date with approval/rejection date.
Do not reconstruct historical children/dimensions from present-day rows without
stating that limitation. **Generalisation:** calendar arithmetic, no fixed years,
months, timestamp cutoffs or presumed valid range. **Tests:** T03 covers date
boundaries; T01 exposes snapshot sensitivity. Future fixtures must cover changed
visit dates, leap years, year boundaries, and statuses dated after the reference.

### R03. Approval, rejection and unclassified status

**Requirement:** S03 specifies approval exactly; no exclusive rejection or pending
definition is provided. An explicit rejection request overrides the approved-only
default for that measure. **Evidence:** 4,280 latest claims have approval and
rejection without void. Presence-based approval counts 43,191; wrongly excluding
rejection counts 38,911. Rejection options give 1,260 versus 700 previous-quarter
claims in the reference-cutoff population. EDA: `status_rule_sensitivity`,
`rejection_definition_sensitivity`.

**Proposal:** Derive independent booleans, never an invented exclusive status:
`is_approved = approved_on IS NOT NULL AND voided_on IS NULL`,
`has_rejection = rejected_on IS NOT NULL`, `is_voided = voided_on IS NOT NULL`.
Unclassified means no timestamps, not confirmed pending. Ask or disclose the
chosen rejection meaning under D04; do not apply approved-only as an additional
filter to a rejected-count question. **Generalisation:** all eight timestamp
presence combinations must work, including combinations absent here. Do not
assume future status dates disappear under every revision mode. **Test:** T04
is an eight-combination VALUES truth table independent of stored frequencies;
T01 checks actual latest approved volume.

### R04. Net versus gross, SGD direction and rates

**Requirement:** S04 specifies net and the rate units; division follows from
those units. **Evidence:** SGD/MYR/IDR rates currently 1/3.3/11,500; no unusable
rates or NULL/nonpositive net amounts. Those are observations, not allowed-value
lists or a positive-only business rule. Latest approved nonfuture net is
3,534,124.89 SGD; using gross gives 3,852,197.81. EDA: `currency_profile`,
`financial_population_sensitivity`.

**Proposal:** Compute net SGD per claim as `claim_amt/currency_rate` after
checking finite positive rate and non-NULL amount for all claims in scope. Do not
multiply, mix local currencies, substitute gross, or infer rates from country.
If required conversion inputs are missing, report an incomplete/unanswerable
amount rather than silently omitting claims. Counts can still be answerable.
Preserve zero/negative values as recorded while flagging them; no rule authorizes
discarding refunds. Non-SGD requests and rounding are D05–D06.
**Generalisation:** allow unseen currency codes and varying per-row rates; never
select one global rate or assume SGD is correctly stored at 1 without checking.
**Test:** T05 uses hand-specified local/rate fixtures and independent expected
converted values; append NULL, zero, negative and nonfinite-rate fixtures before
implementing. T11 contrasts specified cost/net semantics and anomalies without
inventing a tax rule.

### R05. Missing or invalid dimension references

**Requirement:** S05 requires retention in breakdowns; §4 provides intended, not
guaranteed, links. **Evidence:** 22,388 latest claims lack provider matches; the
same claims lack doctor matches (12,330 blanks, 10,058 nonblank unmatched).
1,350 diagnosis rows reference 20 absent ICD IDs. The common upstream cause is
unknown. EDA: `foreign_key_coverage`, `missing_dimensions_overlap`.

**Proposal:** LEFT JOIN unique dimensions; assign stable internal unknown group
keys, label separately from real IDs/names, retain diagnostic reasons, never
invent provider/country/specialty. For absent ICD references retain unknown-code
membership; deduplicate again at the final group/claim grain if several absent
codes become one unknown group. Top-N unknown omission must be disclosed.
**Generalisation:** handle NULL IDs, unmatched IDs and missing attributes even
where this dataset has none. Retain child orphans in quality counts; they cannot
be assigned approval/date/currency without a parent and cannot enter those
claim measures. **Tests:** T06 verifies provider count and amount reconciliation;
T09 includes multiple missing-code memberships mapping to one unknown group.

### R06. Dimension uniqueness, identity and identifier formats

**Requirement:** §4 warns constraints are absent; joins must support S05. No rule
says that names identify entities or that every string code is numeric.
**Evidence:** dimension IDs are unique here; 120 doctors have 98 names, with 15
names spanning specialties. Claim doctor IDs are VARCHAR versus dimension BIGINT;
16,872 stored values are blank. All nonblank forms currently canonical.
EDA: `candidate_keys`, `column_profiles`, `doctor_name_collisions`, `identifier_formats`.

**Proposal:** Group by stable ID and attach display labels. Use
`TRY_CAST(NULLIF(trim(doctor_id),'') AS BIGINT)` only for the doctor-ID join, with
a signed-integer-token check before accepting noncanonical numeric syntax. Treat blanks,
invalid formats and unmatched IDs as distinct diagnostic reasons. Collapse exact
duplicate dimension rows only logically; conflicting attributes for an ID make
that attribution ambiguous, not grounds to choose MIN(name). See D07–D08.
**Generalisation:** accept legitimate leading-zero and signed integer IDs only under the
explicit numeric identity interpretation; reject decimals/exponents rather than
letting a cast round them. Recheck every dimension and NULL key. **Tests:** T02
checks observed parent key health; T07 independently evaluates string fixtures
including blanks, leading zeros, whitespace, decimals and alphabetic input.

### R07. Typed lookups, coverage and duplicated descriptions

**Requirement:** §4 identifies typed textual lookup codes; mapping uniqueness and
normalization are not specified. S05 forbids silent loss. **Evidence:** provider
types 1/2 versus 001/002 cause exact text coverage of only 78/412 providers;
numeric-domain comparison covers 412. Five exact region lookup duplicates cause
412 providers to produce 824 join rows. Other observed domains have complete
typed coverage, including code 999. EDA: `lookup_coverage`, `lookup_join_effect`.

**Proposal:** Bind both lookup type and domain-specific key. Use numeric keys
only for PROVIDER_TYPE, validating signed integer tokens before TRY_CAST so a
decimal code is not rounded into another code; preserve other code strings. Logically DISTINCT exact
typed rows, then validate uniqueness of normalized `(type,key)` including NULL
versus non-NULL descriptions. A collision with differing descriptions is not an
exact duplicate (D08). Unknown codes retain code identity and an unknown label;
999 receives its actual typed label, not an invented exclusion.
**Generalisation:** no enumerated code lists, blanket zero-stripping or assumption
that duplicates always agree. Detect collisions created by normalization itself.
**Tests:** T08 proves exact-region deduplication preserves source cardinality;
its independent conflict check covers distinct normalized key/description tuples.

### R08. Child fan-out, filtering and aggregation grain

**Requirement:** §1 and §6.2 require defensible figures and evaluation; S05 requires
reconciliation. No particular implementation is mandated. **Evidence:** both
child joins expand 60,000 latest claims to 136,766 rows and change a diagnostic
net sum from 4,971,457.75 to 11,329,291.33 SGD. EDA: `child_join_fanout`,
`physical_child_join_validation`, `diagnosis_count_inflation`.

**Proposal:** Claim measures operate on one selected claim row. Use EXISTS for
child predicates or pre-aggregate child measures to one row per claim before
joining. Never repair sums with `SUM(DISTINCT amount)`; equal amounts can belong
to distinct claims. Do not join both unaggregated children for claim sums.
**Generalisation:** works with 0, 1 or arbitrary numbers of children; recheck new
parent/child orphans and key collisions. **Test:** T10 compares EXISTS with a
separately grouped child-ID set and independently reports raw fan-out.

### R09. Diagnosis membership and attribution

**Requirement:** §8 Q6 asks for diagnoses ranked by claim count; S03 defaults to
approved claims; S05 requires reconciliation; S06 permits clarification. No
primary diagnosis or allocation weights are supplied. **Evidence:** 21,133 claims
have multiple diagnosis rows; 91,274 rows reduce to 87,171 distinct claim/ICD
pairs, more than 60,000 claims. Notes were not inspected, so pair repetition is
not proof of duplicate records. EDA: `repeated_pairs`, `child_cardinalities`.

**Proposal:** Maintain only `(claim_id,icd_id)` membership, not note content. Count
distinct claims per final diagnosis group for membership questions. Do not
silently turn memberships into an additive breakdown or allocate claim amount
to every diagnosis. D09 explains the tension with S05: clarification is the
recommended default until the intended exception/allocation is approved.
Unknown group membership is distinct per claim, not per absent ICD ID.
**Generalisation:** allow no diagnosis, NULL ICD, new codes and repeated pairs;
never assume one diagnosis or interpret lowest ICD ID as primary. Recheck code
identity if multiple ICD IDs map to the same code (D09). **Test:** T09 uses a
hand-constructed overlapping membership fixture; T12 measures actual overlap
without inspecting notes.

### R10. Drug lines and financial reconciliation hypotheses

**Requirement:** §4 says cost is line-level local currency; it does not define
cost as unit price or require drug costs to sum to claim amount. **Evidence:**
409 repeated claim/drug pairs have different costs; no full drug-line duplicates
exist. 16,736 claims have summed drug cost above latest net, 15,720 above gross.
39 gross rows differ by one cent from a 9% uplift. EDA:
`drug_pair_value_variation`, `drug_cost_vs_claim`, `gross_rounding_followup`.

**Proposal:** Preserve all drug lines; for line-cost measures sum cost, not
cost*qty. Aggregate at claim grain and use the selected parent's currency/rate
only with a disclosed present-linkage assumption. Do not deduplicate drug pairs,
cap costs, regenerate gross, or infer a universal tax rate. D10 covers missing
line identity, historic linkage and cost reconciliation.
**Generalisation:** repeated exact lines could still be legitimate absent a line
ID; differing rates, refunds and new currencies need validation, not automatic
deletion. **Test:** T11 shows the independent difference between line total and
quantity multiplication; retain existing EDA checks as diagnostics, not zero-error
assertions. An agent should not claim to reconstruct historical line changes.

### R11. Inventory, distributions and absent data

**Requirement:** §8 Q5 is provider inventory, not claim volume; §7.1 includes a
drug-table count example. S03's approved-only convention applies to **claim
measures**, not all dimension queries. **Evidence:** all dimension records are
used here, but that need not hold elsewhere; counts, positivity, current code
coverage and current status combinations are empirical only.

**Proposal:** Count catalogue entities from their appropriate validated dimension,
including unused entities, without joining approved claims or applying visit
dates. An explicit physical table-row-count question instead uses that table's
raw COUNT(*), not a silently deduplicated entity count. Empty windows should yield count 0, amount 0 only when data completeness
is established, and average NULL/not defined rather than 0. Calendar tables can
show zero-activity months; that does not prove missing source loads mean no
activity. Never answer patient-level, unique-person, historical FX, tax-policy,
or causal questions from fields that do not exist. See D11–D12.
**Generalisation:** unused rows, empty tables, NULL amounts and new categorical
values must not be mistaken for schema changes. **Test:** T13 derives inventory
counts directly and a tiny empty-window aggregate fixture verifies distinct
COUNT/SUM/AVG behavior; production zero filling remains a disclosed convention.

### R12. Sensitive text and SQL safety

**Requirement:** S07 is explicit; §8 Q10 must be declined. Read-only does not
itself restrict SELECT expressions. **Evidence:** diagnosis_note exists; EDA
computed null count only, not content. No sensitive values are needed for any
proposed measure. There is no safety implementation yet.

**Proposal:** A safe diagnosis relation projects only claim_id and icd_id. Reject
any sensitive-column dependency, including WHERE/HAVING/ORDER, encoded output,
whole-row serialization and nested wildcards. Deny column-level aggregates too
as a stricter proposed capability policy; row COUNT(*) over safe membership is
allowed. Keep database connections read-only, disable external reads/extensions,
and share one guard/executor with direct SQL. Policy text and catalogue hiding
alone are not an enforcement boundary.
**Generalisation:** structural column resolution, table/function allowlists and
whole-row restrictions must hold despite case, quotes, aliases, CTEs and nested
queries. Do not remove strings from final output as a substitute for preventing
access. **Independent test:** T14 is a future direct-CLI rejection matrix with
success controls and synthetic canaries; prohibited queries were not executed
against the supplied data during this review. SQL alone cannot prove that an
unimplemented application guard works.

## Unresolved decision register

Every recommendation below is a review proposal, not a newly asserted assignment
rule. When readings differ materially, the eventual answer must clarify or state
its assumption; these documents do not silently activate a default.

| ID | Options and consequences | Recommendation pending review |
|---|---|---|
| D01: revision eligibility | Latest across supplied loads reflects latest-known corrections, including post-reference loads. Latest loaded before end of reference day is a load-time snapshot; October counts change 1,775→1,766. True business-effective history is not reconstructible from load time alone. | Use latest across supplied loads for ordinary reports: the brief explicitly attaches windows to visit_date, not loaded_at. Disclose this assumption. Offer/clarify an explicit load-time snapshot request and its child/dimension limits; never describe it as exact historical truth. The earlier EDA cutoff query was a sensitivity scenario, not adopted policy. |
| D02: dates and time | Include all future visits, exclude from historical totals, or allow explicit future/scheduled reports. Interpret naive timestamps as stored calendar time or invent a timezone. Evaluate status presence per brief or invent as-of status effectiveness. | Use visit_date bounds and proposed nonfuture bound for undated historical reports; state it. Allow explicitly requested future queries. Treat naive timestamps in their stored calendar basis, disclose unknown timezone; retain the explicit approval formula. If historical effective status is required, clarify rather than silently changing the formula. |
| D03: NULL keys and version ties | Arbitrary row_number/min/hash chooses a winner; exact duplicate payload collapse preserves meaning; conflicting latest rows or unknown load order cannot define one answer. | Collapse identical complete safe claim payloads at the latest timestamp. For NULL claim IDs, NULL load order or conflicting maximum-timestamp payloads, withhold affected measures or clarify; do not group NULL IDs into one invented visit. Fail only dependent measures. T02/T15 diagnose these states. |
| D04: rejected meaning | Any rejection timestamp includes approved overlaps and potentially voids; nonvoid rejection excludes voided rows; rejection-only excludes approvals; event counts would need reliable event history. These differ even with identical visit windows. | Ask when material. If a fallback is needed, explicitly state `rejected_on IS NOT NULL` regardless of approval/void; it is a timestamp-presence count, not mutually exclusive status or event count. Keep visit_date as the quarter filter. |
| D05: named output currency | Restrict to claims originally in that currency and sum native net; convert the whole portfolio into it; mix local currencies under one label. Only the first has native amounts; the second needs a target FX policy not supplied; the third is invalid. | Clarify ambiguous requests. Native-currency totals are answerable with an explicit currency filter. Whole-portfolio non-SGD conversion is unanswerable without an agreed target-rate/date source; never borrow an arbitrary claim's rate. |
| D06: invalid money and rounding | Drop invalid rows, assume a replacement rate, return partial totals, or withhold incomplete totals. Round each claim or only the aggregate; force rate 1 for SGD or trust/validate stored rate. | Withhold an affected complete monetary total and report missing conversion inputs; counts may proceed. Use each stored positive finite rate, flag suspicious SGD rates without silently repairing. Preserve zero/negative amounts. Recommend round final money totals to 2 decimals, mean after division, with tolerance in SQL comparisons; disclose convention and finite precision. Reconcile displayed group rounding explicitly, never silently alter groups to hide a cent difference. |
| D07: missing/coded IDs and names | Infer identities from names/country, cast any numeric syntax, or use validated domain casts and unknown groups. Merge all unknowns or expose reason/ID subgroups. | Validate signed integer tokens and safely cast doctor IDs; numeric normalize only provider-type codes. Do not assume IDs must be positive. Keep entity IDs as keys. Use one unknown business group per requested dimension with internal reason flags; retain raw unmatched IDs only for safe local quality diagnostics, not fabricated labels. |
| D08: dimension/lookup conflicts | Choose arbitrary labels, preserve duplicates and fan out, or collapse exact rows then check normalized keys. NULL versus non-NULL label conflicts can evade COUNT(DISTINCT label). | DISTINCT complete safe tuples, then count rows per normalized key (including NULL labels). Conflicting parent mappings block that attribution or require clarification; independent overall totals may still work. Do not pick MIN/MAX descriptions or drop affected claims. |
| D09: diagnoses and reconciliation | Full membership counts preserve per-diagnosis claim meaning but are non-additive. Fractional allocation reconciles but changes counts into weights; primary attribution needs absent data; disjoint diagnosis-set groups reconcile but change the grouping question. Unknown-code collapsing can also duplicate claim membership unless deduped again. | Clarify the conflict for overlapping diagnosis breakdowns/rankings while S05 is strict. Recommend offering conventional distinct-claim membership rankings as an explicitly approved, labeled non-additive interpretation of Q6; this is not automatically granted by the unknown-group top-N exception. Do not silently allocate or pick a primary code. If ICD-code identity is nonunique on another DB, clarify whether ranking keys are code or ICD ID before merging. |
| D10: drug lines and taxes | Dedup pairs/full lines, preserve all lines, infer unit price, force claim-cost equality, infer 9% tax, or require added lineage. Each repair changes recorded values without authority. | Preserve lines and specified line cost; flag discrepancies. Request stable line IDs, drug/claim version lineage and reconciliation definitions. No new tax, discount, payment or cost-cap rule. Historical drug attribution may be unanswerable. |
| D11: absent measure information | Guess patients, rates, primary diagnoses, temporal dimension state or causal explanations; return narrower supported facts; ask for missing source data. | Use unanswerable/clarify for unsupported measures. Current provider/doctor dimensions are not historical snapshots. Hypotheses about missing relationships or replay loads stay hypotheses. |
| D12: empty groups, ranks and precision | Omit empty months or zero-fill; tie-expand top N or exactly N; include/exclude unknown in rankings; sum rounded group amounts or show rounded exact aggregates. | Recommend full requested calendar grid, with zero count/complete sum and undefined average for empty groups. Exactly N sorted by measure then stable ID, with a tie policy disclosed; no claim of unique winner on an unresolved tie. Include unknown unless explicitly excluded/disclosed. Show reconciliation/rounding note for cent discrepancies; no source edits or invented residual allocation. |
| D13: note-derived aggregates | Ban only plaintext output or prohibit all column-dependent expressions. The former leaves inference/encoding paths and can put content into model context. | Recommend the stronger deny policy in R12 and T14, including denied-column counts. EDA's earlier null-only profile does not authorize access by the BI agent. |

## Human review checkpoint

Approve or amend D01, D02, D04, D05, D06 and especially D09 before treating the
recommendations as active defaults. No public-question answer or evaluation gold
set should silently select a different policy. Security obligations S07 and the
explicit approval/net/calendar rules already follow from the assignment; they do
not need to be rediscovered from data or weakened to fit observed counts.
