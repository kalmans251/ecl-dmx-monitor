'use strict';
const $=id=>document.getElementById(id);
let token=sessionStorage.getItem('eclToken')||'',modes={},state=null,cameraUrl='',busy=0,opBusy=0;
function headers(){return {'X-Access-Token':token,'Content-Type':'application/json'}}
async function api(path,body){const r=await fetch(path,{headers:headers(),signal:AbortSignal.timeout(6000),...(body?{method:'POST',body:JSON.stringify(body)}:{})});if(!r.ok){let j=await r.json();throw Error(j.error||r.status)}return r.json()}
function msg(s){$('message').textContent=s}
function setToken(){const v=prompt('설정 파일 access_token (로컬 기본값 빈 값)',token);if(v!==null){token=v;sessionStorage.setItem('eclToken',v);loadModes()}}
$('token').onclick=setToken;
$('settingsJump').onclick=()=>{document.querySelector('.advanced').open=true;$('analysisPanel').scrollIntoView({behavior:'smooth'})};
$('screenFull').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen?.();
$('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.querySelector('.video').requestFullscreen?.();
for(const a of document.querySelectorAll('.sidebar a'))a.onclick=()=>document.querySelectorAll('.sidebar a').forEach(b=>b.classList.toggle('active',a===b));
$('savePreset').onclick=()=>{if(!state)return;try{localStorage.setItem('eclLightPreset',JSON.stringify({mode:state.mode,speed:state.speed,brightness:state.brightness,gain:state.gain,beat_lead_ms:state.beat_ai?.lead_ms??40,beat_predict:state.beat_ai?.predict_enabled??true,beat_auto_sync:state.beat_ai?.auto_sync??true}));msg('조명 설정 저장 완료')}catch(e){msg(e.message)}};
$('loadPreset').onclick=()=>{try{const p=JSON.parse(localStorage.getItem('eclLightPreset')||'null');if(!p)return msg('저장된 설정 없음');control(p)}catch(e){msg(e.message)}};
for(let x=9;x>=0;x--){const strip=document.createElement('div');strip.className='strip';for(let y=4;y>=0;y--){const el=document.createElement('div');el.className='pixel';el.id='p'+x+'_'+y;strip.append(el)}$('pixels').append(strip)}
for(let i=0;i<10;i++){const el=document.createElement('div');el.className='bar';el.id='band'+i;el.style.height='0%';$('spectrum').append(el)}
async function loadModes(){try{modes=await api('/api/modes');const el=$('modeSelect');el.replaceChildren();for(const [label,filter] of [['일반 조명',n=>n<100],['FFT 음악',n=>n>=100&&n<200],['AI 박자',n=>n>=200]]){const g=document.createElement('optgroup');g.label=label;for(const [key,name] of Object.entries(modes)){if(!filter(+key))continue;const o=document.createElement('option');o.value=key;o.textContent=key+' · '+name;g.append(o)}el.append(g)}if(state)el.value=state.mode}catch(e){msg(e.message)}}
async function control(p){busy++;try{await api('/api/control',p);msg('조명 설정 적용')}catch(e){msg(e.message)}finally{busy--}}
$('modeSelect').onchange=()=>control({mode:+$('modeSelect').value});
$('outputSwitch').onchange=()=>control({output_enabled:$('outputSwitch').checked});
$('off').onclick=()=>control({mode:0});
const fields=[['brightness','%'],['speed','×'],['gain','×'],['volume','%']];
for(const [id,suffix] of fields){const el=$(id);el.oninput=()=>$(id+'Value').textContent=el.value+suffix;el.onchange=async()=>{if(id==='volume'){busy++;try{await api('/api/volume',{value:+el.value});msg('PC 출력 볼륨 설정')}catch(e){msg(e.message)}finally{busy--}}else control({[id]:+el.value})}}
const opFields={autoEnabled:'auto',sleepEnabled:'sleep_enabled',muteSleep:'mute_sleep',blackoutSleep:'blackout_sleep',wakeDelay:'wake_delay',sleepDelay:'sleep_delay'};
async function operation(p){opBusy++;try{await api('/api/operation',p);msg('운전 설정 적용')}catch(e){msg(e.message)}finally{opBusy--}}
for(const [id,key] of Object.entries(opFields))$(id).onchange=()=>operation({[key]:$(id).type==='checkbox'?$(id).checked:+$(id).value});
$('manualActive').onclick=()=>operation({manual:'active'});
$('manualSleep').onclick=()=>operation({manual:'sleep'});
function status(id,value,good=false){const el=$(id);el.textContent=value;el.classList.toggle('good',good)}
function renderOperation(s){
 const o=s.operation,d=s.detection,c=s.camera,a=s.output;
 const people=d.fresh?(d.count>0?d.count+'명 감지':'사람 미감지'):'감지 대기 / 오류';
 status('personBadge',people,d.fresh&&d.count>0);status('opPerson',people,d.fresh&&d.count>0);
 $('personMethod').textContent=d.error||d.method+(d.infer_ms!=null?' · '+d.infer_ms+' ms':'');
 status('opDetector',d.fresh?'온라인':'대기 / 오류',d.fresh);
 const badge=$('operationBadge');badge.textContent=o.sleeping?'● SLEEP MODE':o.auto?'● ACTIVE MODE':'● MANUAL MODE';badge.classList.toggle('sleep',o.sleeping);
 $('operationReason').textContent=o.reason;$('countdown').textContent=o.remaining==null?'':o.remaining+'초';
 $('outputError').textContent=a.error||'';
 const lit=s.dmx_enabled&&!s.sleep_blackout&&s.output_enabled&&s.mode!==0&&!s.dmx_error&&s.output_recent;
 status('opDmx',!s.dmx_enabled?'SIMULATION':s.dmx_error?'송신 오류':lit?'활성':'소등 / 대기',lit);
 status('dmxOutput',lit?'활성':s.sleep_blackout?'슬립 소등':!s.output_enabled||s.mode===0?'소등':'대기',lit);
 status('opCamera',c.fresh?'온라인':'대기',c.fresh);
 status('opAi',s.beat_ai?.fresh?'추적 중':'대기',!!s.beat_ai?.fresh);
 status('opAudio',a.muted===true?'음소거':a.muted===false?'음소거 해제':'미확인',a.muted===false);
 if(!opBusy){for(const [id,key] of Object.entries(opFields)){const el=$(id);if(document.activeElement===el)continue;if(el.type==='checkbox')el.checked=!!o[key];else{if(![...el.options].some(x=>+x.value===o[key]))el.add(new Option(o[key],o[key]));el.value=o[key]}}}
}
const leadLabel=v=>(v>0?'+':'')+v+' ms';
$('beatLead').oninput=()=>$('beatLeadValue').textContent=leadLabel(Number($('beatLead').value));
$('beatLead').onchange=()=>control({beat_lead_ms:Number($('beatLead').value)});
$('beatPredict').onchange=()=>control({beat_predict:$('beatPredict').checked});
$('beatAutoSync').onchange=()=>control({beat_auto_sync:$('beatAutoSync').checked});
function renderBeat(a){if(!a)return;if(!busy&&document.activeElement!==$('beatAutoSync'))$('beatAutoSync').checked=a.auto_sync!==false;$('beatLead').disabled=a.auto_sync!==false;$('effectiveLead').textContent=a.effective_lead_ms==null?'--':leadLabel(a.effective_lead_ms);$('phaseError').textContent=a.phase_error_ms==null?'--':leadLabel(a.phase_error_ms);if(!busy&&document.activeElement!==$('beatLead')){$('beatLead').value=a.lead_ms??40;$('beatLeadValue').textContent=leadLabel(a.lead_ms??40)}if(!busy&&document.activeElement!==$('beatPredict'))$('beatPredict').checked=a.predict_enabled!==false;$('predictionStatus').textContent=!a.predict_enabled?'검출 후 점등':a.prediction_locked?'예측 동기화':'BPM 안정화 대기';$('aiBpm').textContent=a.bpm??'--';$('aiBeat').textContent=a.beat_in_bar??'--';$('aiBars').textContent=a.fresh?a.bars:'--';const pulse=a.fresh&&a.visual_age_ms!=null&&a.visual_age_ms>=0&&a.visual_age_ms<220;$('aiPulse').textContent=pulse?(a.visual_predicted?'PREDICTED':a.downbeat?'DOWNBEAT':'BEAT'):'BEAT WAIT';$('aiPulse').classList.toggle('beat-active',pulse);$('aiStatus').textContent=a.status+' · '+a.device;$('aiInfer').textContent=a.infer_ms==null?'--':a.infer_ms+' ms';$('aiLag').textContent=a.lag_ms==null?'--':a.lag_ms+' ms';$('aiError').textContent=a.error||(!a.fresh?'AI 입력/박자 대기':'모델 추론 활성');}

async function poll(){try{
 state=await api('/api/state');const s=state;
 $('serverBadge').textContent='● Online';$('serverBadge').classList.remove('offline');
 renderBeat(s.beat_ai);renderOperation(s);
 for(let x=0;x<10;x++)for(let y=0;y<5;y++){const [r,g,b,w]=s.pixels[x][y],el=$('p'+x+'_'+y),rgb='rgb('+Math.min(255,r+w)+','+Math.min(255,g+w)+','+Math.min(255,b+w)+')';el.style.background=rgb;el.style.boxShadow=r+g+b+w?'0 0 9px '+rgb:'none'}
 for(let i=0;i<10;i++)$('band'+i).style.height=(100*(s.audio.bands[i]||0))+'%';
 const level=Math.round(100*Math.max(0,...s.audio.bands));$('audioLevel').textContent=level+'%';$('levelMeter').value=level;
 for(const [id,suffix] of fields){const value=id==='volume'?s.output.volume:s[id];if(value!=null&&!busy&&document.activeElement!==$(id)){$(id).value=value;$(id+'Value').textContent=value+suffix}}
 $('volume').disabled=s.output.volume==null;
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
 }catch(e){$('serverBadge').textContent='● Offline';$('serverBadge').classList.add('offline');msg('서버 연결: '+e.message)}finally{setTimeout(poll,150)}}
async function cameraPoll(){try{if(state?.camera.fresh){const r=await fetch('/api/camera',{headers:headers(),signal:AbortSignal.timeout(3000)});if(r.ok){const url=URL.createObjectURL(await r.blob());$('camera').src=url;if(cameraUrl)URL.revokeObjectURL(cameraUrl);cameraUrl=url}}}catch(e){}finally{setTimeout(cameraPoll,120)}}
setInterval(()=>{const t=new Date().toLocaleString('ko-KR');$('clock').textContent=t;$('cameraClock').textContent=state?.camera.fresh?t:''},1000);
loadModes();poll();cameraPoll();
