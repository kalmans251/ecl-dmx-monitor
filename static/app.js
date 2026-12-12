'use strict';
const $=id=>document.getElementById(id);let token=sessionStorage.getItem('eclToken')||'', modes={},tab='show',state=null,cameraUrl='',busy=0;
function headers(){return {'X-Access-Token':token,'Content-Type':'application/json'}}
async function api(path,body){const limit=path==='/api/music'?(body?.action==='current'?15000:38000):path==='/api/media'?15000:6000;try{const r=await fetch(path,{headers:headers(),signal:AbortSignal.timeout(limit),...(body?{method:'POST',body:JSON.stringify(body)}:{})});if(!r.ok){let j=await r.json();throw Error(j.error||r.status)}return r.json()}catch(e){if(e.name==='TimeoutError'||e.name==='AbortError')throw Error('서버 응답 시간 초과 · 실제 재생 상태 확인 후 다시 요청');throw e}}
function msg(s){$('message').textContent=s}
function setToken(){const v=prompt('설정 파일의 access_token (로컬 기본값은 빈 값)',token);if(v!==null){token=v;sessionStorage.setItem('eclToken',v);loadModes();loadCharts()}}
$('token').onclick=setToken;
let chart='charts',chartBusy=false,chartNames={},songs=[],catalog='',listName='곡 목록',playlist=false;
try{chart=localStorage.getItem('eclYtChart')||'charts';$('autoEq').checked=localStorage.getItem('eclAutoEq')==='1'}catch(e){}
$('autoEq').onchange=()=>{try{localStorage.setItem('eclAutoEq',$('autoEq').checked?'1':'0')}catch(e){}};
function clearList(){songs=[];catalog='';playlist=false;listName='곡 목록';renderSongs()}
function renderSongs(){
 const box=$('songList');box.replaceChildren();$('listTitle').textContent=listName;$('listCount').textContent=songs.length+'개';
 if(!songs.length){const el=document.createElement('div');el.className='muted';el.textContent='인기차트에서 재생목록을 선택하거나 곡을 검색하세요.';box.append(el);return}
 for(const [i,s] of songs.entries()){
  const row=document.createElement('div');row.className='song-row';row.setAttribute('role','listitem');
  const rank=document.createElement('span');rank.className='song-rank';rank.textContent=i+1;
  const cover=document.createElement('span');cover.className='song-cover';cover.textContent='♫';
  if(s.cover){const img=document.createElement('img');img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.src=s.cover;img.onerror=()=>img.remove();cover.append(img)}
  const info=document.createElement('div');info.className='song-info';const title=document.createElement('strong');title.textContent=s.title;const artist=document.createElement('small');artist.textContent=(s.kind==='playlist'?'재생목록 · ':'')+s.artist;info.append(title,artist);
  const b=document.createElement('button');b.textContent=s.kind==='playlist'?'열기':'▶';b.title=s.title+(s.kind==='playlist'?' 열기':' 재생 요청');b.disabled=chartBusy||!catalog||!s.playable;b.onclick=()=>chartAction('track',{song_id:s.song_id,catalog});
  row.append(rank,cover,info,b);box.append(row)
 }
}
function renderCharts(){
 const box=$('charts');box.replaceChildren();if(!(chart in chartNames))chart='charts';
 for(const [key,name] of Object.entries(chartNames)){
  const b=document.createElement('button');b.textContent=name;b.classList.toggle('active',key===chart);b.disabled=chartBusy;
  b.onclick=()=>{chart=key;try{localStorage.setItem('eclYtChart',chart)}catch(e){}clearList();chartAction('list')};box.append(b)
 }
 const disabled=chartBusy||!Object.keys(chartNames).length;
 $('currentPlayer').disabled=disabled;$('chartList').disabled=disabled;$('chartAll').disabled=disabled||!playlist;$('chartShuffle').disabled=$('chartAll').disabled;$('searchButton').disabled=disabled;$('playlistButton').disabled=disabled;
 renderSongs()
}
async function loadCharts(){try{chartNames=await api('/api/charts');renderCharts()}catch(e){$('chartStatus').textContent=e.message}}
async function chartAction(action,extra={}){
 if(chartBusy)return;chartBusy=true;
 if(['open','list','search','playlist'].includes(action))clearList();
 renderCharts();$('chartStatus').textContent=['list','search','playlist'].includes(action)?'목록 조회 중…':'YouTube Music 요청 중…';
 try{
  const r=await api('/api/music',{chart,action,...extra});$('chartStatus').textContent=r.name+' · '+r.message;
  if(r.status==='listed'){songs=r.songs;catalog=r.catalog;listName=r.name;playlist=r.playlist}
  if(r.status==='requested'&&$('autoEq').checked){
   const m=Number($('autoShow').value);tab=m===299?'ai':'eq';document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));renderModes();if(state?.mode!==m)await control({mode:m});
  }
 }catch(e){$('chartStatus').textContent=e.message;if(action==='track'&&e.message.includes('목록'))catalog=''}
 finally{chartBusy=false;renderCharts()}
}
$('currentPlayer').onclick=()=>chartAction('current');
$('chartList').onclick=()=>chartAction('list');
$('chartAll').onclick=()=>chartAction('all');
$('chartShuffle').onclick=()=>chartAction('shuffle');
$('musicSearch').onsubmit=e=>{e.preventDefault();const query=$('query').value.trim();if(query)chartAction('search',{query})};
$('playlistForm').onsubmit=e=>{e.preventDefault();const url=$('playlistUrl').value.trim();if(url)chartAction('playlist',{url})};
$('savePreset').onclick=()=>{if(!state)return;try{localStorage.setItem('eclLightPreset',JSON.stringify({mode:state.mode,speed:state.speed,brightness:state.brightness,gain:state.gain,beat_lead_ms:state.beat_ai?.lead_ms??40,beat_predict:state.beat_ai?.predict_enabled??true,beat_auto_sync:state.beat_ai?.auto_sync??true}));msg('조명 설정 저장 완료')}catch(e){msg(e.message)}};
$('loadPreset').onclick=()=>{try{const p=JSON.parse(localStorage.getItem('eclLightPreset')||'null');if(!p)return msg('저장된 설정 없음');control(p)}catch(e){msg(e.message)}};

for(let x=9;x>=0;x--){const strip=document.createElement('div');strip.className='strip';for(let y=4;y>=0;y--){const el=document.createElement('div');el.className='pixel';el.id=`p${x}_${y}`;strip.append(el)}$('pixels').append(strip)}
for(let i=0;i<10;i++){const el=document.createElement('div');el.className='bar';el.id='band'+i;el.style.height='0%';$('spectrum').append(el)}
function renderModes(){const box=$('modes');box.replaceChildren();for(const [key,name] of Object.entries(modes)){const n=+key;if(!n||(tab==='show'?n>=100:tab==='eq'?(n<100||n>=200):n<200))continue;let b=document.createElement('button');b.textContent=`${n===99||n===199||n===299?'AUTO':n} · ${name}`;b.dataset.mode=n;b.classList.toggle('active',state?.mode===n);b.onclick=()=>control({mode:n});box.append(b)}}
async function loadModes(){try{modes=await api('/api/modes');renderModes()}catch(e){msg(e.message)}}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>{tab=b.dataset.tab;document.querySelectorAll('[data-tab]').forEach(x=>x.classList.toggle('active',x===b));renderModes()};
async function control(p){busy++;try{await api('/api/control',p);msg('설정 적용 요청 완료')}catch(e){msg(e.message)}finally{busy--}}
$('off').onclick=()=>control({mode:0});
const fields=[['brightness','%'],['speed','×'],['gain','×'],['volume','%']];
for(const [id,suffix] of fields){const el=$(id);el.oninput=()=>$(id+'Value').textContent=el.value+suffix;el.onchange=async()=>{if(id==='volume'){busy++;try{await api('/api/volume',{value:+el.value});msg('PC 출력 볼륨 설정')}catch(e){msg(e.message)}finally{busy--}}else control({[id]:+el.value})}}
let mediaBusy=false;
for(const b of document.querySelectorAll('[data-media]'))b.onclick=async()=>{if(mediaBusy)return;mediaBusy=true;try{const r=await api('/api/media',{action:b.dataset.media});msg(r.message||'플레이어 명령 요청 완료')}catch(e){msg(e.message)}finally{mediaBusy=false}};
$('full').onclick=()=>{const el=document.querySelector('.video');if(document.fullscreenElement)document.exitFullscreen();else el.requestFullscreen?.()};
function time(s){return Number.isFinite(s)?Math.floor(s/60).toString().padStart(2,'0')+':'+Math.floor(s%60).toString().padStart(2,'0'):'--:--'}
const leadLabel=v=>(v>0?'+':'')+v+' ms';
$('beatLead').oninput=()=>$('beatLeadValue').textContent=leadLabel(Number($('beatLead').value));
$('beatLead').onchange=()=>control({beat_lead_ms:Number($('beatLead').value)});
$('beatPredict').onchange=()=>control({beat_predict:$('beatPredict').checked});
$('beatAutoSync').onchange=()=>control({beat_auto_sync:$('beatAutoSync').checked});
function renderBeat(a){if(!a)return;if(!busy&&document.activeElement!==$('beatAutoSync'))$('beatAutoSync').checked=a.auto_sync!==false;$('beatLead').disabled=a.auto_sync!==false;$('effectiveLead').textContent=a.effective_lead_ms==null?'--':leadLabel(a.effective_lead_ms);$('phaseError').textContent=a.phase_error_ms==null?'--':leadLabel(a.phase_error_ms);if(!busy&&document.activeElement!==$('beatLead')){$('beatLead').value=a.lead_ms??40;$('beatLeadValue').textContent=leadLabel(a.lead_ms??40)}if(!busy&&document.activeElement!==$('beatPredict'))$('beatPredict').checked=a.predict_enabled!==false;$('predictionStatus').textContent=!a.predict_enabled?'검출 후 점등':a.prediction_locked?'예측 동기화':'BPM 안정화 대기';$('aiBpm').textContent=a.bpm??'--';$('aiBeat').textContent=a.beat_in_bar??'--';$('aiBars').textContent=a.fresh?a.bars:'--';const pulse=a.fresh&&a.visual_age_ms!=null&&a.visual_age_ms>=0&&a.visual_age_ms<220;$('aiPulse').textContent=pulse?(a.visual_predicted?'PREDICTED':a.downbeat?'DOWNBEAT':'BEAT'):'BEAT WAIT';$('aiPulse').classList.toggle('beat-active',pulse);$('aiStatus').textContent=a.status+' · '+a.device;$('aiInfer').textContent=a.infer_ms==null?'--':a.infer_ms+' ms';$('aiLag').textContent=a.lag_ms==null?'--':a.lag_ms+' ms';$('aiError').textContent=a.error||(!a.fresh?'AI 입력/박자 대기':'모델 추론 활성');}
async function poll(){try{state=await api('/api/state');const s=state;const req=s.media.request;$('bridgeDetail').textContent='확장 '+(s.media.extension_version||'버전 미확인')+' · '+(req?.stage==='queued'?'명령 전달 대기 '+req.remaining_s+'초':req?.stage==='executing'?'Chrome 실행 중 '+req.remaining_s+'초':s.media.bridge_connected?'명령 대기':'연결 확인 필요');$('bridgeStatus').textContent=s.media.bridge_connected?(s.media.tab_ready?'Chrome 음악 탭 연결됨':'확장 연결 · 음악 탭 대기'):'확장 연결 대기';renderBeat(s.beat_ai);for(let x=0;x<10;x++)for(let y=0;y<5;y++){const [r,g,b,w]=s.pixels[x][y],el=$(`p${x}_${y}`),rgb=`rgb(${Math.min(255,r+w)},${Math.min(255,g+w)},${Math.min(255,b+w)})`;el.style.background=rgb;el.style.boxShadow=r+g+b+w?`0 0 10px ${rgb}`:'none'}for(let i=0;i<10;i++)$('band'+i).style.height=(100*s.audio.bands[i])+'%';for(const [id,suffix] of fields){let value=id==='volume'?s.media.volume:s[id];if(value!==undefined&&!busy&&document.activeElement!==$(id)){$(id).value=value;$(id+'Value').textContent=value+suffix}}$('volume').disabled=s.media.volume===undefined;$('playerTarget').textContent=s.media.tab_ready?'제어 대상: '+(s.media.playlist_title||(s.media.page_type==='playlist'?'현재 재생목록':s.media.page_type==='watch'?'현재 곡 재생 페이지':'YouTube Music')):'연결된 재생 탭 확인 대기';$('track').textContent=s.media.title||'재생곡 정보 없음';$('artist').textContent=s.media.artist||s.media.error||'';$('app').textContent=s.media.app||'';$('playbackState').textContent=s.media.error?'재생 상태 확인 불가':s.media.state==='PLAYING'?'PLAYING · 재생 중':s.media.state||'재생 확인 대기';$('position').textContent=time(s.media.position);$('duration').textContent=time(s.media.duration);$('progress').max=s.media.duration||1;$('progress').value=s.media.position||0;$('shuffleStatus').textContent='셔플 '+(s.media.shuffle===true?'ON':s.media.shuffle===false?'OFF':'—');$('repeatStatus').textContent='반복 '+({all:'전체',one:'한 곡',off:'OFF'}[s.media.repeat]||'—');for(const b of document.querySelectorAll('[data-media]')){const active={shuffle_toggle:s.media.shuffle===true,shuffle_on:s.media.shuffle===true,shuffle_off:s.media.shuffle===false,repeat_toggle:s.media.repeat==='all'||s.media.repeat==='one',repeat_all:s.media.repeat==='all',repeat_one:s.media.repeat==='one',repeat_off:s.media.repeat==='off'}[b.dataset.media];b.classList.toggle('media-active',!!active);b.disabled=mediaBusy||!s.media.bridge_connected||!s.media.tab_ready||s.media.capabilities?.[b.dataset.media]!==true;b.title=b.disabled?(s.media.error||'현재 음악 탭/대기열에서 이 기능을 사용할 수 없습니다'):'음악 제어'}$('audioStatus').textContent=s.audio.error|| (s.audio.fresh?s.audio.device:'오디오 신호 대기');$('cameraIp').textContent=s.camera_ip;$('cameraStatus').textContent=s.camera.fresh?'영상 수신':'대기';$('cameraMessage').textContent=s.camera.fresh?'':s.camera.error;$('camera').hidden=!s.camera.fresh;$('artnet').textContent=s.artnet_ip+':6454';$('dmxStatus').textContent=!s.dmx_enabled?'SIMULATION':s.dmx_error?'송신 오류':s.output_recent?'UDP 송신 중':'대기';$('activeMode').textContent=s.active_mode+' · '+(modes[s.active_mode]||'');for(const b of $('modes').children)b.classList.toggle('active',+b.dataset.mode===s.mode);if(!busy&&$('message').textContent==='연결 대기')msg('서버 연결 정상')}catch(e){msg('서버 연결: '+e.message)}finally{setTimeout(poll,150)}}
async function cameraPoll(){try{if(state?.camera.fresh){const r=await fetch('/api/camera',{headers:headers()});if(r.ok){const url=URL.createObjectURL(await r.blob());$('camera').src=url;if(cameraUrl)URL.revokeObjectURL(cameraUrl);cameraUrl=url}}}catch(e){}finally{setTimeout(cameraPoll,120)}}
setInterval(()=>$('clock').textContent=new Date().toLocaleString('ko-KR'),1000);loadModes();loadCharts();poll();cameraPoll();
