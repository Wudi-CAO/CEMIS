#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

# agent_pdf_mcp.py - PDF parsing functionality Agent via MCP service

from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from langchain.agents import create_tool_calling_agent, AgentExecutor
from langchain.tools import tool
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.prompts import MessagesPlaceholder
import gradio as gr
import os
import sys
import asyncio

# Add current directory to Python path for importing MCP client
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'testsse'))
from mcp_client import MCPClient

# =======================
# 1. Custom Tools: PDF Parsing Tools (via MCP service)
# =======================

# Initialize MCP client
mcp_client = None

async def initialize_mcp_client():
    """Initialize MCP client"""
    global mcp_client
    if mcp_client is None:
        mcp_client = MCPClient({
            "type": "sse",
            "url": "http://localhost:8002"  # MCP service address
        })
        await mcp_client.connect()

@tool
def parse_pdf(file_path: str) -> str:
    """
    Parse PDF file through MCP service to extract text and table data
    """
    try:
        # Run asynchronous code in a new event loop
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        # Initialize MCP client
        loop.run_until_complete(initialize_mcp_client())
        
        # Check if file exists
        if not os.path.exists(file_path):
            return f"错误：文件 {file_path} 不存在"
        
        # Check if it's a PDF file
        if not file_path.lower().endswith('.pdf'):
            return f"错误：文件 {file_path} 不是PDF格式"
        
        # Call analyze_pdf tool of MCP service
        analyze_result = loop.run_until_complete(mcp_client.call_tool("analyze_pdf", {
            "file_path": file_path
        }))
        
        if not analyze_result or "error" in str(analyze_result).lower():
            return f"分析PDF文件时出错：{analyze_result}"
        
        # Call detect_pdf_tables tool of MCP service
        tables_result = loop.run_until_complete(mcp_client.call_tool("detect_pdf_tables", {
            "file_path": file_path
        }))
        
        if not tables_result or "error" in str(tables_result).lower():
            return f"检测PDF表格时出错：{tables_result}"
        
        # Combine results
        result = f"PDF文件分析结果：\n{analyze_result}\n\n表格检测结果：\n{tables_result}"
        
        # If content is too long, return only the first 3000 characters
        if len(result) > 3000:
            result = result[:3000] + "\n\n... (内容已截断)"
            
        return f"PDF文件解析成功，内容如下：\n\n{result}"
        
    except Exception as e:
        return f"通过MCP服务解析PDF文件时出错：{str(e)}"
    finally:
        if 'loop' in locals():
            loop.close()

# =======================
# 2. Initialize Local Large Model (Qwen3 via Ollama)
# =======================

llm = ChatOllama(
    model="qwen3",
    temperature=0.3,
)

# =======================
# 3. Create Prompt (supporting history messages)
# =======================

prompt = ChatPromptTemplate.from_messages([
    ("system", "你是一个有用的 AI 助手。请使用提供的工具来回答用户的问题。你可以解析PDF文件并提取其中的文本和表格数据。如果用户提到PDF文件，请指导他们上传文件。"),
    MessagesPlaceholder(variable_name="chat_history"),  # History message placeholder
    ("human", "{input}"),
    ("placeholder", "{agent_scratchpad}"),
])

# =======================
# 4. Create Agent
# =======================

tools = [parse_pdf]

agent = create_tool_calling_agent(
    llm=llm,
    tools=tools,
    prompt=prompt,
)

agent_executor = AgentExecutor(
    agent=agent,
    tools=tools,
    verbose=True,
    handle_parsing_errors=True
)

# =======================
# 5. Add Conversation Memory (independent session per user)
# =======================

def get_session_history(session_id: str):
    # Use memory storage (Redis can be used in production)
    if not hasattr(get_session_history, "store"):
        get_session_history.store = {}
    if session_id not in get_session_history.store:
        get_session_history.store[session_id] = InMemoryChatMessageHistory()
    return get_session_history.store[session_id]

# Wrap into a runnable chain with history
agent_with_history = RunnableWithMessageHistory(
    runnable=agent_executor,
    get_session_history=get_session_history,
    input_messages_key="input",
    history_messages_key="chat_history",
)

# =======================
# 6. Interface for other Python files to call
# =======================

def query_agent(message: str, session_id: str = "default") -> str:
    """
    Interface for other Python files to call
    
    Args:
        message (str): User input message
        session_id (str): Session ID, defaults to "default"
        
    Returns:
        str: Agent's response
    """
    try:
        response = agent_with_history.invoke(
            {"input": message},
            config={"configurable": {"session_id": session_id}}
        )
        return response["output"]
    except Exception as e:
        return f"❌ 错误: {str(e)}"

def query_agent_with_pdf(message: str, file_path: str, session_id: str = "default") -> str:
    """
    Interface for other Python files to call (with PDF file processing)
    
    Args:
        message (str): User input message
        file_path (str): PDF file path
        session_id (str): Session ID, defaults to "default"
        
    Returns:
        str: Agent's response
    """
    try:
        # Call PDF parsing tool
        pdf_result = parse_pdf.invoke({"file_path": file_path})
        # Add PDF content to message
        full_message = f"用户上传了一个PDF文件，请根据以下内容回答问题：\n\n{pdf_result}\n\n用户的问题：{message}"
        
        response = agent_with_history.invoke(
            {"input": full_message},
            config={"configurable": {"session_id": session_id}}
        )
        return response["output"]
    except Exception as e:
        return f"❌ 错误: {str(e)}"

# =======================
# 7. Gradio Web UI
# =======================

# Store uploaded file paths
uploaded_files = {}

def upload_file(file):
    """Handle file upload"""
    if file is not None:
        uploaded_files["current"] = file.name
        return f"✅ 文件上传成功: {file.name}\n\n现在您可以询问关于这个PDF文件的问题了。"
    return "❌ 文件上传失败"

def chat(message, history):
    """
    Gradio chat interface
    """
    try:
        # Check if there's an uploaded file to process
        if "current" in uploaded_files and ("pdf" in message.lower() or "文件" in message.lower() or "内容" in message.lower()):
            file_path = uploaded_files["current"]
            # Call PDF parsing tool
            pdf_result = parse_pdf.invoke({"file_path": file_path})
            # Add PDF content to message
            message = f"用户上传了一个PDF文件，请根据以下内容回答问题：\n\n{pdf_result}\n\n用户的问题：{message}"
        
        response = agent_with_history.invoke(
            {"input": message},
            config={"configurable": {"session_id": "default"}}
        )
        return response["output"]
    except Exception as e:
        return f"❌ 错误: {str(e)}"

# Create Gradio interface - Use ChatInterface to ensure chat functionality works properly
demo = gr.ChatInterface(
    fn=chat,
    title="本地 Qwen3 Agent 助手",
    description="基于 Ollama + LangChain + Qwen3 的本地 Agent，专门用于PDF解析（通过MCP服务）。",
    examples=[
        "你好",
        "请解析我上传的PDF文件"
    ],
    theme=gr.themes.Soft(),
)

# =======================
# 8. Start Service
# =======================

if __name__ == "__main__":
    print("🚀 正在启动 Web UI...")
    print("🌐 启动完成后请访问 http://localhost:7863")
    
    demo.launch(
        share=False, 
        server_name="127.0.0.1", 
        server_port=7863,  # Use a different port
    )