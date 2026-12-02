import os, io, traceback, re, base64
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
import fitz
try:
    from pypdf import PdfReader
except:
    from PyPDF2 import PdfReader
try:
    import google.generativeai as genai
    GENAI_OK = True
except:
    GENAI_OK = False
try:
    from supabase import create_client
    SUPABASE_LIB_OK = True
except:
    SUPABASE_LIB_OK = False

GEMINI_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()
# Support ALL key names - jo bhi Render me ho, pakad lega
SUPABASE_SERVICE = (os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
SUPABASE_ANON = (os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY") or os.getenv("SUPABASE_PUBLISHABLE") or "").strip()

if GENAI_OK and GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)
    try:
        model = genai.GenerativeModel("gemini-2.0-flash")
    except:
        model = None
else:
    model = None

def get_supabase():
    if not SUPABASE_LIB_OK or not SUPABASE_URL:
        return None
    key = SUPABASE_SERVICE or SUPABASE_ANON
    if not key:
        return None
    try:
        return create_client(SUPABASE_URL, key)
    except Exception as e:
        print("SUPABASE CREATE FAILED:", e)
        return None

PWA_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AI Study Bot</title><style>body{font-family:system-ui;margin:0;background:#0f172a;color:#fff}header{padding:14px;background:#1e293b;display:flex;justify-content:space-between}button{background:#22c55e;border:0;padding:12px 16px;border-radius:10px;font-weight:700;width:100%;margin:6px 0}input,select,textarea{width:100%;padding:12px;border-radius:10px;border:0;margin:6px 0;color:#000}.card{background:#1e293b;margin:12px;padding:14px;border-radius:14px}.msg{background:#334155;padding:10px;border-radius:10px;margin:8px 0;white-space:pre-wrap}</style></head><body><header><b>📚 AI Study Bot</b><span>● LIVE</span></header><div class="card"><h3>📤 Upload PDF</h3><input type="file" id="f" accept=".pdf"><input id="subj" placeholder="Subject - jaise History"><input id="cls" placeholder="Class - jaise 8"><button onclick="up()">Upload</button><div id="upRes"></div></div><div class="card"><h3>📚 Modules Dekho</h3><button onclick="mods()">Modules Dekho</button><div id="mods"></div></div><div class="card"><h3>💬 Ask</h3><textarea id="q" placeholder="What is JDK?"></textarea><button onclick="ask()">Ask</button><div id="ans"></div></div><script>async function up(){let f=document.getElementById('f').files[0];if(!f)return alert('PDF chuno');let fd=new FormData();fd.append('file',f);fd.append('subject',document.getElementById('subj').value||'General');fd.append('class_name',document.getElementById('cls').value||'');document.getElementById('upRes').innerText='Uploading...';try{let r=await fetch('/upload-module',{method:'POST',body:fd});let j=await r.json();document.getElementById('upRes').innerText=JSON.stringify(j)}catch(e){document.getElementById('upRes').innerText='Error: '+e}}async function mods(){document.getElementById('mods').innerText='Loading...';try{let r=await fetch('/modules');let j=await r.json();document.getElementById('mods').innerText=JSON.stringify(j).slice(0,2000)}catch(e){document.getElementById('mods').innerText='Error: '+e}}async function ask(){let q=document.getElementById('q').value;if(!q)return;document.getElementById('ans').innerText='Socha ja raha hai...';let fd=new FormData();fd.append('question',q);let r=await fetch('/ask',{method:'POST',body:fd});let j=await r.json();document.getElementById('ans').innerText=j.answer||JSON.stringify(j)}</script></body></html>"""

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/debug")
def debug():
    sb = get_supabase()
    info = {"supabase_url_set": bool(SUPABASE_URL), "service_key_set": bool(SUPABASE_SERVICE), "anon_key_set": bool(SUPABASE_ANON), "gemini_set": bool(GEMINI_KEY), "supabase_lib": SUPABASE_LIB_OK, "model": bool(model)}
    if sb:
        try:
            r = sb.table("modules").select("id").limit(1).execute()
            info["modules_table"] = "OK"
            info["modules_sample"] = str(r.data)[:200]
        except Exception as e:
            info["modules_table"] = "ERROR: " + str(e)[:500]
    else:
        info["modules_table"] = "NO_CLIENT"
    return info

@app.get("/modules")
def list_modules():
    try:
        sb = get_supabase()
        if sb is None:
            return JSONResponse({"modules": [], "error": "supabase client not created - check SUPABASE_URL / SERVICE_KEY", "debug": "/debug kholo"})
        try:
            res = sb.table("modules").select("*").execute()
            return {"modules": res.data or []}
        except Exception as e:
            return JSONResponse({"modules": [], "error": str(e)[:800]})
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"modules": [], "error": "server crash: " + str(e)[:800]})

@app.get("/pwa", response_class=HTMLResponse)
def pwa():
    return PWA_HTML

@app.get("/", response_class=HTMLResponse)
def home():
    return PWA_HTML

@app.post("/upload-module")
async def upload_module(file: UploadFile = File(...), subject: str = Form("General"), class_name: str = Form(""), language: str = Form("Hindi")):
    try:
        sb = get_supabase()
        if sb is None:
            return JSONResponse({"status": "error", "error": "Supabase not connected - /debug kholo"}, status_code=500)
        data = await file.read()
        text = ""
        images_found = 0
        try:
            doc = fitz.open(stream=data, filetype="pdf")
            for page in doc:
                text += page.get_text() + "\n"
                images_found += len(page.get_images())
        except:
            try:
                reader = PdfReader(io.BytesIO(data))
                for p in reader.pages:
                    text += (p.extract_text() or "") + "\n"
            except Exception as e:
                return JSONResponse({"status": "error", "error": "PDF read failed: " + str(e)[:300]}, status_code=500)
        if not text.strip():
            return JSONResponse({"status": "error", "error": "PDF me text nahi mila - scanned image PDF hai"}, status_code=400)
        # Save module - embedding skip karke direct save, taaki upload kabhi fail na ho
        try:
            ins = sb.table("modules").insert({"title": file.filename, "subject": subject, "class_name": class_name, "language": language, "content": text[:50000]}).execute()
            mid = ins.data[0]["id"] if ins.data else None
        except Exception as e:
            # Agar content column nahi hai to bina content ke try karo
            ins = sb.table("modules").insert({"title": file.filename, "subject": subject, "class_name": class_name, "language": language}).execute()
            mid = ins.data[0]["id"] if ins.data else None
        # Chunks - chhote chunks, embedding ke bina bhi search ke liye text save
        chunks = [text[i:i+2000] for i in range(0, min(len(text), 20000), 2000)]
        for ch in chunks:
            try:
                sb.table("module_chunks").insert({"module_id": mid, "content": ch}).execute()
            except:
                pass
        return {"status": "ready", "module_id": mid, "chunks": len(chunks), "images_found": images_found, "chars": len(text)}
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"status": "error", "error": str(e)[:800]}, status_code=500)

@app.post("/ask")
async def ask(question: str = Form(...), subject: str = Form(""), language: str = Form("Hindi")):
    try:
        sb = get_supabase()
        ctx = ""
        if sb:
            try:
                r = sb.table("module_chunks").select("content").limit(5).execute()
                ctx = "\n".join([(x.get("content") or "")[:1000] for x in (r.data or [])])
            except:
                ctx = ""
        if model is None:
            return {"answer": "Gemini key nahi mili - Render me GEMINI_API_KEY check karo."}
        prompt = f"""Tum ek best teacher ho. Student ko simple Hindi/Hinglish me samjhao.
Sawal: {question}
Book ka content (agar hai to isi se jawab do, agar nahi hai to apne knowledge se):
{ctx[:4000]}
Format:
✨ Title
📌 Definition: 2 line
🔑 Key Points: 3-4 points
📝 Example: 1 simple example
❓ Practice: 1 sawal
Aasan bhasha, teacher style. [Page] ya 'context ke according' mat likhna."""
        resp = model.generate_content(prompt)
        return {"answer": resp.text}
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"answer":