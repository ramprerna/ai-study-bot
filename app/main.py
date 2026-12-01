import os, io, traceback, re
import httpx
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pypdf import PdfReader
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-3.8-flash")
SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()
SUPABASE_KEY = (os.getenv("SUPABASE_SERVICE_KEY") or "").strip()
PUB_KEY = (os.getenv("SUPABASE_PUBLISHABLE_KEY") or "").strip()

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

def clean_text(t):
    t = re.sub(r"\[Page \d+\]", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()

@app.post("/upload-module")
async def upload_module(file: UploadFile = File(...), module_name: str = Form(...), subject: str = Form("General"), class_name: str = Form("")):
    content = await file.read()
    reader = PdfReader(io.BytesIO(content))
    full_text = ""
    for i, page in enumerate(reader.pages):
        t = page.extract_text() or ""
        full_text += f"\n{t}"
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
            return {"answer": "Is topic ki details is module me nahi hai. Dusra module try karo ya teacher se poochho."}
        context_text = clean_text("\n\n".join([c['content'] for c in contexts]))
        prompt = f"""You are India's best teacher - like Khan Sir + 【entity-Alakh Pandey¦canonical_name=Alakh Pandey】 style. You explain tough topics in 1 minute, in easy Hinglish, with full clarity.

STRICT RULES:
- NEVER say 'context ke according', 'Bachhe', 'According to context', 'As per given text'. Just give direct, confident answer.
- NEVER show [Page], page numbers, URLs, or raw PDF text.
- Language: Perfect Hinglish - Hindi in Roman + simple English. Easy for Class 9-12 student.
- Tone: Friendly, confident, motivating. Like a top teacher explaining on board.

ANSWER FORMAT - ALWAYS FOLLOW THIS EXACT STRUCTURE:

**✨ {question} - Simple me Samjho**

**📌 Definition:**
[1-2 lines, ekdum simple, yaad karne layak]

**🔑 Key Points:**
- [Point 1 - short]
- [Point 2 - short]
- [Point 3 - short]
- [Point 4 - short]

**💡 Real-Life Example:**
[1 easy example jo roz ki life se ho]

**📝 Exam me Kaise Likhe:**
[2-3 lines ka exam-ready answer]

**🎯 Yaad Rakhne ki Trick:**
[1 line trick / full form / shortcut]

- Keep total answer short, clean, and beautiful. No extra bakwaas, no repetition.
- Use emojis only as shown above.
- If answer not fully in context, use your knowledge but keep it 100% correct and simple.

Context (for facts only, do not mention it):
{context_text}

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

@app.get("/")
async def root():
    return {"status": "AI Study Bot Backend Running"}