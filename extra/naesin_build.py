# -*- coding: utf-8 -*-
"""등급콕: 내신 등급 계산기 정적 사이트 생성기. python3 build.py → site/"""
import json, os

BASE = os.environ.get("BASE", "https://gongsiradar.github.io/naesin/")
SITE = "등급콕"
GC = "stocksi"  # GoatCounter

CSS = """
/* VOICE everyday · IDEA 성적표·석차 카드 · PICTURE 등급 막대(수강자 전체를 칸으로) · COLOUR 종이 흰색, 먹색, 남색+형광 노랑 강조 · TYPE Pretendard/system · LAYOUT 제목 아래 계산기 카드, 옆에 결과 */
:root{--bg:#fbfaf6;--ink:#16181d;--mut:#5d6270;--line:#e3e0d6;--acc:#1f3fbf;--hi:#ffe14d;--card:#fff;--g1:#1f3fbf;--g2:#4a68d9;--g3:#8aa0e8;--g4:#c4cff4;--g5:#e6eaf8}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#121317;--ink:#eceef3;--mut:#a3a8b5;--line:#2a2d35;--acc:#8ea6ff;--hi:#e8c92a;--card:#1a1c22;--g1:#8ea6ff;--g2:#6c86e6;--g3:#4b62b8;--g4:#33437f;--g5:#262f55}}
:root[data-theme=dark]{--bg:#121317;--ink:#eceef3;--mut:#a3a8b5;--line:#2a2d35;--acc:#8ea6ff;--hi:#e8c92a;--card:#1a1c22;--g1:#8ea6ff;--g2:#6c86e6;--g3:#4b62b8;--g4:#33437f;--g5:#262f55}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 Pretendard,"Apple SD Gothic Neo","Noto Sans KR","Malgun Gothic",system-ui,sans-serif}
.w{max-width:1080px;margin:0 auto;padding:0 max(5vw,16px)}
header{border-bottom:2px solid var(--ink)}header .w{display:flex;align-items:center;gap:18px;flex-wrap:wrap;padding-block:14px}
.logo{font-weight:900;font-size:21px;color:var(--ink);text-decoration:none;letter-spacing:-.03em}.logo b{background:var(--hi);color:#16181d;padding:0 3px}
nav{display:flex;gap:4px;flex-wrap:wrap}nav a{color:var(--ink);text-decoration:none;padding:6px 10px;font-size:15px;border-radius:6px}nav a[aria-current]{background:var(--ink);color:var(--bg)}
h1{font-size:clamp(28px,4.5vw,42px);line-height:1.12;letter-spacing:-.025em;margin:26px 0 6px}.lead{color:var(--mut);margin:0 0 20px;max-width:62ch}
.grid{display:grid;grid-template-columns:minmax(0,1fr);gap:18px}@media(min-width:860px){.grid{grid-template-columns:minmax(0,5fr) minmax(0,6fr)}}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px}
label{display:block;font-size:14px;color:var(--mut);margin:10px 0 4px}
input,select{width:100%;font:inherit;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink)}
.row2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.row3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.seg{display:flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}.seg button{flex:1;font:inherit;padding:9px;border:0;background:none;color:var(--ink);cursor:pointer}.seg button[aria-pressed=true]{background:var(--ink);color:var(--bg);font-weight:700}
.big{font-size:56px;font-weight:900;line-height:1;letter-spacing:-.03em}.big small{font-size:22px;font-weight:700;margin-left:4px}
.res{display:flex;align-items:flex-end;gap:16px;flex-wrap:wrap}.res .k{color:var(--mut);font-size:14px}
.bar{display:flex;height:46px;border-radius:8px;overflow:hidden;margin:16px 0 6px;position:relative}.bar div{display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:700;color:#fff;min-width:0;overflow:hidden;white-space:nowrap}
.bar .g4,.bar .g5{color:var(--ink)}.pin{position:absolute;top:-8px;bottom:-8px;width:3px;background:var(--hi);box-shadow:0 0 0 1px #16181d}
table{border-collapse:collapse;width:100%}td,th{padding:7px 6px;border-top:1px solid var(--line);text-align:left;font-size:15px}th{font-size:13px;color:var(--mut);font-weight:600}
tr.me td{background:color-mix(in srgb,var(--hi) 45%,transparent)}
.tw{overflow-x:auto}.btn{font:inherit;font-weight:700;padding:10px 14px;border-radius:8px;border:1px solid var(--ink);background:var(--ink);color:var(--bg);cursor:pointer}.btn.ghost{background:none;color:var(--ink)}
.subj{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr) minmax(0,2fr) 40px;gap:6px;align-items:center;margin-bottom:6px}.subj button{border:0;background:none;color:var(--mut);font-size:20px;cursor:pointer}
.note{font-size:14px;color:var(--mut)}h2{font-size:22px;margin:34px 0 8px;letter-spacing:-.02em}
.faq h3{font-size:17px;margin:18px 0 4px}.faq p{margin:0;color:var(--ink)}
footer{margin-top:50px;border-top:1px solid var(--line);padding-block:20px;color:var(--mut);font-size:14px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin:18px 0}.tiles a{display:block;padding:18px;border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--ink);text-decoration:none}.tiles a b{display:block;font-size:19px;margin-bottom:4px}.tiles a span{color:var(--mut);font-size:14px}
"""

PAGES = [
    ("index.html", "홈", "등급콕 · 내신 등급 계산기 (5등급제·9등급제)",
     "내신 석차로 등급 계산, 평균 내신 등급, 지필·수행 환산 점수를 한 번에. 2025년 고1부터 바뀐 5등급제와 9등급제 모두 지원해요."),
    ("rank.html", "석차→등급", "내신 등급 계산기 · 석차로 5등급·9등급 바로 계산 | 등급콕",
     "수강자 수와 석차(동석차 포함)를 넣으면 5등급제·9등급제 등급과 중간석차백분율, 등급별 석차 컷을 바로 보여 줘요."),
    ("average.html", "평균 등급", "평균 내신 등급 계산기 · 학점(단위수) 반영 | 등급콕",
     "과목별 학점과 등급을 넣으면 학점 가중 평균 내신 등급과 국영수·국영수사과 평균을 계산해요. 입력은 이 기기에만 저장돼요."),
    ("score.html", "점수 환산", "지필·수행평가 환산 점수 계산기 · 성취도 A~E | 등급콕",
     "중간·기말·수행평가 점수와 반영 비율을 넣으면 환산 총점과 성취도(A~E), 목표 점수까지 남은 점수를 계산해요."),
]

FAQ = {
    "rank.html": [
        ("5등급제 1등급은 몇 %까지예요?", "1등급은 상위 10% 이하, 2등급은 34% 이하, 3등급은 66% 이하, 4등급은 90% 이하, 나머지는 5등급이에요. 2025학년도 고1부터 적용돼요."),
        ("9등급제 등급 비율은요?", "1등급 4%, 2등급 11%, 3등급 23%, 4등급 40%, 5등급 60%, 6등급 77%, 7등급 89%, 8등급 96%, 9등급 100%(누적)예요. 2026학년도 고3까지 적용돼요."),
        ("동점자가 있으면 등급은 어떻게 정해요?", "중간석차 = 석차 + (동석차 인원 - 1) ÷ 2 로 계산해요. 동점자가 많아서 중간석차가 경계를 넘으면 동점자 모두 아래 등급이 될 수 있어요. 예를 들어 96명 중 1등 동점자가 19명이면 1등급이 한 명도 안 나올 수 있어요."),
        ("등급별 인원은 어떻게 정해요?", "수강자 수 × 누적 비율을 반올림해서 각 등급의 누적 인원을 정해요. 예: 96명 과목의 5등급제 1등급은 96 × 10% = 9.6 → 10명이에요."),
    ],
    "average.html": [
        ("평균 등급은 왜 학점을 곱해요?", "대학과 학교는 보통 (등급 × 학점)의 합을 학점 합으로 나눈 '학점 가중 평균'을 써요. 학점이 큰 과목의 등급이 더 크게 반영돼요."),
        ("성취도만 있고 석차등급이 없는 과목은요?", "그 과목은 평균에서 빼요. 칸을 비워 두면 계산에서 자동으로 빠져요."),
    ],
    "score.html": [
        ("성취도 A~E 기준은요?", "보통 환산 점수 90점 이상 A, 80점 이상 B, 70점 이상 C, 60점 이상 D, 60점 미만 E예요. 학교·과목에 따라 다를 수 있어요."),
        ("환산 점수는 어떻게 계산해요?", "각 평가의 (받은 점수 ÷ 만점) × 반영 비율을 모두 더해요. 예: 중간 80/100 × 30% + 기말 90/100 × 40% + 수행 27/30 × 30% = 24 + 36 + 27 = 87점."),
    ],
}

JS_COMMON = """
const $=s=>document.querySelector(s);const ls=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}};
const rnd=x=>Math.floor(x+0.5+1e-9);
const CUM={5:[10,34,66,90,100],9:[4,11,23,40,60,77,89,96,100]};
function cuts(n,sys){return CUM[sys].map(p=>Math.min(n,rnd(n*p/100)))}
// 동점자가 없으면 '수강자 × 누적 비율 반올림' 인원으로, 동점자가 있으면 중간석차백분율로 정해요(시행지침 예시와 같게)
function gradeOf(mid,n,sys,t){if(t>1){const p=mid/n*100;const C=CUM[sys];for(let i=0;i<C.length;i++)if(p<=C[i]+1e-9)return i+1;return C.length}
 const c=cuts(n,sys);for(let i=0;i<c.length;i++)if(mid<=c[i]+1e-9)return i+1;return c.length}
"""

JS_RANK = """
let sys=+(ls('dk_sys')||5);
function seg(){document.querySelectorAll('[data-sys]').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.sys===sys))}
function calc(){const n=Math.max(1,Math.floor(+$('#n').value||0)),r=Math.max(1,Math.min(n,Math.floor(+$('#r').value||1))),t=Math.max(1,Math.floor(+$('#t').value||1));
 const mid=r+(t-1)/2,pct=mid/n*100,g=gradeOf(mid,n,sys,t),c=cuts(n,sys);
 $('#g').innerHTML=g+'<small>등급</small>';$('#pct').textContent=pct.toFixed(2)+'%';$('#mid').textContent=(Number.isInteger(mid)?mid:mid.toFixed(1))+'등';
 const nx=g>1?c[g-2]:null;$('#tip').textContent=g===1?'최상위 등급이에요.':(nx===0?`이 과목은 수강자가 적어서 ${g-1}등급 인원이 0명이에요.`:`${g-1}등급이 되려면 ${nx}등 안(동점자 포함 중간석차 기준)에 들어야 해요.`);
 const cols=['g1','g2','g3','g4','g5','g5','g5','g5','g5'];let prev=0,bar='',rows='';
 c.forEach((v,i)=>{const cnt=v-prev;const w=cnt/n*100;bar+=`<div class="${sys===5?cols[i]:(i<2?'g1':i<4?'g2':i<6?'g3':i<8?'g4':'g5')}" style="width:${w}%;background:var(--${sys===5?cols[i]:(i<2?'g1':i<4?'g2':i<6?'g3':i<8?'g4':'g5')})">${w>6?(i+1):''}</div>`;
  rows+=`<tr class="${i+1===g?'me':''}"><td>${i+1}등급</td><td>${CUM[sys][i]}%</td><td>${cnt>0?(prev+1)+'~'+v+'등':'없음'}</td><td>${cnt}명</td></tr>`;prev=v});
 $('#bar').innerHTML=bar+`<span class="pin" style="left:calc(${Math.min(99.5,mid/n*100)}% - 1px)" title="내 위치"></span>`;$('#tb').innerHTML=rows;
 ls('dk_rank',JSON.stringify({n,r,t}))}
document.querySelectorAll('[data-sys]').forEach(b=>b.onclick=()=>{sys=+b.dataset.sys;ls('dk_sys',sys);seg();calc()});
try{const v=JSON.parse(ls('dk_rank')||'null');if(v){$('#n').value=v.n;$('#r').value=v.r;$('#t').value=v.t}}catch(e){}
['#n','#r','#t'].forEach(s=>$(s).addEventListener('input',calc));seg();calc();
"""

JS_AVG = """
const DEF=[['공통국어1','국어',4,2],['공통수학1','수학',4,3],['공통영어1','영어',4,2],['통합사회1','사회',4,2],['통합과학1','과학',4,3],['한국사1','사회',3,1]];
const KIND=['국어','수학','영어','사회','과학','기타'];
let rows;try{rows=JSON.parse(ls('dk_avg')||'null')}catch(e){}if(!Array.isArray(rows))rows=DEF.map(x=>x.slice());
function draw(){$('#rows').innerHTML=rows.map((r,i)=>`<div class="subj"><input aria-label="과목" value="${String(r[0]).replace(/[&<>"]/g,'')}" data-i="${i}" data-f="0"><select aria-label="교과" data-i="${i}" data-f="1">${KIND.map(k=>`<option${k===r[1]?' selected':''}>${k}</option>`).join('')}</select><input aria-label="학점" type="number" min="0" max="10" value="${r[2]}" data-i="${i}" data-f="2"><button aria-label="삭제" data-del="${i}">×</button></div>`).join('');
 document.querySelectorAll('#rows [data-f]').forEach(e=>e.oninput=()=>{rows[+e.dataset.i][+e.dataset.f]=e.dataset.f==='0'||e.dataset.f==='1'?e.value:+e.value;calc()});
 document.querySelectorAll('#rows [data-del]').forEach(e=>e.onclick=()=>{rows.splice(+e.dataset.del,1);draw();calc()});
 $('#grades').innerHTML=rows.map((r,i)=>`<label>${String(r[0]).replace(/[&<>"]/g,'')||'과목'} 등급</label><select data-g="${i}"><option value="">석차등급 없음</option>${[1,2,3,4,5,6,7,8,9].map(g=>`<option${g===r[3]?' selected':''}>${g}</option>`).join('')}</select>`).join('');
 document.querySelectorAll('[data-g]').forEach(e=>e.onchange=()=>{rows[+e.dataset.g][3]=e.value?+e.value:null;calc()})}
function avg(f){let s=0,w=0;rows.forEach(r=>{if(r[3]&&r[2]>0&&f(r)){s+=r[3]*r[2];w+=r[2]}});return w?s/w:null}
function calc(){const a=avg(()=>true),b=avg(r=>['국어','수학','영어'].includes(r[1])),c=avg(r=>r[1]!=='기타');
 $('#g').innerHTML=a?a.toFixed(2)+'<small>등급</small>':'–';$('#a2').textContent=b?b.toFixed(2):'–';$('#a3').textContent=c?c.toFixed(2):'–';
 let s=0,w=0;rows.forEach(r=>{if(r[3]&&r[2]>0){s+=r[3]*r[2];w+=r[2]}});$('#how').textContent=w?`(${rows.filter(r=>r[3]&&r[2]>0).map(r=>r[3]+'×'+r[2]).join(' + ')}) ÷ ${w} = ${(s/w).toFixed(2)}`:'등급을 넣으면 계산 과정이 나와요.';
 ls('dk_avg',JSON.stringify(rows))}
$('#add').onclick=()=>{rows.push(['','기타',2,null]);draw();calc()};$('#reset').onclick=()=>{rows=DEF.map(x=>x.slice());draw();calc()};
draw();calc();
"""

JS_SCORE = """
const D0=[['중간고사',100,80,30],['기말고사',100,90,40],['수행평가',30,27,30]];
let ev;try{ev=JSON.parse(ls('dk_score')||'null')}catch(e){}if(!Array.isArray(ev))ev=D0.map(x=>x.slice());
function draw(){$('#rows').innerHTML='<div class="subj note" style="margin-bottom:2px"><span>평가</span><span>만점 / 받은 점수</span><span>반영 비율(%)</span><span></span></div>'+ev.map((r,i)=>`<div class="subj"><input aria-label="평가 이름" value="${String(r[0]).replace(/[&<>"]/g,'')}" data-i="${i}" data-f="0"><div class="row2"><input aria-label="만점" type="number" min="1" value="${r[1]}" data-i="${i}" data-f="1"><input aria-label="받은 점수" type="number" min="0" value="${r[2]??''}" placeholder="?" data-i="${i}" data-f="2"></div><input aria-label="반영 비율" type="number" min="0" max="100" value="${r[3]}" data-i="${i}" data-f="3"><button aria-label="삭제" data-del="${i}">×</button></div>`).join('');
 document.querySelectorAll('#rows [data-f]').forEach(e=>e.oninput=()=>{const f=+e.dataset.f;ev[+e.dataset.i][f]=f===0?e.value:(e.value===''?null:+e.value);calc()});
 document.querySelectorAll('#rows [data-del]').forEach(e=>e.onclick=()=>{ev.splice(+e.dataset.del,1);draw();calc()})}
const LV=[[90,'A'],[80,'B'],[70,'C'],[60,'D'],[0,'E']];
function calc(){let got=0,ratio=0,left=0;ev.forEach(r=>{if(r[1]>0&&r[3]>0){ratio+=r[3];if(r[2]!=null&&r[2]!==''){got+=Math.min(r[2],r[1])/r[1]*r[3]}else left+=r[3]}});
 const tgt=+$('#tgt').value||90;const lv=(LV.find(x=>got>=x[0])||LV[4])[1];
 $('#g').innerHTML=got.toFixed(1)+'<small>점</small>';$('#lv').textContent=left?'(남은 평가 전)':lv;
 $('#rt').textContent=ratio+'%'+(ratio!==100?' · 비율 합이 100%가 아니에요':'');
 const need=tgt-got;$('#need').textContent=left?(need<=0?'이미 목표를 넘었어요.':need>left?`남은 평가(${left}%)를 다 맞아도 ${tgt}점은 어려워요.`:`남은 평가 ${left}% 중에서 ${need.toFixed(1)}점(=${(need/left*100).toFixed(0)}% 득점)이 필요해요.`):(got>=tgt?`목표 ${tgt}점을 넘었어요.`:`목표까지 ${need.toFixed(1)}점 모자라요.`);
 ls('dk_score',JSON.stringify(ev))}
$('#add').onclick=()=>{ev.push(['평가',100,null,10]);draw();calc()};$('#tgt').oninput=calc;draw();calc();
"""

BODY = {
"rank.html": """
<h1>석차로 내신 등급 계산</h1><p class="lead">수강자 수와 내 석차만 넣으면 돼요. 동점자가 있으면 동석차 인원도 넣으세요.</p>
<div class="grid"><div class="card">
 <div class="seg" role="group" aria-label="등급제"><button data-sys="5">5등급제 <span class="note">(2025 고1부터)</span></button><button data-sys="9">9등급제 <span class="note">(2026 고3까지)</span></button></div>
 <div class="row3"><div><label for="n">수강자 수</label><input id="n" type="number" min="1" value="96" inputmode="numeric"></div>
 <div><label for="r">내 석차</label><input id="r" type="number" min="1" value="12" inputmode="numeric"></div>
 <div><label for="t">동석차 인원</label><input id="t" type="number" min="1" value="1" inputmode="numeric"></div></div>
 <p class="note">동점자가 없으면 동석차 인원은 1이에요.</p>
</div><div class="card" aria-live="polite">
 <div class="res"><div class="big" id="g">–</div><div><div class="k">중간석차백분율</div><b id="pct">–</b></div><div><div class="k">중간석차</div><b id="mid">–</b></div></div>
 <p id="tip" style="margin:10px 0 0"></p>
 <div class="bar" id="bar" aria-label="수강자 전체를 등급별로 나눈 막대. 노란 선이 내 위치"></div><p class="note" style="margin:0">막대 하나가 수강자 전체예요. 노란 선이 내 위치예요.</p>
 <div class="tw"><table><thead><tr><th>등급</th><th>누적 비율</th><th>석차 범위</th><th>인원</th></tr></thead><tbody id="tb"></tbody></table></div>
</div></div>
<p class="note">등급별 누적 인원은 수강자 수 × 누적 비율을 반올림해서 정했어요. 실제 등급은 학교 성적표가 기준이에요. 경계에 동점자가 많으면 학교 처리에 따라 다를 수 있어요.</p>
""",
"average.html": """
<h1>평균 내신 등급 계산</h1><p class="lead">과목·교과·학점을 고치고, 오른쪽에서 아래 결과 칸에서 등급을 고르면 학점 가중 평균이 바로 나와요. 입력은 이 기기에만 저장돼요.</p>
<div class="grid"><div class="card"><div class="subj note"><span>과목</span><span>교과</span><span>학점</span><span></span></div><div id="rows"></div>
 <p><button class="btn ghost" id="add" type="button">+ 과목 추가</button> <button class="btn ghost" id="reset" type="button">예시로 되돌리기</button></p></div>
<div class="card" aria-live="polite"><div class="res"><div class="big" id="g">–</div><div><div class="k">국영수</div><b id="a2">–</b></div><div><div class="k">국영수사과</div><b id="a3">–</b></div></div>
 <p class="note" id="how"></p><div id="grades" class="row2" style="grid-template-columns:repeat(2,minmax(0,1fr))"></div></div></div>
""",
"score.html": """
<h1>지필·수행 환산 점수 계산</h1><p class="lead">평가마다 만점, 받은 점수, 반영 비율을 넣어요. 아직 안 본 시험은 받은 점수를 비워 두면 목표까지 몇 점이 필요한지 알려 줘요.</p>
<div class="grid"><div class="card"><div id="rows"></div><p><button class="btn ghost" id="add" type="button">+ 평가 추가</button></p>
 <label for="tgt">목표 환산 점수</label><input id="tgt" type="number" min="0" max="100" value="90"></div>
<div class="card" aria-live="polite"><div class="res"><div class="big" id="g">–</div><div><div class="k">성취도</div><b id="lv">–</b></div><div><div class="k">반영 비율 합</div><b id="rt">–</b></div></div>
 <p id="need" style="font-size:18px;font-weight:700;margin:14px 0 0"></p><p class="note">성취도는 90·80·70·60점 기준이에요. 학교마다 다를 수 있어요.</p></div></div>
""",
"index.html": """
<h1>내신 등급, 3초 만에 계산</h1><p class="lead">2025년 고1부터 바뀐 5등급제와 기존 9등급제 모두 돼요. 가입 없이, 입력한 성적은 내 기기에만 저장돼요.</p>
<div class="tiles"><a href="rank.html"><b>석차 → 등급</b><span>수강자 수와 석차로 등급·등급 컷 보기</span></a>
<a href="average.html"><b>평균 내신 등급</b><span>학점 반영 평균, 국영수·국영수사과 평균</span></a>
<a href="score.html"><b>지필·수행 환산 점수</b><span>환산 총점, 성취도, 목표까지 남은 점수</span></a></div>
<h2>5등급제 한눈에 보기</h2><div class="tw"><table><thead><tr><th>등급</th><th>누적 비율</th><th>100명이면</th></tr></thead><tbody>
<tr><td>1등급</td><td>10% 이하</td><td>1~10등</td></tr><tr><td>2등급</td><td>34% 이하</td><td>11~34등</td></tr><tr><td>3등급</td><td>66% 이하</td><td>35~66등</td></tr><tr><td>4등급</td><td>90% 이하</td><td>67~90등</td></tr><tr><td>5등급</td><td>100%</td><td>91~100등</td></tr></tbody></table></div>
""",
}
JS = {"rank.html": JS_RANK, "average.html": JS_AVG, "score.html": JS_SCORE, "index.html": ""}


def page(fn, short, title, desc):
    nav = "".join(f'<a href="{p[0] if p[0] != "index.html" else "./"}"{" aria-current=page" if p[0] == fn else ""}>{p[1]}</a>' for p in PAGES)
    faq = FAQ.get(fn) or (FAQ["rank.html"][:2] if fn == "index.html" else [])
    faq_html = ""
    if faq:
        faq_html = '<section class="faq"><h2>자주 묻는 질문</h2>' + "".join(f"<h3>{q}</h3><p>{a}</p>" for q, a in faq) + "</section>"
        faq_html += '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}, ensure_ascii=False) + "</script>"
    url = BASE + ("" if fn == "index.html" else fn)
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{desc}"><link rel="canonical" href="{url}">
<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}"><meta property="og:type" content="website"><meta property="og:image" content="{BASE}og.png"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%23ffe14d'/%3E%3Ctext x='16' y='23' font-size='20' text-anchor='middle' font-family='sans-serif' font-weight='900'%3E1%3C/text%3E%3C/svg%3E">
<script data-goatcounter="https://{GC}.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
<style>{CSS}</style></head><body>
<header><div class="w"><a class="logo" href="./">등급<b>콕</b></a><nav>{nav}</nav></div></header>
<main class="w">{BODY[fn]}{faq_html}</main>
<footer><div class="w"><p><button class="btn" type="button" id="shr">친구에게 공유하기</button> <span id="shm"></span></p>등급콕은 학생이 만든 무료 계산기예요. 계산 결과는 참고용이고, 실제 성적은 학교 성적표가 기준이에요. 입력한 성적은 서버로 보내지 않고 이 기기에만 저장돼요.</div></footer>
<script>{JS_COMMON}{JS[fn]}
document.getElementById('shr').onclick=async()=>{{const url=location.href.split('#')[0];try{{window.goatcounter&&goatcounter.count&&goatcounter.count({{path:'naesin-share',title:'등급콕 공유',event:true}})}}catch(e){{}}
 try{{if(navigator.share){{await navigator.share({{title:'등급콕 · 내신 등급 계산기',url}});return}}}}catch(e){{return}}
 try{{await navigator.clipboard.writeText(url);document.getElementById('shm').textContent='링크를 복사했어요. 단톡방에 붙여 넣어 보내세요.'}}catch(e){{}}}};</script></body></html>"""


os.makedirs("site", exist_ok=True)
for p in PAGES:
    open(os.path.join("site", p[0]), "w", encoding="utf-8").write(page(*p))
open("site/sitemap.xml", "w").write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    + "".join(f"<url><loc>{BASE}{'' if p[0] == 'index.html' else p[0]}</loc></url>\n" for p in PAGES) + "</urlset>\n")
open("site/robots.txt", "w").write(f"User-agent: *\nAllow: /\nSitemap: {BASE}sitemap.xml\n")
print("ok", len(PAGES))
