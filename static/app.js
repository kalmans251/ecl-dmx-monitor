'use strict';
const $=id=>document.getElementById(id);let token=sessionStorage.getItem('eclToken')||'', modes={},tab='show',state=null,cameraUrl='',busy=0;
function headers(){return {'X-Access-Token':token,'Content-Type':'application/json'}}
async function api(path,body){const limit=(path==='/api/media'||path==='/api/queue-command')?35000:6000;try{const r=await fetch(path,{headers:headers(),signal:AbortSignal.timeout(limit),...(body?{method:'POST',body:JSON.stringify(body)}:{})});if(!r.ok){let j=await r.json();throw Error(j.error||r.status)}return r.json()}catch(e){if(e.name==='TimeoutError'||e.name==='AbortError')throw Error('서버 응답 시간 초과 · 연결 확인 후 다시 요청');throw e}}
function msg(s){$('message').textContent=s}
function setToken(){const v=prompt('설정 파일의 access_token (로컬 기본값은 빈 값)',token);if(v!==null){token=v;sessionStorage.setItem('eclToken',v);loadModes()}}
$('token').onclick=setToken;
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
$('full').onclick=()=>{const el=document.querySelector('.video');if(document.fullscreenElement)document.exitFullscreen();else el.requestFullscreen?.()};
function time(s){return Number.isFinite(s)?Math.floor(s/60).toString().padStart(2,'0')+':'+Math.floor(s%60).toString().padStart(2,'0'):'--:--'}
let mediaBusy=false,mediaFeedback=false;
async function mediaCommand(action,value){
 if(mediaBusy||queueBusy)return;mediaBusy=true;mediaFeedback=true;
 $('melonMessage').textContent='멜론 명령 처리 중…';renderMedia(state?.media);
 try{const r=await api('/api/media',value===undefined?{action}:{action,value});$('melonMessage').textContent=(r.message||'명령 수락')+(Number.isFinite(r.elapsed_ms)?' · '+r.elapsed_ms+' ms':'')}
 catch(e){$('melonMessage').textContent=e.message}
 finally{mediaBusy=false;renderMedia(state?.media)}
}
for(const b of document.querySelectorAll('[data-media]'))b.onclick=()=>mediaCommand(b.dataset.media);
let seekDragging=false,seekTrack=null;
const seekEl=$('melonSeek');
function captureSeekTrack(){const m=state?.media;if(!m?.capabilities?.seek)return;seekTrack={title:m.title||'',artist:m.artist||''};seekDragging=true}
seekEl.addEventListener('pointerdown',captureSeekTrack);
seekEl.addEventListener('keydown',e=>{if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End','PageUp','PageDown'].includes(e.key)&&!seekDragging)captureSeekTrack()});
seekEl.oninput=()=>{if(!seekDragging)captureSeekTrack();$('position').textContent=time(+seekEl.value);seekEl.style.setProperty('--seek-fill',(100*(+seekEl.value)/(+seekEl.max||1))+'%')};
seekEl.onchange=()=>{const track=seekTrack;seekDragging=false;seekTrack=null;if(track)mediaCommand('seek',{...track,seconds:+seekEl.value})};
seekEl.addEventListener('pointerup',()=>setTimeout(()=>{seekDragging=false;seekTrack=null},0));
seekEl.addEventListener('pointercancel',()=>{seekDragging=false;seekTrack=null});
seekEl.addEventListener('blur',()=>{seekDragging=false;seekTrack=null});
let queueItems=[],queueFingerprint='',queuePending=false,queueError='재생목록 조회 대기',queueScroll={},queueBusy=false;
const queueArtCache=new Map();
function coverSrc(row){return row?.cover&&/^[A-Za-z0-9+/=]+$/.test(row.cover)&&row.cover.length<30000?'data:image/jpeg;base64,'+row.cover:''}
function currentRow(row,m){const title=m?.title||'',artist=m?.artist||'';if(!title)return false;return row.title===title&&(!artist||row.artist===artist||row.label===title+' '+artist)||row.label===title+' '+artist||row.label===title+' '+artist+' 아티스트 채널'}
function renderQueue(m){
 const list=$('queueList');
 const key=JSON.stringify([queueItems,queueError,m?.title,m?.artist,m?.state,queueBusy,mediaBusy]);
 if(key===queueFingerprint)return;
 queueFingerprint=key;
 const scroll=list.scrollTop;
 list.replaceChildren();
 if(!queueItems.length){const empty=document.createElement('div');empty.className='queue-empty';empty.textContent=queueError||'재생목록에 곡이 없습니다.';list.append(empty)}
 queueItems.forEach((row,i)=>{
  const active=currentRow(row,m);
  const el=document.createElement('div');el.className='queue-row'+(active?' current':'');el.setAttribute('role','listitem');if(active)el.setAttribute('aria-current','true');
  const idx=document.createElement('span');idx.className='queue-index';idx.textContent=i+1;
  const cover=document.createElement('div');cover.className='queue-cover';cover.textContent='♫';const src=coverSrc(row);if(src){const img=document.createElement('img');img.alt='';img.loading='lazy';img.src=src;cover.append(img)}
  const meta=document.createElement('div');meta.style.minWidth='0';const title=document.createElement('div');title.className='queue-title';title.textContent=row.title||row.label;title.title=row.label||row.title;const artist=document.createElement('div');artist.className='queue-artist';artist.textContent=row.artist||'가수 정보 미확인';meta.append(title,artist);
  const indicator=document.createElement('button');indicator.className='queue-now';indicator.textContent=active&&m?.state==='PLAYING'?'▮▮':'▶';indicator.type='button';indicator.title=row.playable?'이 곡 재생':'현재 멜론에서 재생 버튼 미확인';indicator.setAttribute('aria-label',(row.title||row.label)+' 재생');indicator.disabled=!row.playable||queueBusy||mediaBusy;
  const play=()=>{if(!indicator.disabled)queueCommand('queue_play',row.label)};
  indicator.onclick=e=>{e.stopPropagation();play()};el.classList.toggle('playable',!!row.playable);el.onclick=play;
  el.append(idx,cover,meta,indicator);list.append(el);
 });list.scrollTop=scroll;
 const now=queueItems.find(row=>currentRow(row,m)),src=coverSrc(now),img=$('nowArt');
 if(src){if(img.getAttribute('src')!==src)img.src=src;img.hidden=false}else{img.hidden=true;img.removeAttribute('src')}
}
function renderQueueNavigation(){
 $('queuePrev').disabled=queueBusy||mediaBusy||!queueScroll.previous;
 $('queueNext').disabled=queueBusy||mediaBusy||!queueScroll.next;
 $('queuePageInfo').textContent=Number.isFinite(queueScroll.percent)?'목록 위치 '+queueScroll.percent+'%':'멜론에 표시된 목록';
}
function applyQueue(r){
 queueItems=Array.isArray(r.items)?r.items:[];queueScroll=r.scroll||{};$('queueCount').textContent=queueItems.length+'곡'+(r.stale?' · 이전 목록':' 인식');queueError=r.error||'';
 $('queueStatus').textContent=r.error?(r.stale?'이전 정상 목록 표시 · ':'')+r.error:('현재 노출된 목록 · 앨범 이미지 '+(r.cover_count??0)+'개'+(!queueScroll.previous&&!queueScroll.next?' · 더 많은 곡은 멜론 목록 스크롤 후 갱신':'')+(r.timeline_error?' · 시간 미확인':''));
 renderQueueNavigation();renderQueue(state?.media);
}
async function queueCommand(action,value){
 if(queueBusy||mediaBusy)return;queueBusy=true;renderQueueNavigation();renderQueue(state?.media);
 $('melonMessage').textContent=action==='queue_play'?'선택 곡 재생 요청 중…':'멜론 목록 이동 중…';mediaFeedback=true;
 try{const r=await api('/api/queue-command',{action,value});if(r.queue){applyQueue(r.queue);$('queueList').scrollTop=0}$('melonMessage').textContent=r.message||'요청 완료'}
 catch(e){$('melonMessage').textContent=e.message}
 finally{queueBusy=false;renderQueueNavigation();renderQueue(state?.media)}
}
$('queuePrev').onclick=()=>queueCommand('queue_page','previous');
$('queueNext').onclick=()=>queueCommand('queue_page','next');
async function queuePoll(){
 if(queuePending||queueBusy)return;queuePending=true;
 try{const r=await api('/api/queue');if(!queueBusy)applyQueue(r)}
 catch(e){$('queueStatus').textContent=e.message}
 finally{queuePending=false}
}
$('queueRefresh').onclick=async()=>{try{await api('/api/queue-refresh',{});$('queueStatus').textContent='멜론 목록 및 앨범 갱신 요청 · 조회 중';}catch(e){$('queueStatus').textContent=e.message}};
$('playToggle').onclick=()=>mediaCommand(state?.media?.state==='PLAYING'?'pause':'play');
$('eqJump').onclick=()=>$('analysisPanel').scrollIntoView({behavior:'smooth',block:'start'});
$('settingsJump').onclick=()=>setToken();
for(const a of document.querySelectorAll('.sidebar a'))a.onclick=()=>{document.querySelectorAll('.sidebar a').forEach(b=>b.classList.toggle('active',a===b))};
setInterval(queuePoll,3000);queuePoll();
function renderMedia(m){
 if(!m)return;
 renderQueue(m);renderQueueNavigation();
 const playing=m.state==='PLAYING';
 $('playGlyph').hidden=playing;$('pauseGlyph').hidden=!playing;
 $('playToggle').disabled=mediaBusy||queueBusy||!m.connected||m.capabilities?.[playing?'pause':'play']!==true;
 $('playToggle').title=playing?'일시정지':'재생';$('playToggle').setAttribute('aria-label',playing?'일시정지':'재생');
 $('melonStatus').textContent=m.connected?(m.control_ready?'멜론 제어 연결':'멜론 창 인식 · 제어 확인 중'):'미연결';
 $('track').textContent=m.title||'재생곡 정보 없음';$('artist').textContent=m.artist||'';
 $('melonState').textContent=m.connected?({PLAYING:'PLAYING · 재생 중',PAUSED:'PAUSED · 일시정지',STOPPED:'STOPPED · 정지'}[m.state]||m.state||'상태 확인 중'):'세션 대기';
 if(!seekDragging)$('position').textContent=time(m.position);$('duration').textContent=m.duration?time(m.duration):'--:--';
 $('progress').max=m.duration||1;$('progress').value=m.position||0;
 const seek=$('melonSeek'),canSeek=!!(m.connected&&m.capabilities?.seek&&m.duration);
 seek.disabled=mediaBusy||queueBusy||!canSeek;seek.hidden=!canSeek;$('progress').hidden=canSeek;
 if(!seekDragging){seek.max=m.duration||1;seek.value=m.position||0}
 seek.style.setProperty('--seek-fill',(100*(+seek.value)/(+seek.max||1))+'%');
 $('shuffleStatus').textContent='셔플 '+(m.shuffle===true?'ON':m.shuffle===false?'OFF':'상태 미확인');
 $('repeatStatus').textContent='반복 '+({all:'전체',one:'한 곡',off:'OFF'}[m.repeat]||'—');
 $('melonSessions').textContent=(m.backend||'')+' · '+((m.sessions||[]).join(' / ')||'인식된 창 없음');
 $('melonControls').textContent=(m.controls||[]).map(c=>[c.role||c.type,c.name,c.id,c.help,c.invoke?'Invoke':''].filter(Boolean).join(' / ')).join('\n')||'접근성 버튼 정보 없음';
 $('melonCaps').textContent=(m.cache_source?'탐색 '+m.cache_source+' · '+(m.lookup_ms??'—')+' ms · ':'')+'지원 명령: '+(Object.entries(m.capabilities||{}).filter(([k,v])=>v).map(([k])=>k).join(', ')||'없음')+(m.error?' · '+m.error:'');
 if(!mediaBusy&&(!m.connected||!mediaFeedback))$('melonMessage').textContent=m.error||m.metadata_warning||'멜론 연결됨 · 제어 버튼으로 실제 동작을 확인하세요.';
 for(const b of document.querySelectorAll('[data-media]')){
  b.disabled=mediaBusy||queueBusy||!m.connected||m.capabilities?.[b.dataset.media]!==true;
  b.title=b.disabled?'현재 멜론 세션에서 미지원 또는 처리 중':'멜론 Windows 접근성 버튼 호출';
  const a=b.dataset.media;b.classList.toggle('media-active',a==='shuffle_toggle'&&m.shuffle===true||a==='repeat_toggle'&&(m.repeat==='all'||m.repeat==='one')||a==='shuffle_on'&&m.shuffle===true||a==='shuffle_off'&&m.shuffle===false||a==='repeat_all'&&m.repeat==='all'||a==='repeat_one'&&m.repeat==='one'||a==='repeat_off'&&m.repeat==='off');
 }
}
const leadLabel=v=>(v>0?'+':'')+v+' ms';
$('beatLead').oninput=()=>$('beatLeadValue').textContent=leadLabel(Number($('beatLead').value));
$('beatLead').onchange=()=>control({beat_lead_ms:Number($('beatLead').value)});
$('beatPredict').onchange=()=>control({beat_predict:$('beatPredict').checked});
$('beatAutoSync').onchange=()=>control({beat_auto_sync:$('beatAutoSync').checked});
function renderBeat(a){if(!a)return;if(!busy&&document.activeElement!==$('beatAutoSync'))$('beatAutoSync').checked=a.auto_sync!==false;$('beatLead').disabled=a.auto_sync!==false;$('effectiveLead').textContent=a.effective_lead_ms==null?'--':leadLabel(a.effective_lead_ms);$('phaseError').textContent=a.phase_error_ms==null?'--':leadLabel(a.phase_error_ms);if(!busy&&document.activeElement!==$('beatLead')){$('beatLead').value=a.lead_ms??40;$('beatLeadValue').textContent=leadLabel(a.lead_ms??40)}if(!busy&&document.activeElement!==$('beatPredict'))$('beatPredict').checked=a.predict_enabled!==false;$('predictionStatus').textContent=!a.predict_enabled?'검출 후 점등':a.prediction_locked?'예측 동기화':'BPM 안정화 대기';$('aiBpm').textContent=a.bpm??'--';$('aiBeat').textContent=a.beat_in_bar??'--';$('aiBars').textContent=a.fresh?a.bars:'--';const pulse=a.fresh&&a.visual_age_ms!=null&&a.visual_age_ms>=0&&a.visual_age_ms<220;$('aiPulse').textContent=pulse?(a.visual_predicted?'PREDICTED':a.downbeat?'DOWNBEAT':'BEAT'):'BEAT WAIT';$('aiPulse').classList.toggle('beat-active',pulse);$('aiStatus').textContent=a.status+' · '+a.device;$('aiInfer').textContent=a.infer_ms==null?'--':a.infer_ms+' ms';$('aiLag').textContent=a.lag_ms==null?'--':a.lag_ms+' ms';$('aiError').textContent=a.error||(!a.fresh?'AI 입력/박자 대기':'모델 추론 활성');}
async function poll(){try{state=await api('/api/state');const s=state;$('serverBadge').textContent='● ONLINE';$('serverBadge').classList.remove('offline');renderMedia(s.media);renderBeat(s.beat_ai);for(let x=0;x<10;x++)for(let y=0;y<5;y++){const [r,g,b,w]=s.pixels[x][y],el=$(`p${x}_${y}`),rgb=`rgb(${Math.min(255,r+w)},${Math.min(255,g+w)},${Math.min(255,b+w)})`;el.style.background=rgb;el.style.boxShadow=r+g+b+w?`0 0 10px ${rgb}`:'none'}for(let i=0;i<10;i++)$('band'+i).style.height=(100*s.audio.bands[i])+'%';for(const [id,suffix] of fields){let value=id==='volume'?s.media.volume:s[id];if(value!==undefined&&!busy&&document.activeElement!==$(id)){$(id).value=value;$(id+'Value').textContent=value+suffix}}$('volume').disabled=s.media.volume===undefined;$('audioStatus').textContent=s.audio.error|| (s.audio.fresh?s.audio.device:'오디오 신호 대기');$('cameraIp').textContent=s.camera_ip;$('cameraStatus').textContent=s.camera.fresh?'영상 수신':'대기';$('cameraMessage').textContent=s.camera.fresh?'':s.camera.error;$('camera').hidden=!s.camera.fresh;$('artnet').textContent=s.artnet_ip+':6454';$('dmxStatus').textContent=!s.dmx_enabled?'SIMULATION':s.dmx_error?'송신 오류':s.output_recent?'UDP 송신 중':'대기';$('activeMode').textContent=s.active_mode+' · '+(modes[s.active_mode]||'');for(const b of $('modes').children)b.classList.toggle('active',+b.dataset.mode===s.mode);if(!busy&&$('message').textContent==='연결 대기')msg('서버 연결 정상')}catch(e){$('serverBadge').textContent='● OFFLINE';$('serverBadge').classList.add('offline');msg('서버 연결: '+e.message)}finally{setTimeout(poll,150)}}
async function cameraPoll(){try{if(state?.camera.fresh){const r=await fetch('/api/camera',{headers:headers()});if(r.ok){const url=URL.createObjectURL(await r.blob());$('camera').src=url;if(cameraUrl)URL.revokeObjectURL(cameraUrl);cameraUrl=url}}}catch(e){}finally{setTimeout(cameraPoll,120)}}
setInterval(()=>$('clock').textContent=new Date().toLocaleString('ko-KR'),1000);loadModes();poll();cameraPoll();
