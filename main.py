import os, io, traceback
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
    GENAI_OK=True
except:
    GENAI_OK=False
try:
    from supabase import create_client
    SB_OK=True
except:
    SB_OK=False
GEMINI_KEY=(os.getenv('GEMINI_API_KEY') or '').strip()
SB_URL=(os.getenv('SUPABASE_URL') or '').strip()
SB_SERVICE=(os.getenv('SUPABASE_SERVICE_KEY') or os.getenv('SUPABASE_KEY') or '').strip()
SB_ANON=(os.getenv('SUPABASE_PUBLISHABLE_KEY') or os.getenv('SUPABASE_ANON_KEY') or '').strip()
model=None
if GENAI_OK and GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)
    model=genai.GenerativeModel('gemini-3.8-flash')
def get_sb():
    if not SB_OK or not SB_URL: return None
    k=SB_SERVICE or SB_ANON
    if not k: return None
    try: return create_client(SB_URL,k)
    except Exception as e: print(e); return None
PWA='<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AI Study Bot</title><style>body{font-family:system-ui;margin:0;background:#0f172a;color:#fff}button{background:#22c55e;border:0;padding:12px;border-radius:10px;font-weight:700;width:100%;margin:6px 0}input,textarea{width:100%;padding:12px;border-radius:10px;border:0;margin:6px 0;color:#000}.card{background:#1e293b;margin:12px;padding:14px;border-radius:14px}.msg{background:#334155;padding:10px;border-radius:10px;white-space:pre-wrap}</style></head><body><h2 style="padding:12px">AI Study Bot - LIVE</h2><div class="card"><h3>Upload PDF</h3><input type="file" id="f" accept=".pdf"><input id="sj" placeholder="Subject"><button onclick="up()">Upload</button><div id="ur"></div></div><div class="card"><h3>Modules</h3><button onclick="mods()">Modules Dekho</button><div id="md"></div></div><div class="card"><h3>Ask</h3><select id="lang"><option value="English">English</option><option value="Hindi">Hindi</option><option value="Hinglish" selected>Hinglish</option></select><textarea id="q" placeholder="What is JDK?"></textarea><button onclick="ask()">Ask</button><div id="an" class="msg"></div></div><script>let AC=null; async function cancelUp(){ if(AC) AC.abort(); } async function up(){let f=document.getElementById("f").files[0];if(!f)return alert("PDF chuno");let fd=new FormData();fd.append("file",f);fd.append("subject",document.getElementById("sj").value||"General");fd.append("class_name","");document.getElementById("ur").innerText="Uploading...";AC=new AbortController(); let r=await fetch("/upload-module",{method:"POST",body:fd,signal:AC.signal});document.getElementById("ur").innerText=await r.text()}async function mods(){document.getElementById("md").innerText="Loading...";AC=new AbortController(); let r=await fetch("/modules");document.getElementById("md").innerText=await r.text()}function clean(t){return (t||"").replace(/\*\*([^*]+)\*\*/g,"<b>$1</b>").replace(/\*([^*]+)\*/g,"<i>$1</i>").replace(/`([^`]+)`/g,"<b>$1</b>").replace(/\n/g,"<br>")} async function ask(){let q=document.getElementById("q").value;let fd=new FormData();fd.append("question",q);fd.append("language",document.getElementById("lang").value);document.getElementById("an").innerText="Socha ja raha hai...";AC=new AbortController(); let r=await fetch("/ask",{method:"POST",body:fd,signal:AC.signal});let j=await r.json();document.getElementById("an").innerHTML=clean(j.answer)||JSON.stringify(j)}</script></body></html>'
app=FastAPI()
app.add_middleware(CORSMiddleware,allow_origins=['*'],allow_credentials=True,allow_methods=['*'],allow_headers=['*'])
@app.get('/debug')
def debug():
    sb=get_sb()
    d={'url':bool(SB_URL),'service':bool(SB_SERVICE),'anon':bool(SB_ANON),'gemini':bool(GEMINI_KEY)}
    if sb:
        try:
            r=sb.table('modules').select('id').limit(1).execute()
            d['modules']='OK'
        except Exception as e: d['modules']='ERROR:'+str(e)[:400]
    else: d['modules']='NO_CLIENT'
    return d
@app.get('/modules')
def mods():
    try:
        sb=get_sb()
        if sb is None: return {'modules':[],'error':'no supabase client'}
        r=sb.table('modules').select('*').execute()
        return {'modules':r.data or []}
    except Exception as e: return {'modules':[],'error':str(e)[:500]}
@app.get('/pwa',response_class=HTMLResponse)
def pwa(): return PWA
@app.get('/',response_class=HTMLResponse)
def home(): return PWA
@app.post('/upload-module')
async def upl(file: UploadFile = File(...), subject: str = Form('General'), class_name: str = Form(''), language: str = Form('Hindi')):
    try:
        sb=get_sb()
        if sb is None: return JSONResponse({'status':'error','error':'no supabase'},status_code=500)
        data=await file.read()
        txt=''
        try:
            doc=fitz.open(stream=data,filetype='pdf')
            for pg in doc: txt+=pg.get_text()+'\n'
        except:
            rd=PdfReader(io.BytesIO(data))
            for pg in rd.pages: txt+=(pg.extract_text() or '')+'\n'
        ins=sb.table('modules').insert({'name':file.filename,'subject':subject,'class_name':class_name,'file_url':'','language':language}).execute()
        mid=ins.data[0]['id'] if ins.data else None
        chs=[{'module_id':mid,'content':txt[i:i+2000]} for i in range(0,min(len(txt),16000),2000)]
        try: sb.table('module_chunks').insert(chs).execute()
        except:
            pass
        return {'status':'ready','module_id':mid,'chunks':len(chs)}
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({'status':'error','error':str(e)[:600]},status_code=500)
@app.post('/ask')
async def askfn(question: str = Form(...), language: str = Form('Hinglish')):
    try:
        sb=get_sb()
        ctx=''
        if sb:
            try:
                rr=sb.table('module_chunks').select('content').order('created_at', desc=True).limit(2).execute()
                ctx='\n'.join([(x.get('content') or '')[:800] for x in (rr.data or [])])
            except: ctx=''
        if model is None: return {'answer':'Gemini key nahi mili'}
        p='You are best teacher. Answer in '+language+' language only. Simple words. NEVER use **, *, backtick, #, --- in answer. Use plain text only. Use emoji headings like Definition, Key Points, Example. Question: '+question+' Book content: '+ctx[:3000]+' Format: Definition in 2 lines, Key Points 3 points, Example 1, Practice 1.'
        r=model.generate_content(p)
        return {'answer':r.text}
    except Exception as e: return {'answer':'Error: '+str(e)[:400]}