'use strict';
const $=id=>document.getElementById(id);
let token=sessionStorage.getItem('eclToken')||'',modes={},state=null,cameraUrl='',busy=0,opBusy=0;
function headers(){return {'X-Access-Token':token,'Content-Type':'application/json'}}
async function api(path,body){const r=await fetch(path,{headers:headers(),signal:AbortSignal.timeout(6000),...(body?{method:'POST',body:JSON.stringify(body)}:{})});if(!r.ok){if(path==='/api/speaker'&&r.status===404)throw Error(spMissing);let j=await r.json();throw Error(j.error||r.status)}return r.json()}
function msg(s){$('message').textContent=s}
function setToken(){const v=prompt('설정 파일 access_token (로컬 기본값 빈 값)',token);if(v!==null){token=v;sessionStorage.setItem('eclToken',v);loadModes();liveConnect()}}
$('token').onclick=setToken;
$('settingsJump').onclick=()=>{document.querySelector('.advanced').open=true;$('analysisPanel').scrollIntoView({behavior:'smooth'})};
$('screenFull').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen?.();
$('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.querySelector('.video').requestFullscreen?.();
for(const a of document.querySelectorAll('.sidebar a'))a.onclick=()=>document.querySelectorAll('.sidebar a').forEach(b=>b.classList.toggle('active',a===b));
$('savePreset').onclick=()=>{if(!state)return;try{localStorage.setItem('eclLightPreset',JSON.stringify({mode:state.mode,speed:state.speed,brightness:state.brightness,gain:state.gain,beat_lead_ms:state.beat_ai?.lead_ms??40,beat_predict:state.beat_ai?.predict_enabled??true,beat_auto_sync:state.beat_ai?.auto_sync??true}));msg('조명 설정 저장 완료')}catch(e){msg(e.message)}};
$('loadPreset').onclick=()=>{try{const p=JSON.parse(localStorage.getItem('eclLightPreset')||'null');if(!p)return msg('저장된 설정 없음');control(p)}catch(e){msg(e.message)}};
const lineAddr=[89,129,9,169,49,149,29,69,109,189];
const pixelEls=Array.from({length:10},()=>Array(5));
for(let x=9;x>=0;x--){
 const strip=document.createElement('div');strip.className='strip';
 const lamps=document.createElement('div');lamps.className='lamps';
 for(let y=4;y>=0;y--){
  const el=document.createElement('div');el.className='pixel';el.id='p'+x+'_'+y;
  el.dataset.address=lineAddr[x]+y*4;el.title='DMX '+el.dataset.address+' · RGBW 0,0,0,0';lamps.append(el);pixelEls[x][y]=el;
 }
 const label=document.createElement('small');label.className='fixture-label';label.textContent=String(x+1).padStart(2,'0');
 strip.append(lamps,label);$('pixels').append(strip);
}
const canvas=$('spectrum'),ctx=canvas.getContext('2d');
let fftValues=Array(128).fill(0),fftWidth=0,fftHeight=0,fftGradient=null;
function sizeFFT(){
 const r=canvas.getBoundingClientRect(),dpr=Math.max(1,window.devicePixelRatio||1);
 const w=Math.max(1,Math.round(r.width*dpr)),h=Math.max(1,Math.round(r.height*dpr));
 if(w===fftWidth&&h===fftHeight)return;
 canvas.width=fftWidth=w;canvas.height=fftHeight=h;
 fftGradient=ctx.createLinearGradient(0,h,0,0);fftGradient.addColorStop(0,'#16b96e');fftGradient.addColorStop(.65,'#55f43f');fftGradient.addColorStop(1,'#c5ff79');drawFFT();
}
function drawFFT(){
 if(!fftWidth||!fftHeight)return;
 const w=fftWidth,h=fftHeight;ctx.clearRect(0,0,w,h);
 ctx.strokeStyle='#27343c77';ctx.lineWidth=1;
 for(let i=1;i<5;i++){const y=h*i/5;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke()}
 const step=w/128,bar=Math.max(.55,step-Math.min(1.2,step*.22));ctx.fillStyle=fftGradient||'#55f43f';
 for(let i=0;i<128;i++){const v=Math.max(0,Math.min(1,Number(fftValues[i])||0)),bh=v*h;if(bh>0)ctx.fillRect(i*step,h-bh,bar,bh)}
}
new ResizeObserver(sizeFFT).observe(canvas);sizeFFT();
let liveController=null,liveGeneration=0,latestFrame=null,drawPending=false,lastLiveAt=0,received=0,rateSince=performance.now();
function renderPulse(a){
 const pulse=a?.fresh&&a.visual_age_ms!=null&&a.visual_age_ms>=0&&a.visual_age_ms<220;
 $('aiPulse').textContent=pulse?(a.visual_predicted?'PREDICTED':a.downbeat?'DOWNBEAT':'BEAT'):'BEAT WAIT';
 $('aiPulse').classList.toggle('beat-active',!!pulse);
}
function renderLive(){
 drawPending=false;const f=latestFrame;if(!f)return;
 for(let x=0;x<10;x++)for(let y=0;y<5;y++){
  const p=f.pixels[x][y],el=pixelEls[x][y],key=p.join(',');
  if(el.dataset.rgbw===key)continue;
  el.dataset.rgbw=key;const [r,g,b,w]=p;
  // Add white channel for a screen approximation; actual fixture optics differ.
  const rgb='rgb('+Math.min(255,r+w)+','+Math.min(255,g+w)+','+Math.min(255,b+w)+')';
  el.style.setProperty('--lamp-color',rgb);el.classList.toggle('lit',r+g+b+w>0);
  el.title='DMX '+el.dataset.address+' · RGBW '+key;
 }
 fftValues=f.fft?.bands128||Array(128).fill(0);drawFFT();
 const rate=f.fft?.sample_rate||0,level=Math.round(100*(f.fft?.level||0));
 $('fftRate').textContent='128 BAND'+(rate?' · '+(rate/1000).toFixed(1)+' kHz':'');
 $('audioLevel').textContent=level+'%';$('levelMeter').value=level;
 renderPulse(f.beat);renderBass(f.bass,f.bass_extra);
 $('liveStatus').textContent=f.simulated?'시뮬레이션 프레임':f.send_error?'DMX 송신 오류 · 계산 프레임':'실제 DMX 송신 프레임';
}
function acceptLive(f){
 if(!Array.isArray(f.pixels)||f.pixels.length!==10)return;
 latestFrame=f;lastLiveAt=performance.now();received++;
 if(!drawPending){drawPending=true;requestAnimationFrame(renderLive)}
}
async function liveConnect(){
 const gen=++liveGeneration;
 liveController?.abort();const controller=new AbortController();liveController=controller;
 let reader=null;
 try{
  const r=await fetch('/api/live',{headers:headers(),signal:controller.signal,cache:'no-store'});
  if(!r.ok||!r.body)throw Error('실시간 프레임 연결 '+r.status);
  reader=r.body.getReader();const decoder=new TextDecoder();let buffer='';
  while(gen===liveGeneration){
   const {done,value}=await reader.read();if(done)break;
   buffer+=decoder.decode(value,{stream:true});
   const lines=buffer.split('\n');buffer=lines.pop();
   if(buffer.length>65536)throw Error('실시간 데이터 형식 오류');
   // Drop old frames in the same chunk instead of replaying a backlog.
   let last=null;
   for(const line of lines)if(line.trim())last=JSON.parse(line);
   if(last)acceptLive(last);
  }
 }catch(e){if(gen===liveGeneration)$('liveStatus').textContent='실시간 프레임 재연결 중'}
 finally{try{await reader?.cancel()}catch(e){}if(gen===liveGeneration)setTimeout(()=>{if(gen===liveGeneration)liveConnect()},700)}
}
setInterval(()=>{
 const now=performance.now(),elapsed=(now-rateSince)/1000;
 $('liveRate').textContent=lastLiveAt&&now-lastLiveAt<1500?(received/Math.max(.1,elapsed)).toFixed(1)+' FPS':'연결 대기';
 received=0;rateSince=now;
 if(!lastLiveAt||now-lastLiveAt>1500){
  $('liveStatus').textContent='실시간 프레임 수신 대기';$('pixels').classList.add('stale');fftValues=Array(128).fill(0);drawFFT();renderPulse(null);renderBass(null,false);
 }else $('pixels').classList.remove('stale');
},1000);

async function loadModes(){try{modes=await api('/api/modes');const el=$('modeSelect');el.replaceChildren();for(const [label,filter] of [['일반 조명',n=>n<100],['FFT 음악',n=>n>=100&&n<200],['AI 박자',n=>n>=200]]){const g=document.createElement('optgroup');g.label=label;for(const [key,name] of Object.entries(modes)){if(!filter(+key))continue;const o=document.createElement('option');o.value=key;o.textContent=key+' · '+name;g.append(o)}el.append(g)}if(state)el.value=state.mode}catch(e){msg(e.message)}}
async function control(p){busy++;try{await api('/api/control',p);msg('조명 설정 적용')}catch(e){msg(e.message)}finally{busy--}}
$('modeSelect').onchange=()=>control({mode:+$('modeSelect').value});
$('bassOriginal').onclick=()=>control({mode:207});$('bassCompare').onclick=()=>control({mode:211});
$('bassSensitivity').oninput=()=>$('bassSensitivityValue').textContent=(+$('bassSensitivity').value).toFixed(1)+'×';
$('bassSensitivity').onchange=()=>control({bass_sensitivity:+$('bassSensitivity').value});
function renderBass(b,extra){$('bassHits').textContent='저음 타격 '+(b?.count||0)+'회';$('bassRms').textContent=b?.fresh?'RMS '+b.rms.toFixed(4):'RMS —';status('bassState',extra?'HALF BEAT':b?.fresh&&b.age_ms!=null&&b.age_ms<100?'BASS HIT':b?.fresh?'LISTENING':'대기',!!extra);$('bassError').textContent=b?.error||'강한 반박자만 추가 점등 · 전체 AI 입력 유지'}
$('outputSwitch').onchange=()=>control({output_enabled:$('outputSwitch').checked});
$('off').onclick=()=>control({mode:0});
const fields=[['brightness','%'],['speed','×'],['gain','×']];
for(const [id,suffix] of fields){const el=$(id);el.oninput=()=>$(id+'Value').textContent=el.value+suffix;el.onchange=()=>control({[id]:+el.value})}
// Coalesce slider events so the PC and PoE volume follow the drag without
// concurrent writes or stale polling values overwriting the user's input.
let volumeSending=false,volumeDragging=false,pendingVolume=null;
$('volume').onpointerdown=()=>{volumeDragging=true};
window.addEventListener('pointerup',()=>{volumeDragging=false});
window.addEventListener('pointercancel',()=>{volumeDragging=false});
$('volume').oninput=()=>{pendingVolume=+$('volume').value;$('volumeValue').textContent=pendingVolume+'%';flushVolume()};
async function flushVolume(){
 if(volumeSending)return;
 volumeSending=true;
 try{
   while(pendingVolume!==null){
     const value=pendingVolume;pendingVolume=null;
     await api('/api/volume',{value});
   }
   msg('PC / PoE 스피커 음량 설정');
 }catch(e){pendingVolume=null;msg(e.message)}
 finally{volumeSending=false}
}
const opFields={autoEnabled:'auto',sleepEnabled:'sleep_enabled',muteSleep:'mute_sleep',blackoutSleep:'blackout_sleep',wakeDelay:'wake_delay',sleepDelay:'sleep_delay',fadeOut:'fade_out',fadeIn:'fade_in'};
async function operation(p){opBusy++;try{await api('/api/operation',p);msg('운전 설정 적용')}catch(e){msg(e.message)}finally{opBusy--}}
for(const [id,key] of Object.entries(opFields))$(id).onchange=()=>operation({[key]:$(id).type==='checkbox'?$(id).checked:+$(id).value});
let scheduleDirty=false,scheduleSaving=false;
for(const id of ['scheduleEnabled','scheduleStart','scheduleEnd'])$(id).oninput=()=>{scheduleDirty=true;$('scheduleError').textContent='변경사항 저장 필요'};
$('scheduleSave').onclick=async()=>{
 const p={schedule_enabled:$('scheduleEnabled').checked,schedule_start:$('scheduleStart').value,schedule_end:$('scheduleEnd').value};
 if(!p.schedule_start||!p.schedule_end||p.schedule_start===p.schedule_end){$('scheduleError').textContent='서로 다른 시작/종료 시간을 설정하세요.';return}
 scheduleSaving=true;$('scheduleSave').disabled=true;
 try{await api('/api/operation',p);scheduleDirty=false;$('scheduleError').textContent='저장 완료';msg('운용 시간 예약 저장')}
 catch(e){$('scheduleError').textContent=e.message}
 finally{scheduleSaving=false;$('scheduleSave').disabled=false}
};
function renderSchedule(o){
 if(!scheduleDirty&&!scheduleSaving){
  if(document.activeElement!==$('scheduleStart'))$('scheduleStart').value=o.schedule_start;
  if(document.activeElement!==$('scheduleEnd'))$('scheduleEnd').value=o.schedule_end;
  if(document.activeElement!==$('scheduleEnabled'))$('scheduleEnabled').checked=o.schedule_enabled;
 }
 $('scheduleStatus').textContent=!o.schedule_enabled?'예약 OFF':o.schedule_allowed?'● 운용 가능':'● 시간 외 정지';
 $('scheduleStatus').classList.toggle('good',o.schedule_enabled&&o.schedule_allowed);
 $('scheduleInfo').textContent='서버 PC '+(o.schedule_now||'—')+(o.schedule_enabled?' · '+o.schedule_start+'~'+o.schedule_end+(o.schedule_overnight?' (익일)':''):'');
 $('scheduleNext').textContent=o.schedule_next?'다음 '+o.schedule_next_action+' '+o.schedule_next:'다음 전환 —';
 $('manualActive').disabled=o.schedule_enabled&&!o.schedule_allowed;
}
$('manualActive').onclick=()=>operation({manual:'active'});
$('manualSleep').onclick=()=>operation({manual:'sleep'});
function status(id,value,good=false){const el=$(id);el.textContent=value;el.classList.toggle('good',good)}
function renderOperation(s){
 const o=s.operation,d=s.detection,c=s.camera,a=s.output;
 renderSchedule(o);
 const people=d.fresh?(d.count>0?d.count+'명 감지':'사람 미감지'):'감지 대기 / 오류';
 status('personBadge',people,d.fresh&&d.count>0);status('opPerson',people,d.fresh&&d.count>0);
 $('personMethod').textContent=d.error||d.method+(d.infer_ms!=null?' · '+d.infer_ms+' ms':'')+(d.warning?' · '+d.warning:'');
 $('personFps').textContent=d.fresh&&d.fps!=null?'검출 '+d.fps+' FPS':'검출 FPS —';
 $('personCount').textContent=d.fresh?d.count:'—';$('personTotal').textContent=d.total_count??0;$('personDevice').textContent='연산 '+(d.device||'—')+' · '+(d.provider||'대기');
 status('opDetector',d.fresh?'온라인':'대기 / 오류',d.fresh);
 const badge=$('operationBadge');badge.textContent=a.player?.phase==='resuming'?'● RESUMING':a.player?.phase==='pausing'?'● PAUSING':a.phase==='fading_out'?'● FADING OUT':a.phase==='fading_in'?'● FADING IN':o.mode==='SCHEDULE OFF'?'● SCHEDULE OFF':o.sleeping?'● SLEEP MODE':o.auto?'● ACTIVE MODE':'● MANUAL MODE';badge.classList.toggle('sleep',o.sleeping);
 $('operationReason').textContent=o.reason;$('countdown').textContent=o.remaining==null?'':o.remaining+'초';
 $('outputError').textContent=a.error||'';
 const guard=a.guard||{};
 $('guardStatus').textContent=guard.enabled===false?'세션 보호 OFF':guard.error?'오디오 보호 오류 · '+guard.error:guard.requested?(guard.ready?'세션 보호 · '+guard.muted_sessions+'/'+guard.sessions+' 음소거'+(guard.sessions===0?' (멜론 세션 대기)':''):'세션 보호 확인 중'):guard.owned?'세션 복원 대기':'세션 보호 대기';
 if(a.device_warning)$('guardStatus').textContent+=' · '+a.device_warning;
 if(a.transition&&a.transition!=='MANUAL'&&a.transition!=='ACTIVE'&&a.transition!=='SCHEDULE OFF'&&a.transition!=='SLEEP')badge.textContent='● '+a.transition;
 const p=a.player||{}; $('playerStatus').textContent='멜론 · '+({pausing:'일시정지 확인 중',resuming:'재생 확인 중',paused:'일시정지 확인',playing:'재생 확인',error:'제어 실패',idle:'전환 대기'}[p.phase]||'대기')+(p.message?' · '+p.message:'')+(p.cache?' · 캐시 '+({ready:'준비',warming:'탐색 중',waiting:'대기'}[p.cache]||p.cache):'')+(p.elapsed_ms!=null?' · '+p.elapsed_ms+' ms':'')+(p.actual?' · 상태 '+p.actual:'')+(p.retry_seconds!=null?' · '+p.retry_seconds+'초 후 재확인':'')+(p.resume_hold?' · 재개 확인까지 음소거 유지':'')+(p.warm_error?' · '+p.warm_error:'');
 const lit=s.dmx_enabled&&!s.sleep_blackout&&s.output_enabled&&s.mode!==0&&!s.dmx_error&&s.output_recent;
 const fadeLabel=s.led_fade_phase==='fading_out'?'감소':s.led_fade_phase==='fading_in'?'증가':'';
 status('opDmx',!s.dmx_enabled?'SIMULATION':s.dmx_error?'송신 오류':fadeLabel&&lit?fadeLabel+' '+s.led_fade_percent+'%':lit?'활성':'소등 / 대기',lit);
 $('ledFadeBrightness').textContent=s.effective_brightness==null?'—':s.effective_brightness+'% / 설정 '+s.brightness+'%';
 status('dmxOutput',lit?(fadeLabel||'활성'):s.sleep_blackout?'슬립 소등':!s.output_enabled||s.mode===0?'소등':'대기',lit);
 status('opCamera',c.fresh?'온라인':'대기',c.fresh);
 status('opAi',s.beat_ai?.fresh?'추적 중':'대기',!!s.beat_ai?.fresh);
 status('opAudio',a.phase==='fading_out'?'감소 '+(a.volume??'—')+'%':a.phase==='fading_in'?'증가 '+(a.volume??'—')+'%':a.muted===true?'음소거':a.muted===false?'음소거 해제':'미확인',a.muted===false);
 if(!opBusy){for(const [id,key] of Object.entries(opFields)){const el=$(id);if(document.activeElement===el)continue;if(el.type==='checkbox')el.checked=!!o[key];else{if(![...el.options].some(x=>+x.value===o[key]))el.add(new Option(o[key],o[key]));el.value=o[key]}}}
}
const leadLabel=v=>(v>0?'+':'')+v+' ms';
$('beatLead').oninput=()=>$('beatLeadValue').textContent=leadLabel(Number($('beatLead').value));
$('beatLead').onchange=()=>control({beat_lead_ms:Number($('beatLead').value)});
$('beatPredict').onchange=()=>control({beat_predict:$('beatPredict').checked});
$('beatAutoSync').onchange=()=>control({beat_auto_sync:$('beatAutoSync').checked});
function renderBeat(a){if(!a)return;if(!busy&&document.activeElement!==$('beatAutoSync'))$('beatAutoSync').checked=a.auto_sync!==false;$('beatLead').disabled=a.auto_sync!==false;$('effectiveLead').textContent=a.effective_lead_ms==null?'--':leadLabel(a.effective_lead_ms);$('phaseError').textContent=a.phase_error_ms==null?'--':leadLabel(a.phase_error_ms);if(!busy&&document.activeElement!==$('beatLead')){$('beatLead').value=a.lead_ms??40;$('beatLeadValue').textContent=leadLabel(a.lead_ms??40)}if(!busy&&document.activeElement!==$('beatPredict'))$('beatPredict').checked=a.predict_enabled!==false;$('predictionStatus').textContent=!a.predict_enabled?'검출 후 점등':a.prediction_locked?'예측 동기화':'BPM 안정화 대기';$('aiBpm').textContent=a.bpm??'--';$('aiBeat').textContent=a.beat_in_bar??'--';$('aiBars').textContent=a.fresh?a.bars:'--';$('aiStatus').textContent=a.status+' · '+a.device;$('aiInfer').textContent=a.infer_ms==null?'--':a.infer_ms+' ms';$('aiLag').textContent=a.lag_ms==null?'--':a.lag_ms+' ms';$('aiError').textContent=a.error||(!a.fresh?'AI 입력/박자 대기':'모델 추론 활성');}

const spMissing='스피커 API를 찾을 수 없습니다. 최신 프로젝트 폴더에서 기존 server.py를 종료 후 다시 실행하고 새로고침하세요.';
let spBusy=false,spWorkerError='';
$('spOpen').onclick=()=>$('spPanel').showModal();
$('spClose').onclick=()=>$('spPanel').close();
async function sendSpeaker(action){
 if(spBusy&&action!=='stop')return;
 spBusy=true;
 const payload={action,level:+$('spLevel').value,gain:+$('spGain').value};
 try{await api('/api/speaker',payload);$('spError').textContent='';}
 catch(e){msg(e.message);$('spError').textContent=e.message}
 finally{spBusy=false}
}
$('spLive').onclick=()=>sendSpeaker('live');
$('spTest').onclick=()=>sendSpeaker('test');
$('spStop').onclick=()=>sendSpeaker('stop');
for(const [id,action] of [['spLevel','volume'],['spGain','gain']]){
 $(id).oninput=()=>$(id+'Out').textContent=$(id).value+'%';
 $(id).onchange=()=>sendSpeaker(action);
}
function renderSpeaker(p){
 if(!p){
   $('spState').textContent='서버 업데이트 확인 필요';
   $('spDevice').textContent='스피커 API 없음';
   $('spError').textContent=spMissing;
   $('spOpen').classList.remove('on');
   $('spOpen').textContent='! 스피커';
   for(const id of ['spLevel','spGain','spTest','spLive','spStop'])$(id).disabled=true;
   return;
 }
 if($('spError').textContent===spMissing)$('spError').textContent='';
 const on=p.mode!=='off';
 $('spOpen').classList.toggle('on',on);
 $('spOpen').textContent=p.error?'! 스피커':on?'● 스피커':'◖ 스피커';
 $('spAddress').textContent='RP-52P  ·  '+p.ip+'  ·  Opus 128 kbps';
 $('spState').textContent=p.disabled?'시뮬레이션 · 송출 해제':p.status+(p.mode==='live'&&p.effective_gain!=null?' · 적용 게인 '+p.effective_gain+'%':'');
 $('spDevice').textContent=(p.reported==null?'장치 상태 미확인':(p.broadcasting?'방송':'대기')+' · 장치 음량 '+p.reported+'%')+' · '+p.packets+' 프레임'+(p.ack?' · ACK':'');
 if(p.error)$('spError').textContent=p.error;
 else if(spWorkerError&&$('spError').textContent===spWorkerError)$('spError').textContent='';
 spWorkerError=p.error||'';
 for(const [id,val] of [['spLevel',p.level],['spGain',p.gain]]){
   if(!spBusy&&document.activeElement!==$(id)){$(id).value=val;$(id+'Out').textContent=val+'%'}
   $(id).disabled=p.disabled;
 }
 $('spLive').disabled=$('spTest').disabled=p.disabled||on||!p.permitted||spBusy;
 $('spStop').disabled=p.disabled;
 if(!on&&!p.disabled&&!p.permitted&&!p.error)$('spState').textContent='슬립 또는 PC 음소거 · 송출 대기';
}

async function poll(){try{
 state=await api('/api/state');const s=state;
 $('serverBadge').textContent='● Online';$('serverBadge').classList.remove('offline');
 renderSpeaker(s.speaker);renderBeat(s.beat_ai);renderOperation(s);
 if(!busy&&s.bass&&document.activeElement!==$('bassSensitivity')){$('bassSensitivity').value=s.bass.sensitivity;$('bassSensitivityValue').textContent=s.bass.sensitivity.toFixed(1)+'×'}
 $('bassOriginal').classList.toggle('selected',s.mode===207);$('bassCompare').classList.toggle('selected',s.mode===211);
 for(const [id,suffix] of fields){const value=s[id];if(value!=null&&!busy&&document.activeElement!==$(id)){$(id).value=value;$(id+'Value').textContent=value+suffix}}
 $('volume').disabled=s.output.volume==null||s.output.phase!=='active'||s.operation.mute_requested;
 if((!volumeSending&&!volumeDragging)||$('volume').disabled){
   if(s.output.volume!=null)$('volume').value=s.output.volume;
   $('volumeValue').textContent=s.output.volume==null?'—':s.output.volume+'%';
 }
 if(!busy){if(document.activeElement!==$('modeSelect'))$('modeSelect').value=s.mode;if(document.activeElement!==$('outputSwitch'))$('outputSwitch').checked=s.output_enabled}
 $('audioStatus').textContent=s.audio.error||(s.audio.fresh?s.audio.device:'오디오 신호 대기');
 status('audioSummary',s.audio.fresh?'수신 중':'대기',s.audio.fresh);status('beatSummary',s.beat_ai?.fresh?'추적 중':'대기',!!s.beat_ai?.fresh);
 $('cameraIp').textContent=s.camera_ip;status('cameraStatus',s.camera.fresh?'Online':'대기',s.camera.fresh);status('cameraLive',s.camera.fresh?'● LIVE':'● WAIT',s.camera.fresh);
 $('cameraResolution').textContent=s.camera.fresh?s.camera.width+' × '+s.camera.height:'—';$('cameraFps').textContent=s.camera.fresh?s.camera.fps+' fps':'—';
 $('cameraMessage').textContent=s.camera.fresh?'':s.camera.error;$('cameraMessage').hidden=s.camera.fresh;$('camera').hidden=!s.camera.fresh;
 $('artnet').textContent=s.artnet_ip+':6454';$('universe').textContent=s.universe;
 status('dmxStatus',!s.dmx_enabled?'SIMULATION':s.dmx_error?'송신 오류':s.output_recent?'UDP 송신 중':'대기',s.dmx_enabled&&!s.dmx_error&&s.output_recent);
 $('activeMode').textContent=s.active_mode+' · '+(modes[s.active_mode]||'');
 if(!busy&&$('message').textContent==='연결 대기')msg('서버 연결 정상')
 }catch(e){$('serverBadge').textContent='● Offline';$('serverBadge').classList.add('offline');msg('서버 연결: '+e.message)}finally{setTimeout(poll,500)}}
async function cameraPoll(){try{
 if(state?.camera.fresh){
  const detect=$('personBoxes').checked&&state?.detection?.fresh;
  const options={headers:headers(),signal:AbortSignal.timeout(3000)};
  let r=await fetch(detect?'/api/camera-detection':'/api/camera',options),annotated=detect;
  if(!r.ok&&detect){r=await fetch('/api/camera',options);annotated=false}
  if(r.ok){
   const url=URL.createObjectURL(await r.blob());
   $('camera').src=url;if(cameraUrl)URL.revokeObjectURL(cameraUrl);cameraUrl=url;
   $('cameraViewType').textContent=annotated?'CAM 01 · DETECT':'CAM 01 · LIVE';
  }
 }
 }catch(e){}finally{setTimeout(cameraPoll,50)}}
setInterval(()=>{const t=new Date().toLocaleString('ko-KR');$('clock').textContent=t;$('cameraClock').textContent=state?.camera.fresh?t:''},1000);
loadModes();poll();cameraPoll();liveConnect();
