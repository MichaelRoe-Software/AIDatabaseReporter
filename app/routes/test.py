"""Test route for conversation persistence experiments.

This endpoint allows testing whether LLMs maintain context across multiple messages
in a conversation thread. Now uses LangChain's memory components.
"""
from fastapi import APIRouter, HTTPException, Request
from app.services.langchain_llm import get_llm_service
from langchain.memory import ConversationBufferMemory
from langchain_core.messages import HumanMessage, AIMessage
import logging
from typing import Any, Dict, List

logger = logging.getLogger(__name__)
router = APIRouter()

# Store conversation memory in-memory (simple implementation for testing)
# In production, use Redis, database, or session storage
conversation_memories: Dict[str, ConversationBufferMemory] = {}

@router.post("/test/conversation")
async def test_conversation(request: Request) -> Dict[str, Any]:
    """Test conversation persistence with LangChain memory.

    Send messages and see if the LLM remembers previous context.
    Use 'reset' in the message to clear conversation history.
    """
    try:
        data = await request.json()
        message = data.get("message")
        session_id = data.get("session_id", "default")

        if not message:
            raise HTTPException(status_code=400, detail="Message parameter is required")

        # Handle reset command
        if message.lower().strip() == "reset":
            if session_id in conversation_memories:
                del conversation_memories[session_id]
            return {
                "response": "Conversation history cleared.",
                "message_count": 0,
                "history": []
            }

        # Initialize or retrieve LangChain memory
        if session_id not in conversation_memories:
            conversation_memories[session_id] = ConversationBufferMemory(
                memory_key="chat_history",
                return_messages=True
            )

        memory = conversation_memories[session_id]

        # Get chat history
        chat_history = memory.load_memory_variables({}).get("chat_history", [])

        # Prepare messages for LLM
        messages = []
        for msg in chat_history:
            if hasattr(msg, 'type'):
                if msg.type == "human":
                    messages.append({"role": "user", "content": msg.content})
                elif msg.type == "ai":
                    messages.append({"role": "assistant", "content": msg.content})

        # Add current message
        messages.append({"role": "user", "content": message})

        # Send to LLM using LangChain
        logger.info(f"Sending conversation with {len(messages)} messages")
        llm_service = get_llm_service()
        response = await llm_service.chat(messages)

        if not response:
            raise HTTPException(status_code=500, detail="LLM did not return a response")

        # Save to LangChain memory
        memory.save_context({"input": message}, {"output": response})

        # Get updated history
        updated_history = memory.load_memory_variables({}).get("chat_history", [])

        # Format history for response
        history_list = []
        for msg in updated_history:
            if hasattr(msg, 'type'):
                role = "user" if msg.type == "human" else "assistant"
                history_list.append({"role": role, "content": msg.content})

        return {
            "response": response,
            "message_count": len(history_list),
            "history": history_list
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in test conversation endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/test/conversation/{session_id}")
async def get_conversation_history(session_id: str) -> Dict[str, Any]:
    """Retrieve conversation history for a session using LangChain memory."""
    if session_id not in conversation_memories:
        return {
            "session_id": session_id,
            "message_count": 0,
            "history": []
        }

    memory = conversation_memories[session_id]
    chat_history = memory.load_memory_variables({}).get("chat_history", [])

    # Format history
    history_list = []
    for msg in chat_history:
        if hasattr(msg, 'type'):
            role = "user" if msg.type == "human" else "assistant"
            history_list.append({"role": role, "content": msg.content})

    return {
        "session_id": session_id,
        "message_count": len(history_list),
        "history": history_list
    }

@router.delete("/test/conversation/{session_id}")
async def clear_conversation_history(session_id: str) -> Dict[str, Any]:
    """Clear LangChain conversation memory for a session."""
    if session_id in conversation_memories:
        del conversation_memories[session_id]
        return {"message": f"Conversation history cleared for session: {session_id}"}
    return {"message": f"No conversation history found for session: {session_id}"}
