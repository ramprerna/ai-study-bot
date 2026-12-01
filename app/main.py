import httpx
import os, uuid, io
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pypdf import PdfReader
import google.generativeai as genai
from supabase import create_client
from dotenv import load_dotenv

load_dotenv()
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-1.5-flash")
supabase = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SERVICE_KEY"))
app = FastAPI(title="AI Study Bot API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def chunk_text(text, size=800, overlap=100):
    chunks = []
    for i in range(0, len(text), size-overlap):
        chunks.append(text[i:i+size])
    return [c for c in chunks if len(c.strip()) > 50]

def get_embedding(text):
    r = genai.embed_content(model="models/text-embedding-004", content=text)
    return r['embedding']

@app.post("/upload-module")
async def upload_module(file: UploadFile = File(...), module_name: str = Form(...), subject: str = Form("General"), class_name: str = Form("")):
    content = await file.read()
    file_url = ""
    reader = PdfReader(io.BytesIO(content))
    full_text = ""
    for i, page in enumerate(reader.pages):
        t = page.extract_text() or ""
        full_text += f"\n[Page {i+1}] {t}"
    headers = {"apikey": os.getenv("SUPABASE_SERVICE_KEY"), "Authorization": f"Bearer {os.getenv('SUPABASE_SERVICE_KEY')}", "Content-Type": "application/json", "Prefer": "return=representation"}
r = httpx.post(f"{os.getenv('SUPABASE_URL')}/rest/v1/modules", headers=headers, json={"name": module_name, "subject": subject, "class_name": class_name, "file_url": file_url, "total_pages": len(reader.pages)})
mod = r.json()[0]
    module_id = mod["id"]
    chunks = chunk_text(full_text)
    rows = []
    for idx, ch in enumerate(chunks):
        emb = get_embedding(ch)
        rows.append({"module_id": module_id, "content": ch, "chunk_index": idx, "embedding": emb})
        if len(rows) >= 20:
            supabase.table("module_chunks").insert(rows).execute()
            rows = []
    if rows:
        supabase.table("module_chunks").insert(rows).execute()
    return {"status": "ready", "module_id": module_id, "chunks": len(chunks), "pages": len(reader.pages)}

@app.post("/ask")
async def ask(question: str = Form(...), module_id: str = Form("all"), answer_style: str = Form("simple")):
    q_emb = get_embedding(question)
    params = {"query_embedding": q_emb, "match_count": 5}
    if module_id != "all":
        params["filter_module_id"] = module_id
    res = supabase.rpc("match_chunks", params).execute()
    contexts = res.data or []
    if not contexts:
        return {"answer": "Ye topic is module me nahi mila. Dusra module try karo."}
    context_text = "\n\n".join([f"[Source: {c.get('module_name','Module')}] {c['content']}" for c in contexts])
    prompt = f"You are a helpful Indian teacher for Class 9-12 students. Answer in Hinglish - Hindi + English mix, easy words. Style: {answer_style}. RULES: Answer ONLY using Context. Use bullet points, one example. Context:\n{context_text}\n\nQuestion: {question}"
    resp = model.generate_content(prompt)
    return {"answer": resp.text, "sources": contexts}

@app.get("/modules")
async def list_modules():
    return supabase.table("modules").select("*").order("created_at", desc=True).execute().data

@app.get("/")
async def root():
    return {"status": "AI Study Bot Backend Running"}