"""Finished apps for a small business. Each one works as it is and is short enough for a chat to change.

The facts that a business changes are in one CONFIG object at the top of the script. Every price and name there is a sample.
"""

from __future__ import annotations

import json
from typing import Any

_STYLE = """*{box-sizing:border-box}body{margin:0 auto;max-width:560px;padding:16px;font:16px/1.5 system-ui,sans-serif;color:#1c1917;background:#fafaf9}
h1{margin:0 0 4px;font-size:24px}h2{margin:24px 0 8px;font-size:18px}p{margin:0 0 12px}.muted{color:#57534e;font-size:14px}
label{display:block;margin:0 0 12px;font-weight:600}input,select,textarea{display:block;width:100%;min-height:44px;margin-top:4px;padding:8px 12px;border:1px solid #a8a29e;border-radius:8px;background:#fff;font:inherit;font-weight:400}
.row{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:12px 0;border-bottom:1px solid #e7e5e4}.row input{width:76px;margin:0}
button{min-height:48px;padding:10px 18px;border:1px solid #0f766e;border-radius:8px;background:#0f766e;color:#fff;font:inherit;font-weight:600;cursor:pointer}
button.plain{background:#fff;color:#0f766e;min-height:40px;padding:6px 12px}button:disabled{opacity:.6}.wide{width:100%}.total{font-size:20px;font-weight:700}
.card{padding:12px;margin:0 0 8px;border:1px solid #e7e5e4;border-radius:8px;background:#fff}[role=status]{min-height:24px;margin:12px 0}:focus-visible{outline:3px solid #99f6e4}"""

_COMMON = """const $=id=>document.getElementById(id),say=t=>{$('say').textContent=t},vnd=n=>n.toLocaleString('vi-VN')+'đ';
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e};
$('name').textContent=CONFIG.ten;$('intro').textContent=CONFIG.gioiThieu;
const phoneOk=v=>/^0\\d{9}$/.test(v.replace(/[ .-]/g,''));
async function send(list,row,done){const b=$('send');b.disabled=true;say('Đang gửi…');try{await narna.data.add(list,row);say(done);return true}catch(e){say('Chưa gửi được. Bạn thử lại sau ít phút nhé.');return false}finally{b.disabled=false}}
async function mine(list,show){let rows=[];try{rows=await narna.data.list(list)}catch(e){return}$('mine').replaceChildren(...rows.map(r=>{const c=el('div',null,'card');c.append(el('div',show(r.data)));
if(CONFIG.choHuy){const b=el('button','Hủy','plain');b.onclick=async()=>{if(!confirm('Hủy mục này?'))return;b.disabled=true;try{await narna.data.remove(list,r.id);mine(list,show)}catch(e){b.disabled=false;say('Chưa hủy được. Bạn thử lại nhé.')}};c.append(b)}return c}));$('mineTitle').hidden=!rows.length}"""


def _page(title: str, config: dict[str, Any], lists: str, body: str, script: str) -> str:
    return (
        '<!doctype html>\n<html lang="vi">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f'<meta name="narna-data" content="{lists}">\n<title>{title}</title>\n<style>\n{_STYLE}\n</style>\n</head>\n<body>\n<h1 id="name"></h1>\n<p id="intro" class="muted"></p>\n{body}\n'
        '<h2 id="mineTitle" hidden>Bạn đã gửi</h2>\n<div id="mine"></div>\n'
        f"<script>\nconst CONFIG={json.dumps(config, ensure_ascii=False, indent=1)};\n{_COMMON}\n{script}\n</script>\n</body>\n</html>"
    )


_CONTACT = '<label>Tên<input id="ten" autocomplete="name" required></label>\n<label>Số điện thoại<input id="sdt" type="tel" autocomplete="tel" required></label>'
_CART = """const rows=CONFIG.mon.map(m=>{const r=el('div',null,'row'),t=el('div');t.append(el('div',m.ten),el('div',vnd(m.gia)+(m.donVi?' / '+m.donVi:''),'muted'));
const i=el('input');i.type='number';i.min=0;i.max=999;i.value=0;i.inputMode='numeric';i.setAttribute('aria-label','Số lượng '+m.ten);i.oninput=sum;r.append(t,i);$('menu').append(r);return{m,i}});
function picked(){return rows.map(({m,i})=>({...m,sl:Math.max(0,Math.floor(+i.value||0))})).filter(x=>x.sl)}
function sum(){const t=picked().reduce((a,x)=>a+x.gia*x.sl,0);$('total').textContent=vnd(t);return t}sum();"""

TEMPLATES: dict[str, dict[str, str]] = {
    "order": {
        "title": "Đặt hàng",
        "about": "Khách chọn món, thấy tổng tiền, gửi đơn. Đơn vào được Bán hàng và Google Sheets.",
        "ask": "Đổi app này cho tiệm của tôi.\nTên tiệm: \nMón và giá: \nGiao ở đâu, phí giao: ",
        "page": _page(
            "Đặt hàng",
            {
                "ten": "Tiệm bánh của bạn", "gioiThieu": "Chọn món, để lại số điện thoại, tiệm sẽ gọi xác nhận. Giá dưới đây là giá mẫu.", "choHuy": True,
                "mon": [{"ten": "Bánh kem 16 cm", "gia": 250000, "donVi": "cái"}, {"ten": "Bánh mì bơ tỏi", "gia": 35000, "donVi": "cái"}, {"ten": "Trà đào", "gia": 30000, "donVi": "ly"}],
            },
            "orders:private",
            f'<div id="menu"></div>\n<p class="row"><span>Tổng tiền</span><span id="total" class="total"></span></p>\n<form id="form">\n{_CONTACT}\n<label>Địa chỉ<input id="diachi" autocomplete="street-address" required></label>\n'
            '<label>Ghi chú<textarea id="ghichu" rows="2"></textarea></label>\n<button id="send" class="wide">Đặt hàng</button>\n</form>\n<p id="say" role="status"></p>',
            _CART + """
const show=d=>d['Sản phẩm']+'. '+vnd(d['Tổng tiền']);
$('form').onsubmit=async e=>{e.preventDefault();const p=picked();if(!p.length)return say('Bạn chọn ít nhất một món nhé.');if(!phoneOk($('sdt').value))return say('Số điện thoại cần 10 số, bắt đầu bằng 0.');
if(await send('orders',{'Tên':$('ten').value.trim(),'Số điện thoại':$('sdt').value,'Địa chỉ':$('diachi').value.trim(),'Sản phẩm':p.map(x=>x.sl+' x '+x.ten).join(', '),'Tổng tiền':sum(),'Ghi chú':$('ghichu').value.trim()},'Tiệm đã nhận đơn và sẽ gọi bạn để xác nhận.')){rows.forEach(r=>r.i.value=0);sum();mine('orders',show)}};
mine('orders',show);""",
        ),
    },
    "booking": {
        "title": "Đặt lịch",
        "about": "Khách chọn dịch vụ, ngày, giờ. Khách tự hủy được và anh/chị được báo.",
        "ask": "Đổi app này cho tiệm của tôi.\nTên tiệm: \nDịch vụ và giá: \nGiờ mở cửa, ngày nghỉ: ",
        "page": _page(
            "Đặt lịch",
            {
                "ten": "Tiệm của bạn", "gioiThieu": "Chọn dịch vụ và giờ, tiệm sẽ gọi xác nhận. Giá dưới đây là giá mẫu.", "choHuy": True,
                "dichVu": [{"ten": "Cắt tóc", "gia": 80000}, {"ten": "Gội đầu dưỡng sinh", "gia": 120000}, {"ten": "Sơn gel", "gia": 150000}],
                "moCua": 9, "dongCua": 19, "moiLichPhut": 30, "ngayNghi": [1],
            },
            "bookings:private",
            f'<form id="form">\n<label>Dịch vụ<select id="dv"></select></label>\n<label>Ngày<input id="ngay" type="date" required></label>\n<label>Giờ<select id="gio" required></select></label>\n{_CONTACT}\n'
            '<label>Ghi chú<textarea id="ghichu" rows="2"></textarea></label>\n<button id="send" class="wide">Đặt lịch</button>\n</form>\n<p id="say" role="status"></p>',
            """// ngayNghi: 0 là Chủ nhật, 1 là Thứ hai, … 6 là Thứ bảy
CONFIG.dichVu.forEach((d,i)=>{const o=el('option',d.ten+' ('+vnd(d.gia)+')');o.value=i;$('dv').append(o)});
const pad=n=>String(n).padStart(2,'0'),iso=d=>d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());$('ngay').min=iso(new Date());
function hours(){const v=$('ngay').value;$('gio').replaceChildren();if(!v)return;const d=new Date(v+'T00:00');if(CONFIG.ngayNghi.includes(d.getDay()))return say('Tiệm nghỉ ngày này, bạn chọn ngày khác nhé.');say('');
const now=new Date();for(let m=CONFIG.moCua*60;m<CONFIG.dongCua*60;m+=CONFIG.moiLichPhut){if(v===iso(now)&&m<=now.getHours()*60+now.getMinutes())continue;$('gio').append(el('option',pad(Math.floor(m/60))+':'+pad(m%60)))}if(!$('gio').options.length)say('Hôm nay đã hết giờ, bạn chọn ngày khác nhé.')}
$('ngay').onchange=hours;const show=d=>d['Dịch vụ']+', '+d['Giờ']+' ngày '+d['Ngày'].split('-').reverse().join('/');
$('form').onsubmit=async e=>{e.preventDefault();if(!$('gio').value)return say('Bạn chọn ngày và giờ nhé.');if(!phoneOk($('sdt').value))return say('Số điện thoại cần 10 số, bắt đầu bằng 0.');const chon=$('dv').value,d=CONFIG.dichVu[chon];
if(await send('bookings',{'Tên':$('ten').value.trim(),'Số điện thoại':$('sdt').value,'Dịch vụ':d.ten,'Ngày':$('ngay').value,'Giờ':$('gio').value,'Tổng tiền':d.gia,'Ghi chú':$('ghichu').value.trim()},'Tiệm đã nhận lịch và sẽ gọi bạn để xác nhận.'))mine('bookings',show)};
mine('bookings',show);""",
        ),
    },
    "quote": {
        "title": "Báo giá",
        "about": "Khách tự chọn hạng mục, thấy giá tạm tính có thuế, tải bảng giá và gửi yêu cầu.",
        "ask": "Đổi app này cho công ty của tôi.\nTên công ty: \nHạng mục, đơn vị, đơn giá: \nThuế VAT: ",
        "page": _page(
            "Báo giá",
            {
                "ten": "Công ty của bạn", "gioiThieu": "Chọn hạng mục để xem giá tạm tính. Đơn giá dưới đây là giá mẫu.", "choHuy": True, "thueVAT": 10,
                "mon": [{"ten": "Thiết kế logo", "gia": 3000000, "donVi": "bộ"}, {"ten": "In danh thiếp", "gia": 120000, "donVi": "hộp"}, {"ten": "Bảng hiệu", "gia": 1500000, "donVi": "m²"}],
            },
            "quotes:private",
            f'<div id="menu"></div>\n<p class="row"><span>Tạm tính, chưa thuế</span><span id="total" class="total"></span></p>\n<p class="row"><span id="vatName"></span><span id="grand" class="total"></span></p>\n'
            f'<p><button id="file" type="button" class="plain">Tải bảng giá (.csv)</button></p>\n<form id="form">\n{_CONTACT}\n<label>Công ty<input id="cty" autocomplete="organization"></label>\n<label>Yêu cầu thêm<textarea id="ghichu" rows="3"></textarea></label>\n'
            '<button id="send" class="wide">Gửi yêu cầu báo giá</button>\n</form>\n<p id="say" role="status"></p>',
            _CART + """
$('vatName').textContent='Tổng gồm VAT '+CONFIG.thueVAT+'%';const grand=()=>{const t=Math.round(sum()*(1+CONFIG.thueVAT/100));$('grand').textContent=vnd(t);return t};grand();rows.forEach(r=>r.i.addEventListener('input',grand));
$('file').onclick=()=>{const p=picked();if(!p.length)return say('Bạn chọn ít nhất một hạng mục nhé.');const q=v=>'"'+String(v).replace(/"/g,'""')+'"';
const lines=[['Hạng mục','Đơn vị','Số lượng','Đơn giá','Thành tiền'],...p.map(x=>[x.ten,x.donVi,x.sl,x.gia,x.gia*x.sl]),['Tổng gồm VAT','','','',grand()]];
narna.save(new Blob(['\\ufeff'+lines.map(l=>l.map(q).join(',')).join('\\r\\n')],{type:'text/csv'}),'bao-gia.csv').catch(()=>{})};
const show=d=>d['Sản phẩm']+'. '+vnd(d['Tổng tiền']);
$('form').onsubmit=async e=>{e.preventDefault();const p=picked();if(!p.length)return say('Bạn chọn ít nhất một hạng mục nhé.');if(!phoneOk($('sdt').value))return say('Số điện thoại cần 10 số, bắt đầu bằng 0.');
if(await send('quotes',{'Tên':$('ten').value.trim(),'Số điện thoại':$('sdt').value,'Công ty':$('cty').value.trim(),'Sản phẩm':p.map(x=>x.sl+' '+x.donVi+' '+x.ten).join(', '),'Tổng tiền':grand(),'Yêu cầu':$('ghichu').value.trim()},'Đã gửi. Công ty sẽ gọi lại với báo giá chính thức.'))mine('quotes',show)};
mine('quotes',show);""",
        ),
    },
    "attendance": {
        "title": "Chấm công",
        "about": "Nhân viên bấm vào ca, ra ca trên điện thoại. Anh/chị xem giờ và tải CSV. Nên bật chỉ người được mời.",
        "ask": "Đổi app này cho cửa hàng của tôi.\nTên cửa hàng: \nTên nhân viên: \nCác ca làm: ",
        "page": _page(
            "Chấm công",
            {"ten": "Chấm công", "gioiThieu": "Chọn tên, bấm khi bắt đầu và khi xong ca. Tên và ca dưới đây là mẫu.", "choHuy": False, "nhanVien": ["Nhân viên 1", "Nhân viên 2"], "ca": ["Ca sáng", "Ca chiều", "Ca tối"]},
            "shifts:private",
            '<form id="form">\n<label>Tên<select id="ten"></select></label>\n<label>Ca<select id="ca"></select></label>\n<label>Ghi chú<input id="ghichu"></label>\n<button id="send" class="wide"></button>\n</form>\n<p id="say" role="status"></p>',
            """CONFIG.nhanVien.forEach(n=>$('ten').append(el('option',n)));CONFIG.ca.forEach(n=>$('ca').append(el('option',n)));
const show=d=>d['Việc']+' '+d['Giờ']+' ngày '+d['Ngày']+', '+d['Tên']+', '+d['Ca'];let last={};
// The newest line of a person says which button comes next. The owner also sees the server's own time for each line.
async function refresh(){try{const rows=await narna.data.list('shifts');last={};rows.forEach(r=>{last[r.data['Tên']]??=r.data});label();mine('shifts',show)}catch(e){say('Chưa tải được lịch sử. Bạn mở lại app nhé.')}}
const next=()=>last[$('ten').value]?.['Việc']==='Vào ca'?'Ra ca':'Vào ca',label=()=>{$('send').textContent=next()};$('ten').onchange=label;label();
$('form').onsubmit=async e=>{e.preventDefault();const d=new Date(),v=next(),h=d.toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit'});
if(await send('shifts',{'Tên':$('ten').value,'Ca':$('ca').value,'Việc':v,'Ngày':d.toLocaleDateString('vi-VN'),'Giờ':h,'Ghi chú':$('ghichu').value.trim()},'Đã ghi '+v.toLowerCase()+' lúc '+h+'.')){$('ghichu').value='';refresh()}};
refresh();""",
        ),
    },
}
