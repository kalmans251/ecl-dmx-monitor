'use strict';
const $=id=>document.getElementById(id);let token=sessionStorage.getItem('eclToken')||'', modes={},tab='show',state=null,cameraUrl='',busy=0;
function headers(){return {'X-Access-Token':token,'Content-Type':'application/json'}}
async function api(path,body){const r=await fetch(path,{headers:headers(),...(body?{method:'POST',body:JSON.stringify(body)}:{})});if(!r.ok){let j=await r.json();throw Error(j.error||r.status)}return r.json()}
function msg(s){$('message').textContent=s}
function setToken(){const v=prompt('설정 파일의 access_token (로컬 기본값은 빈 값)',token);if(v!==null){token=v;sessionStorage.setItem('eclToken',v);loadModes();loadCharts()}}
$('token').onclick=setToken;
let chart='top100',chartBusy=false,chartNames={},songs=[],catalog='',listName='곡 목록';
try{chart=localStorage.getItem('eclChart')||'top100';$('autoEq').checked=localStorage.getItem('eclAutoEq')==='1'}catch(e){}
$('autoEq').onchange=()=>{try{localStorage.setItem('eclAutoEq',$('autoEq').checked?'1':'0')}catch(e){}};
function clearList(){songs=[];catalog='';listName='곡 목록';renderSongs()}
function renderSongs(){
 const box=$('songList');box.replaceChildren();$('listTitle').textContent=listName;$('listCount').textContent=songs.length+'곡';
 if(!songs.length){const el=document.createElement('div');el.className='muted';el.textContent=chart==='my'?'마이뮤직은 공식 창에서 선택하세요.':'목록을 조회하세요.';box.append(el);return}
 for(const [i,s] of songs.entries()){
  const row=document.createElement('div');row.className='song-row';row.setAttribute('role','listitem');
  const rank=document.createElement('span');rank.className='song-rank';rank.textContent=s.rank??i+1;
  const cover=document.createElement('span');cover.className='song-cover';cover.textContent='♫';
  if(s.cover){const img=document.createElement('img');img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.src=s.cover;img.onerror=()=>img.remove();cover.append(img)}
  const info=document.createElement('div');info.className='song-info';
  const title=document.createElement('strong');title.textContent=s.title;
  const artist=document.createElement('small');artist.textContent=s.artist+(s.album?' · '+s.album:'');info.append(title,artist);
  const b=document.createElement('button');b.textContent='▶';b.title=s.title+' 재생 요청';b.disabled=chartBusy||!s.playable||!catalog;b.onclick=()=>chartAction('track',{song_id:s.song_id,catalog});
  row.append(rank,cover,info,b);box.append(row)
 }
}
function renderCharts(){
 const box=$('charts');box.replaceChildren();
 if(!(chart in chartNames))chart='top100';
 for(const [key,name] of Object.entries(chartNames)){
  const b=document.createElement('button');b.textContent=name;b.classList.toggle('active',key===chart);
  b.disabled=chartBusy;b.onclick=()=>{chart=key;try{localStorage.setItem('eclChart',chart)}catch(e){}clearList();renderCharts();if(chart!=='my')chartAction('list');else $('chartStatus').textContent='마이뮤직은 공식 창에서 선택하세요.'};box.append(b)
 }
 $('chartOpen').disabled=chartBusy||!Object.keys(chartNames).length;
 $('chartList').disabled=chartBusy||chart==='my'||!Object.keys(chartNames).length;
 $('chartAll').disabled=chartBusy||chart==='my'||!Object.keys(chartNames).length;
 $('chartShuffle').disabled=$('chartAll').disabled;$('searchButton').disabled=chartBusy||!Object.keys(chartNames).length;
 for(const b of $('songList').querySelectorAll('button'))b.disabled=chartBusy||!catalog||!songs[[...$('songList').children].indexOf(b.parentElement)]?.playable;
}
async function loadCharts(){try{chartNames=await api('/api/charts');renderCharts();renderSongs()}catch(e){$('chartStatus').textContent=e.message}}
async function chartAction(action,extra={}){
 if(chartBusy)return;chartBusy=true;
 if(action!=='track')clearList();
 renderCharts();$('chartStatus').textContent=action==='list'||action==='search'?'곡 목록 조회 중…':'멜론 재생/연결 요청 중…';
 try{
  const r=await api('/api/melon',{chart,action,...extra});
  $('chartStatus').textContent=r.name+' · '+r.message;
  if(r.status==='listed'){songs=r.songs;catalog=r.catalog;listName=r.name}
  if(r.status==='requested'&&$('autoEq').checked){
   tab='eq';document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab==='eq'));renderModes();await control({mode:199});
  }
 }catch(e){$('chartStatus').textContent=e.message;if(action==='track'){catalog=''}}
 finally{chartBusy=false;renderCharts();renderSongs()}
}
$('chartOpen').onclick=()=>chartAction('open');
$('chartList').onclick=()=>chartAction('list');
$('chartAll').onclick=()=>chartAction('all');
$('chartShuffle').onclick=()=>chartAction('shuffle');
$('musicSearch').onsubmit=e=>{e.preventDefault();const query=$('query').value.trim();if(query)chartAction('search',{query})};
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
async function poll(){try{state=await api('/api/state');const s=state;for(let x=0;x<10;x++)for(let y=0;y<5;y++){const [r,g,b,w]=s.pixels[x][y],el=$(`p${x}_${y}`),rgb=`rgb(${Math.min(255,r+w)},${Math.min(255,g+w)},${Math.min(255,b+w)})`;el.style.background=rgb;el.style.boxShadow=r+g+b+w?`0 0 10px ${rgb}`:'none'}for(let i=0;i<10;i++)$('band'+i).style.height=(100*s.audio.bands[i])+'%';for(const [id,suffix] of fields){let value=id==='volume'?s.media.volume:s[id];if(value!==undefined&&!busy&&document.activeElement!==$(id)){$(id).value=value;$(id+'Value').textContent=value+suffix}}$('volume').disabled=s.media.volume===undefined;$('track').textContent=s.media.title||'재생곡 정보 없음';$('artist').textContent=s.media.artist||s.media.error||'';$('app').textContent=s.media.app||'';$('playbackState').textContent=s.media.error?'재생 상태 확인 불가':s.media.state==='PLAYING'?'PLAYING · 재생 중':s.media.state||'재생 확인 대기';$('position').textContent=time(s.media.position);$('duration').textContent=time(s.media.duration);$('progress').max=s.media.duration||1;$('progress').value=s.media.position||0;for(const b of document.querySelectorAll('[data-media]'))b.disabled=!!s.media.error||s.media.capabilities?.[b.dataset.media]===false;$('audioStatus').textContent=s.audio.error|| (s.audio.fresh?s.audio.device:'오디오 신호 대기');$('cameraIp').textContent=s.camera_ip;$('cameraStatus').textContent=s.camera.fresh?'영상 수신':'대기';$('cameraMessage').textContent=s.camera.fresh?'':s.camera.error;$('camera').hidden=!s.camera.fresh;$('artnet').textContent=s.artnet_ip+':6454';$('dmxStatus').textContent=!s.dmx_enabled?'SIMULATION':s.dmx_error?'송신 오류':s.output_recent?'UDP 송신 중':'대기';$('activeMode').textContent=s.active_mode+' · '+(modes[s.active_mode]||'');for(const b of $('modes').children)b.classList.toggle('active',+b.dataset.mode===s.mode);if(!busy&&$('message').textContent==='연결 대기')msg('서버 연결 정상')}catch(e){msg('서버 연결: '+e.message)}finally{setTimeout(poll,150)}}
async function cameraPoll(){try{if(state?.camera.fresh){const r=await fetch('/api/camera',{headers:headers()});if(r.ok){const url=URL.createObjectURL(await r.blob());$('camera').src=url;if(cameraUrl)URL.revokeObjectURL(cameraUrl);cameraUrl=url}}}catch(e){}finally{setTimeout(cameraPoll,120)}}
setInterval(()=>$('clock').textContent=new Date().toLocaleString('ko-KR'),1000);loadModes();loadCharts();poll();cameraPoll();
