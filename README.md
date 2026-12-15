# Hirvagaar standalone local AI

This is the separate local AI project for Hirvagaar. The shop application remains in the main `Hirvagarr` folder on port 8000. This assistant runs on port 8080 and uses Ollama with Qwen3 8B.

Start it with:

```bash
cd "/Users/akshay/Research Project"
./.venv/bin/python server.py
```

Open <http://localhost:8080>. The project virtual environment contains the Kokoro voice module; using system `python3` bypasses it and can make the local voice endpoint fail. Ollama must be running locally with `qwen3:8b` installed.
