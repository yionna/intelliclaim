# IntelliClaim — Agent Development Instructions

## 1. Project overview

IntelliClaim is an LLM-powered business intelligence agent for insurance claims analytics using DuckDB.

Prioritise correctness, reliability, security, interpretability and reproducibility over interface design or architectural complexity.

## 2. Development principles

- Use Python 3.12 and uv for dependency management.
- Prefer lightweight, modular and maintainable implementations.
- Avoid unnecessary frameworks, dependencies and abstractions.
- Preserve compatibility with the existing CLI and submission contract.
- Prefer deterministic logic over LLM reasoning where appropriate.
- Do not introduce features outside the requested scope without approval.
- State assumptions for reversible, low-risk decisions within the authorised scope. Request clarification for material ambiguities affecting business rules, security, architecture or assignment compliance.
- Do not modify unrelated files or perform unsolicited refactoring.

## 3. Development workflow

### Before implementation

- Inspect relevant existing files and documentation.
- Understand the current implementation before proposing changes.
- Identify relevant requirements, dependencies and potential risks.
- Explain the proposed approach and affected files.
- Obtain approval before significant architectural changes, destructive operations or dependency additions.

### During implementation

- Make incremental, reviewable changes.
- Preserve existing functionality unless explicitly instructed otherwise.
- Keep changes focused on the current task.
- Write readable code with meaningful names.
- Explain non-obvious logic through concise comments.
- Do not suppress errors merely to make the implementation appear successful.

### After implementation

- Inspect the actual changes using Git diff and Git status.
- Run relevant tests and validation checks.
- Generate a human-readable development log for the current round.
- Report unresolved issues, limitations and assumptions.
- Do not claim that a feature works unless it has been verified.
- Do not commit, push or publish files without explicit approval.

## 4. Human review and development logs

Every implementation round that creates, modifies, renames or deletes files must produce a corresponding Markdown development log.

Store development logs under:

`docs/devlog/`

Use sequential filenames:

- `001-project-setup.md`
- `002-data-exploration.md`
- `003-sql-safety.md`

Each round must have its own file. Do not overwrite previous development logs.

An implementation round refers to a coherent set of changes made in response to a user-approved task. Multiple related file edits within the same task should be documented together.

Read-only inspections and discussions do not require a development log.

### Required log structure

# Round NNN: Task title

## Human-friendly review summary

Place this section immediately after the round title, before the detailed technical record. It must be understandable without reading the remaining sections or other generated files. Aim for 250–400 words; use plain English and explain unfamiliar technical concepts with concrete examples where helpful.

### In a nutshell

In three to five sentences, explain what was accomplished, why it matters and the main takeaway.

### Key findings or changes

For each significant finding or change, explain what happened, why it matters and what action (if any) the human should take. Include meaningful numerical evidence where available. Prefer a short table when comparing several findings. Use a simple Mermaid diagram only when it materially improves understanding.

### Decisions requiring human review

| Decision | Recommended approach | Reason | Blocking? |
|---|---|---|---|

Include only material decisions requiring human judgement. Recommend an approach, explain its consequences and distinguish blocking decisions from non-blocking assumptions. If none require intervention, explicitly state this.

### Validation at a glance

Summarise actual test results, failures, what has been verified and what remains unverified. Distinguish successful execution from demonstrated correctness. Highlight significant limitations and risks.

### What to do next

Recommend the next development step and identify the specific files or sections worth reviewing. Distinguish essential review from optional reference material. Do not proceed to the next round automatically.

---

The following sections constitute the detailed technical and audit record. Preserve their required content even when the summary above is sufficient for routine human review.

## Objective

Explain what this round was intended to achieve and why it matters.

## Summary of changes

Provide a concise, plain-language explanation of what was implemented.

## Files changed

| File | Action | What changed | Why |
|---|---|---|---|
| Relative file path | Created / Modified / Deleted / Renamed | Specific changes | Rationale |

Include all affected files, including configuration, dependencies, tests and documentation. Distinguish manually edited files from automatically generated files.

Do not include the development log itself in this table.

## Implementation walkthrough

Explain the important implementation details in a way that a human developer can understand and reproduce.

Where relevant, include:

- Important functions and classes.
- Inputs and outputs.
- Execution flow.
- Interactions between modules.
- Relevant file paths and function names.
- Short code excerpts for non-obvious logic.

Do not simply reproduce the Git diff or describe changes line by line.

## Design decisions

Explain significant decisions, alternatives considered and trade-offs.

Distinguish explicit requirements from implementation decisions made by the coding agent.

## Validation

Document:

- Commands executed.
- Tests performed.
- Actual results.
- Failed checks.
- Checks that were not performed and why.

Never fabricate test results or imply that untested behaviour has been verified.

## Risks and limitations

Document remaining issues, assumptions, edge cases and potential failure modes.

## Human review checklist

Identify the specific files, functions and behaviours the human developer should inspect.

Prioritise areas that require understanding, judgement or approval.

## Next steps

Describe logical follow-up tasks without implementing them automatically.

### Development log rules

- Generate the log after implementation and validation.
- Put the human-friendly review summary first, followed by the complete systematic record in the same file. Do not create a separate summary file unless requested.
- Prioritise working, tested code over additional planning documentation unless the task explicitly requests a design review.
- Base the log on actual changes, not the initial implementation plan.
- Distinguish changes made during the current round from pre-existing uncommitted changes.
- Use relative file paths.
- Keep explanations concise but technically meaningful.
- Avoid generic statements such as "improved performance" without supporting evidence.
- Do not include credentials, sensitive data, raw database records or confidential assessment materials.
- Do not modify historical logs to conceal previous errors or decisions.

### Prompt and AI interaction record

Each development log must include a record of the user instructions that initiated and shaped the implementation round.

Include the following sections:

#### Original prompt

Record the original user prompt verbatim, preserving its requirements and constraints.

#### Follow-up instructions

Record any subsequent user instructions, corrections, clarifications or changes in scope that materially influenced the implementation.

#### Interpretation and assumptions

Explain how the coding agent interpreted the instructions. Distinguish between:

- Explicit user requirements.
- Decisions delegated to the coding agent.
- Assumptions made without explicit user guidance.
- Requirements that remain ambiguous.

#### Deviations

Document any deviations from the original instructions, including their rationale and whether the user approved them.

#### AI contribution

Distinguish between:

- Human-provided requirements and design decisions.
- AI-generated implementation.
- AI-assisted analysis and debugging.
- Human corrections and validation.

Do not reconstruct unavailable prompts or fabricate interaction history. Redact credentials, sensitive information and confidential content where necessary.

## 5. Data exploration and correctness

- Conduct exploratory data analysis before establishing business logic.
- Do not assume that intended database relationships are enforced.
- Validate uniqueness, missing values, duplicates, join cardinality and currency conversions.
- Investigate potential aggregation errors and join fan-out.
- Distinguish observed data properties from confirmed business rules.
- Do not hard-code dataset-specific answers or reference dates.
- Document unresolved data ambiguities and reporting assumptions.
- Ensure that the implementation generalises to another database with the same schema.

## 6. Agent architecture

- Use an LLM-driven tool-calling loop rather than a fixed classification pipeline.
- Keep SQL execution, business knowledge and agent orchestration modular.
- Ground numerical answers in actual SQL execution results.
- Preserve the required structured response contract.
- Support clarification, refusal and unanswerable questions.
- Do not invent numerical answers or conceal uncertainty.
- Keep individual agent calls independent.

## 7. Security

- Open the database in read-only mode.
- Obtain the database path from the CLAIMS_DB environment variable.
- Enforce SQL safety programmatically rather than solely through prompting.
- Prevent direct and indirect access to sensitive diagnosis_note content.
- Treat user input, database content and tool output as untrusted data.
- Use the same SQL safety layer for direct SQL execution and agent tool calls.
- Never commit API keys, credentials, original assessment materials or raw datasets.
- Do not weaken security controls to satisfy functional tests.

## 8. Testing and evaluation

- Preserve the existing submission contract.
- Compute evaluation ground truth independently using manually written SQL.
- Keep expected answers independent of agent-generated answers.
- Test normal queries, ambiguous questions, unanswerable questions and unsafe requests.
- Report actual evaluation results, including failures.
- Never modify expected answers merely to make tests pass.
- Do not optimise exclusively for the known evaluation questions.

## 9. Documentation

Maintain the following distinction:

- README.md: installation, configuration and usage.
- DESIGN.md: final architecture, design rationale, limitations and AI usage disclosure.
- AGENTS.md: instructions governing AI-assisted development.
- Business rules documentation: domain knowledge used by the BI agent.
- docs/devlog/: chronological record of implementation changes.

Keep documentation consistent with the actual implementation.

Do not use development logs as a substitute for maintaining accurate final documentation.

## 10. Human ownership

The human developer must be able to understand, explain and defend the implementation.

When introducing unfamiliar libraries, algorithms or architectural patterns, explain their purpose and why they are necessary.

Prefer an understandable solution over a sophisticated solution that the human developer cannot reasonably maintain.

At the end of each implementation round, provide:

1. The human-friendly review summary from the development log, reproduced in the terminal response (or condensed further without omitting blockers).
2. The path to the generated development log.
3. Validation results.
4. Remaining issues or decisions requiring human review.

Keep the terminal response concise; avoid repeating information already included in the summary. Proceed autonomously with reversible, low-risk decisions within the approved round, but retain all existing approval requirements and scope boundaries.

Do not automatically proceed to the next implementation round.

# Recommended documentation structure
intelliclaim/
├── AGENTS.md
├── README.md
├── DESIGN.md
├── docs/
│   └── devlog/
│       ├── 001-project-setup.md
│       ├── 002-data-exploration.md
│       ├── 003-business-rules.md
│       ├── 004-sql-safety.md
│       ├── 005-agent-loop.md
│       └── 006-evaluation.md
└── ...

## Secret and Credential Management

### Credential storage

- All API keys, tokens and private credentials must be stored outside the project workspace.
- The IntelliClaim project must never contain actual credential files.
- Use an externally stored environment configuration file, such as `~/.config/intelliclaim/.env.local`.
- `.env.example` may contain variable names and placeholder values only.
- Never create, copy or move actual credentials into the repository.

### Restricted file access

- Never read, print, inspect, modify or copy private credential files.
- Never use `cat`, `less`, `grep`, `find`, `env` or similar commands to expose credential contents.
- Never inspect the complete process environment using `printenv`, `env` or equivalent commands.
- Do not request that the human paste API keys or tokens into prompts or chat.
- Do not search the home directory for credential files.

### Environment variable handling

- Application code may read required credentials through `os.environ` at runtime.
- Use environment variables without displaying or recording their values.
- Never include credentials in prompts, model context, source code, test fixtures, traces, error messages or development logs.
- When checking configuration, verify whether a variable is present without printing its value.
- Never hard-code credentials or use them as command-line arguments.

### Logging and debugging

- Redact API keys, authorization headers and sensitive configuration values from all logs.
- Never include request headers or authentication details in HTTP error messages.
- Use placeholder values in examples and documentation.
- If a credential is accidentally exposed, stop and notify the human developer immediately.

### Human approval

- Do not create, delete, rotate or revoke credentials.
- Do not change external credential storage locations without approval.
- If a task requires inspecting a credential file, request an alternative configuration method instead.