# Development Notes (Human's interpretation with succinct points)
## EDA findings and actionable items (Execution 002)
1. "Duplicate roles" -> reflection of claim review history. The final status should be the latest version. Action: Select the appropriate latest claim version before applying approval or other status filters.
2. Relational disconnection -> 22,388 claims cannot be matched to a provider. Those same claims also cannot be matched to a doctor *(unknown cause)*. Note: INNER JOIN could silently discard over a third of claims. Action: Use LEFT JOIN where unmatched claims should remain in the reporting population. Preserve them under an unknown or unmatched category when appropriate. Don't invent missing provider information.
3. TRAP: Joining tables can multiply financial amounts (join fan-out). Action: Use claim-level aggregation, pre-aggregate child tables or use EXISTS for child-based filtering. Simply using COUNT(DISTINCT claim_id) will fix some counting problems, but it won't fix inflated monetary sums.
4. Currency conversion -> SGD, MYR and IDR. Action: Enforce the following conversion rule: claim_amt / currency_rate. Use claim_amt for net claim amounts, rather than grand_total. Don't let the LLM decide the conversion direction on its own.
5. Other data quality problems, see eda/findings.md

| Finding | Interpretation | What to do |
| --- | --- | --- |
| Five duplicate lookup rows | Region joins can double records | Deduplicate exact lookup rows logically |
| Doctor IDs stored as strings and integers | Inconsistent join types | Use safe casting |
| 120 doctors but 98 distinct names | Names are not unique identifiers | Group by doctor ID |
| Provider codes `1` versus `001` | Formatting mismatch | Normalise the provider-type join |
| 371 latest claims have future visit dates | Potential temporal anomaly | Apply the specified reporting date rules |
| 4,280 claims have both approval and rejection timestamps, without voids | Statuses are not mutually exclusive | Follow the supplied approval definition |
| 409 repeated claim/drug pairs | Different costs suggest potentially separate bill lines | Do not blindly deduplicate |
| 1,350 unmatched ICD references | Incomplete diagnosis reference data | Preserve or disclose unknown codes |