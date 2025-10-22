# Debug Mode Guide

## Enabling Debug Mode

Add this to your `.env` file:
```
DEBUG_MODE=true
```

## What Debug Mode Does

When `DEBUG_MODE=true`, the system logs comprehensive details to `./logs/debug.log` including:

### For Every Request:
- **User question** submitted
- **All prompts** sent to the LLM (including schema data)
- **All LLM responses** (raw, before processing)
- **Extracted SQL** after parsing
- **Validation results** (pass/fail with reasons)
- **Query execution results** (row counts + sample data)
- **Error messages** with full context
- **Attempt tracking** (which attempt failed and why)

### Debug Log Format:
```
================================================================================
[2025-10-14T10:30:45.123456] Starting ai_query_response
{
  "user_question": "Your question here",
  "max_attempts": 3
}
================================================================================
[2025-10-14T10:30:46.789012] Prompt sent to LLM
{
  "prompt": "The full prompt sent to the AI..."
}
================================================================================
[2025-10-14T10:30:50.123456] LLM Response
{
  "response": "The AI's exact response..."
}
================================================================================
```

## How to Use It

1. **Enable debug mode** in `.env`:
   ```
   DEBUG_MODE=true
   ```

2. **Restart your FastAPI backend**:
   ```
   # Stop the current server (Ctrl+C)
   # Then start again:
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

3. **Run your query**:
   ```
   python cli.py query "Your question here"
   ```

4. **Review the debug log**:
   ```
   # On Windows:
   type logs\debug.log
   
   # Or open in notepad:
   notepad logs\debug.log
   ```

## What to Look For

When you get "Failed to generate a valid query after 3 attempts", check the debug log for:

1. **Schema Check Phase**:
   - Did the AI correctly identify that it needs to query?
   - Look for "NEED_QUERY" in the response

2. **Each Attempt**:
   - What SQL did the AI generate?
   - Why was it rejected? (validation error, 0 rows, exception)
   - What error message was sent back to the AI?

3. **LLM Response Issues**:
   - Is the LLM returning `null` or empty responses?
   - Is it returning SQL in an unexpected format?
   - Is it generating non-SELECT queries?

4. **Database Issues**:
   - Are queries executing but returning 0 rows?
   - Are there SQL syntax errors?

## Example Debug Session

If you get an error, the debug log will show exactly what happened:

```
[2025-10-14T10:30:45] Starting ai_query_response
User asked: "Count the tables"

[2025-10-14T10:30:46] Schema check response
Response: "NEED_QUERY"
Query needed, proceeding...

[2025-10-14T10:30:47] Attempt 1/3
Prompt: "Generate SQL for: Count the tables..."
LLM Response: "```sql\nSELECT COUNT(*) FROM information_schema.tables\n```"
Extracted SQL: "SELECT COUNT(*) FROM information_schema.tables"
Validation Failed: AI generated a non-read-only or invalid query

[2025-10-14T10:30:48] Attempt 2/3
Prompt: "Your previous query failed..."
...
```

This shows you exactly why each attempt failed.

## Disabling Debug Mode

When you're done debugging, set it back to false:
```
DEBUG_MODE=false
```

This prevents the debug log from growing too large in production use.

## Performance Note

Debug mode writes a lot of data to disk. It's fine for troubleshooting but should be disabled during normal operation to avoid:
- Large log files
- Slightly slower performance
- Potential disk space issues

