import os, io, traceback, re, base64
import httpx
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pypdf import PdfReader
import fitz
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-3.8-flash")
vision_model = genai.GenerativeModel("gemini-3.8-flash")
SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()
SUPABASE_KEY = (os.getenv("SUPABASE_SERVICE_KEY") or "").strip()
PUB_KEY = (os.getenv("SUPABASE_PUBLISHABLE_KEY") or "").strip()

def headers():
    return {"apikey": PUB_KEY, "Authorization": f"Bearer {SUPABASE_KEY}", "Content-Type": "application/json", "Prefer": "return=representation"}

app = FastAPI(title="AI Study Bot API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

PWA_HTML = """<!DOCTYPE html><html lang="hi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<title>AI Study Bot</title><meta name="theme-color" content="#6d28d9">
<style>*{box-sizing:border-box;margin:0;padding:0}html,body{height:100%;height:100dvh}body{font-family:system-ui;background:#f6f2ff;display:flex;flex-direction:column;overflow:hidden}
header{background:linear-gradient(135deg,#6d28d9,#2563eb);color:#fff;padding:16px 16px 14px;flex-shrink:0}header h1{font-size:22px}header p{font-size:12px;opacity:.9;margin-top:4px}.live{display:inline-block;background:#22c55e;color:#fff;font-size:11px;padding:3px 10px;border-radius:999px;margin-top:8px}
main{flex:1;overflow-y:auto;padding:12px 12px 12px;display:flex;flex-direction:column;gap:12px}
.card{background:#fff;border-radius:20px;padding:16px;box-shadow:0 2px 12px rgba(0,0,0,.08);width:100%}
input,select,textarea{width:100%;padding:13px;border:1px solid #ddd;border-radius:12px;margin:6px 0;font-size:15px;background:#fafafa}textarea{resize:none}
button{background:#6d28d9;color:#fff;border:0;padding:14px;border-radius:999px;font-weight:700;width:100%;font-size:15px;cursor:pointer}button:active{transform:scale(.98)}button:disabled{opacity:.6}
.chip{display:inline-block;background:#ede9fe;color:#6d28d9;padding:8px 12px;border-radius:999px;font-size:12px;font-weight:700;margin:4px 4px 0 0;cursor:pointer;border:1px solid #ddd6fe}
.msg{max-width:88%;padding:12px 14px;border-radius:18px;line-height:1.6;font-size:14px;white-space:pre-wrap;word-break:break-word}.msg.user{background:#6d28d9;color:#fff;align-self:flex-end;border-bottom-right-radius:6px}.msg.bot{background:#fff;align-self:flex-start;border-bottom-left-radius:6px;box-shadow:0 1px 6px rgba(0,0,0,.07)}
.ok{background:#ecfdf5;padding:10px;border-radius:12px;word-break:break-word;font-size:13px}.err{background:#fef2f2;padding:10px;border-radius:12px;font-size:13px}.small{font-size:12px;color:#666;line-height:1.5}
.mod{border:1px solid #eee;border-radius:14px;padding:12px;margin-top:8px;background:#fafaff}.mod b{font-size:14px}.mod p{font-size:12px;color:#666}
.progress{height:8px;background:#eee;border-radius:999px;overflow:hidden;margin-top:8px}.progress div{height:100%;background:linear-gradient(90deg,#6d28d9,#2563eb);width:0%;transition:width .3s}
nav{flex-shrink:0;background:#fff;display:flex;border-top:1px solid #eee;padding:8px 4px calc(8px + env(safe-area-inset-bottom))}nav button{background:none;color:#888;font-size:12px;padding:8px;font-weight:700}nav button.active{color:#6d28d9;background:#f5f3ff;border-radius:12px}
.tab{display:none;flex-direction:column;gap:12px}.tab.active{display:flex}
.chatbox{flex:1;display:flex;flex-direction:column;gap:10px;overflow-y:auto;min-height:260px;background:#f1eaff;border-radius:16px;padding:12px}
.inputrow{display:flex;gap:8px;align-items:flex-end}.inputrow textarea{flex:1;margin:0}.inputrow button{width:56px;height:48px;border-radius:50%;flex-shrink:0;font-size:20px;padding:0}
</style></head>
<body><header><h1>🤖 AI Study Bot</h1><p>Apne PDF se seekho • Hindi + English • Image + Diagram</p><span class="live">● LIVE Backend Connected</span></header>
<main>
<div id="tab-upload" class="tab active">
<div class="card"><h3>📤 PDF Upload Karo</h3><p class="small">Drive se: Choose File → Drive → PDF Select karo</p><input id="file" type="file" accept=".pdf"><input id="mname" placeholder="Module Name - jaise NEET"><input id="subj" placeholder="Subject - jaise Science"><input id="cls" placeholder="Class - jaise 7th"><button id="upBtn" onclick="doUpload()">⬆️ Upload PDF</button><div class="progress"><div id="progBar"></div></div><div id="upMsg"></div></div>
<div class="card"><h3>📚 Mere Modules</h3><p class="small">Neeche button dabao, saare asli modules dikhenge</p><button onclick="doList()">Modules Dekho</button><div id="listMsg"></div></div>
<div class="card"><h3>✨ Kya-Kya Kar Sakta Hu?</h3><p class="small">✅ Big PDF • ✅ Image + Diagram • ✅ Hindi + English<br>✅ Exam Answer • ✅ Drive se Upload • ✅ PWA App</p></div>
</div>
<div id="tab-ask" class="tab">
<div class="card" style="flex:1;display:flex;flex-direction:column"><h3>💬 Chat - Apne Module Se Poocho</h3><div class="chatbox" id="chatBox"><div class="msg bot">Namaste! 🙏 Main tumhara AI Study Bot hu. Pehle Upload tab se PDF upload karo, phir yahan se kuch bhi poochho. Jaise - <b>What is JDK?</b></div></div><div style="margin-top:10px"><span class="chip" onclick="quickAsk('What is JDK?')">What is JDK?</span><span class="chip" onclick="quickAsk('Heart ka diagram samjhao')">❤️ Diagram Samjhao</span><span class="chip" onclick="quickAsk('Exam me kaise likhe?')">📝 Exam Tip</span></div><div class="inputrow" style="margin-top:10px"><textarea id="q" rows="1" placeholder="Apna question likho..."></textarea><button onclick="doAsk()">➤</button></div><div id="askMsg"></div></div>
</div>
<div id="tab-help" class="tab">
<div class="card"><h3>📱 Android Me App Kaise Lagaye?</h3><p class="small" style="font-size:14px;line-height:1.8"><b>1.</b> Is page ko <b>Chrome</b> me kholo<br><b>2.</b> Chrome ke <b>3 dot (⋮) → Add to Home screen</b> dabao<br><b>3.</b> Home Screen par <b>AI Study Bot</b> icon aa jayega!<br><br><b>Drive se Upload:</b> Upload → Choose File → Drive → PDF<br><b>Problem ho to:</b> Chrome me hi kholo, Meta AI App ke andar se File nahi khulega.</p><button onclick="location.reload()">🔄 Page Refresh Karo</button></div>
<div class="card"><h3>🎯 Top Questions</h3><p class="small">In par click karo, jawab turant aayega</p><span class="chip" onclick="goAsk('Photosynthesis kya hai?')">Photosynthesis</span><span class="chip" onclick="goAsk('Newton ke laws samjhao')">Newton Laws</span><span class="chip" onclick="goAsk('Human Heart ka diagram samjhao')">Human Heart</span></div>
</div>
</main>
<nav><button class="active" onclick="showTab('upload',this)">📤<br>Upload</button><button onclick="showTab('ask',this)">💬<br>Ask / Chat</button><button onclick="showTab('help',this)">📱<br>Install</button></nav>
<script>
function showTab(id,btn){document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));document.getElementById('tab-'+id).classList.add('active');document.querySelectorAll('nav button').forEach(b=>b.classList.remove('active'));btn.classList.add('active')}
function goAsk(t){showTab('ask',document.querySelectorAll('nav button')[1]);document.getElementById('q').value=t;doAsk()}
function quickAsk(t){document.getElementById('q').value=t;doAsk()}
async function doUpload(){const f=document.getElementById('file').files[0];const m=document.getElementById('upMsg');const bar=document.getElementById('progBar');if(!f){m.innerHTML='<div class=err>Pehle PDF Choose Karo</div>';return}const fd=new FormData();fd.append('file',f);fd.append('module_name',document.getElementById('mname').value||f.name);fd.append('subject',document.getElementById('subj').value||'General');fd.append('class_name',document.getElementById('cls').value||'');document.getElementById('upBtn').disabled=true;bar.style.width='30%';m.innerHTML='Uploading... 2 min wait karo, diagram bhi samjhe ja rahe hain...';try{const r=await fetch('/upload-module',{method:'POST',body:fd});const j=await r.json();bar.style.width='100%';m.innerHTML='<div class=ok><b>✅ Ho Gaya!</b><br>'+JSON.stringify(j,null,2)+'</div>'}catch(e){bar.style.width='0%';m.innerHTML='<div class=err>Error: '+e.message+'</div>'}document.getElementById('upBtn').disabled=false;setTimeout(()=>bar.style.width='0%',2000)}
async function doAsk(){const q=document.getElementById('q').value.trim();const box=document.getElementById('chatBox');if(!q)return;box.innerHTML+='<div class=msg user>'+q+'</div>';document.getElementById('q').value='';box.scrollTop=box.scrollHeight;const load=document.createElement('div');load.className='msg bot';load.textContent='Bot soch raha hai... 30 sec wait karo...';box.appendChild(load);box.scrollTop=box.scrollHeight;const fd=new FormData();fd.append('question',q);fd.append('module_id','all');fd.append('answer_style','simple');try{const r=await fetch('/ask',{method:'POST',body:fd});const j=await r.json();load.textContent=j.answer||JSON.stringify(j)}catch(e){load.textContent='Error: '+e.message}box.scrollTop=box.scrollHeight}
async function doList(){const m=document.getElementById('listMsg');m.innerHTML='Loading...';try{const r=await fetch('/modules');const j=await r.json();if(!j.length){m.innerHTML='<div class=err>Abhi koi module nahi hai. Pehle Upload karo.</div>';return}m.innerHTML=j.map(x=>'<div class=mod><b>'+(x.name||'Module')+'</b><p>'+(x.subject||'')+' • '+(x.class_name||'')+' • '+(x.total_pages||'')+' pages</p></div>').join('')}catch(e){m.innerHTML='<div class=err>'+e.message+'</div>'}}
document.getElementById('q').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();doAsk()}});
</script></body></html>"""

@app.get("/pwa", response_class=HTMLResponse)
async def pwa():
    return PWA_HTML

def chunk_text(text, size=800, overlap=100):
    chunks = []
    for i in range(0, len(text), size-overlap):
        chunks.append(text[i:i+size])
    return [c for c in chunks if len(c.strip()) > 50]

def get_embedding(text):
    r = genai.embed_content(model="models/gemini-embedding-001", content=text)
    return r['embedding']

def clean_text(t):
    t = re.sub(r"\[Page \d+\]", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()

def describe_image(image_bytes):
    try:
        img = {"mime_type": "image/png", "data": base64.b64encode(image_bytes).decode()}
        resp = vision_model.generate_content(["Is image/diagram ko detail me samjhao. Kya-kya likha hai, labels kya hain? Answer Hinglish me, simple words me.", img])
        return resp.text
    except:
        return ""

@app.post("/upload-module")
async def upload_module(file: UploadFile = File(...), module_name: str = Form(...), subject: str = Form("General"), class_name: str = Form("")):
    content = await file.read()
    reader = PdfReader(io.BytesIO(content))
    full_text = ""
    for page in reader.pages:
        full_text += f"\n{page.extract_text() or ''}"
    image_descriptions = ""
    try:
        doc = fitz.open(stream=content, filetype="pdf")
        count = 0
        for page_num, page in enumerate(doc):
            if count >= 20:
                break
            for img in page.get_images(full=True):
                if count >= 20:
                    break
                try:
                    xref = img[0]
                    pix = fitz.Pixmap(doc, xref)
                    if pix.n > 4:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    img_bytes = pix.tobytes("png")
                    if len(img_bytes) < 5000:
                        continue
                    desc = describe_image(img_bytes)
                    if desc:
                        image_descriptions += f"\n\n[Diagram - Page {page_num+1}] {desc}"
                        count += 1
                except:
                    continue
    except Exception as e:
        print("Image error:", e)
    full_text += image_descriptions
    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.post(f"{SUPABASE_URL}/rest/v1/modules", headers=headers(), json={"name": module_name, "subject": subject, "class_name": class_name, "file_url": "", "total_pages": len(reader.pages)})
        if r.status_code not in [200, 201]:
            return {"error": "SUPABASE_INSERT_FAILED", "status": r.status_code, "detail": r.text[:500]}
        mod = r.json()[0]
        module_id = mod["id"]
        chunks = chunk_text(full_text)
        rows = []
        for idx, ch in enumerate(chunks):
            emb = get_embedding(ch)
            rows.append({"module_id": module_id, "content": ch, "chunk_index": idx, "embedding": emb})
            if len(rows) >= 10:
                await client.post(f"{SUPABASE_URL}/rest/v1/module_chunks", headers=headers(), json=rows)
                rows = []
        if rows:
            await client.post(f"{SUPABASE_URL}/rest/v1/module_chunks", headers=headers(), json=rows)
    return {"status": "ready", "module_id": module_id, "chunks": len(chunks), "pages": len(reader.pages), "images_found": image_descriptions.count("[Diagram")}

@app.post("/ask")
async def ask(question: str = Form(...), module_id: str = Form("all"), answer_style: str = Form("simple")):
    try:
        q_emb = get_embedding(question)
        payload = {"query_embedding": q_emb, "match_count": 5}
        if module_id.lower() != "all" and module_id != "":
            payload["filter_module_id"] = module_id
        async with httpx.AsyncClient(timeout=60.0) as client:
            r = await client.post(f"{SUPABASE_URL}/rest/v1/rpc/match_chunks", headers=headers(), json=payload)
            if r.status_code not in [200, 201]:
                return {"error": "MATCH_FAILED", "status": r.status_code, "detail": r.text[:800]}
            contexts = r.json() or []
        if not contexts:
            return {"answer": "Is topic ki details is module me nahi hai. Dusra module try karo ya teacher se poochho."}
        context_text = clean_text("\n\n".join([c['content'] for c in contexts]))
        prompt = f"""You are India's best teacher - like Khan Sir + 【entity-Alakh Pandey¦canonical_name=Alakh Pandey】 style. Explain in easy Hinglish.
NEVER say 'context ke according', 'Bachhe', 'According to context'. Just give direct answer.
NEVER show [Page], page numbers, URLs.
FORMAT:
**✨ {question} - Simple me Samjho**
**📌 Definition:** [1-2 lines]
**🔑 Key Points:** [4 points]
**🖼️ Diagram Samjho (agar diagram hai to):** [step-by-step]
**💡 Real-Life Example:** [1 example]
**📝 Exam me Kaise Likhe:** [2-3 lines]
**🎯 Yaad Rakhne ki Trick:** [1 line]
Context: {context_text}
Question: {question}
"""
        resp = model.generate_content(prompt)
        return {"answer": resp.text, "sources": contexts}
    except Exception as e:
        return {"error": "ASK_FAILED", "detail": str(e)[:1000]}

@app.get("/modules")
async def list_modules():
    async with httpx.AsyncClient() as client:
        r = await client.get(f"{SUPABASE_URL}/rest/v1/modules?order=created_at.desc", headers=headers())
        return r.json()

@app.get("/pwa", response_class=HTMLResponse)
def pwa():
    return PWA_HTML

@app.get("/", response_class=HTMLResponse)
def home():
    return PWA_HTML