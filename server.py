"""Local Hirvagaar AI API worker, used by the AI Plant Search page."""
import json
import os
import re
import tempfile
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from memory_store import HierarchicalMemory

ROOT = Path(__file__).parent
DATA_DIR = Path(os.environ.get("HIRVAGAAR_DATA_DIR", ROOT)).expanduser().resolve()
ENRICHED_DATA = Path(os.environ.get("HIRVAGAAR_ENRICHED_DATA", DATA_DIR / "ultimate_plant_data_enriched.csv")).expanduser().resolve()
MEMORY_DB = Path(os.environ.get("HIRVAGAAR_MEMORY_DB", ROOT / "memory_tiers.sqlite3")).expanduser().resolve()
MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
TTS_MODEL = os.environ.get("TTS_MODEL", "mlx-community/Kokoro-82M-bf16")
TTS_VOICE = os.environ.get("TTS_VOICE", "af_heart")
TTS_SPEED = float(os.environ.get("TTS_SPEED", "0.94"))
MAX_RECORDS_IN_CONTEXT = 50
MEMORY = HierarchicalMemory(MEMORY_DB, DATA_DIR / "ultimate_plant_data.csv", ENRICHED_DATA)


def answer(question, session_id):
    records = MEMORY.retrieve_cold(question, limit=MAX_RECORDS_IN_CONTEXT)
    episodic = MEMORY.session_context(session_id)
    prompt = "\n\n".join([
        "You are Hirvagaar's local plant assistant. AI Plant Search is your user interface.",
        "Answer in the user's language. Support English, Hindi and Marathi.",
        "Use all supplied records when relevant. Do not silently omit named records; include each relevant plant or fruit as its own item. Separate known facts, estimates and uncertainty.",
        "Values in fields beginning qwen_ are unverified model estimates; label them as estimates and never present them as source-verified facts. Wikimedia image metadata is attribution data; preserve its source link and license.",
        "Do not invent fertilizer doses or diagnose disease without evidence. For fertilizer advice, recommend a soil test and label directions.",
        "Use the prior-session memory as context when relevant. Treat compressed states as structured notes, not as verbatim quotations.",
        "Question: " + question,
        "Hot recent session turns: " + json.dumps(episodic["hot_recent_turns"], ensure_ascii=False),
        "Warm compressed session states: " + json.dumps(episodic["warm_compressed_states"], ensure_ascii=False),
        "Cold metadata-indexed botanical records: " + json.dumps(records, ensure_ascii=False),
    ])
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps({"model": MODEL, "prompt": prompt, "stream": False, "options": {"temperature": 0.2}}).encode(),
        headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=90) as response:
        body = json.loads(response.read())
    model_answer = body.get("response", "The local model returned no answer.")
    turn_no = MEMORY.save_turn(session_id, question, model_answer)
    plant_card = None
    normalized_question = re.sub(r"[^\w ]+", " ", question.casefold()).strip()
    question_words = set(normalized_question.split())
    matches = []
    for record in records:
        aliases = re.split(r"/|\(|\)|&", record.get("name") or "")
        for alias in aliases:
            alias = re.sub(r"\b(wild|tree|plant|scrub|rainforest)\b", "", alias, flags=re.I)
            alias = re.sub(r"[^\w ]+", " ", alias.casefold()).strip()
            if not alias:
                continue
            if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", normalized_question):
                matches.append((len(alias.split()), record))
                continue
            significant = [word for word in alias.split() if len(word) >= 4]
            if len(significant) == 1 and significant[0] in question_words:
                matches.append((1, record))
    if matches:
        plant_card = max(matches, key=lambda match: match[0])[1]
    return {
        "answer": model_answer,
        "plant_card": plant_card,
        "memory": {"session_id": session_id, "turn": turn_no, "hot_turns_in_context": len(episodic["hot_recent_turns"]), "warm_states_in_context": len(episodic["warm_compressed_states"]), "cold_records_retrieved": len(records)},
        "trace": {
            "command": "python3 server.py",
            "model": MODEL,
            "endpoint": "http://127.0.0.1:11434/api/generate",
            "request": {"model": MODEL, "stream": False, "temperature": 0.2, "records_found": len(records)},
            "prompt": prompt,
            "ollama_response": body,
        },
    }


def synthesize(text):
    """Generate speech with the installed local Kokoro voice model."""
    from mlx_audio.tts.generate import generate_audio

    with tempfile.TemporaryDirectory(prefix="research-ai-tts-") as folder:
        prefix = str(Path(folder) / "reply")
        generate_audio(text=text[:5000], model=TTS_MODEL, voice=TTS_VOICE, speed=TTS_SPEED, file_prefix=prefix)
        files = sorted(Path(folder).glob("reply_*.wav"))
        if not files:
            raise FileNotFoundError("Kokoro did not create a WAV file")
        return files[0].read_bytes()


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        payload = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status); self.send_header("content-type", "application/json; charset=utf-8"); self.send_header("access-control-allow-origin", "*"); self.end_headers(); self.wfile.write(payload)

    def send_audio(self, payload):
        self.send_response(200); self.send_header("content-type", "audio/wav"); self.send_header("content-length", str(len(payload))); self.send_header("cache-control", "no-store"); self.end_headers(); self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/health":
            return self.send_json(200, {"service": "hirvagaar-ai", "status": "ok", "model": MODEL})
        return self.send_json(404, {"error": "Use the Hirvagaar AI Plant Search page."})

    def do_POST(self):
        if self.path == "/api/plant":
            try:
                length = int(self.headers.get("content-length", "0")); body = json.loads(self.rfile.read(length))
                name = str(body.get("name", "")).strip()[:200]
                if not name: return self.send_json(400, {"error": "Provide a plant name."})
                record = MEMORY.find_plant(name)
                if not record: return self.send_json(404, {"error": "Plant not found."})
                return self.send_json(200, {
                    "record_id": record.get("record_id"), "name": record.get("name"),
                    "image_url": record.get("wikimedia_thumb_url"),
                    "original_image_url": record.get("wikimedia_original_url"),
                    "credit": record.get("wikimedia_credit"), "license": record.get("wikimedia_license"),
                    "source_url": record.get("wikimedia_page_url"), "entity_kind": record.get("entity_kind"),
                    "is_fruiting": record.get("is_fruiting"), "category": record.get("category"),
                    "group": record.get("group_name"),
                    "description": record.get("description"), "soil": record.get("soil"),
                    "qwen_soil_estimate": record.get("qwen_suitable_soil"),
                    "qwen_growing_season": record.get("qwen_growing_season"),
                    "qwen_height_estimate": record.get("qwen_height_estimate"),
                    "qwen_soil_ph_class": record.get("qwen_soil_ph_class"),
                    "watering": record.get("watering"), "region": record.get("region"),
                    "inferred_fields": record.get("inferred_fields"),
                })
            except Exception as error:
                return self.send_json(400, {"error": "Invalid plant lookup request.", "detail": str(error)})
        if self.path == "/api/tts":
            try:
                length = int(self.headers.get("content-length", "0")); body = json.loads(self.rfile.read(length)); text = str(body.get("text", "")).strip()[:5000]
                if not text: return self.send_json(400, {"error": "No text to speak."})
                return self.send_audio(synthesize(text))
            except Exception as error:
                return self.send_json(503, {"error": "The local Kokoro voice is unavailable.", "detail": str(error)})
        if self.path != "/api/chat": return self.send_json(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("content-length", "0")); body = json.loads(self.rfile.read(length)); question = str(body.get("question", "")).strip()[:2000]
            if not question: return self.send_json(400, {"error": "Ask a question first."})
            session_id = str(body.get("session_id", "default"))[:80]
            if not re.fullmatch(r"[A-Za-z0-9_-]+", session_id):
                return self.send_json(400, {"error": "Invalid session identifier."})
            self.send_json(200, answer(question, session_id))
        except Exception as error:
            self.send_json(503, {"error": "The local Ollama model is unavailable.", "detail": str(error)})


if __name__ == "__main__":
    host = os.environ.get("HIRVAGAAR_AI_HOST", "127.0.0.1")
    port = int(os.environ.get("HIRVAGAAR_AI_PORT", "8080"))
    print(f"Hirvagaar AI listening on {host}:{port} (data: {DATA_DIR})")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
