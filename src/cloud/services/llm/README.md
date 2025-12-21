# PDF Parsing Agent

This is a PDF document parsing tool based on the MCP (Model Control Protocol) architecture, using the Qwen3 large language model as the core reasoning engine. It can parse text and table data from PDF files.

## Features

- Based on MCP architecture, calling PDF parsing service through standardized protocol
- Supports PDF document structure analysis
- Supports PDF table detection and extraction
- Provides both Web UI interface and programming interface
- Supports multi-turn conversations and session persistence

## Technical Architecture

```
┌─────────────────┐      ┌──────────────────────┐     ┌──────────────────┐
│   User/App      │────▶│  PDF Parsing Agent   │────▶│  MCP PDF Service │
└─────────────────┘      │  (agent_pdf_mcp.py)  │     │  (pdf_mcp_server.│
                         └──────────────────────┘     │   py)            │
                                                      └──────────────────┘
                                                               │
                                                      ┌────────▼──────────┐
                                                      │  PyMuPDF Library  │
                                                      └───────────────────┘
```

## Directory Structure

```
pdf_extractor/
├── agent_pdf_mcp.py      # Main Agent Implementation
├── pdf_mcp_server.py     # MCP PDF Parsing Service
├── start_service.py      # Service Startup Script
├── example_usage.py      # Usage Examples
└── README.md             # Documentation
```

## Installation Dependencies

Before using, please ensure the necessary dependencies are installed:

```bash
pip install langchain langchain-ollama gradio pymupdf4llm pandas
```

## Starting Services

### Method 1: Using startup script (Recommended)

```bash
python start_service.py
```

This will start both the MCP service and Agent UI simultaneously. Then visit http://localhost:7863 to use the web interface.

### Method 2: Start services separately

1. Start the MCP PDF service:
```bash
python pdf_mcp_server.py
```

2. Start the Agent UI:
```bash
python agent_pdf_mcp.py
```

## Usage

### 1. Web UI Method

Visit http://localhost:7863, upload a PDF file, and then you can converse with it to ask questions about the PDF content.

### 2. Programming Interface Method

In other Python files, you can directly call:

```python
from agent_pdf_mcp import query_agent, query_agent_with_pdf

# Direct conversation
response = query_agent("Hello, what can you do?")
print(response)

# Query with PDF file
response = query_agent_with_pdf(
    "Please analyze the content of this PDF file", 
    "path/to/your/pdf_file.pdf"
)
print(response)
```

For more usage examples, please refer to [example_usage.py](file:///d:/Workspace/mcp/NAQ_LLM_Tool/pdf_extractor/example_usage.py).

## MCP Service Details

The MCP service provides the following tools:

1. **analyze_pdf** - Analyze PDF document structure, returning page count, text, and image information
2. **detect_pdf_tables** - Detect tables in PDF and return table information
3. **extract_pdf_table** - Extract data from specified tables in PDF
4. **export_pdf_table_to_csv** - Export extracted table data to CSV file

## Notes

1. Ensure the Ollama service is running and the qwen3 model is installed
2. Ensure port 8002 is not occupied by other programs
3. Uploaded PDF files need to have read permissions
4. If connection issues occur, check firewall settings

## Troubleshooting

1. **Cannot connect to MCP service**: Check if the MCP service started normally and if the port is correct
2. **PDF parsing failed**: Check if the file path is correct and if the file is corrupted
3. **Model unresponsive**: Check if the Ollama service is running normally and if the qwen3 model is installed