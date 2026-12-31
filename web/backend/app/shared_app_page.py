"""The page around a shared app, and the isolation that the app runs in.

The app is code that a stranger wrote. It runs in a sandboxed frame with an origin of its own, so it cannot
read the NARNA sign-in or this device's files. Its policy blocks the requests that could carry away what a
visitor typed; peer connections are only removed by script, so the notice about passwords stays on the page. The page around it always says who made the app, and asks before a link leaves it.
"""

from __future__ import annotations

import html
import json
import re

_CDN = "https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://unpkg.com"
SANDBOX = "allow-scripts allow-forms allow-modals"
CONTENT_POLICY = "; ".join([
    f"sandbox {SANDBOX}",
    "default-src 'none'",
    f"script-src 'unsafe-inline' 'unsafe-eval' {_CDN}",
    f"style-src 'unsafe-inline' {_CDN} https://fonts.googleapis.com",
    f"font-src data: {_CDN} https://fonts.gstatic.com",
    "img-src data: blob:",
    "media-src data: blob:",
    "connect-src 'none'",
    "form-action 'none'",
    "base-uri 'none'",
    "frame-ancestors 'self'",
])

TEXT = {
    "vi": {
        "by": "App do người dùng NARNA tạo", "warn": "Đừng nhập mật khẩu, mã OTP hay số thẻ vào app này.",
        "install": "Cài app", "report": "Báo xấu", "close": "Đóng", "send": "Gửi báo cáo", "open": "Mở",
        "installTitle": "Cài app lên máy",
        "installHelp": "Trên máy tính hoặc Android: mở link này bằng Chrome hoặc Edge, bấm menu ⋮ rồi chọn Cài đặt ứng dụng. "
                       "Trên iPhone: mở bằng Safari, bấm Chia sẻ rồi chọn Thêm vào MH chính.",
        "reportTitle": "App này có gì không ổn?", "reportHint": "Ví dụ: giả mạo, lừa đảo, nội dung xấu",
        "reported": "Đã nhận báo cáo. Cảm ơn bạn.", "reportFailed": "Chưa gửi được, bạn thử lại sau nhé.",
        "leave": "App muốn mở liên kết này", "saveTitle": "App muốn lưu file này", "save": "Lưu file", "make": "Tạo app của bạn với NARNA",
        "goneTitle": "Link này không còn mở được", "gone": "Người tạo đã tắt link, hoặc app đang bị tạm dừng để kiểm tra.",
        "description": "Mở là dùng ngay, không cần tài khoản.",
        "keeps": "Người tạo app xem được những gì bạn gửi.", "answers": "Câu trả lời trong app do AI viết, có thể sai.",
        "invitedTitle": "App này chỉ dành cho người được mời", "invitedWait": "Đang kiểm tra tài khoản của bạn…",
        "invitedIn": "Đăng nhập NARNA rồi mở lại link này.", "signIn": "Đăng nhập",
        "invitedNo": "Tài khoản này chưa được mời. Bạn xin người tạo app một link mời nhé.",
    },
    "en": {
        "by": "Made by a NARNA user", "warn": "Do not enter passwords, one-time codes or card numbers in this app.",
        "install": "Install", "report": "Report", "close": "Close", "send": "Send report", "open": "Open",
        "installTitle": "Install this app",
        "installHelp": "On a computer or Android: open this link in Chrome or Edge, then choose Install in the ⋮ menu. "
                       "On iPhone: open it in Safari, tap Share, then Add to Home Screen.",
        "reportTitle": "What is wrong with this app?", "reportHint": "For example: fake, scam, harmful content",
        "reported": "Report received. Thank you.", "reportFailed": "The report was not sent. Please try again later.",
        "leave": "The app wants to open this link", "saveTitle": "The app wants to save this file", "save": "Save", "make": "Make your own app with NARNA",
        "goneTitle": "This link no longer opens", "gone": "The person who made it turned it off, or it is paused for a check.",
        "description": "Opens right away, no account needed.",
        "keeps": "The person who made this app sees what you send.", "answers": "AI writes the answers in this app. They can be wrong.",
        "invitedTitle": "Only invited people can open this app", "invitedWait": "Checking your account…",
        "invitedIn": "Sign in to NARNA, then open this link again.", "signIn": "Sign in",
        "invitedNo": "This account was not invited. Ask the person who made the app for an invite link.",
    },
}

# Runs before the app's own code. A sandboxed page has no localStorage, and most small apps use it, so the app
# gets a stand-in that the page around it keeps on this device. Links go to that page, which asks first.
_SHIM = """<script>(function(){
var KEY="narna-app",saved={};
// The page puts the saved data in the address. The name keeps it when the app reloads itself.
try{var kept=JSON.parse(window.name||"{}"),mark="#"+KEY+"=";
  if(location.hash.indexOf(mark)===0){saved=JSON.parse(decodeURIComponent(location.hash.slice(mark.length)))||{};history.replaceState(null,"",location.pathname)}
  else if(kept&&kept[KEY])saved=kept[KEY];
}catch(e){}
// The policy does not cover peer connections in every browser.
["RTCPeerConnection","webkitRTCPeerConnection"].forEach(function(n){try{Object.defineProperty(window,n,{value:undefined})}catch(e){}});
function tell(m){m[KEY]=1;parent.postMessage(m,"*")}
function store(data,keep){
  var api={
    getItem:function(k){k=String(k);return Object.prototype.hasOwnProperty.call(data,k)?data[k]:null},
    setItem:function(k,v){data[String(k)]=String(v);keep()},
    removeItem:function(k){delete data[String(k)];keep()},
    clear:function(){Object.keys(data).forEach(function(k){delete data[k]});keep()},
    key:function(i){var k=Object.keys(data)[i];return k===undefined?null:k}
  };
  return new Proxy(api,{
    get:function(t,k){if(k==="length")return Object.keys(data).length;if(k in t)return t[k];var v=typeof k==="string"?t.getItem(k):null;return v===null?undefined:v},
    set:function(t,k,v){t.setItem(k,v);return true},
    deleteProperty:function(t,k){t.removeItem(k);return true},
    has:function(t,k){return k in t||k in data},
    ownKeys:function(){return Object.keys(data)},
    getOwnPropertyDescriptor:function(t,k){return k in data?{value:data[k],writable:true,enumerable:true,configurable:true}:undefined}
  });
}
var copy=Object.assign(Object.create(null),saved);
function keep(){var o={};o[KEY]=copy;try{window.name=JSON.stringify(o)}catch(e){}tell({type:"save",data:Object.assign({},copy)})}
try{
  Object.defineProperty(window,"localStorage",{configurable:true,value:store(copy,keep)});
  Object.defineProperty(window,"sessionStorage",{configurable:true,value:store(Object.create(null),function(){})});
}catch(e){}
// narna.data: rows that the page around the app sends to NARNA. Each call answers with a promise.
var waiting={},turn=0;
function ask(op,name,value){return new Promise(function(ok,no){var id=++turn;waiting[id]=[ok,no];tell({type:"data",id:id,op:op,name:String(name),value:value})})}
window.addEventListener("message",function(e){
  var m=e.data;if(e.source!==parent||!m||m[KEY]!==1)return;
  if(m.type==="pick"){picking=!!m.on;ring(null);return}
  // The assistant changed the rows. A page that does not say how to draw them again is loaded again.
  if(m.type==="changed"){if(typeof window.narna.onchange==="function")window.narna.onchange();else location.reload();return}
  if(m.type!=="answer"||!waiting[m.id])return;
  var w=waiting[m.id];delete waiting[m.id];if(m.error)w[1](new Error(m.error));else w[0](m.value);
});
window.narna={inside:false,onchange:null,
  read:function(what){return ask("read",what)},tell:function(text){tell({type:"tell",text:String(text)})},go:function(path){tell({type:"go",path:String(path)})},
  ask:function(q){return ask("ask","",String(q))},save:function(blob,name){return ask("file",name,blob)},data:{
  add:function(name,row){return ask("add",name,row)},
  list:function(name){return ask("list",name)},
  update:function(name,id,row){return ask("update",name,{id:id,row:row})},
  remove:function(name,id){return ask("remove",name,id)},
  photo:function(name,file){return ask("photo",name,file)},
  photoUrl:function(ref){return ask("photoUrl",ref)}
}};
// NARNA's own editor asks the person to point at the part they want changed.
var picking=false,marked=null;
function ring(el){if(marked)marked.style.outline=marked.__was;marked=el;if(el){el.__was=el.style.outline;el.style.outline="3px solid #0e7490"}}
["pointerdown","pointerup","mousedown","mouseup","touchstart","submit"].forEach(function(n){window.addEventListener(n,function(e){if(picking){e.stopImmediatePropagation();if(n==="submit")e.preventDefault()}},{capture:true,passive:false})});
window.addEventListener("click",function(e){
  if(!picking)return;e.preventDefault();e.stopImmediatePropagation();
  var el=e.target;if(!el||!el.tagName)return;ring(el);
  var c=el.cloneNode(true);c.removeAttribute("style");
  tell({type:"picked",tag:el.tagName.toLowerCase(),text:String(el.innerText||el.value||el.placeholder||el.alt||"").trim().slice(0,120),code:c.outerHTML.slice(0,300)});
},true);
function leave(u){try{tell({type:"open",url:new URL(u,"https://invalid.invalid/").href})}catch(e){}}
window.open=function(u){if(u)leave(u);return null};
window.addEventListener("click",function(e){
  var a=e.target&&e.target.closest&&e.target.closest("a[href]");
  if(!a||e.defaultPrevented)return;
  var h=a.getAttribute("href")||"";
  if(h.charAt(0)==="#"||/^javascript:/i.test(h))return;
  e.preventDefault();leave(h);
});
})()</script>"""

_HEAD = re.compile(r"<head(?:\s[^>]*)?>", re.I)
_HTML = re.compile(r"<html(?:\s[^>]*)?>", re.I)
_DOCTYPE = re.compile(r"^\s*<!doctype[^>]*>", re.I)


# Pages often write "input{width:100%}", which also stretches a checkbox. This is stronger than that rule and weaker than any class.
_TICKS = "<style>html body input:where([type=checkbox],[type=radio]){width:auto;flex:none}</style>"


def content(app_html: str, *, inside: bool = False) -> str:
    """inside: opened by a signed-in person inside NARNA, where the page may read and change what its owner may."""
    shim = _SHIM + ("<script>window.narna.inside=true</script>" if inside else "")
    shim += _TICKS
    for pattern in (_HEAD, _HTML, _DOCTYPE):
        found = pattern.search(app_html)
        if found:
            return app_html[: found.end()] + shim + app_html[found.end():]
    return "<!doctype html>" + shim + app_html


_STYLE = """
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{display:flex;flex-direction:column;background:#fff;color:#18181b;font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header{display:flex;align-items:center;gap:8px;padding:8px 12px;border-bottom:1px solid #e4e4e7}
header div{flex:1;min-width:0}header strong,header span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
header span,footer{color:#52525b;font-size:12px}
button,.go{min-height:36px;padding:6px 12px;border:1px solid #d4d4d8;border-radius:8px;background:#fff;color:#18181b;font:inherit;text-decoration:none;cursor:pointer;white-space:nowrap}
.main{background:#0e7490;border-color:#0e7490;color:#fff}
button:focus-visible,a:focus-visible,textarea:focus-visible{outline:2px solid #0e7490;outline-offset:2px}
iframe{flex:1;width:100%;min-height:0;border:0;background:#fff}
footer{padding:6px 12px calc(6px + env(safe-area-inset-bottom));border-top:1px solid #e4e4e7;text-align:center}footer a{color:#0e7490}
dialog{width:min(420px,calc(100vw - 32px));border:0;border-radius:14px;padding:18px;color:inherit}dialog::backdrop{background:rgba(0,0,0,.45)}
dialog h2{margin:0 0 8px;font-size:17px}dialog p{margin:0 0 12px;overflow-wrap:anywhere}
textarea{width:100%;min-height:80px;margin-bottom:12px;padding:8px;border:1px solid #d4d4d8;border-radius:8px;font:inherit}
.row{display:flex;gap:8px;justify-content:flex-end;align-items:center}
.gone{margin:auto;padding:24px;max-width:420px;text-align:center}.gone h1{font-size:20px}
@media(prefers-color-scheme:dark){body,button,.go,dialog,textarea{background:#18181b;color:#f4f4f5}header,footer,button,.go,textarea{border-color:#3f3f46}
header span,footer{color:#a1a1aa}.main{background:#0e7490;border-color:#0e7490;color:#fff}footer a{color:#67e8f9}}
"""

_SCRIPT = """
var app=JSON.parse(document.getElementById("app").textContent),$=function(id){return document.getElementById(id)};
var frame=$("frame"),KEY="narna-app",slot="narna-app:"+app.id,saved=null;
try{saved=JSON.parse(localStorage.getItem(slot)||"null")}catch(e){}
frame.src=app.content+"#"+KEY+"="+encodeURIComponent(JSON.stringify(saved||{}));
window.addEventListener("message",function(e){
  var m=e.data;
  if(e.source!==frame.contentWindow||!m||m[KEY]!==1)return;
  if(m.type==="save"){
    var text="";try{text=JSON.stringify(m.data)}catch(x){return}
    if(text&&text.length<=200000)try{localStorage.setItem(slot,text)}catch(x){}
  }
  if(m.type==="data"){data(m);return}
  if(m.type==="open"&&!document.querySelector("dialog[open]")){
    var u;try{u=new URL(String(m.url).slice(0,2000))}catch(x){return}
    if(["https:","http:","tel:","mailto:","sms:"].indexOf(u.protocol)<0||u.hostname==="invalid.invalid")return;
    $("leave-url").textContent=u.href;$("leave-go").href=u.href;$("leave").showModal();
  }
});
var visitor="";
try{visitor=localStorage.getItem("narna-app-visitor:"+app.id)||""}catch(e){}
if(!visitor){visitor=Array.from(crypto.getRandomValues(new Uint8Array(16)),function(b){return b.toString(16).padStart(2,"0")}).join("");try{localStorage.setItem("narna-app-visitor:"+app.id,visitor)}catch(e){}}
function data(m){
  if(m.op==="file"){file(m,answer);return}
  if(m.op==="photo"||m.op==="photoUrl"){picture(m,answer);return}
  function answer(x){x[KEY]=1;x.type="answer";x.id=m.id;frame.contentWindow.postMessage(x,"*")}
  var url=app.data+"/"+encodeURIComponent(String(m.name)),o={headers:{"X-Narna-Visitor":visitor}};
  if(m.op==="add"){o.method="POST";o.headers["Content-Type"]="application/json";try{o.body=JSON.stringify({row:m.value})}catch(x){answer({error:"bad row"});return}}
  else if(m.op==="remove"){o.method="DELETE";url+="/"+encodeURIComponent(String(m.value))}
  else if(m.op==="ask"){url=app.ask;o.method="POST";o.headers["Content-Type"]="application/json";o.body=JSON.stringify({question:String(m.value)})}
  else if(m.op!=="list"){answer({error:"unknown call"});return}
  fetch(url,o).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(typeof j.detail==="string"?j.detail:"failed");answer({value:m.op==="list"?j.rows:m.op==="add"?j.row:m.op==="ask"?j.answer:true})})})
    .catch(function(x){answer({error:String(x&&x.message||"failed").slice(0,200)})});
}
// An app cannot download by itself. The person sees the name and presses Save. Nothing that can run is allowed.
var FILES={mp4:"video/mp4",webm:"video/webm",gif:"image/gif",png:"image/png",jpg:"image/jpeg",jpeg:"image/jpeg",webp:"image/webp",stl:"model/stl","3mf":"model/3mf",obj:"text/plain",glb:"model/gltf-binary",csv:"text/csv",txt:"text/plain",json:"application/json",pdf:"application/pdf",mp3:"audio/mpeg",wav:"audio/wav",ics:"text/calendar"};
function file(m,answer){
  var name=String(m.name).replace(/[^\p{L}\p{N}\p{M} ._()-]/gu,"_").replace(/^[. ]+/,"").slice(-100),type=FILES[(name.split(".").pop()||"").toLowerCase()];
  if(!(m.value instanceof Blob)||name.indexOf(".")<1||!type){answer({error:"this kind of file cannot be saved"});return}
  if(m.value.size>157286400){answer({error:"the file is too large"});return}
  if(document.querySelector("dialog[open]")){answer({error:"busy"});return}
  var url=URL.createObjectURL(new Blob([m.value],{type:type})),done=false,go=$("save-go"),box=$("save");
  $("save-name").textContent=name+" ("+Math.max(1,Math.round(m.value.size/1024)).toLocaleString()+" KB)";
  go.href=url;go.download=name;
  go.onclick=function(){done=true;setTimeout(function(){box.close()},0)};
  box.onclose=function(){setTimeout(function(){URL.revokeObjectURL(url)},60000);answer(done?{value:true}:{error:"cancelled"})};
  box.showModal();
}
// Pictures are made small here, and only a small copy leaves the device.
function picture(m,answer){
  var h={"X-Narna-Visitor":visitor},said=function(x){answer({error:String(x&&x.message||"failed").slice(0,200)})};
  function ok(r){return r.ok?r:r.json().then(function(j){throw new Error(typeof j.detail==="string"?j.detail:"failed")})}
  if(m.op==="photoUrl"){
    fetch(app.photo+"/"+encodeURIComponent(String(m.name).replace(/^photo:/,"")),{headers:h}).then(ok).then(function(r){return r.blob()}).then(function(b){
      var f=new FileReader();f.onload=function(){answer({value:f.result})};f.onerror=said;f.readAsDataURL(b)}).catch(said);
    return;
  }
  if(!(m.value instanceof Blob)||m.value.size>30000000){answer({error:"choose a picture"});return}
  createImageBitmap(m.value,{imageOrientation:"from-image"}).catch(function(){throw new Error("this picture cannot be read")}).then(function(i){
    var k=Math.min(1,1280/Math.max(i.width,i.height)),c=document.createElement("canvas");
    c.width=Math.max(1,Math.round(i.width*k));c.height=Math.max(1,Math.round(i.height*k));
    var x=c.getContext("2d");x.fillStyle="#fff";x.fillRect(0,0,c.width,c.height);x.drawImage(i,0,0,c.width,c.height);
    return new Promise(function(done){c.toBlob(done,"image/jpeg",0.8)});
  }).then(function(b){h["Content-Type"]="image/jpeg";return fetch(app.photo+"/"+encodeURIComponent(String(m.name)),{method:"POST",headers:h,body:b})})
    .then(ok).then(function(r){return r.json()}).then(function(j){answer({value:j.photo})}).catch(said);
}
$("leave-go").addEventListener("click",function(){$("leave").close()});
document.querySelectorAll("[data-close]").forEach(function(b){b.addEventListener("click",function(){b.closest("dialog").close()})});
var ask=null,installed=matchMedia("(display-mode: standalone)").matches||navigator.standalone===true;
$("install").hidden=installed;
window.addEventListener("beforeinstallprompt",function(e){e.preventDefault();ask=e});
window.addEventListener("appinstalled",function(){$("install").hidden=true});
$("install").addEventListener("click",function(){if(ask){ask.prompt();ask=null}else $("how").showModal()});
$("report").addEventListener("click",function(){$("report-note").textContent="";$("report-send").disabled=false;$("bad").showModal()});
$("report-send").addEventListener("click",function(){
  $("report-send").disabled=true;
  fetch(app.report,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({reason:$("reason").value})})
    .then(function(r){if(!r.ok)throw 0;$("report-note").textContent=app.reported})
    .catch(function(){$("report-note").textContent=app.reportFailed;$("report-send").disabled=false});
});
"""


def page_policy(nonce: str) -> str:
    # frame-src also stops the app from sending its own frame to another site.
    return (
        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src 'self'; manifest-src 'self'; "
        "connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


def _document(lang: str, nonce: str, title: str, head: str, body: str) -> str:
    return (
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="robots" content="noindex">'
        f'<title>{html.escape(title)}</title><link rel="icon" href="/favicon-32.png">{head}<style nonce="{nonce}">{_STYLE}</style></head>'
        f"<body>{body}</body></html>"
    )


def page(*, app_id: str, title: str, site: str, lang: str, nonce: str, keeps_data: bool = False, invited: bool = False, answers: bool = False) -> str:
    t = {key: html.escape(value) for key, value in TEXT[lang].items()}
    name, base = html.escape(title), f"/a/{app_id}"
    data = json.dumps({
        "id": app_id, "content": f"{base}/content", "report": f"{base}/report", "data": f"{base}/data", "photo": f"{base}/photo", "ask": f"{base}/ask",
        "reported": TEXT[lang]["reported"], "reportFailed": TEXT[lang]["reportFailed"],
    }).replace("<", "\\u003c")
    head = (
        f'<meta name="description" content="{t["by"]}. {t["description"]}"><meta property="og:title" content="{name}">'
        f'<meta property="og:description" content="{t["by"]}. {t["description"]}"><meta property="og:type" content="website">'
        f'<meta property="og:url" content="{html.escape(site)}{base}"><meta property="og:image" content="{html.escape(site)}/pwa-icon-512.png">'
        f'<link rel="manifest" href="{base}/manifest.webmanifest"{" crossorigin=\"use-credentials\"" if invited else ""}><link rel="apple-touch-icon" href="/pwa-icon-192.png">'
        f'<meta name="apple-mobile-web-app-title" content="{name}"><meta name="theme-color" content="#0e7490">'
    )
    body = f"""<header><div><strong>{name}</strong><span>{t["by"]}</span></div>
<button id="report" type="button">{t["report"]}</button><button id="install" type="button" class="main">{t["install"]}</button></header>
<iframe id="frame" title="{name}" sandbox="{SANDBOX}" referrerpolicy="no-referrer"></iframe>
<footer>{t["answers"] + " " if answers else ""}{t["keeps"] + " " if keeps_data else ""}{t["warn"]} <a href="/" target="_blank" rel="noopener">{t["make"]}</a></footer>
<dialog id="how" aria-labelledby="how-t"><h2 id="how-t">{t["installTitle"]}</h2><p>{t["installHelp"]}</p><div class="row"><button type="button" data-close>{t["close"]}</button></div></dialog>
<dialog id="leave" aria-labelledby="leave-t"><h2 id="leave-t">{t["leave"]}</h2><p id="leave-url"></p><div class="row"><button type="button" data-close>{t["close"]}</button><a id="leave-go" class="go main" target="_blank" rel="noopener noreferrer">{t["open"]}</a></div></dialog>
<dialog id="save" aria-labelledby="save-t"><h2 id="save-t">{t["saveTitle"]}</h2><p id="save-name"></p><div class="row"><button type="button" data-close>{t["close"]}</button><a id="save-go" class="go main">{t["save"]}</a></div></dialog>
<dialog id="bad" aria-labelledby="bad-t"><h2 id="bad-t">{t["reportTitle"]}</h2><textarea id="reason" maxlength="300" aria-labelledby="bad-t" placeholder="{t["reportHint"]}"></textarea><p id="report-note" role="status"></p><div class="row"><button type="button" data-close>{t["close"]}</button><button id="report-send" type="button" class="main">{t["send"]}</button></div></dialog>
<script id="app" type="application/json" nonce="{nonce}">{data}</script><script nonce="{nonce}">{_SCRIPT}</script>"""
    return _document(lang, nonce, title, head, body)


def gone_page(lang: str, nonce: str) -> str:
    t = {key: html.escape(value) for key, value in TEXT[lang].items()}
    body = f'<div class="gone"><h1>{t["goneTitle"]}</h1><p>{t["gone"]}</p><p><a class="go main" href="/">{t["make"]}</a></p></div>'
    return _document(lang, nonce, TEXT[lang]["goneTitle"], "", body)


_INVITED = """
var key="";try{key=localStorage.getItem("uap_api_key")||""}catch(e){}
var show=function(id){["wait","in","no"].forEach(function(x){document.getElementById(x).hidden=x!==id})};
if(!key)show("in");
else fetch(location.pathname.replace(/\\/$/,"")+"/pass",{method:"POST",headers:{Authorization:"Bearer "+key}}).then(function(r){
  if(r.ok)location.reload();else show(r.status===401?"in":"no")}).catch(function(){show("no")});
"""


def invited_page(lang: str, nonce: str, app_id: str) -> str:
    t = {key: html.escape(value) for key, value in TEXT[lang].items()}
    body = (
        f'<div class="gone"><h1>{t["invitedTitle"]}</h1><p id="wait">{t["invitedWait"]}</p>'
        f'<div id="in" hidden><p>{t["invitedIn"]}</p><p><a class="go main" href="/signup">{t["signIn"]}</a></p></div>'
        f'<p id="no" hidden>{t["invitedNo"]}</p></div><script nonce="{nonce}">{_INVITED}</script>'
    )
    return _document(lang, nonce, TEXT[lang]["invitedTitle"], "", body)


_COLOURS = ("#0e7490", "#4338ca", "#b45309", "#15803d", "#be185d", "#1d4ed8")


def icon(app_id: str, title: str) -> str:
    letter = next((ch for ch in title if ch.isalnum()), "N").upper()[:1]
    colour = _COLOURS[sum(map(ord, app_id)) % len(_COLOURS)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512"><rect width="512" height="512" fill="{colour}"/>'
        f'<text x="256" y="350" font-family="system-ui,sans-serif" font-size="270" font-weight="700" fill="#fff" text-anchor="middle">{html.escape(letter)}</text></svg>'
    )


def manifest(app_id: str, title: str, lang: str) -> dict:
    base = f"/a/{app_id}"
    return {
        "id": base, "name": title, "short_name": title[:24], "start_url": base, "scope": base, "display": "standalone", "lang": lang,
        "background_color": "#ffffff", "theme_color": "#0e7490",
        "icons": [
            {"src": f"{base}/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
            {"src": "/pwa-icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/pwa-icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        ],
    }
