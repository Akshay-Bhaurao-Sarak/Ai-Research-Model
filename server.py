"""Standalone local Hirvagaar AI assistant. Run with: python3 server.py"""
import csv
import json
import os
import tempfile
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent
MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
TTS_MODEL = os.environ.get("TTS_MODEL", "mlx-community/Kokoro-82M-bf16")
TTS_VOICE = os.environ.get("TTS_VOICE", "af_heart")
TTS_SPEED = float(os.environ.get("TTS_SPEED", "0.94"))
MAX_RECORDS_IN_CONTEXT = 50


def find_records(question):
    terms = question.casefold().split()
    matches = []
    path = ROOT / "ultimate_plant_data.csv"
    if not path.exists():
        return matches
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            text = " ".join(row.values()).casefold()
            if all(term in text for term in terms):
                matches.append({
                    "name": row.get("Name of Plant", ""),
                    "description": row.get("Description • supplied notes", ""),
                    "watering": row.get("Watering by season • estimates", ""),
                    "soil": row.get("Suitable soil • reference", ""),
                    "region": row.get("Reported growing or wild regions", ""),
                    "category": row.get("Category", ""),
                    "record": row.get("Record ID", ""),
                })
                if len(matches) == MAX_RECORDS_IN_CONTEXT:
                    break
    return matches


def answer(question):
    records = find_records(question)
    prompt = "\n\n".join([
        "You are Hirvagaar's standalone local plant assistant.",
        "Answer in the user's language. Support English, Hindi and Marathi.",
        "Use all supplied records when relevant. Do not silently omit named records; include each relevant plant or fruit as its own item. Separate known facts, estimates and uncertainty.",
        "Do not invent fertilizer doses or diagnose disease without evidence. For fertilizer advice, recommend a soil test and label directions.",
        "Question: " + question,
        "Local workbook records: " + json.dumps(records, ensure_ascii=False),
    ])
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps({"model": MODEL, "prompt": prompt, "stream": False, "options": {"temperature": 0.2}}).encode(),
        headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=90) as response:
        body = json.loads(response.read())
    return {
        "answer": body.get("response", "The local model returned no answer."),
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


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Research AI Model</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css">
<style>
:root{--ink:#18231d;--muted:#6b786f;--green:#1f6b4d;--mint:#dcefe4;--cream:#fafcf8;--line:#dfe9e2;--purple:#eee7ff}
*{box-sizing:border-box}body{margin:0;min-height:100vh;color:var(--ink);font:16px 'DM Sans',system-ui,sans-serif;background:radial-gradient(circle at 15% 0%,#edf8ef 0,#fafcf8 34%,#f5f8fb 100%)}
.shell{width:min(94vw,1040px);margin:0 auto;padding:48px 0 64px}.topbar{display:flex;align-items:center;justify-content:space-between;gap:16px}.topline{display:flex;align-items:center;gap:10px;color:var(--green);font-weight:700;letter-spacing:.02em}.spark{display:grid;place-items:center;width:32px;height:32px;border-radius:11px;background:linear-gradient(135deg,#ccf2d8,#e9e4ff);font-size:19px}.view-toggle{display:flex;align-items:center;gap:8px;padding:9px 14px;border:1px solid var(--line);border-radius:999px;background:#fff;color:var(--green);font:600 13px 'DM Sans',sans-serif;cursor:pointer;box-shadow:0 3px 12px #315b4508}.view-toggle:hover{background:#edf8f0}.hero{max-width:780px;margin:62px auto 38px;text-align:center}.eyebrow{margin:0 0 18px;color:var(--muted);font-size:14px}.hero h1{margin:0;font:600 clamp(2.6rem,7vw,5.3rem)/1.02 'Space Grotesk',sans-serif;letter-spacing:-.065em;background:linear-gradient(105deg,#1e6d4b 10%,#5d57a7 82%);-webkit-background-clip:text;background-clip:text;color:transparent}.hero p{max-width:580px;margin:22px auto 0;color:var(--muted);font-size:17px;line-height:1.65}
.search-form{display:flex;align-items:center;gap:8px;max-width:780px;margin:0 auto;padding:8px 10px 8px 20px;background:#fff;border:1px solid #dce7df;border-radius:32px;box-shadow:0 8px 30px #315b4512,0 1px 5px #315b4510;transition:.2s}.search-form:focus-within{border-color:#8cc5a4;box-shadow:0 8px 35px #315b4520,0 0 0 4px #dff2e5}.search-form input{min-width:0;flex:1;padding:12px 0;border:0;outline:0;background:transparent;color:var(--ink);font:16px inherit}.search-form input::placeholder{color:#9aa69e}.icon-button{display:grid;place-items:center;width:42px;height:42px;padding:0;border:0;border-radius:50%;background:transparent;color:#718077;font-size:19px;cursor:pointer}.icon-button:hover{background:#f0f5f1;color:var(--green)}.icon-button.listening{background:#ffe3e3;color:#c43e3e;box-shadow:0 0 0 5px #ffecec}.send{background:var(--green);color:#fff;box-shadow:0 4px 10px #1f6b4d30}.send:hover{background:#17563d;color:#fff}.status{min-height:24px;margin:18px 0 0;color:var(--muted);text-align:center;font-size:14px}
.answer{margin-top:42px}.answer[hidden]{display:none}.answer-head{display:flex;align-items:end;justify-content:space-between;margin-bottom:18px}.answer-head h2{margin:0;font:600 24px 'Space Grotesk',sans-serif}.answer-head span{color:var(--muted);font-size:13px}.research-note,.subject,.full-width{margin:0 0 16px;padding:21px 24px;background:rgba(255,255,255,.8);border:1px solid var(--line);border-radius:20px;color:#526158;line-height:1.7}.subject{display:flex;align-items:baseline;gap:12px;background:linear-gradient(100deg,#eef8f0,#f2efff);color:var(--ink)}.subject strong{font:600 21px 'Space Grotesk',sans-serif}.subject span{color:var(--muted)}.section-title{margin:30px 0 14px;text-align:center;font:600 24px 'Space Grotesk',sans-serif;color:var(--ink)}.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.card{padding:24px;background:rgba(255,255,255,.78);border:1px solid var(--line);border-radius:22px;box-shadow:0 5px 20px #315b4508}.card:nth-child(2){background:linear-gradient(145deg,#fff, #f1f7ff)}.card:nth-child(3){background:linear-gradient(145deg,#fff, #f6f1ff)}.card:nth-child(4){background:linear-gradient(145deg,#fff, #eef9f2)}.card-label{display:flex;align-items:center;gap:10px;margin-bottom:15px;color:var(--green);font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.08em}.card-number{display:grid;place-items:center;width:28px;height:28px;border-radius:9px;background:var(--mint);font-size:13px}.card h3{margin:0;color:#26372e;font:600 19px 'Space Grotesk',sans-serif}.card-body{color:#526158;line-height:1.7;white-space:pre-wrap}.card-body p{margin:0 0 10px}.card-body p:last-child{margin-bottom:0}.keynote{display:flex;gap:14px;align-items:flex-start;margin-top:18px;padding:21px 24px;background:#1d352a;color:#e9f7ec;border-radius:20px}.keynote i{color:#b6e5c0;font-size:21px}.keynote h3{margin:0 0 5px;font:600 16px 'Space Grotesk',sans-serif}.keynote p{margin:0;color:#c6dacb;line-height:1.6}.error{color:#a33d3d}.footer{margin-top:54px;color:#9aa69e;text-align:center;font-size:12px}
.raw-screen{margin-top:42px;padding:24px;background:#050706;border:1px solid #26332a;border-radius:18px;color:#e4f5e7;font:13px/1.65 ui-monospace,SFMono-Regular,Menlo,monospace;box-shadow:0 12px 35px #0002}.raw-screen[hidden]{display:none}.raw-screen h2{margin:0 0 18px;color:#9de6ad;font:600 20px 'Space Grotesk',sans-serif}.raw-block{margin:0 0 18px;padding:14px 16px;overflow:auto;border:1px solid #1f3025;border-radius:10px;background:#0b110d;white-space:pre-wrap;word-break:break-word}.raw-label{display:block;margin-bottom:7px;color:#8aa894;font-size:11px;text-transform:uppercase;letter-spacing:.1em}
@media(max-width:860px){.cards{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:680px){.shell{padding-top:28px}.hero{margin-top:54px}.cards{grid-template-columns:1fr}.search-form{padding-left:16px}.hero p{font-size:15px}.answer-head{align-items:start;gap:12px;flex-direction:column}}
</style></head>
<body><main class="shell"><div class="topbar"><div class="topline"><span class="spark">✦</span><span>Research AI Model</span></div><button class="view-toggle" id="rawToggle" type="button"><i class="bi bi-terminal"></i><span>Move to raw view</span></button></div>
<section class="hero"><p class="eyebrow">Standalone local intelligence · Ollama · Qwen3 8B</p><h1>What would you like to research?</h1><p>Ask thoughtful questions about plants, growing conditions, and the knowledge in your local research library.</p></section>
<form class="search-form" id="form"><input id="q" autocomplete="off" placeholder="Ask anything about your research…" required><button class="icon-button" id="mic" type="button" aria-label="Use microphone"><i class="bi bi-mic-fill"></i></button><button class="icon-button send" type="submit" aria-label="Send question"><i class="bi bi-arrow-right"></i></button></form>
<div class="status" id="status" aria-live="polite"></div><section id="answer" class="answer" hidden></section><section id="rawScreen" class="raw-screen" hidden><h2>Raw execution view</h2><div id="rawContent"></div></section><div class="footer">Your local research assistant · Answers are generated on this device</div></main>
<script>
const f=document.querySelector('#form'),q=document.querySelector('#q'),a=document.querySelector('#answer'),status=document.querySelector('#status'),rawScreen=document.querySelector('#rawScreen'),rawContent=document.querySelector('#rawContent'),rawToggle=document.querySelector('#rawToggle');let lastTrace=null;
const escapeHtml=s=>s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));
function cleanMarkdown(text){return text.replace(/\*\*([^*]+)\*\*/g,'"$1"').replace(/\*([^*]+)\*/g,'"$1"').replace(/\*/g,'').replace(/^\s*[-•]\s*/gm,'').trim()}
function paragraphs(text){return cleanMarkdown(text).split(/\n\s*\n/).map(x=>x.trim()).filter(Boolean).map(x=>'<p>'+escapeHtml(x).replace(/\n/g,'<br>')+'</p>').join('')}
function preferredVoice(text){
  const voices=speechSynthesis.getVoices();
  const lang=/[\u0900-\u097F]/.test(text)?'hi-IN':'en-IN';
  const sameLanguage=voices.filter(v=>v.lang.toLowerCase().startsWith(lang.slice(0,2).toLowerCase()));
  const naturalNames=/Google|Microsoft|Samantha|Ava|Karen|Daniel|Natural|Premium|Enhanced/i;
  return sameLanguage.find(v=>naturalNames.test(v.name))||sameLanguage.find(v=>!v.localService)||sameLanguage[0]||voices.find(v=>naturalNames.test(v.name))||voices[0];
}
function speakNaturally(text){
  if(!text)return;
  fetch('/api/tts',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({text})}).then(r=>{if(!r.ok)throw new Error('Local Kokoro voice unavailable');return r.blob()}).then(blob=>{if(window.currentReplyAudio)window.currentReplyAudio.pause();window.currentReplyAudio=new Audio(URL.createObjectURL(blob));window.currentReplyAudio.play()}).catch(err=>{status.textContent=err.message;status.className='status error'})
}
function showRaw(){if(!lastTrace){rawContent.innerHTML='<div class="raw-block">Run a question first to see the local execution trace.</div>'}else{const t=lastTrace;rawContent.innerHTML='<span class="raw-label">Command</span><div class="raw-block">'+escapeHtml(t.command)+'</div><span class="raw-label">Model and endpoint</span><div class="raw-block">'+escapeHtml(JSON.stringify({model:t.model,endpoint:t.endpoint,request:t.request},null,2))+'</div><span class="raw-label">Prompt sent to Ollama</span><div class="raw-block">'+escapeHtml(t.prompt)+'</div><span class="raw-label">Raw Ollama response</span><div class="raw-block">'+escapeHtml(JSON.stringify(t.ollama_response,null,2))+'</div>'}a.hidden=true;rawScreen.hidden=false;rawToggle.querySelector('span').textContent='Return to research view';rawToggle.querySelector('i').className='bi bi-layout-text-window-reverse'}
function showResearch(){rawScreen.hidden=true;if(lastTrace)a.hidden=false;rawToggle.querySelector('span').textContent='Move to raw view';rawToggle.querySelector('i').className='bi bi-terminal'}
function renderAnswer(raw){
  const clean=cleanMarkdown(raw), chunks=[];
  const hasHeadings=/^\s*#{1,6}\s+/m.test(raw);
  if(hasHeadings){raw.split(/\n(?=\s*#{1,6}\s+)/).forEach(part=>{const section=part.match(/^\s*#{1,6}\s*([^\n]+)\n?([\s\S]*)$/);if(section)chunks.push({title:cleanMarkdown(section[1]),body:section[2]});else if(part.trim())chunks.push({title:'Research note',body:part})})}
  if(!chunks.length)clean.split(/\n\s*\n/).filter(Boolean).forEach((body,i)=>chunks.push({title:['Overview','Key details','Care guidance','Research notes'][i]||'Research note',body}));
  const keynoteParts=chunks.filter(x=>/key ?notes?|keynote/i.test(x.title));
  const noteParts=chunks.filter(x=>/research note/i.test(x.title));
  const recommendation=chunks.find(x=>/recommendation/i.test(x.title));
  const featureSection=chunks.find(x=>/fruit.*mango.*feature|mango.*feature/i.test(x.title));
  const subject=chunks.find(x=>/^(mango|fruit|plant|scientific name|botanical)/i.test(x.title));
  const researchNote=noteParts.map(x=>x.body).join('\n\n')||(!hasHeadings?clean:'');
  const subjectText=subject?cleanMarkdown(subject.title+(subject.body?' — '+subject.body:'')):'';
  const featureText=featureSection?cleanMarkdown(featureSection.body):'';
  const entries=(featureText.match(/(?:^|\n)\s*(?:\d+[.)]|[-•])\s+[^\n]+(?:\n(?!\s*(?:\d+[.)]|[-•])\s+)[^\n]+)*/g)||[]).map(x=>x.replace(/^\s*(?:\d+[.)]|[-•])\s*/,'').trim());
  const cards=(entries.length?entries:featureText.split(/\n\s*\n/).map(x=>x.trim()).filter(Boolean)).map((entry,i)=>{const lines=entry.split('\n');return {title:cleanMarkdown(lines.shift()||('Entry '+(i+1))),body:lines.join('\n')}});
  const keynote=keynoteParts.map(x=>x.body).join('\n\n')||'Review the cards above for the most useful takeaways from this research.';
  a.innerHTML='<div class="answer-head"><h2>Research summary</h2><span>'+cards.length+' feature entries</span></div>'+(researchNote?'<div class="research-note">'+paragraphs(researchNote)+'</div>':'')+(subjectText?'<div class="subject"><strong>'+escapeHtml(subjectText.split(' — ')[0])+'</strong><span>'+escapeHtml(subjectText.split(' — ').slice(1).join(' — '))+'</span></div>':'')+(featureSection?'<h3 class="section-title">'+escapeHtml(featureSection.title)+'</h3><div class="cards">'+cards.map((c,i)=>'<article class="card"><div class="card-label"><span class="card-number">'+(i+1)+'</span>Feature '+(i+1)+'</div><h3>'+escapeHtml(c.title)+'</h3><div class="card-body">'+paragraphs(c.body)+'</div></article>').join('')+'</div>':'')+(recommendation?'<section class="full-width"><h3>Recommendation</h3>'+paragraphs(recommendation.body)+'</section>':'')+'<aside class="keynote"><i class="bi bi-stars"></i><div><h3>Keynote</h3><div>'+paragraphs(keynote)+'</div></div></aside>';
}
f.onsubmit=async e=>{e.preventDefault();const question=q.value.trim();if(!question)return;a.hidden=false;rawScreen.hidden=true;status.textContent='Researching locally…';status.className='status';a.innerHTML='<div class="answer-head"><h2>Research summary</h2></div>';try{let r=await fetch('/api/chat',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question})});let b=await r.json();if(!r.ok)throw new Error(b.error||'No answer');lastTrace=b.trace||null;renderAnswer(b.answer||'No answer returned.');status.textContent='';speakNaturally(b.answer||'')}catch(err){status.textContent=err.message;status.className='status error';}};
rawToggle.onclick=()=>rawScreen.hidden?showRaw():showResearch();
const R=window.SpeechRecognition||window.webkitSpeechRecognition;let activeRecognition=null;const micButton=document.querySelector('#mic');micButton.onclick=()=>{if(!R){status.textContent='Voice input is unavailable in this browser';status.className='status error';return}if(activeRecognition){activeRecognition.stop();return}const x=new R;activeRecognition=x;x.lang='en-IN';x.continuous=false;x.interimResults=false;x.maxAlternatives=1;micButton.classList.add('listening');status.textContent='Listening…';status.className='status';x.onresult=e=>{const spoken=e.results?.[0]?.[0]?.transcript?.trim();x.stop();if(spoken){q.value=spoken;f.requestSubmit()}};x.onerror=e=>{if(e.error!=='aborted'){status.textContent='Voice input error: '+e.error;status.className='status error'}x.stop()};x.onend=()=>{activeRecognition=null;micButton.classList.remove('listening');if(status.textContent==='Listening…')status.textContent=''};x.start()};
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        payload = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status); self.send_header("content-type", "application/json; charset=utf-8"); self.send_header("access-control-allow-origin", "*"); self.end_headers(); self.wfile.write(payload)

    def send_audio(self, payload):
        self.send_response(200); self.send_header("content-type", "audio/wav"); self.send_header("content-length", str(len(payload))); self.send_header("cache-control", "no-store"); self.end_headers(); self.wfile.write(payload)

    def do_GET(self):
        body = PAGE.encode(); self.send_response(200); self.send_header("content-type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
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
            self.send_json(200, answer(question))
        except Exception as error:
            self.send_json(503, {"error": "The local Ollama model is unavailable.", "detail": str(error)})


if __name__ == "__main__":
    print("Hirvagaar standalone AI listening on port 8080")
    ThreadingHTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
