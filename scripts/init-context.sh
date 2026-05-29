#!/bin/bash

# 1. Copy context/*.example.md files
for example_file in context/*.example.md; do
  if [ -f "$example_file" ]; then
    base_name="${example_file%.example.md}.md"
    cp "$example_file" "$base_name"
    echo "Copied: $example_file → $base_name"
  fi
done

# 2. Copy .env.example to .env
if [ -f ".env.example" ]; then
  cp ".env.example" ".env"
  echo "Copied: .env.example → .env"
fi

# 3. Check for uv and set up project
if ! command -v uv &> /dev/null; then
  echo ""
  echo "⚠️  uv not found. Installation instructions:"
  echo ""
  echo "Linux/macOS: curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "Windows: powershell -c \"irm https://astral.sh/uv/install.ps1 | iex\""
  echo ""
  echo "After install, run this script again."
else
  echo "✓ uv found"
  echo ""
  echo "Installing dependencies with uv sync..."
  uv sync
  echo ""
  echo "Activating virtual environment..."
  source .venv/bin/activate
  echo "✓ Project setup complete!"
fi
