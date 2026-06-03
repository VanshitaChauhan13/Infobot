#!/bin/bash
# Quick setup script for macOS/Linux

echo "Installing Python dependencies..."
pip install -r requirements.txt

echo ""
echo "Setup complete!"
echo ""
echo "NEXT STEPS:"
echo "1. Download and install Ollama from https://ollama.ai"
echo "2. Open a new terminal and run:"
echo "   ollama pull llama3"
echo "   ollama pull nomic-embed-text"
echo "   ollama serve"
echo "3. In another terminal, run from this directory:"
echo "   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"
echo "4. Open http://localhost:8000 in your browser"
echo ""
