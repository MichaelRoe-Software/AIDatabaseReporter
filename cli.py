#!/usr/bin/env python3
"""
Terminal CLI client for AI Database Reporter backend.

Features:
- Natural language query execution with live progress
- Report generation with CSV export
- Schema inspection and cache refresh
- Health checks with preflight diagnostics
- Configurable timeouts and endpoints

Usage Examples:
    python cli.py health
    python cli.py query "How many users registered today?"
    python cli.py report "Generate sales summary by region"
    python cli.py schema get
    python cli.py schema refresh
"""
import sys
import requests
import os
from dotenv import load_dotenv
import json
import threading
import time
from typing import Optional

# Load environment configuration
load_dotenv()

# ===== Configuration =====
# Backend connection settings (can be overridden via environment)
BACKEND_HOST = os.getenv("BACKEND_HOST", "localhost")
BACKEND_PORT = os.getenv("BACKEND_PORT", "8000")
API_URL = os.getenv("API_URL_OVERRIDE") or f"http://{BACKEND_HOST}:{BACKEND_PORT}"

# Timeout settings
CLI_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "1200")) + 60  # LLM timeout + 60s buffer
QUICK_TIMEOUT = 30  # For health/schema operations

# ===== Utility Functions =====

def is_html(content: str) -> bool:
    """Detect if response is HTML (indicates wrong server or error page)."""
    snippet = content.strip().lower()[:200]
    return snippet.startswith('<!doctype html') or snippet.startswith('<html')


def preflight() -> bool:
    """Check that the backend responds with expected JSON health object.

    This detects common issues like:
    - Apache/nginx on wrong port
    - Uvicorn not running
    - Network connectivity problems

    Returns:
        bool: True if backend is responding correctly, False otherwise
    """
    try:
        resp = requests.get(f"{API_URL}/", timeout=5)
        ctype = resp.headers.get('content-type', '')

        # Check if we got HTML instead of JSON
        if 'application/json' not in ctype:
            if is_html(resp.text):
                print("⚠ Connected to a non-API server on", API_URL)
                print("Received HTML instead of JSON. This often means:")
                print("  • Another service (e.g. Apache) is bound to that port")
                print("  • Uvicorn is running on a different interface/port")
                print("  • BACKEND_HOST/BACKEND_PORT mismatch")
                return False

        # Try parsing JSON response
        try:
            data = resp.json()
        except Exception:
            print("⚠ Could not parse JSON from root endpoint.")
            return False

        # Verify expected structure
        if 'status' in data:
            return True

        print("⚠ Root endpoint JSON missing 'status' key.")
        return False

    except requests.ConnectionError as e:
        print("❌ Cannot connect to backend:", e)
        return False
    except requests.Timeout:
        print("❌ Preflight timeout connecting to backend.")
        return False


def health_command() -> bool:
    """Execute health check command.

    Returns:
        bool: True if healthy, False otherwise
    """
    print(f"Preflight check to {API_URL} ...")
    ok = preflight()
    if not ok:
        print("Result: FAILED")
        print("Troubleshooting:")
        print("  1. Is uvicorn running? Example: uvicorn app.main:app --host 0.0.0.0 --port 8000")
        print("  2. Is another service occupying the port? (netstat / tasklist / lsof)")
        print("  3. If running inside WSL or container, use the correct HOST/IP")
        print("  4. Set API_URL_OVERRIDE or BACKEND_HOST/BACKEND_PORT env vars")
    else:
        print("Result: OK")
    return ok


def countdown_timer_thread(timeout_seconds: int, stop_event: threading.Event) -> None:
    """Display a countdown timer with progress bar in a separate thread.

    Args:
        timeout_seconds: Total timeout duration
        stop_event: Event to signal when to stop the countdown
    """
    start_time = time.time()
    while not stop_event.is_set():
        elapsed = int(time.time() - start_time)
        remaining = timeout_seconds - elapsed

        if remaining <= 0:
            break

        minutes = remaining // 60
        seconds = remaining % 60

        # Create progress bar visualization
        progress = (elapsed / timeout_seconds) * 100
        bar_length = 30
        filled = int((progress / 100) * bar_length)
        bar = '█' * filled + '░' * (bar_length - filled)

        # Print countdown with progress bar on same line (overwrite previous)
        print(f"\r⏳ Waiting for AI response... [{bar}] {minutes:02d}:{seconds:02d} remaining ({int(progress)}%)", end='', flush=True)

        time.sleep(1)


def send_request(endpoint: str, data: Optional[dict] = None, method: str = "post") -> dict:
    """Send HTTP request to backend API with proper error handling.

    Args:
        endpoint: API endpoint path (e.g., /query, /report)
        data: JSON payload for POST requests
        method: HTTP method (post or get)

    Returns:
        dict: JSON response from server

    Exits:
        Calls sys.exit(1) on timeout, HTTP errors, or connection failures
    """
    # Run preflight check for main query/report endpoints
    if endpoint in ("/query", "/report"):
        if not preflight():
            print("Aborting request due to failed preflight.")
            sys.exit(1)

    url = f"{API_URL}{endpoint}"

    try:
        if method == "post":
            # Display request information
            print(f"Sending request to {endpoint}...")
            print(f"Timeout set to: {CLI_TIMEOUT}s ({CLI_TIMEOUT//60} minutes)")
            print(f"Model: {os.getenv('LLM_MODEL', 'not set')}")
            print()

            # Start countdown timer in background thread
            timer_stop = threading.Event()
            timer_thread = threading.Thread(target=lambda: countdown_timer_thread(CLI_TIMEOUT, timer_stop))
            timer_thread.daemon = True
            timer_thread.start()

            try:
                # Execute POST request with full timeout
                resp = requests.post(url, json=data, timeout=CLI_TIMEOUT)
            finally:
                # Stop timer and clean up
                timer_stop.set()
                timer_thread.join(timeout=1)
                print()  # New line after timer

        else:  # GET request
            resp = requests.get(url, timeout=30)

        # Enhanced 404 diagnostics - detect HTML error pages
        if resp.status_code == 404 and is_html(resp.text):
            print("\n❌ Received HTML 404 page. This likely means you're hitting Apache or another server, not the FastAPI app.")
            print("Check that uvicorn is running on the same host/port shown below:")
            print(f"  Expected API URL: {API_URL}")
            print("Remedies:")
            print("  • Stop the other service or change FastAPI port (e.g. --port 8010)")
            print("  • Set BACKEND_HOST to the actual interface where uvicorn listens")
            print("  • Use API_URL_OVERRIDE to target a specific URL")
            sys.exit(1)

        # Raise exception for HTTP errors (4xx, 5xx)
        resp.raise_for_status()
        return resp.json()

    except requests.exceptions.Timeout:
        print(f"\n\n❌ Request timeout after {CLI_TIMEOUT}s ({CLI_TIMEOUT//60} minutes).")
        print(f"The LLM model took too long to respond.")
        print(f"\n🔧 Troubleshooting:")
        print(f"  1. Current LLM_TIMEOUT: {os.getenv('LLM_TIMEOUT', '1200')}s")
        print(f"  2. Current Model: {os.getenv('LLM_MODEL', 'unknown')}")
        print(f"  3. Try increasing LLM_TIMEOUT in .env (e.g., LLM_TIMEOUT=3600)")
        print(f"  4. Check logs/debug.log for details")
        sys.exit(1)

    except requests.exceptions.HTTPError as e:
        print(f"\n❌ HTTP Error {e.response.status_code}: {e.response.text}")
        sys.exit(1)

    except requests.exceptions.RequestException as e:
        print(f"\n❌ Connection Error: Could not connect to server at {API_URL}")
        print(f"   {e}")
        sys.exit(1)


# ===== Command Handlers =====

def test_conversation_command():
    """Interactive conversation test to verify LLM context persistence.

    Tests whether the LLM remembers previous messages in the conversation.
    """
    print("\n" + "="*60)
    print("🧪 CONVERSATION PERSISTENCE TEST")
    print("="*60)
    print("This test checks if the LLM maintains context across messages.")
    print("Test sequence:")
    print("  1. Tell AI: 'I like oranges'")
    print("  2. Ask AI: 'What do I like?'")
    print("  3. If AI remembers 'oranges', context is persistent!")
    print("="*60 + "\n")

    if not preflight():
        print("❌ Backend is not responding. Cannot run test.")
        return

    session_id = f"test_{int(time.time())}"

    # Step 1: Provide contextual information
    print("📤 Step 1: Sending contextual information...")
    print("   Message: 'I like oranges'\n")

    try:
        resp = requests.post(
            f"{API_URL}/test/conversation",
            json={"message": "I like oranges", "session_id": session_id},
            timeout=CLI_TIMEOUT
        )
        resp.raise_for_status()
        result = resp.json()

        print("✅ AI Response:")
        print(f"   {result.get('response', 'No response')}")
        print(f"   (Messages in conversation: {result.get('message_count', 0)})\n")

    except Exception as e:
        print(f"❌ Error in step 1: {e}\n")
        return

    # Small delay for dramatic effect
    time.sleep(1)

    # Step 2: Test if AI remembers context
    print("📤 Step 2: Testing memory...")
    print("   Message: 'What do I like?'\n")

    try:
        resp = requests.post(
            f"{API_URL}/test/conversation",
            json={"message": "What do I like?", "session_id": session_id},
            timeout=CLI_TIMEOUT
        )
        resp.raise_for_status()
        result = resp.json()

        print("✅ AI Response:")
        print(f"   {result.get('response', 'No response')}")
        print(f"   (Messages in conversation: {result.get('message_count', 0)})\n")

        # Analyze result
        response_text = result.get('response', '').lower()
        if 'orange' in response_text:
            print("="*60)
            print("🎉 SUCCESS! The AI remembered 'oranges' from the context!")
            print(f"   Model: {os.getenv('LLM_MODEL', 'unknown')}")
            print("   Context persistence: ✅ CONFIRMED")
            print("="*60)
        else:
            print("="*60)
            print("⚠️  CONTEXT NOT PRESERVED")
            print("   The AI did not mention 'oranges' in its response.")
            print(f"   Model: {os.getenv('LLM_MODEL', 'unknown')}")
            print("   This may indicate:")
            print("   • The model doesn't support conversation history")
            print("   • The API doesn't pass message history correctly")
            print("   • The model is too small to maintain context")
            print("="*60)

        # Show full conversation history
        print("\n📜 Full Conversation History:")
        print("-" * 60)
        for i, msg in enumerate(result.get('history', []), 1):
            role = msg.get('role', 'unknown').upper()
            content = msg.get('content', '')
            print(f"{i}. {role}: {content}")
        print("-" * 60)

    except Exception as e:
        print(f"❌ Error in step 2: {e}\n")
        return

    print(f"\n💡 Tip: Use session_id '{session_id}' to view history via API")
    print(f"   GET {API_URL}/test/conversation/{session_id}")

def chat_command():
    """Launch interactive chat mode for query clarification"""
    print("\n" + "="*60)
    print("🤖 INTERACTIVE CHAT MODE")
    print("="*60)
    print("The AI will ask clarifying questions if your request is ambiguous.")
    print("Type 'exit', 'quit', or 'q' to end the chat.\n")

    if not preflight():
        print("❌ Backend is not responding. Cannot start chat.")
        return

    print("Ready! Ask your question:\n")

    session_id = None

    while True:
        # Get user input
        print("You: ", end="", flush=True)
        user_input = input().strip()

        # Check for exit
        if user_input.lower() in ['exit', 'quit', 'q']:
            print("\n👋 Chat ended. Goodbye!\n")
            break

        if not user_input:
            continue

        # Prepare request
        payload = {"question": user_input}
        if session_id:
            payload["session_id"] = session_id
            payload["user_response"] = user_input

        # Send request
        print("\n🤔 Thinking...", end="", flush=True)

        try:
            resp = requests.post(
                f"{API_URL}/query/chat",
                json=payload,
                timeout=CLI_TIMEOUT
            )
            resp.raise_for_status()
            result = resp.json()
        except Exception as e:
            print(f"\r❌ Error: {e}\n")
            session_id = None
            continue

        # Clear thinking indicator
        print("\r" + " " * 20 + "\r", end="", flush=True)

        status = result.get("status")

        if status == "needs_clarification":
            # AI needs more info
            session_id = result.get("session_id")
            message = result.get("message", "Can you provide more details?")
            print(f"Assistant: 🔍 {message}\n")

        elif status == "completed":
            # Query executed successfully
            structured = result.get("structured_query", "")
            if structured:
                print(f"Assistant: ✅ Got it! Executing: {structured}\n")

            print("─" * 60)
            print("📊 RESULT:")
            print("─" * 60)
            print(result.get("result", "No result"))
            print("─" * 60 + "\n")

            # Reset for next question
            session_id = None
            print("Ready for your next question!\n")

        elif status == "error":
            print(f"Assistant: ❌ {result.get('message', 'Unknown error')}\n")
            session_id = None

        else:
            print(f"Assistant: {result.get('message', 'No response')}\n")
            session_id = None

def main():
    """Main CLI entry point - parse arguments and dispatch commands."""

    # Handle 'health' command (no question argument needed)
    if len(sys.argv) >= 2 and sys.argv[1].lower() == 'health':
        health_command()
        return

    # Handle 'test' command for conversation persistence testing
    if len(sys.argv) >= 2 and sys.argv[1].lower() == 'test':
        test_conversation_command()
        return

    # Handle 'chat' command for interactive clarification
    if len(sys.argv) >= 2 and sys.argv[1].lower() == 'chat':
        chat_command()
        return

    # Require at least command + argument for other operations
    if len(sys.argv) < 3:
        print("Usage: python cli.py [query|report|schema|health|test|chat] [question or 'get']")
        print("\nExamples:")
        print("  python cli.py health")
        print("  python cli.py test")
        print("  python cli.py chat                    # Interactive mode with clarification")
        print("  python cli.py query \"How many users are in the database?\"")
        print("  python cli.py report \"Generate a summary of all users\"")
        print("  python cli.py schema get")
        print("  python cli.py schema refresh")
        print(f"\n⚙️  Configuration:")
        print(f"  Timeout: {CLI_TIMEOUT}s ({CLI_TIMEOUT//60} minutes)")
        print(f"  Model: {os.getenv('LLM_MODEL', 'not set')}")
        print(f"  Backend: {API_URL}")
        return

    cmd = sys.argv[1].lower()
    arg = sys.argv[2] if len(sys.argv) > 2 else None

    # ===== Query Command =====
    if cmd == "query":
        result = send_request("/query", {"query": arg})
        print("\n" + "="*60)
        print("✅ QUERY RESULT:")
        print("="*60)
        print(result.get("result", "No result"))
        print("="*60 + "\n")

    # ===== Report Command =====
    elif cmd == "report":
        result = send_request("/report", {"content": arg})
        print("\n" + "="*60)
        print("✅ REPORT CREATED:")
        print("="*60)
        print(result.get("message", "No message"))
        if result.get("report_id"):
            print(f"Report ID: {result['report_id']}")
        print("="*60 + "\n")

    # ===== Schema Commands =====
    elif cmd == "schema":
        # Handle 'schema refresh' subcommand
        if arg and arg.lower() == "refresh":
            print("Refreshing schema cache...")
            try:
                resp = requests.post(f"{API_URL}/schema/refresh", timeout=QUICK_TIMEOUT)
                resp.raise_for_status()
                data = resp.json()
                print("\n" + "="*60)
                print("✅ SCHEMA REFRESHED:")
                print("="*60)
                print(f"Tables loaded: {data.get('tables')}\n")
                print("Sample (first 3 tables):")
                schema = data.get("schema", {})
                for i, (tbl, cols) in enumerate(schema.items()):
                    if i >= 3:
                        break
                    print(f"  - {tbl}: {cols[:5]}{'...' if len(cols) > 5 else ''}")
                print("="*60 + "\n")
            except requests.exceptions.RequestException as e:
                print(f"❌ Failed to refresh schema: {e}")
            return

        # Default: Get current schema
        result = send_request("/schema", method="get")
        print("\n" + "="*60)
        print("📊 DATABASE SCHEMA:")
        print("="*60)
        print(json.dumps(result.get("schema", {}), indent=2))
        print("="*60 + "\n")

    # ===== Unknown Command =====
    else:
        print(f"❌ Unknown command: {cmd}")
        print("Valid commands: query, report, schema, health")


if __name__ == "__main__":
    main()
