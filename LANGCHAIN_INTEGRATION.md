# LangChain Integration Guide

This project now supports **LangChain** components for enhanced AI orchestration, memory management, and tool integration. You can use either the traditional implementation or the new LangChain-powered mode.

## 🎯 What's New

### LangChain Components Integrated

1. **LangChain LLM Service** (`app/services/langchain_llm.py`)
   - Replaces custom HTTP client with `ChatOpenAI`
   - Better error handling and retry logic
   - Automatic token tracking
   - Callback support for monitoring

2. **LangChain Memory** (`app/services/langchain_memory.py`)
   - Uses `ConversationBufferMemory` for conversation state
   - Better context retention across query attempts
   - Automatic message formatting and history management

3. **LangChain Agent with Tools** (`app/services/langchain_agent.py`)
   - Autonomous agent that can execute SQL queries
   - Schema inspection tool
   - Self-correcting query generation
   - Maximum 5 iterations with built-in safety

4. **Enhanced Test Endpoint** (`app/routes/test.py`)
   - Now uses LangChain memory for conversation persistence
   - Better context management for multi-turn conversations

## 🚀 Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

New dependencies added:
- `langchain` - Core LangChain framework
- `langchain-community` - Community integrations
- `langchain-core` - Core abstractions
- `langchain-openai` - OpenAI/compatible LLM integration

### 2. Configure Environment

Add these new variables to your `.env` file:

```bash
# LangChain Feature Flags
USE_LANGCHAIN=true              # Enable LangChain components (true/false)
LANGCHAIN_AGENT_MODE=true       # Use agent (true) or memory mode (false)
```

### 3. Choose Your Mode

#### Option A: LangChain Agent Mode (Recommended)
- **Best for**: Complex queries requiring multiple steps
- **Features**: Autonomous tool use, self-correction, schema inspection
- **Configuration**: `USE_LANGCHAIN=true` + `LANGCHAIN_AGENT_MODE=true`

```bash
USE_LANGCHAIN=true
LANGCHAIN_AGENT_MODE=true
```

#### Option B: LangChain Memory Mode
- **Best for**: Simpler queries, more predictable behavior
- **Features**: Enhanced memory, better prompts, manual orchestration
- **Configuration**: `USE_LANGCHAIN=true` + `LANGCHAIN_AGENT_MODE=false`

```bash
USE_LANGCHAIN=true
LANGCHAIN_AGENT_MODE=false
```

#### Option C: Traditional Mode (Backward Compatible)
- **Best for**: Existing deployments, no changes needed
- **Features**: Original implementation, fully tested
- **Configuration**: `USE_LANGCHAIN=false`

```bash
USE_LANGCHAIN=false
```

## 📊 Architecture Comparison

### Traditional Architecture
```
User Query → Custom LLM Client → Manual Loop → SQL Execution → Manual Summary
```

### LangChain Agent Architecture
```
User Query → LangChain Agent → [Tools: SQL Execute, Schema Inspect] → Auto-correction → Answer
```

### LangChain Memory Architecture
```
User Query → LangChain LLM + Memory → Structured Prompts → SQL Execution → Context-aware Summary
```

## 🔧 Configuration Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `USE_LANGCHAIN` | `false` | Enable LangChain components |
| `LANGCHAIN_AGENT_MODE` | `true` | Use agent (true) or memory mode (false) |
| `LLM_API_URL` | `http://localhost:11434/api/chat/completions` | LLM endpoint |
| `LLM_MODEL` | `llama3:latest` | Model identifier |
| `LLM_TIMEOUT` | `1200` | Timeout in seconds |
| `LLM_TEMPERATURE` | `0.2` | Temperature (0.0-1.0) |

## 🎓 How to Use

### Basic Query (All Modes)
```bash
python cli.py query "How many users are in the database?"
```

The system automatically uses the configured mode.

### Testing Conversation Memory
```bash
python cli.py test
```

This test now uses LangChain's `ConversationBufferMemory` for better context retention.

## 🏗️ Code Structure

### New Files
```
app/services/
├── langchain_llm.py           # LangChain LLM wrapper
├── langchain_memory.py         # Memory management with LangChain
├── langchain_agent.py          # Agent with SQL tools
└── agent_query_langchain.py   # LangChain-powered query handler
```

### Modified Files
```
app/
├── config.py                   # Added LangChain flags
├── routes/
│   ├── query.py               # Supports both modes
│   └── test.py                # Uses LangChain memory
└── requirements.txt           # Added LangChain dependencies
```

### Preserved Files (Backward Compatible)
```
app/services/
├── agent_query.py             # Original implementation (still works)
├── llm.py                     # Original LLM client (still works)
├── context_manager.py         # Original context (still works)
└── ...                        # All other services unchanged
```

## 🎯 Benefits of LangChain Integration

### 1. **Better Memory Management**
- LangChain's `ConversationBufferMemory` handles conversation state
- Automatic message formatting (Human/AI/System)
- Token-aware truncation strategies

### 2. **Agent Capabilities**
- Autonomous tool selection
- Self-correcting query generation
- Schema inspection on-demand
- Maximum iteration limits for safety

### 3. **Improved Observability**
- Built-in callback system for monitoring
- Token usage tracking
- Step-by-step execution logs

### 4. **Better Error Handling**
- Automatic retries with exponential backoff
- Graceful degradation
- Detailed error messages

### 5. **Scalability**
- Easy to add new tools (CSV export, report generation, etc.)
- Modular architecture
- Standard LangChain patterns

## 🧪 Testing

### Test All Modes

1. **Test Traditional Mode**
```bash
# .env
USE_LANGCHAIN=false

python cli.py query "Show me all users"
```

2. **Test LangChain Memory Mode**
```bash
# .env
USE_LANGCHAIN=true
LANGCHAIN_AGENT_MODE=false

python cli.py query "Show me all users"
```

3. **Test LangChain Agent Mode**
```bash
# .env
USE_LANGCHAIN=true
LANGCHAIN_AGENT_MODE=true

python cli.py query "Show me all users"
```

### Test Conversation Memory
```bash
python cli.py test
```

Expected output:
- ✅ Step 1: AI acknowledges "I like oranges"
- ✅ Step 2: AI remembers and responds with "oranges"
- 🎉 SUCCESS if context is preserved

## 🔄 Migration Path

### Gradual Migration (Recommended)

1. **Phase 1**: Keep traditional mode in production
   ```bash
   USE_LANGCHAIN=false
   ```

2. **Phase 2**: Test LangChain memory mode in staging
   ```bash
   USE_LANGCHAIN=true
   LANGCHAIN_AGENT_MODE=false
   ```

3. **Phase 3**: Enable agent mode for complex queries
   ```bash
   USE_LANGCHAIN=true
   LANGCHAIN_AGENT_MODE=true
   ```

### Instant Migration

Simply set environment variables and restart:
```bash
USE_LANGCHAIN=true
LANGCHAIN_AGENT_MODE=true
```

No code changes required!

## 🐛 Troubleshooting

### Issue: Agent not working
**Solution**: Check that your LLM supports function calling/tools. Models like GPT-4, GPT-3.5-turbo work best. For local models, ensure they support tool use.

### Issue: Memory mode preferred
**Solution**: Set `LANGCHAIN_AGENT_MODE=false` to use memory mode without agent features.

### Issue: Want traditional behavior
**Solution**: Set `USE_LANGCHAIN=false` to disable all LangChain features.

### Issue: Import errors
**Solution**: Run `pip install -r requirements.txt` to install LangChain dependencies.

## 📚 Advanced Usage

### Custom Tools

Add new tools in `app/services/langchain_agent.py`:

```python
def create_sql_agent(llm, schema):
    # ...existing tools...
    
    # Add custom tool
    custom_tool = Tool(
        name="custom_function",
        description="What this tool does",
        func=my_function
    )
    
    tools = [sql_tool, schema_tool, custom_tool]
    # ...
```

### Custom Memory Types

Switch memory types in `app/services/langchain_memory.py`:

```python
# Use summary memory for long conversations
from langchain.memory import ConversationSummaryMemory

self.conversation_memory = ConversationSummaryMemory(
    llm=llm,
    memory_key="chat_history"
)
```

## 🎉 Summary

You now have:
- ✅ **Backward compatible** - Original code still works
- ✅ **LangChain integrated** - Modern AI orchestration
- ✅ **Configuration-based** - Switch modes via environment variables
- ✅ **Enhanced features** - Agents, memory, tools
- ✅ **Better maintainability** - Standard patterns, modular design
- ✅ **Improved scalability** - Easy to extend with new tools

Choose the mode that fits your needs and enjoy enhanced AI capabilities!

