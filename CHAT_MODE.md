# Interactive Chat Mode - Question Clarification System

## Overview

The new **Interactive Chat Mode** adds an intelligent clarification layer that parses user questions through AI before executing database queries. The AI can engage in a conversation with the user to resolve ambiguities and ensure clear, structured requests.

## 🎯 Key Features

### 1. **Ambiguity Detection**
The AI automatically identifies unclear or ambiguous questions:
- Missing time periods ("How many users?" → needs date range)
- Vague aggregations ("Show me sales" → needs grouping)
- Incomplete context ("What about orders?" → needs specific info)

### 2. **Conversational Clarification**
The AI asks follow-up questions ONE at a time:
- "What time period are you interested in?"
- "Would you like total sales or sales by product?"
- "Do you want recent orders or all orders?"

### 3. **Structured Query Generation**
Once clarified, the AI generates a structured query description:
- "Count of users where created_at is in October 2025"
- "Top 5 products ordered by sales amount descending"
- "List of orders from the last 30 days with customer details"

### 4. **Automatic Execution**
After clarification, the system automatically executes the query and returns results.

## 🚀 Usage

### Quick Start

```bash
python cli.py chat
```

This launches an interactive session where you can chat with the AI.

### Example Conversation 1: Ambiguous Question

```
You: How many users?
