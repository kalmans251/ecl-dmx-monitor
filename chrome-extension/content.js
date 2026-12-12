'use strict';
(() => {
if(globalThis.__eclMusicBridgeLoaded)return;
globalThis.__eclMusicBridgeLoaded=true;
const BASE='https://music.youtube.com';
const BAR='ytmusic-player-bar';
const ROWS='ytmusic-responsive-list-item-renderer,ytmusic-two-row-item-renderer,ytmusic-playlist-panel-video-renderer,ytmusic-navigation-button-renderer';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const text=e=>e?.textContent?.trim()||'';
const visible=e=>!!e&&e.getClientRects().length>0&&!e.disabled&&e.getAttribute('aria-disabled')!=='true';
const find=(selectors,root=document)=>{for(const s of selectors){for(const e of root.querySelectorAll(s)){if(visible(e))return e}}return null};
function validLink(link){try{const u=new URL(link,BASE);return u.origin===BASE&&(['/watch','/playlist'].includes(u.pathname))?u.href:''}catch(e){return ''}}
const CONTROL={
 play:['#play-pause-button','.play-pause-button','[aria-label="Play"]','[aria-label="재생"]','[title="Play"]','[title="재생"]'],
 pause:['#play-pause-button','.play-pause-button','[aria-label="Pause"]','[aria-label="일시중지"]','[aria-label="일시정지"]','[title="Pause"]'],
 next:['#next-button','.next-button','[aria-label="Next"]','[aria-label="Next track"]','[aria-label="다음 곡"]','[aria-label="다음"]','[title="Next"]','[title="다음 곡"]'],
 previous:['#previous-button','.previous-button','[aria-label="Previous"]','[aria-label="Previous track"]','[aria-label="이전 곡"]','[aria-label="이전"]','[title="Previous"]','[title="이전 곡"]']
};
const mediaElement=()=>document.querySelector('video.html5-main-video')||document.querySelector('video')||document.querySelector('audio');
function controlButton(action){const bar=document.querySelector(BAR);return bar?find(CONTROL[action]||[],bar):null}
function state(){
 const bar=document.querySelector(BAR),v=mediaElement();
 const md=navigator.mediaSession?.metadata;
 const cap={};
 for(const k of ['play','pause','next','previous'])cap[k]=!!controlButton(k);
 if(v&&(v.currentSrc||v.readyState>0)){cap.play=true;cap.pause=true;}
 const sh=bar?.querySelector('.shuffle'),rep=bar?.querySelector('.repeat');
 const pressed=sh?.getAttribute('aria-pressed');
 cap.shuffle_on=cap.shuffle_off=visible(sh)&&['true','false'].includes(pressed);
 cap.repeat_all=cap.repeat_off=visible(rep)&&repeatMode(rep)!==null;
 const title=md?.title||text(bar?.querySelector('.title'));
 return {title,artist:md?.artist||text(bar?.querySelector('.byline')),album:md?.album||'',state:document.querySelector('.ad-showing')?'AD':!v||(!title&&!v.currentSrc)?'UNKNOWN':v.paused?'PAUSED':v.readyState<3?'BUFFERING':'PLAYING',position:v&&Number.isFinite(v.currentTime)?v.currentTime:0,duration:v&&Number.isFinite(v.duration)?v.duration:0,capabilities:cap};
}
function repeatMode(el){
 const l=(el.getAttribute('aria-label')||el.getAttribute('title')||'').toLowerCase();
 if(/repeat one|repeat song|한 곡 반복|한곡 반복|한 곡만 반복/.test(l))return 'one';
 if(/repeat all|repeat playlist|전체 반복|재생목록 반복/.test(l))return 'all';
 if(/repeat off|반복 사용 안 함|반복 해제|반복 안 함/.test(l))return 'off';
 return null;
}
function check(expires){if(!Number.isFinite(expires)||Date.now()/1000>=expires)throw Error('명령 만료: 실제 재생 상태를 확인하세요')}
async function waitFor(fn,expires,ms=6500){const until=Date.now()+ms;do{check(expires);const result=fn();if(result)return result;await sleep(200)}while(Date.now()<until);throw Error('공식 페이지 요소를 찾지 못했습니다')}
function extract(){
 const out=[];
 for(const row of document.querySelectorAll(ROWS)){
   const title=row.querySelector('.title a,.title yt-formatted-string,.title,.flex-column:first-child a,yt-formatted-string.flex-column:first-child');
   const links=[...row.querySelectorAll('a[href]')];
   const preferred=title?.matches('a[href]')?title:title?.querySelector('a[href]');
   const a=[preferred,...links].find(e=>e&&validLink(e.href));
   if(!a)continue;
   const img=row.querySelector('ytmusic-thumbnail-renderer img,img');
   const name=(text(title)||text(a)||a.getAttribute('aria-label')||'').slice(0,200);
   if(!name)continue;
   out.push({href:validLink(a.href),title:name,artist:text(row.querySelector('.subtitle,.secondary-flex-columns,.flex-column:nth-child(2),.byline')).slice(0,200),cover:(img?.currentSrc||img?.src||'').slice(0,1000)});
   if(out.length>=120)break;
 }
 return out;
}
async function list(expires){
 await waitFor(()=>extract().length>0,expires,10000);
 let rows=extract();
 for(let i=0;i<5&&rows.length<100;i++){
   check(expires);
   const all=document.querySelectorAll(ROWS);all[all.length-1]?.scrollIntoView({block:'end'});
   await sleep(350);const next=extract();if(next.length<=rows.length)break;rows=next;
 }
 return {rows,url:location.href};
}
const PLAY=['ytmusic-responsive-header-renderer ytmusic-play-button-renderer','ytmusic-detail-header-renderer ytmusic-play-button-renderer','ytmusic-responsive-header-renderer button[aria-label="Play"]','ytmusic-responsive-header-renderer button[aria-label="재생"]','ytmusic-detail-header-renderer button[aria-label="Play"]','ytmusic-detail-header-renderer button[aria-label="재생"]'];
const SHUFFLE=['ytmusic-responsive-header-renderer button[aria-label*="Shuffle" i]','ytmusic-responsive-header-renderer button[aria-label*="셔플"]','ytmusic-responsive-header-renderer button[aria-label*="무작위"]','ytmusic-detail-header-renderer button[aria-label*="Shuffle" i]','ytmusic-detail-header-renderer button[aria-label*="셔플"]'];
async function click(selectors,expires){const el=await waitFor(()=>find(selectors),expires);check(expires);el.click()}
async function transport(action,expires){
 const before=state();
 if(before.state==='AD')throw Error('광고 재생 중: 공식 플레이어 상태 확인');
 if(!before.capabilities[action])throw Error('현재 플레이어에서 지원하지 않는 명령');
 if(action==='play'||action==='pause'){
   const target=action==='play'?'PLAYING':'PAUSED';
   if(before.state===target||(action==='play'&&before.state==='BUFFERING'))return '이미 '+(action==='play'?'재생 중':'일시정지 상태');
   const v=mediaElement(),button=controlButton(action);
   check(expires);
   if(button)button.click();
   else if(v){
     // Standard HTML media methods; Chrome autoplay restrictions still apply.
     if(action==='pause')v.pause();
     else await v.play();
   }else throw Error('재생할 음악을 먼저 선택하세요');
   const reached=()=>{const s=state();return s.state===target||(action==='play'&&s.state==='BUFFERING')};
   try{await waitFor(reached,expires,2200)}
   catch(e){
     check(expires);const current=mediaElement();
     if(!current||state().state==='AD')throw e;
     // Idempotent fallback, not a second toggle.
     if(action==='pause')current.pause();else await current.play();
     await waitFor(reached,expires,2200);
   }
   return action==='play'?'재생 상태 확인':'일시정지 확인';
 }else if(action==='next'||action==='previous'){
   const oldUrl=location.href,oldTitle=before.title,oldTime=before.position;
   const button=controlButton(action);
   if(!button)throw Error('현재 재생 대기열에 '+(action==='next'?'다음':'이전')+' 곡 버튼이 없습니다');
   check(expires);button.click();
   try{
     await waitFor(()=>{const s=state();return s.title&&s.title!==oldTitle||location.href!==oldUrl||(action==='previous'&&oldTime>3&&s.position<oldTime-2)},expires,3500);
     return action==='next'?'다음 곡 전환 확인':'이전 곡 또는 현재 곡 처음으로 이동 확인';
   }catch(e){check(expires);return '곡 이동 요청 전송 · 전환 여부 확인 필요'}
 }
 else if(action.startsWith('shuffle')){
   const el=find([BAR+' .shuffle']);const pressed=el?.getAttribute('aria-pressed');
   if(!el||!['true','false'].includes(pressed))throw Error('셔플 상태 확인 불가');
   if(pressed!==(action==='shuffle_on'?'true':'false')){check(expires);el.click()}
 }else if(action.startsWith('repeat')){
   const target=action==='repeat_all'?'all':'off';
   for(let i=0;i<3;i++){
     const el=find([BAR+' .repeat']);if(!el||repeatMode(el)===null)throw Error('반복 상태 확인 불가');
     if(repeatMode(el)===target)return;check(expires);el.click();await sleep(250)
   }
   const el=find([BAR+' .repeat']);if(!el||repeatMode(el)!==target)throw Error('반복 설정 확인 실패');
 }
}
async function execute(msg){
 check(msg.expires);
 if(msg.action==='list')return list(msg.expires);
 if(msg.action==='track'){
   // The official watch page may already have begun playback.
   await waitFor(()=>document.querySelector('video'),msg.expires,8000);
   await sleep(400);check(msg.expires);
   const s=state();
   if(s.state==='PAUSED')await transport('play',msg.expires);
 }else if(msg.action==='all'||msg.action==='shuffle')await click(msg.action==='all'?PLAY:SHUFFLE,msg.expires);
 else if(msg.action==='transport'){const message=await transport(msg.media,msg.expires);return {message:message||'플레이어 명령 요청 완료',state:state()}}
 else throw Error('지원하지 않는 명령');
 return {};
}
chrome.runtime.onMessage.addListener((msg,sender,respond)=>{
 if(sender.id!==chrome.runtime.id)return;
 if(msg.type==='state'){respond({ok:true,state:state(),url:location.href});return}
 if(msg.type==='execute'){execute(msg).then(data=>respond({ok:true,...data}),e=>respond({ok:false,error:String(e.message||e).slice(0,200)}));return true}
});
function tick(){try{chrome.runtime.sendMessage({type:'tick'}).catch(()=>{})}catch(e){}}
tick();setInterval(tick,800);
})();
