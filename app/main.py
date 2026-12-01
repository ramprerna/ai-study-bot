SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()
SUPABASE_KEY = (os.getenv("SUPABASE_SERVICE_KEY") or "").strip()
PUB_KEY = (os.getenv("SUPABASE_PUBLISHABLE_KEY") or "").strip()
import os, io, traceback
import httpx
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pypdf import PdfReader
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-2.5-flash")
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_KEY")
PUB_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY")

def headers():
    return {"apikey": PUB_KEY, "Authorization": f"Bearer {SUPABASE_KEY}", "Content-Type": "application/json", "Prefer": "return=representation"}

app = FastAPI(title="AI Study Bot API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def chunk_text(text, size=800, overlap=100):
    chunks = []
    for i in range(0, len(text), size-overlap):
        chunks.append(text[i:i+size])
    return [c for c in chunks if len(c.strip()) > 50]

def get_embedding(text):
    r = genai.embed_content(model="models/gemini-embedding-001", content=text)
    return r['embedding']

@app.post("/upload-module")
async def upload_module(file: UploadFile = File(...), module_name: str = Form(...), subject: str = Form("General"), class_name: str = Form("")):
    content = await file.read()
    reader = PdfReader(io.BytesIO(content))
    full_text = ""
    for i, page in enumerate(reader.pages):
        t = page.extract_text() or ""
        full_text += f"\n[Page {i+1}] {t}"
    async with httpx.AsyncClient(timeout=60.0) as client:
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
    return {"status": "ready", "module_id": module_id, "chunks": len(chunks), "pages": len(reader.pages)}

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
            return {"answer": "Ye topic is module me nahi mila. Dusra module try karo."}
        context_text = "\n\n".join([f"[Source: {c.get('module_name','Module')}] {c['content']}" for c in contexts])
        prompt = f"You are a helpful Indian teacher. Answer in Hinglish, easy words. Style: {answer_style}. Answer ONLY using Context. Use bullet points. Context:\n{context_text}\n\nQuestion: {question}"
        resp = model.generate_content(prompt)
        return {"answer": resp.text, "sources": contexts}
    except Exception as e:
        return {"error": "ASK_FAILED", "detail": str(e)[:1000], "trace": traceback.format_exc()[-1000:]}

@app.get("/modules")
async def list_modules():
    async with httpx.AsyncClient() as client:
        r = await client.get(f"{SUPABASE_URL}/rest/v1/modules?order=created_at.desc", headers=headers())
        return r.json()

@app.get("/")
async def root():
    return {"status": "AI Study Bot Backend Running"}