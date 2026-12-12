'use strict';
const BASE='https://music.youtube.com';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let running=false,lastOpen=0,commandRunning=false;
function bounded(p,ms,label){let timer;return Promise.race([p,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error(label+' 응답 시간 초과')),ms)})]).finally(()=>clearTimeout(timer));}
const TOKEN=/^[A-Za-z0-9_-]{43}$/;
function isMusic(url){try{return new URL(url).origin===BASE}catch(e){return false}}
function check(cmd){if(!cmd||!Number.isFinite(cmd.expires)||Date.now()/1000>=cmd.expires)throw Error('명령 만료')}
function safeURL(url,action){
 const u=new URL(url);
 if(u.origin!==BASE||u.username||u.password||!['/','/charts','/explore','/library','/search','/playlist','/watch'].includes(u.pathname))throw Error('지원하지 않는 음악 주소');
 if(action==='track'&&(u.pathname!=='/watch'||!/^[A-Za-z0-9_-]{11}$/.test(u.searchParams.get('v')||'')))throw Error('곡 주소 오류');
 if(['all','shuffle'].includes(action)&&(u.pathname!=='/playlist'||!/^[A-Za-z0-9_-]{1,150}$/.test(u.searchParams.get('list')||'')))throw Error('재생목록 주소 오류');
 return u.href;
}
async function bridge(cfg,path,body){
 const r=await fetch('http://127.0.0.1:'+cfg.port+'/api/music-bridge/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Music-Bridge':cfg.token},body:JSON.stringify(body),cache:'no-store',signal:AbortSignal.timeout(5000)});
 if(!r.ok)throw Error('서버 연결 '+r.status);return r.json();
}
async function sendMusic(id,msg){
 const tab=await chrome.tabs.get(id);
 if(!isMusic(tab.url))throw Error('YouTube Music 탭 아님');
 const timeout=msg.type==='state'?1500:Math.max(100,Math.min(16000,msg.expires*1000-Date.now()));
 try{return await bounded(chrome.tabs.sendMessage(id,msg),timeout,msg.type==='state'?'음악 탭 상태':'음악 명령')}
 catch(e){
   // Retry only when no listener received the command, never after an ambiguous disconnect.
   if(!/Receiving end does not exist|Could not establish connection/i.test(String(e.message||e)))throw e;
   await bounded(chrome.scripting.executeScript({target:{tabId:id},files:['content.js']}),1500,'음악 탭 스크립트');
   if(msg.type==='execute')check(msg);
   return bounded(chrome.tabs.sendMessage(id,msg),msg.type==='state'?1500:Math.max(100,Math.min(16000,msg.expires*1000-Date.now())), '음악 탭');
 }
}
async function tabState(id){
 if(!Number.isInteger(id))return {error:'YouTube Music 탭을 연결하세요'};
 try{
   const tab=await chrome.tabs.get(id);
   if(!isMusic(tab.url))return {error:'연결된 탭이 YouTube Music이 아닙니다'};
   const r=await sendMusic(id,{type:'state'});
   return r?.state||{error:'음악 탭 상태 확인 불가'};
 }catch(e){return {error:'음악 탭을 열거나 확장 팝업에서 다시 연결하세요'}}
}
async function navigate(id,url,cmd){
 check(cmd);const tab=await chrome.tabs.get(id);if(!isMusic(tab.url))throw Error('연결된 음악 탭이 변경되었습니다');
 await chrome.tabs.update(id,{url});
 const dest=new URL(url);
 await sleep(350);
 for(let i=0;i<50;i++){
   check(cmd);try{
     const t=await chrome.tabs.get(id);
     if(!isMusic(t.url)){if(t.status==='complete')throw Error('공식 Chrome에서 로그인 또는 계정 확인 필요')}
     else{
       const u=new URL(t.url),match=u.pathname===dest.pathname&&['v','list','q'].every(k=>!dest.searchParams.has(k)||dest.searchParams.get(k)===u.searchParams.get(k));
       if(t.status==='complete'&&match){
         const r=await sendMusic(id,{type:'state'});
         if(r?.ok&&isMusic(r.url))return;
       }
     }
   }catch(e){if(String(e.message).includes('로그인'))throw e}
   await sleep(250)
 }
 throw Error('YouTube Music 페이지 로딩 또는 로그인 확인 필요');
}
async function browseTab(cfg,url,cmd){
 let id=cfg.browse;
 if(Number.isInteger(id)&&id!==cfg.player){try{if(!isMusic((await chrome.tabs.get(id)).url))id=null}catch(e){id=null}}else id=null;
 if(!id){check(cmd);const t=await chrome.tabs.create({url,active:false});id=t.id;await chrome.storage.local.set({browse:id});for(let i=0;i<40;i++){check(cmd);try{const loaded=await chrome.tabs.get(id);if(isMusic(loaded.url)&&loaded.status==='complete'){const r=await sendMusic(id,{type:'state'});if(r?.ok&&isMusic(r.url))return id}}catch(e){}await sleep(250)}throw Error('목록 탭 로딩 실패: 로그인 또는 네트워크 상태 확인')}
 await navigate(id,url,cmd);return id;
}
async function execute(cfg,cmd){
 check(cmd);
 if(cmd.action==='current'){
   const tabs=await chrome.tabs.query({url:BASE+'/*'});
   const audible=tabs.filter(t=>t.audible);
   const candidates=audible.length?audible:tabs;
   if(candidates.length!==1)throw Error(candidates.length?'재생 대상이 여러 탭입니다. 원하는 탭에서만 음악을 재생하거나 확장 팝업에서 지정하세요':'YouTube Music 탭을 먼저 열어주세요');
   const selected=candidates[0].id;
   const snapshot=await tabState(selected);check(cmd);
   if(snapshot.error)throw Error(snapshot.error);
   const update={player:selected};if(cfg.browse===selected)update.browse=null;
   await chrome.storage.local.set(update);
   return {ok:true,state:snapshot,message:'현재 음악 탭 연결 완료 · 재생목록 유지'};
 }
 if(cmd.action==='transport'){
   const valid=['play','pause','next','previous','shuffle_on','shuffle_off','shuffle_toggle','repeat_all','repeat_one','repeat_off','repeat_toggle'];
   if(!valid.includes(cmd.media))throw Error('지원하지 않는 명령');
   const t=await chrome.tabs.get(cfg.player);if(!isMusic(t.url))throw Error('음악 탭 다시 연결 필요');
   return sendMusic(cfg.player,{type:'execute',action:'transport',media:cmd.media,expires:cmd.expires});
 }
 const url=safeURL(cmd.url,cmd.action);
 if(cmd.action==='open'){
   const id=await browseTab(cfg,url,cmd);check(cmd);await chrome.tabs.update(id,{active:true});return {ok:true};
 }
 if(cmd.action==='list'){
   const id=await browseTab(cfg,url,cmd);check(cmd);return sendMusic(id,{type:'execute',action:'list',expires:cmd.expires});
 }
 if(!['track','all','shuffle'].includes(cmd.action))throw Error('지원하지 않는 명령');
 await navigate(cfg.player,url,cmd);check(cmd);
 return sendMusic(cfg.player,{type:'execute',action:cmd.action,expires:cmd.expires});
}
async function resolvePlayer(cfg,allowOpen){
 // Never pick the catalog tab as the audio player.
 if(Number.isInteger(cfg.player)&&cfg.player!==cfg.browse){
   try{const t=await chrome.tabs.get(cfg.player);if(isMusic(t.url))return cfg.player;
     // Keep the designated tab reserved if the user is signing in or has navigated away.
     // Wait for it to return to Music, or for the user to close/re-pair it.
     return cfg.player;
   }catch(e){}
 }
 const tabs=(await chrome.tabs.query({url:BASE+'/*'})).filter(t=>t.id!==cfg.browse);
 const audible=tabs.filter(t=>t.audible);
 if(audible.length===1)return audible[0].id;
 if(tabs.length===1)return tabs[0].id;
 if(tabs.length>1)return null; // do not accidentally control another user's tab
 if(!allowOpen||Date.now()-lastOpen<30000)return null;
 // Verify the saved local credential before opening a tab.
 await bridge(cfg,'complete',{id:'reconnect-check',result:{}});
 lastOpen=Date.now();
 const t=await chrome.tabs.create({url:BASE+'/',active:false});
 return t.id;
}
async function pump(allowOpen=false){
 if(running)return;running=true;
 try{
   const cfg=await chrome.storage.local.get(['port','token','player','browse']);
   if(!TOKEN.test(cfg.token||'')||!Number.isInteger(cfg.port))return;
   const player=await bounded(resolvePlayer(cfg,allowOpen),6500,'음악 탭 검색');
   if(player!==cfg.player){cfg.player=player;await chrome.storage.local.set({player});}
   const snapshot=await tabState(player);
   const r=await bridge(cfg,'poll',{state:{...snapshot,tab_ready:!snapshot.error,extension_version:chrome.runtime.getManifest().version}});
   if(!r.command)return;
   let result;commandRunning=true;
   try{if(r.command.action!=='current'&&!Number.isInteger(cfg.player))throw Error('음악 탭 자동 연결 대기 또는 여러 탭 존재: 확장 팝업에서 재생 탭 지정');result=await bounded(execute(cfg,r.command),Math.max(100,Math.min(30000,r.command.expires*1000-Date.now())),'음악 명령');if(!result||typeof result!=='object')result={ok:false,error:'음악 탭 응답 없음'}}
   catch(e){result={ok:false,error:String(e.message||e).slice(0,200)}}
   // Never retry playback commands. A late completion can be rejected by server.
   await bridge(cfg,'complete',{id:r.command.id,result});
 }catch(e){console.warn('ECL bridge:',String(e.message||e))}
 finally{commandRunning=false;running=false}
}
chrome.runtime.onMessage.addListener((msg,sender,respond)=>{
 if(sender.id!==chrome.runtime.id)return;
 if(msg.type==='tick'&&sender.tab&&isMusic(sender.tab.url)){
   chrome.storage.local.get(['player','browse']).then(c=>{if(sender.tab.id===c.player||!Number.isInteger(c.player)&&sender.tab.id!==c.browse)pump()});return
 }
 if(msg.type==='dashboard-tick'&&sender.tab){
   let u;try{u=new URL(sender.url)}catch(e){return}
   if(!['127.0.0.1','localhost'].includes(u.hostname)||u.protocol!=='http:'||u.pathname!=='/')return;
   chrome.storage.local.get(['port','token']).then(c=>{
     if(TOKEN.test(c.token||'')&&Number(u.port||80)===c.port)pump(true)
   });return
 }
 if(sender.tab||!sender.url?.startsWith(chrome.runtime.getURL('popup.html')))return;
 if(msg.type==='pair'){
   (async()=>{
     if(!Number.isInteger(msg.port)||msg.port<1||msg.port>65535||typeof msg.token!=='string'||!/^[A-Za-z0-9_-]{43}$/.test(msg.token))throw Error('서버 포트 또는 pairing token 확인');
     if(commandRunning)throw Error('이전 음악 명령 실행 중입니다. 완료/시간 초과 후 다시 연결하세요.');
     // Routine heartbeat is not a playback command. Wait briefly for its release.
     for(let i=0;running&&i<25;i++)await sleep(100);
     if(running)throw Error('확장 연결 확인 중입니다. 잠시 후 다시 연결하세요.');
     running=true;
     try{
     const [active]=await chrome.tabs.query({active:true,currentWindow:true});
     if(!active||!isMusic(active.url))throw Error('YouTube Music 탭에서 확장 아이콘을 누르세요');
     const cfg={port:msg.port,token:msg.token,player:active.id};
     const state=await tabState(active.id);
     if(state.error)throw Error('음악 탭을 새로고침한 후 다시 연결하세요');
     await bridge(cfg,'complete',{id:'pair-check',result:{}});await chrome.storage.local.set({...cfg,browse:null});return {ok:true};
     }finally{running=false;pump();}
   })().then(respond,e=>respond({error:e.message}));return true
 }
 if(msg.type==='unpair'){
   chrome.storage.local.remove(['token','player','browse']).then(()=>respond({ok:true}));return true
 }
});
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='ecl-heartbeat')pump()});
chrome.tabs.onRemoved.addListener(id=>{chrome.storage.local.get(['player','browse']).then(async c=>{
 if(id===c.player){await chrome.storage.local.set({player:null});pump()}
 if(id===c.browse)await chrome.storage.local.set({browse:null});
})});
chrome.tabs.onUpdated.addListener((id,change,tab)=>{if(change.status==='complete'&&isMusic(tab.url))pump()});
chrome.runtime.onInstalled.addListener(()=>chrome.alarms.create('ecl-heartbeat',{periodInMinutes:.5}));
chrome.runtime.onStartup.addListener(()=>chrome.alarms.create('ecl-heartbeat',{periodInMinutes:.5}));
chrome.alarms.create('ecl-heartbeat',{periodInMinutes:.5});
