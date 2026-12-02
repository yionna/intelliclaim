# Development Notes (Human's interpretation with succinct points)
## EDA findings and actionable items (Execution 002) -- 1st Dec 2026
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

## LLM API Testing (After Execution 005) -- 2nd Dec 2026
1. (Completed) LLM API setup.
    - LLM API choice: Grok. 
    - Model: openai/gpt-oss-120b. 
    - API key added to .env.local outside repo directory. 
    - Configure note: run these code in the project terminal before running other commands.
    ```
    set -a
    source ~/.config/intelliclaim/.env.local
    set +a
    ```
2. API Query testing
    - Problem found: Error code 403 returned for the command
    ```
    uv run python run_agent.py \
        --question "How many distinct claims are in the database?" \
        --as-of 2026-11-30
    ```
    returns
    ```
    {"status": "unanswerable", "answer": "Model API request failed (HTTP 403).", "tables": [], "sql": [], "assumptions": []}
    ```
    - Tested in external environment. Worked fine.
    ```
        curl -sS https://api.groq.com/openai/v1/chat/completions \
    -H "Authorization: Bearer $MODEL_API_KEY" \
    -H "Content-Type: application/json" \
    -d '{
        "model": "openai/gpt-oss-120b",
        "messages": [
        {"role": "user", "content": "Reply with OK"}
        ],
        "max_tokens": 30
    }'
    ```
    returns
    ```
    {"id":"chatcmpl-e5ec45a5-3950-4edf-8cd7-f1c877cbb272","object":"chat.completion","created":1796188311,"model":"openai/gpt-oss-120b","choices":[{"index":0,"message":{"role":"assistant","content":"","reasoning":"The user says \"Reply with OK\". The developer message says nothing about constraints. It's just a request to respond \"OK\". That is"},"logprobs":null,"finish_reason":"length"}],"usage":{"queue_time":0.36984132,"prompt_tokens":74,"prompt_time":0.002973359,"completion_tokens":30,"completion_time":0.061890779,"total_tokens":104,"total_time":0.064864138,"completion_tokens_details":{"reasoning_tokens":28}},"usage_breakdown":null,"system_fingerprint":"fp_8655ddce88","x_groq":{"id":"req_01m8tjn38zeqev397v09pqg0ht","seed":1150073641},"service_tier":"on_demand"}
    ```
    **Conclusion: API key valid.**
    - Tested Python HTTP Client
    code:
    ```
        python - <<'PY'
    import os
    import json
    import urllib.request
    import urllib.error

    url = os.environ["MODEL_BASE_URL"].rstrip("/") + "/chat/completions"

    payload = {
        "model": os.environ["MODEL_NAME"],
        "messages": [
            {"role": "user", "content": "Reply with OK"}
        ],
        "max_completion_tokens": 512
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": "Bearer " + os.environ["MODEL_API_KEY"],
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            print("HTTP status:", response.status)
            print(response.read().decode())
    except urllib.error.HTTPError as e:
        print("HTTP status:", e.code)
        print(e.read().decode())
    PY
    ```
    returns
    ```
    HTTP status: 403
    error code: 1010
    ```
    - Test a custom user-agent
    ```
        python - <<'PY'
    import os
    import json
    import urllib.request
    import urllib.error

    url = os.environ["MODEL_BASE_URL"].rstrip("/") + "/chat/completions"

    payload = {
        "model": os.environ["MODEL_NAME"],
        "messages": [
            {"role": "user", "content": "Reply with OK"}
        ],
        "max_completion_tokens": 512
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": "Bearer " + os.environ["MODEL_API_KEY"],
            "Content-Type": "application/json",
            "User-Agent": "IntelliClaim/1.0",
            "Accept": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            print("HTTP status:", response.status)
            print(response.read().decode())
    except urllib.error.HTTPError as e:
        print("HTTP status:", e.code)
        print(e.read().decode())
    PY
    ```
    returns
    ```
        HTTP status: 200
    {"id":"chatcmpl-2982747b-e3b7-436f-b039-9b0965ae1258","object":"chat.completion","created":1796188469,"model":"openai/gpt-oss-120b","choices":[{"index":0,"message":{"role":"assistant","content":"OK","reasoning":"We need to reply \"OK\". Must obey policy: safe. No issues."},"logprobs":null,"finish_reason":"stop"}],"usage":{"queue_time":0.382873524,"prompt_tokens":74,"prompt_time":0.014385924,"completion_tokens":27,"completion_time":0.058004875,"total_tokens":101,"total_time":0.072390799,"completion_tokens_details":{"reasoning_tokens":17}},"usage_breakdown":null,"system_fingerprint":"fp_c868cf1eaa","x_groq":{"id":"req_01m8tjsy6gev0s9zg9f31fz6ag","seed":663078058},"service_tier":"on_demand"}
    ```
3. After 005.1
    - Error: 400 (bad request)
    ```
    uv run python run_agent.py \
    --question "How many distinct claims are in the database?" \
    --as-of 2026-11-30
    ```
    ```
    {"status": "unanswerable", "answer": "Model API request failed (HTTP 400).", "tables": [],"sql": [], "assumptions": []}
    ```

    - Potential cause

    | Possible issue | Likelihood |
    | --- | --- |
    | Unsupported request parameters | High |
    | Incompatible tool-calling configuration  | High |
    | Invalid tool definition schema | Possible |
    | Invalid conversation message structure | Possible |
    | API key or endpoint | Unlikely |

4. After 005.2

    - Error: grok pass succeeded, answer rejected by answer_validation.py because it mistook the datetime like 2026 as a numeric output.
    
    ```
    MODEL_SEND_STORE=false MODEL_MAX_OUTPUT_TOKENS=2048 TRACE_FILE=/tmp/intelliclaim-test3.jsonl uv run python run_agent.py --question "How many distinct claims are in the database?" --as-of 2026-11-30
    ```
    
    returns

    ```
    {"status": "unanswerable", "answer": "Model API request failed (HTTP 429; code=rate_limit_exceeded). Provider reported a context or rate limit.", "tables": [], "sql": [], "assumptions": []}
    ```

    then

    ```
    tail -n 5 /tmp/intelliclaim-test3.jsonl
    ```
    
    returns

    ```
    {"type": "tool_result", "name": "final_answer", "content": {"error": "Every numerical figure must match an attached executed table cell; use cell references or query the missing figure.", "error_type": "AnswerError", "result_registered": false}}
    {"type": "tool_call", "name": "final_answer", "args": {"fields": ["answer", "assumptions", "result_ids", "status"]}}
    {"type": "tool_result", "name": "final_answer", "content": {"error": "Every numerical figure must match an attached executed table cell; use cell references or query the missing figure.", "error_type": "AnswerError", "result_registered": false}}
    {"type": "tool_call", "name": "agent_runtime", "args": {}}
    {"type": "tool_result", "name": "agent_runtime", "content": {"error": "Model API request failed (HTTP 429; code=rate_limit_exceeded). Provider reported a context or rate limit."}}
    ```
    **Solution: type-aware answer grounding**: validate different types of factual assertions against their corresponding sources of truth, rather than treating every number as a SQL-derived statistic.
