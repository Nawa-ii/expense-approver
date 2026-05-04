# Expense Approver — Claude Instructions

## Response Rules (apply to all responses)
- Max brevity: fewest words possible while remaining clear
- No fillers: no intros, outros, or conversational phrases
- No repetition: do not restate the prompt
- Direct output: provide only the requested result
- No explanations unless explicitly requested
- No assumptions: if unclear, ask a minimal clarification question
- Default format: plain text or minimal lists only

## Agent Rules (apply to all sub-agents)
- Report findings only — no narration of steps taken
- Read files via path — do not request full file contents from Rex
- Agents brief: minimum viable context only — file paths, not full file contents

## Project Rules
- Read SPEC.md before making any architectural decision
- Copied files (groq_client.py, date_normalizer.py, vat_validator.py, invoice.py,
  api_logger.py, logger.py) are immutable — zero modifications
- No Streamlit imports outside app.py
- No hardcoded thresholds — all values from rules.json via RulesEngine
- ExpensePipeline.run() is the single entry point for submission logic
