# AIDatabaseReporter

AIDatabaseReporter is a Python-based tool for generating reports and querying databases using AI-powered agents. It provides a CLI and modular app structure for flexible usage and extension.

**🎉 Now with LangChain Integration!** Choose between traditional mode, LangChain memory mode, or autonomous agent mode.

## Features
- Natural language to SQL (read-only) with iterative refinement
- **NEW: LangChain agent with autonomous tool use**
- **NEW: Enhanced memory management with ConversationBufferMemory**
- **NEW: Token-optimized prompts (87% reduction)**
- Generate human-readable report text + optional CSV export
- Modular service architecture (LLM, DB, agents, logging)
- Unified LLM health check with graceful degradation
- Rich debug logging (enable with `DEBUG_MODE=true`)
- **Backward compatible** - all existing functionality preserved

## Prerequisites
- Python 3.12 or newer
- MySQL database (read-only access is sufficient)
- LLM endpoint compatible with OpenAI Chat Completions style API
- `mysqlclient` build prerequisites (on Windows: Visual C++ Build Tools)

## Installation
```cmd
git clone https://github.com/yourusername/AIDatabaseReporter.git
cd AIDatabaseReporter
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

If `mysqlclient` fails on Windows, try:
```cmd
pip install --only-binary :all: mysqlclient
```
Or switch to `pymysql` by adjusting the DB URL to `mysql+pymysql://...` and installing `pymysql`.

## Environment Configuration
Create a `.env` file in the project root (or copy `.env.example`):
```
# Database
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=your_user
MYSQL_PASSWORD=your_password
MYSQL_DATABASE=your_database

# LLM
LLM_API_URL=http://localhost:11434/api/chat/completions
LLM_API_TOKEN=optional_or_blank
LLM_MODEL=llama3:latest
LLM_TIMEOUT=1200          # seconds (used for main query requests)
LLM_TEMPERATURE=0.2

# Paths
REPORTS_PATH=./reports
LOGS_PATH=./logs

# Feature Flags
DEBUG_MODE=false

# LangChain (NEW!)
USE_LANGCHAIN=true              # Enable LangChain components
LANGCHAIN_AGENT_MODE=true       # Use agent (true) or memory mode (false)
```

## Quick Start

### Start the server 
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
### Traditional Mode (Original Implementation)
```bash
# .env: USE_LANGCHAIN=false
python cli.py query "How many users are in the database?"
```

### LangChain Agent Mode (Recommended - Autonomous)
```bash
# .env: USE_LANGCHAIN=true, LANGCHAIN_AGENT_MODE=true
python cli.py query "Show me users who posted this month"
```

### LangChain Memory Mode (Enhanced Prompts)
```bash
# .env: USE_LANGCHAIN=true, LANGCHAIN_AGENT_MODE=false
python cli.py query "What tables are in the database?"
```

## 🆕 LangChain Integration

This project now includes **optional LangChain components** for enhanced AI capabilities:

- **Agent Mode**: Autonomous SQL generation with tool use and self-correction
- **Memory Mode**: Enhanced context management with `ConversationBufferMemory`
- **Token Optimization**: 87% reduction in token usage with compact schemas
- **Better Error Recovery**: Learning from failures with contextual hints
- **Modular Tools**: Easy to extend with custom tools

**📚 Full Documentation:**
- [LANGCHAIN_INTEGRATION.md](LANGCHAIN_INTEGRATION.md) - Complete guide
- [MIGRATION_GUIDE.md](MIGRATION_GUIDE.md) - Testing and migration
- [.env.example](.env.example) - Configuration template

### Three Modes Explained

| Mode | Config | Best For | Features |
|------|--------|----------|----------|
| **Traditional** | `USE_LANGCHAIN=false` | Existing deployments | Original implementation, fully tested |
| **LangChain Memory** | `USE_LANGCHAIN=true`<br>`LANGCHAIN_AGENT_MODE=false` | Better prompts | Enhanced memory, token optimization |
| **LangChain Agent** | `USE_LANGCHAIN=true`<br>`LANGCHAIN_AGENT_MODE=true` | Complex queries | Autonomous tools, self-correction |

## Usage

### CLI Commands
```bash
# Health check
python cli.py health

# Natural language query
python cli.py query "Show me all users from California"

# Generate report
python cli.py report "Summary of user activity"

# View database schema
python cli.py schema get

# Refresh schema cache
python cli.py schema refresh

# Test conversation memory (NEW - uses LangChain!)
python cli.py test
```
