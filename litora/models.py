"""Provider selection for all desktop calls. Secrets never enter snapshots."""
import os
import re
from threading import Lock
from urllib.parse import urlsplit
from dotenv import dotenv_values
from .library import ROOT

LOCK=Lock()
FILE=ROOT/'.litora.env'
KEYS={'openai':('LITELLM_BASE_URL','LITELLM_API_KEY'),'anthropic':('ANTHROPIC_BASE_URL','ANTHROPIC_API_KEY'),
      'ollama':('OLLAMA_BASE_URL',None)}


def _protect(value,decrypt=False):
    """Bind saved API credentials to the current Windows user via DPAPI."""
    import base64,ctypes as ct
    from ctypes import wintypes as wt
    class Blob(ct.Structure):
        _fields_=[("size",wt.DWORD),("ptr",ct.c_void_p)]
    data=base64.b64decode(value) if decrypt else value.encode()
    buf=ct.create_string_buffer(data)
    src=Blob(len(data),ct.addressof(buf))
    dest=Blob()
    dll=ct.windll.crypt32
    fn=dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    if not fn(ct.byref(src),None,None,None,None,1,ct.byref(dest)):
        raise ValueError("无法访问 Windows 保存的密钥。")
    try:
        raw=ct.string_at(dest.ptr,dest.size)
        return raw.decode() if decrypt else base64.b64encode(raw).decode()
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dest.ptr))


def unlock():
    if os.name!='nt':return
    for _,key in KEYS.values():
        if not key:continue
        cipher=os.getenv('DPAPI_'+key)
        if cipher:
            try:os.environ[key]=_protect(cipher,True)
            except ValueError:os.environ[key]=''


def config():
    kind=os.getenv('LITORA_LLM_PROVIDER','openai')
    if kind not in KEYS:kind='openai'
    base,key=KEYS[kind]
    return dict(acceleration=(ROOT/"hardware-acceleration").exists(),kind=kind,base=os.getenv(base) or ('https://api.openai.com/v1' if kind=='openai' else ''),
                provider=os.getenv('LITORA_PROVIDER','自定义 / LiteLLM'),keySet=bool(key and os.getenv(key)),
                model=os.getenv('LITORA_LLM_MODEL',''),timeout=os.getenv('LITELLM_API_TIMEOUT','120'),
                limit=os.getenv('LITORA_DAILY_LIMIT','12'),language=os.getenv('LITORA_NATIVE_LANGUAGE','zh'))


def connection(b):
    kind=b['kind']
    base,key=KEYS[kind]
    endpoint=b['base'].strip().rstrip('/')
    url=urlsplit(endpoint)
    local=url.hostname in ('127.0.0.1','localhost','::1')
    if not url.hostname or url.username or url.password or url.fragment or url.query or re.search(r'[\s\\]',endpoint) or not (url.scheme=='https' or (url.scheme=='http' and local)):
        raise ValueError('仅支持 HTTPS 或本机 HTTP 地址。')
    token=b.get('token','').strip()
    if key and not token and endpoint==os.getenv(base,'').rstrip('/') and not b.get('clear'):
        token=os.getenv(key,'')
    if key and not token and not local and not b.get('clear'):raise ValueError('更换云端地址时请重新输入密钥。')
    return kind,base,key,endpoint,token


def save(b):
    kind,base,key,endpoint,token=connection(b)
    model=b['model'].strip()
    if not re.fullmatch(r'[a-zA-Z0-9_.:/@+-]{1,200}',model):raise ValueError('请填写有效的模型 ID。')
    if not 1<=int(b['limit'])<=1000 or not 5<=int(b['timeout'])<=600:raise ValueError('请检查每日数量和超时时间。')
    changes={base:endpoint,'LITORA_LLM_PROVIDER':kind,'LITORA_PROVIDER':b['provider'],
             'LITORA_LLM_MODEL':model,'OPENAI_REASONING_EFFORT':'off','LITORA_DAILY_LIMIT':str(int(b['limit'])),
             'LITORA_NATIVE_LANGUAGE':'en' if b.get('language')=='en' else 'zh','LITELLM_API_TIMEOUT':str(int(b['timeout']))}
    if key and token != os.getenv(key,''):changes[key]=token
    if any(re.search(r'[\r\n\x00]',v) for v in changes.values()):raise ValueError('配置包含换行。')
    with LOCK:
        values={**dotenv_values(FILE,interpolate=False),**changes}
        if key and os.name=='nt' and key in values:
            plain=values.pop(key)
            values['DPAPI_'+key]=_protect(plain) if plain else ''
            if not plain:values[key]=''
        temp=FILE.with_suffix('.tmp')
        def quote(v):return "'"+v.replace('\\','\\\\').replace("'","\\'")+"'"
        content=''.join(k+'='+quote(v)+'\n' for k,v in values.items() if v is not None).encode('utf8')
        if os.name!='nt':
            fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(fd,'wb') as fh:fh.write(content)
        else:
            temp.write_bytes(content)
        temp.replace(FILE)
        path=ROOT/'hardware-acceleration'
        if b.get('acceleration'):path.touch()
        else:path.unlink(missing_ok=True)
        os.environ.update(changes)
    return config()


def test():
    from litora.providers import build_llm_provider
    try:
        provider=build_llm_provider()
        if provider.name=='mock' or not provider.generate('Reply only OK',max_tokens=256).text.strip():raise ValueError()
    except Exception as exc:
        raise ValueError('连接失败，请检查地址、密钥、模型权限和网络。') from exc
    return {'message':'模型连接成功'}


def model_type(row):
    signature=(row.get('mode') or row.get('type') or '').lower()
    name=(row.get('id') or row.get('name') or '').lower()
    if signature in ('chat','completion','responses','text-generation'):return 'chat'
    for kind,pattern in [('embedding','embedding|embed|bge-|e5-'),('image','image|dall-e|flux-|stable-diffusion'),
                         ('audio','audio|whisper|tts|transcription|speech'),('rerank','rerank|moderation|video')]:
        if re.search(pattern,signature or name):return kind
    return 'chat' if not signature or signature=='model' else 'other'


def aliases(b=None):
    import requests
    cfg=config()
    kind,_,_,endpoint,key=connection({**cfg,**(b or {})})
    headers={'x-api-key':key,'anthropic-version':'2023-06-01'} if kind=='anthropic' else ({'Authorization':'Bearer '+key} if key else {})
    suffix={'anthropic':'/v1/models','ollama':'/api/tags','openai':'/models'}[kind]
    try:
        r=requests.get(endpoint+suffix,headers=headers,timeout=12,allow_redirects=False)
        if r.status_code!=200:raise ValueError()
        payload=r.json()
        rows={}
        for row in payload.get('data',payload.get('models',[]))[:3000]:
            if not isinstance(row,dict):continue
            mid=row.get('id') or row.get('name')
            if isinstance(mid,str) and mid:rows[mid]=dict(id=mid,kind=model_type(row))
        if not rows:raise ValueError()
        return dict(models=list(rows.values()))
    except (ValueError,TypeError,AttributeError,requests.RequestException):
        raise ValueError('无法获取模型列表，请检查密钥和地址，或手动输入模型 ID。') from None
