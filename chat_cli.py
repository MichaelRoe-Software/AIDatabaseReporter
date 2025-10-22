"""Interactive Chat CLI for Question Clarification

Provides a conversational interface where the AI can ask follow-up questions
to clarify ambiguous queries before executing them.
"""
import sys
import requests
import os
import time
from typing import Optional, Dict, Any


def print_separator():
    """Print a visual separator"""
    print("\n" + "─" * 60 + "\n")


def print_user_prompt():
    """Print user input prompt"""
    print("You: ", end="", flush=True)


def print_ai_response(message: str, prefix: str = "Assistant"):
    """Print AI response with formatting"""
    print(f"\n{prefix}: {message}\n")


def chat_query(api_url: str, question: str, session_id: Optional[str] = None,
               user_response: Optional[str] = None, timeout: int = 120) -> Dict[str, Any]:
    """Send a chat query request to the backend

    Args:
        api_url: Backend API URL
        question: Initial question or continuation
        session_id: Session ID for continuing conversation
        user_response: User's response to a clarifying question
        timeout: Request timeout

    Returns:
        Response dict with status, message, session_id, etc.
    """
    try:
        payload = {"question": question}
        if session_id:
            payload["session_id"] = session_id
        if user_response:
            payload["user_response"] = user_response

        response = requests.post(
            f"{api_url}/query/chat",
            json=payload,
            timeout=timeout
        )
        response.raise_for_status()
        return response.json()

    except requests.exceptions.Timeout:
        return {
            "status": "error",
            "message": f"Request timeout after {timeout}s. The AI took too long to respond."
        }
    except requests.exceptions.RequestException as e:
        return {
            "status": "error",
            "message": f"Connection error: {str(e)}"
        }


def run_interactive_chat(api_url: str):
    """Run interactive chat session for query clarification"""

    print("\n" + "=" * 60)
    print("🤖 AI Database Chat - Interactive Query Assistant")
    print("=" * 60)
    print("\nI'll help you query the database by asking clarifying questions")
    print("if needed. Type 'exit', 'quit', or 'q' to end the conversation.\n")
    print_separator()

    session_id = None
    conversation_active = False

    while True:
        # Get user input
        if not conversation_active:
            print_user_prompt()
            user_input = input().strip()
        else:
            print_user_prompt()
            user_input = input().strip()

        # Check for exit commands
        if user_input.lower() in ['exit', 'quit', 'q']:
            print("\n👋 Goodbye! Chat session ended.\n")
            break

        if not user_input:
            print("⚠️  Please enter a question or response.\n")
            continue

        # Show thinking indicator
        print("\n🤔 Thinking...", end="", flush=True)

        # Send request
        if not conversation_active:
            # Initial question
            result = chat_query(api_url, user_input)
        else:
            # Continuing conversation
            result = chat_query(api_url, user_input, session_id=session_id, user_response=user_input)

        # Clear thinking indicator
        print("\r" + " " * 20 + "\r", end="", flush=True)

        # Handle response
        status = result.get("status", "error")

        if status == "error":
            print_ai_response(f"❌ Error: {result.get('message', 'Unknown error')}", "System")
            conversation_active = False
            session_id = None
            print_separator()
            continue

        elif status == "needs_clarification":
            # AI is asking a clarifying question
            session_id = result.get("session_id")
            clarifying_question = result.get("message", "Can you provide more details?")
            conversation_active = True

            print_ai_response(f"🔍 {clarifying_question}", "Assistant")
            print("💡 Tip: Provide specific details to help me understand your request better.\n")

        elif status == "clarified":
            # Question is now clear, show structured query
            structured_query = result.get("structured_query", "")
            print_ai_response(f"✅ Got it! I understand you want: {structured_query}", "Assistant")
            print("⏳ Executing query...\n")

            # The backend should execute automatically, show result
            if "result" in result:
                print("─" * 60)
                print("📊 RESULT:")
                print("─" * 60)
                print(result["result"])
                print("─" * 60)

            # Reset for new conversation
            conversation_active = False
            session_id = None
            print_separator()
            print("Ready for your next question!\n")

        elif status == "completed":
            # Query executed and completed
            print_ai_response("✅ Query completed!", "System")

            if "result" in result:
                print("─" * 60)
                print("📊 RESULT:")
                print("─" * 60)
                print(result["result"])
                print("─" * 60)

            # Reset for new conversation
            conversation_active = False
            session_id = None
            print_separator()
            print("Ready for your next question!\n")

        else:
            # Unknown status
            print_ai_response(f"Received: {result.get('message', 'No message')}", "Assistant")
            conversation_active = False
            session_id = None


def main():
    """Main entry point for interactive chat"""
    from dotenv import load_dotenv
    load_dotenv()

    # Get backend URL
    backend_host = os.getenv("BACKEND_HOST", "localhost")
    backend_port = os.getenv("BACKEND_PORT", "8000")
    api_url = os.getenv("API_URL_OVERRIDE") or f"http://{backend_host}:{backend_port}"

    # Check if backend is running
    try:
        response = requests.get(f"{api_url}/", timeout=5)
        if response.status_code != 200:
            print("❌ Backend is not responding correctly.")
            print(f"   Tried: {api_url}")
            print("   Please start the backend: uvicorn app.main:app --reload")
            sys.exit(1)
    except Exception as e:
        print("❌ Cannot connect to backend.")
        print(f"   Tried: {api_url}")
        print(f"   Error: {e}")
        print("   Please start the backend: uvicorn app.main:app --reload")
        sys.exit(1)

    # Run interactive chat
    try:
        run_interactive_chat(api_url)
    except KeyboardInterrupt:
        print("\n\n👋 Chat interrupted. Goodbye!\n")
        sys.exit(0)


if __name__ == "__main__":
    main()

