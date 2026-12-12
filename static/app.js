'use strict';
const $=id=>document.getElementById(id);
let token=sessionStorage.getItem('eclToken')||'',modes={},state=null,cameraUrl='',busy=0,opBusy=0;
function headers(){return {'X-Access-Token':token,'Content-Type':'application/json'}}
async function api(path,body){const r=await fetch(path,{headers:headers(),signal:AbortSignal.timeout(6000),...(body?{method:'POST',body:JSON.stringify(body)}:{})});if(!r.ok){let j=await r.json();throw Error(j.error||r.status)}return r.json()}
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
const rhythmCells=['SUB','KICK','BASS','MID','ATTACK','HIGH'].map(n=>{const e=document.createElement('div');e.className='rhythm-cell';const name=document.createElement('span');name.textContent=n;const fill=document.createElement('i');e.append(name,fill);$('rhythmBands').append(e);return {e,fill}});
function renderRhythm(r){
 const bands=r?.bands||[];rhythmCells.forEach(({e,fill},i)=>{const v=Number(bands[i])||0;fill.style.width=(100*v)+'%';e.classList.toggle('hit',v>.12)});
 const c=r?.group_counts||[0,0,0];$('rhythmCounts').textContent='저음 '+c[0]+' · 중음 '+c[1]+' · 고음 '+c[2];
 $('rhythmMemory').textContent='기억 보정 '+(r?.memory_hits||0)+'회';
 $('rhythmPhase').textContent=r?.fresh&&r.pulse?.some(v=>v>.05)?r.phase||'ONSET':'대기';
}
$('grooveMode').onclick=()=>control({mode:220});
$('humanMode').onclick=()=>control({mode:221});
$('eqGrooveMode').onclick=()=>control({mode:207});
$('eqExtraBass').onchange=()=>control({eq207_extra_bass:$('eqExtraBass').checked});
$('bufferLead').oninput=()=>$('bufferLeadValue').textContent=$('bufferLead').value+' ms';
$('bufferLead').onchange=()=>control({buffer_led_lead_ms:+$('bufferLead').value});
function renderClock(s){const c=s.rhythm_clock||{},r=s.audio_route||{};status('clockLock',c.locked?(c.holdover?'HOLDOVER':'LOCKED'):'LISTENING',!!c.locked);$('clockTempo').textContent=(c.bpm??'—')+' BPM';$('clockPhase').value=c.phase||0;status('routeStatus',r.enabled?(r.status==='playing'?'BUFFER PLAYING':r.status==='error'?'ROUTE ERROR':'BUFFER WAIT'):'DIRECT',r.status==='playing');$('routeDelay').textContent=r.delay_ms==null?'— ms':r.delay_ms+' ms';$('routeDrops').textContent=r.enabled?'재버퍼 '+((r.underruns||0)+(r.overruns||0)):' ' ;$('routeInfo').textContent=r.enabled?(s.audio?.error||('목표 '+r.target_ms+' ms · '+(r.speaker||'스피커 연결 대기')+(r.clock_estimated?' · DAC 시간 추정':''))):'기본 WASAPI · 207/221 모드는 버퍼 없이도 사용 가능';$('bufferLead').disabled=!r.enabled;if(!busy&&document.activeElement!==$('bufferLead')){$('bufferLead').value=s.buffer_led_lead_ms??20;$('bufferLeadValue').textContent=$('bufferLead').value+' ms'}}
function renderGroove(g){const c=g?.counts||[0,0,0];$('grooveHits').textContent=c.join(' / ');$('groovePhase').textContent=g?.fresh&&g.ages?.some(a=>a!=null&&a<.12)?g.phase||'FREE':'대기'}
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
 renderPulse(f.beat);renderRhythm(f.rhythm);renderGroove(f.groove);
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
  $('liveStatus').textContent='실시간 프레임 수신 대기';$('pixels').classList.add('stale');fftValues=Array(128).fill(0);drawFFT();renderPulse(null);renderRhythm(null);renderGroove(null);
 }else $('pixels').classList.remove('stale');
},1000);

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
$('onsetSensitivity').oninput=()=>$('onsetSensitivityValue').textContent=(+$('onsetSensitivity').value).toFixed(1)+'×';
$('onsetSensitivity').onchange=()=>control({onset_sensitivity:+$('onsetSensitivity').value});
let learnBusy=false;
$('learnEnabled').onchange=async()=>{learnBusy=true;try{await api('/api/learning',{enabled:$('learnEnabled').checked});msg('음악 학습 설정 적용')}catch(e){msg(e.message)}finally{learnBusy=false}};
function renderLearning(l,a){
 if(!l)return;
 if(!learnBusy)$('learnEnabled').checked=!!l.enabled;
 $('learnProfiles').textContent=l.profiles||0;$('learnSessions').textContent=l.sessions||0;
 $('learnObservations').textContent=l.observations||0;$('learnOnsets').textContent='타격음 기록 '+(l.onsets||0)+'개';
 $('learnTrack').textContent=l.profile==null?'음향 지문 식별 대기':'PROFILE-'+String(l.profile).padStart(4,'0');
 $('learnMatches').textContent='일치 앵커 '+(l.matches||0);$('learnApplied').textContent='보정 '+(l.applied||0)+'회';
 const applied=a?.memory_support>=2&&l.enabled&&l.mode==='MEMORY READY';
 status('learnMode',applied?'MEMORY + LIVE AI':l.mode||'LIVE AI',applied);
 $('learnStatus').textContent=l.error||({waiting:'학습 초기화',disabled:'학습 OFF',listening:'음향 지문 비교 중',recording:'신규 음향 프로필 기록 중',matched:'기존 음향 프로필 식별',error:'학습 오류 · 실시간 AI 유지'}[l.status]||l.status)+(l.dropped?' · 누락 '+l.dropped:'');
}
const leadLabel=v=>(v>0?'+':'')+v+' ms';
$('beatLead').oninput=()=>$('beatLeadValue').textContent=leadLabel(Number($('beatLead').value));
$('beatLead').onchange=()=>control({beat_lead_ms:Number($('beatLead').value)});
$('beatPredict').onchange=()=>control({beat_predict:$('beatPredict').checked});
$('beatAutoSync').onchange=()=>control({beat_auto_sync:$('beatAutoSync').checked});
function renderBeat(a){if(!a)return;if(!busy&&document.activeElement!==$('beatAutoSync'))$('beatAutoSync').checked=a.auto_sync!==false;$('beatLead').disabled=a.auto_sync!==false;$('effectiveLead').textContent=a.effective_lead_ms==null?'--':leadLabel(a.effective_lead_ms);$('phaseError').textContent=a.phase_error_ms==null?'--':leadLabel(a.phase_error_ms);if(!busy&&document.activeElement!==$('beatLead')){$('beatLead').value=a.lead_ms??40;$('beatLeadValue').textContent=leadLabel(a.lead_ms??40)}if(!busy&&document.activeElement!==$('beatPredict'))$('beatPredict').checked=a.predict_enabled!==false;$('predictionStatus').textContent=!a.predict_enabled?'검출 후 점등':a.prediction_locked?'예측 동기화':'BPM 안정화 대기';$('aiBpm').textContent=a.bpm??'--';$('aiBeat').textContent=a.beat_in_bar??'--';$('aiBars').textContent=a.fresh?a.bars:'--';$('aiStatus').textContent=a.status+' · '+a.device;$('aiInfer').textContent=a.infer_ms==null?'--':a.infer_ms+' ms';$('aiLag').textContent=a.lag_ms==null?'--':a.lag_ms+' ms';$('aiError').textContent=a.error||(!a.fresh?'AI 입력/박자 대기':'모델 추론 활성');}

async function poll(){try{
 state=await api('/api/state');const s=state;
 $('serverBadge').textContent='● Online';$('serverBadge').classList.remove('offline');
 renderBeat(s.beat_ai);renderOperation(s);renderLearning(s.learning,s.beat_ai);renderClock(s);
 if(!busy)$('eqExtraBass').checked=!!s.eq207_extra_bass;
 if(!busy&&s.rhythm&&document.activeElement!==$('onsetSensitivity')){$('onsetSensitivity').value=s.rhythm.sensitivity;$('onsetSensitivityValue').textContent=s.rhythm.sensitivity.toFixed(1)+'×'}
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
 }catch(e){$('serverBadge').textContent='● Offline';$('serverBadge').classList.add('offline');msg('서버 연결: '+e.message)}finally{setTimeout(poll,500)}}
async function cameraPoll(){try{if(state?.camera.fresh){const r=await fetch('/api/camera',{headers:headers(),signal:AbortSignal.timeout(3000)});if(r.ok){const url=URL.createObjectURL(await r.blob());$('camera').src=url;if(cameraUrl)URL.revokeObjectURL(cameraUrl);cameraUrl=url}}}catch(e){}finally{setTimeout(cameraPoll,120)}}
setInterval(()=>{const t=new Date().toLocaleString('ko-KR');$('clock').textContent=t;$('cameraClock').textContent=state?.camera.fresh?t:''},1000);
loadModes();poll();cameraPoll();liveConnect();
