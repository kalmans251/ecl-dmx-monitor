'use strict';
const $=id=>document.getElementById(id);let token=sessionStorage.getItem('eclToken')||'', modes={},tab='show',state=null,cameraUrl='',busy=0;
function headers(){return {'X-Access-Token':token,'Content-Type':'application/json'}}
async function api(path,body){const r=await fetch(path,{headers:headers(),...(body?{method:'POST',body:JSON.stringify(body)}:{})});if(!r.ok){let j=await r.json();throw Error(j.error||r.status)}return r.json()}
function msg(s){$('message').textContent=s}
function setToken(){const v=prompt('설정 파일의 access_token (로컬 기본값은 빈 값)',token);if(v!==null){token=v;sessionStorage.setItem('eclToken',v);loadModes();loadCharts()}}
$('token').onclick=setToken;
let chart='top100',chartBusy=false,chartNames={};
try{chart=localStorage.getItem('eclChart')||'top100'}catch(e){}
function renderCharts(){
 const box=$('charts');box.replaceChildren();
 if(!(chart in chartNames))chart='top100';
 for(const [key,name] of Object.entries(chartNames)){
   const b=document.createElement('button');b.textContent=name;b.classList.toggle('active',key===chart);
   b.disabled=chartBusy;b.onclick=()=>{chart=key;try{localStorage.setItem('eclChart',chart)}catch(e){}renderCharts()};box.append(b)
 }
 $('chartOpen').disabled=chartBusy||!Object.keys(chartNames).length;
 $('chartAll').disabled=chartBusy||chart==='my'||!Object.keys(chartNames).length;
 $('chartShuffle').disabled=$('chartAll').disabled;
}
async function loadCharts(){try{chartNames=await api('/api/charts');renderCharts()}catch(e){$('chartStatus').textContent=e.message}}
async function chartAction(action){
 if(chartBusy)return;chartBusy=true;renderCharts();$('chartStatus').textContent='현장 PC 멜론 창 연결 중…';
 try{const r=await api('/api/melon',{chart,action});$('chartStatus').textContent=r.name+' · '+r.message}
 catch(e){$('chartStatus').textContent=e.message}
 finally{chartBusy=false;renderCharts()}
}
$('chartOpen').onclick=()=>chartAction('open');
$('chartAll').onclick=()=>chartAction('all');
$('chartShuffle').onclick=()=>chartAction('shuffle');
$('savePreset').onclick=()=>{if(!state)return;try{localStorage.setItem('eclLightPreset',JSON.stringify({mode:state.mode,speed:state.speed,brightness:state.brightness,gain:state.gain}));msg('조명 설정 저장 완료')}catch(e){msg(e.message)}};
$('loadPreset').onclick=()=>{try{const p=JSON.parse(localStorage.getItem('eclLightPreset')||'null');if(!p)return msg('저장된 설정 없음');control(p)}catch(e){msg(e.message)}};

for(let x=9;x>=0;x--){const strip=document.createElement('div');strip.className='strip';for(let y=4;y>=0;y--){const el=document.createElement('div');el.className='pixel';el.id=`p${x}_${y}`;strip.append(el)}$('pixels').append(strip)}
for(let i=0;i<10;i++){const el=document.createElement('div');el.className='bar';el.id='band'+i;el.style.height='0%';$('spectrum').append(el)}
function renderModes(){const box=$('modes');box.replaceChildren();for(const [key,name] of Object.entries(modes)){const n=+key;if(!n||(tab==='eq')!==(n>=100))continue;let b=document.createElement('button');b.textContent=`${n===99||n===199?'AUTO':n} · ${name}`;b.dataset.mode=n;b.classList.toggle('active',state?.mode===n);b.onclick=()=>control({mode:n});box.append(b)}}
async function loadModes(){try{modes=await api('/api/modes');renderModes()}catch(e){msg(e.message)}}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>{tab=b.dataset.tab;document.querySelectorAll('[data-tab]').forEach(x=>x.classList.toggle('active',x===b));renderModes()};
async function control(p){busy++;try{await api('/api/control',p);msg('설정 적용 요청 완료')}catch(e){msg(e.message)}finally{busy--}}
$('off').onclick=()=>control({mode:0});
const fields=[['brightness','%'],['speed','×'],['gain','×'],['volume','%']];
for(const [id,suffix] of fields){const el=$(id);el.oninput=()=>$(id+'Value').textContent=el.value+suffix;el.onchange=async()=>{if(id==='volume'){busy++;try{await api('/api/volume',{value:+el.value});msg('PC 출력 볼륨 설정')}catch(e){msg(e.message)}finally{busy--}}else control({[id]:+el.value})}}
for(const b of document.querySelectorAll('[data-media]'))b.onclick=async()=>{try{await api('/api/media',{action:b.dataset.media});msg('플레이어 명령 수락')}catch(e){msg(e.message)}};
$('full').onclick=()=>{const el=document.querySelector('.video');if(document.fullscreenElement)document.exitFullscreen();else el.requestFullscreen?.()};
function time(s){return Number.isFinite(s)?Math.floor(s/60).toString().padStart(2,'0')+':'+Math.floor(s%60).toString().padStart(2,'0'):'--:--'}
async function poll(){try{state=await api('/api/state');const s=state;for(let x=0;x<10;x++)for(let y=0;y<5;y++){const [r,g,b,w]=s.pixels[x][y],el=$(`p${x}_${y}`),rgb=`rgb(${Math.min(255,r+w)},${Math.min(255,g+w)},${Math.min(255,b+w)})`;el.style.background=rgb;el.style.boxShadow=r+g+b+w?`0 0 10px ${rgb}`:'none'}for(let i=0;i<10;i++)$('band'+i).style.height=(100*s.audio.bands[i])+'%';for(const [id,suffix] of fields){let value=id==='volume'?s.media.volume:s[id];if(value!==undefined&&!busy&&document.activeElement!==$(id)){$(id).value=value;$(id+'Value').textContent=value+suffix}}$('volume').disabled=s.media.volume===undefined;$('track').textContent=s.media.title||'재생곡 정보 없음';$('artist').textContent=s.media.artist||s.media.error||'';$('app').textContent=s.media.app||'';$('position').textContent=time(s.media.position);$('duration').textContent=time(s.media.duration);$('progress').max=s.media.duration||1;$('progress').value=s.media.position||0;for(const b of document.querySelectorAll('[data-media]'))b.disabled=!!s.media.error||s.media.capabilities?.[b.dataset.media]===false;$('audioStatus').textContent=s.audio.error|| (s.audio.fresh?s.audio.device:'오디오 신호 대기');$('cameraIp').textContent=s.camera_ip;$('cameraStatus').textContent=s.camera.fresh?'영상 수신':'대기';$('cameraMessage').textContent=s.camera.fresh?'':s.camera.error;$('camera').hidden=!s.camera.fresh;$('artnet').textContent=s.artnet_ip+':6454';$('dmxStatus').textContent=!s.dmx_enabled?'SIMULATION':s.dmx_error?'송신 오류':s.output_recent?'UDP 송신 중':'대기';$('activeMode').textContent=s.active_mode+' · '+(modes[s.active_mode]||'');for(const b of $('modes').children)b.classList.toggle('active',+b.dataset.mode===s.mode);if(!busy&&$('message').textContent==='연결 대기')msg('서버 연결 정상')}catch(e){msg('서버 연결: '+e.message)}finally{setTimeout(poll,150)}}
async function cameraPoll(){try{if(state?.camera.fresh){const r=await fetch('/api/camera',{headers:headers()});if(r.ok){const url=URL.createObjectURL(await r.blob());$('camera').src=url;if(cameraUrl)URL.revokeObjectURL(cameraUrl);cameraUrl=url}}}catch(e){}finally{setTimeout(cameraPoll,120)}}
setInterval(()=>$('clock').textContent=new Date().toLocaleString('ko-KR'),1000);loadModes();loadCharts();poll();cameraPoll();
