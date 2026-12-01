import os, io, traceback, re, base64
import httpx
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pypdf import PdfReader
import fitz  # PyMuPDF - Images nikalne ke liye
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

app = FastAPI(title="AI Study Bot API - With Images")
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

def describe_image(image_bytes):
    # Gemini Vision se diagram samjhao
    try:
        img = {"mime_type": "image/png", "data": base64.b64encode(image_bytes).decode()}
        resp = vision_model.generate_content(["Is image/diagram ko detail me samjhao. Kya-kya likha hai, labels kya hain, diagram kis cheez ka hai? Answer Hinglish me, simple words me, exam ke liye useful tarike se.", img])
        return resp.text
    except Exception as e:
        return ""

@app.post("/upload-module")
async def upload_module(file: UploadFile = File(...), module_name: str = Form(...), subject: str = Form("General"), class_name: str = Form("")):
    content = await file.read()
    reader = PdfReader(io.BytesIO(content))
    full_text = ""
    for page in reader.pages:
        full_text += f"\n{page.extract_text() or ''}"

    # --- IMAGES / DIAGRAMS ---
    image_descriptions = ""
    try:
        doc = fitz.open(stream=content, filetype="pdf")
        count = 0
        for page_num, page in enumerate(doc):
            if count >= 20:  # Max 20 images - warna slow ho jayega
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
                    if len(img_bytes) < 5000:  # Bahut chhoti icon skip karo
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
        prompt = f"""You are India's best teacher - like Khan Sir + Alakh Pandey style. You explain tough topics in 1 minute, in easy Hinglish, with full clarity.

STRICT RULES:
- NEVER say 'context ke according', 'Bachhe', 'According to context'. Just give direct, confident answer.
- NEVER show [Page], page numbers, URLs, or raw PDF text.
- If context has [Diagram] description, explain diagram as if you are drawing it on board - step by step.
- Language: Perfect Hinglish - Hindi in Roman + simple English. Easy for Class 9-12 student.
- Tone: Friendly, confident, motivating.

ANSWER FORMAT:

**✨ {question} - Simple me Samjho**

**📌 Definition:**
[1-2 lines, simple]

**🔑 Key Points:**
- [Point 1]
- [Point 2]
- [Point 3]
- [Point 4]

**🖼️ Diagram Samjho (agar diagram hai to):**
[Diagram ko step-by-step samjhao, labels ke saath. Agar diagram nahi hai to ye section skip karo]

**💡 Real-Life Example:**
[1 easy example]

**📝 Exam me Kaise Likhe:**
[2-3 lines exam-ready]

**🎯 Yaad Rakhne ki Trick:**
[1 line trick]

- Keep answer short, clean, beautiful. No extra bakwaas.
- Use emojis only as shown above.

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
    return {"status": "AI Study Bot Backend Running - With Images"}