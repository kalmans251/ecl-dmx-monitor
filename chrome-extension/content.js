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
 next:['#next-button','.next-button','#next-track-button','.next-track-button','[data-testid="next-button"]'],
 previous:['#previous-button','.previous-button','#previous-track-button','.previous-track-button','#prev-button','.prev-button'],
 shuffle:['#shuffle-button','.shuffle-button','#shuffle','.shuffle'],
 repeat:['#repeat-button','.repeat-button','#repeat','.repeat']
};
const labels={
 next:/^(next(?: track| song| video)?|다음(?:\s*곡|\s*노래|\s*트랙|\s*동영상)?)(?:\s*[\(\[].*)?$/i,
 previous:/^(previous(?: track| song| video)?|이전(?:\s*곡|\s*노래|\s*트랙|\s*동영상)?)(?:\s*[\(\[].*)?$/i,
 shuffle:/shuffle|셔플|무작위|랜덤/i,
 repeat:/repeat|반복/i
};
const iconNames={next:/skip[-_: ]?next|next[-_: ]?track/i,previous:/skip[-_: ]?previous|previous[-_: ]?track/i,shuffle:/shuffle/i,repeat:/repeat/i};
const mediaElement=()=>document.querySelector('video.html5-main-video')||document.querySelector('video')||document.querySelector('audio');
const clickSelector='button,tp-yt-paper-icon-button,paper-icon-button,yt-icon-button,yt-button-shape,[role="button"],a[role="button"]';
function deepRoots(root){
 const roots=[root];
 for(let i=0;i<roots.length&&i<80;i++){
   for(const el of roots[i].querySelectorAll('*'))if(el.shadowRoot)roots.push(el.shadowRoot);
 }
 return roots;
}
function attrs(el){
 return el?['aria-label','title','data-tooltip-text','tooltip','icon','data-icon','name'].map(k=>el.getAttribute(k)||'').filter(Boolean):[];
}
function eligible(el){
 if(!el||!visible(el)||el.closest('[hidden],[aria-hidden="true"],[disabled],[aria-disabled="true"]'))return false;
 let host=el.getRootNode()?.host;
 while(host){if(!visible(host)||host.closest('[hidden],[aria-hidden="true"],[disabled],[aria-disabled="true"]'))return false;host=host.getRootNode()?.host}
 return true;
}
function target(el){
 if(!el)return null;
 const own=el.matches(clickSelector)?el:el.closest(clickSelector);
 if(eligible(own))return own;
 const inner=el.querySelector(clickSelector)||el.shadowRoot?.querySelector(clickSelector);
 if(eligible(inner))return inner;
 return eligible(el)&&el.matches('yt-icon-button,tp-yt-paper-icon-button')?el:null;
}
let scanCache=null;
function controlButton(action){
 // The player bar uses custom clickable hosts. Prefer their exact selectors,
 // including the scoped class pattern used by the public YouTube Music UI.
 const exact={next:'.next-button.ytmusic-player-bar,ytmusic-player-bar #left-controls .next-button',previous:'.previous-button.ytmusic-player-bar,ytmusic-player-bar #left-controls .previous-button',shuffle:'ytmusic-player-bar #right-controls .shuffle,ytmusic-player-bar #left-controls .shuffle',repeat:'ytmusic-player-bar #right-controls .repeat,ytmusic-player-bar #left-controls .repeat'};
 if(exact[action])for(const el of document.querySelectorAll(exact[action])){
   if(eligible(el)&&typeof el.click==='function')return el;
 }
 // Limit matching to actual player controls; never select playlist-header shuffle
 // or unrelated navigation buttons.
 const scopes=scanCache||[...document.querySelectorAll('ytmusic-player-bar,#player-bar,ytmusic-player-page #player-controls,ytmusic-player-page #player-bar,ytmusic-player-page ytmusic-player-controls,ytmusic-player-page .player-controls')].map(scope=>deepRoots(scope));
 for(const roots of scopes){
   for(const selector of CONTROL[action]||[]){
     for(const root of roots)for(const el of root.querySelectorAll(selector)){
       const b=target(el);if(b)return b;
       if(eligible(el)&&typeof el.click==='function'&&el.matches('.next-button,.previous-button,.shuffle,.repeat,#next-button,#previous-button,#shuffle-button,#repeat-button'))return el;
     }
   }
   if(!labels[action])continue;
   for(const root of roots)for(const el of root.querySelectorAll(clickSelector)){
     if(!eligible(el))continue;
     const own=attrs(el);
     const nested=[...el.querySelectorAll('yt-icon,iron-icon,svg,[icon],[data-icon]')].flatMap(attrs);
     if(own.some(v=>labels[action].test(v.trim()))||nested.some(v=>iconNames[action]?.test(v))){
       const b=target(el);if(b)return b;
     }
   }
 }
 return null;
}
function elementsForState(el){
 if(!el)return [];
 const list=[el];
 for(let parent=el.parentElement,i=0;parent&&i<2;i++,parent=parent.parentElement){
   if(parent.matches('yt-icon-button,tp-yt-paper-icon-button,yt-button-shape,.repeat,.shuffle,#repeat,#shuffle'))list.push(parent);
 }
 const host=el.getRootNode()?.host;if(host)list.push(host);
 list.push(...el.querySelectorAll('yt-icon,iron-icon,button,[aria-pressed],[icon]'));
 if(el.shadowRoot)list.push(...el.shadowRoot.querySelectorAll('yt-icon,iron-icon,button,[aria-pressed],[icon]'));
 return list;
}
function shuffleMode(el){
 if(!el)return null;
 for(const node of elementsForState(el)){
   for(const k of ['aria-pressed','aria-checked']){
     const v=node.getAttribute(k);if(v==='true'||v==='false')return v==='true';
   }
   const label=attrs(node).join(' ').toLowerCase();
   if(/(?:shuffle|셔플|무작위).*(?:off|사용 안 함|사용안함|해제|끄기|사용 중지)/.test(label)){
     if(/turn off|끄기|해제하기|사용 중지하기/.test(label))return true;
     return false;
   }
   if(/(?:shuffle|셔플|무작위).*(?:\bon\b|사용 중|활성화됨)/.test(label))return true;
 }
 const bar=document.querySelector(BAR);
 // Current player-bar convention: boolean shuffle-on is present when enabled.
 if(bar&&(el.closest(BAR)||el.getRootNode()?.host?.closest(BAR)))return bar.hasAttribute('shuffle-on');
 return null;
}
function repeatMode(el){
 if(!el)return null;
 for(const node of elementsForState(el)){
   const l=attrs(node).join(' ').toLowerCase().replace(/[_:-]+/g,' ');
   if(/repeat\s*(?:one|1|song)|(?:한\s*곡|한\s*노래|현재\s*곡).*반복|반복.*(?:한\s*곡|현재\s*곡)/.test(l))return 'one';
   if(/repeat\s*(?:off|none)|no repeat|반복.*(?:사용\s*안\s*함|해제|끄기|안\s*함|사용\s*중지)/.test(l))return 'off';
   if(/repeat\s*(?:all|playlist)|(?:전체|재생\s*목록|모든\s*곡).*반복|반복.*(?:전체|재생\s*목록)/.test(l))return 'all';
 }
 return null;
}
function state(){
 scanCache=[...document.querySelectorAll('ytmusic-player-bar,#player-bar,ytmusic-player-page #player-controls,ytmusic-player-page #player-bar,ytmusic-player-page ytmusic-player-controls,ytmusic-player-page .player-controls')].map(scope=>deepRoots(scope));
 try{
 const bar=document.querySelector(BAR),v=mediaElement();
 const md=navigator.mediaSession?.metadata;
 const cap={};
 for(const k of ['play','pause','next','previous'])cap[k]=!!controlButton(k);
 if(v&&(v.currentSrc||v.readyState>0)){cap.play=true;cap.pause=true;}
 const sh=controlButton('shuffle'),rep=controlButton('repeat');
 const shuffle=shuffleMode(sh),repeat=repeatMode(rep);
 cap.shuffle_toggle=!!sh;cap.repeat_toggle=!!rep;
 cap.shuffle_on=cap.shuffle_off=!!sh&&shuffle!==null;
 cap.repeat_all=cap.repeat_one=cap.repeat_off=!!rep&&repeat!==null;
 const title=md?.title||text(bar?.querySelector('.title'));
 const pageType=location.pathname==='/playlist'?'playlist':location.pathname==='/watch'?'watch':'other';
 const playlistTitle=pageType==='playlist'?text(document.querySelector('ytmusic-responsive-header-renderer .title,ytmusic-detail-header-renderer .title')).slice(0,150):'';
 return {title,artist:md?.artist||text(bar?.querySelector('.byline')),album:md?.album||'',
 state:document.querySelector('.ad-showing')?'AD':!v||(!title&&!v.currentSrc)?'UNKNOWN':v.paused?'PAUSED':v.readyState<3?'BUFFERING':'PLAYING',
 position:v&&Number.isFinite(v.currentTime)?v.currentTime:0,duration:v&&Number.isFinite(v.duration)?v.duration:0,capabilities:cap,shuffle,repeat,page_type:pageType,playlist_title:playlistTitle};
 }finally{scanCache=null}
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
   const el=controlButton('shuffle'),before=shuffleMode(el);
   if(!el)throw Error('셔플 버튼 없음');
   if(action==='shuffle_toggle'){
     check(expires);el.click();await sleep(300);
     const after=shuffleMode(controlButton('shuffle'));
     return after===null?'셔플 전환 요청 · 상태 확인 불가':after?'셔플 ON':'셔플 OFF';
   }
   if(before===null)throw Error('셔플 상태 확인 불가: 셔플 전환 버튼 사용');
   const desired=action==='shuffle_on';
   if(before!==desired){check(expires);el.click();await waitFor(()=>shuffleMode(controlButton('shuffle'))===desired,expires,2500);}
   return desired?'셔플 ON 확인':'셔플 OFF 확인';
 }else if(action.startsWith('repeat')){
   const target=action==='repeat_all'?'all':action==='repeat_one'?'one':'off';
   if(action==='repeat_toggle'){
     const el=controlButton('repeat');if(!el)throw Error('반복 버튼 없음');
     check(expires);el.click();await sleep(300);
     const mode=repeatMode(controlButton('repeat'));
     return mode===null?'반복 전환 요청 · 상태 확인 불가':'반복 '+mode;
   }
   for(let i=0;i<3;i++){
     const el=controlButton('repeat'),old=repeatMode(el);
     if(!el||old===null)throw Error('반복 상태 확인 불가: 반복 전환 버튼 사용');
     if(old===target)return '반복 '+target+' 확인';
     check(expires);el.click();
     await waitFor(()=>{const m=repeatMode(controlButton('repeat'));return m!==null&&m!==old},expires,2500);
   }
   if(repeatMode(controlButton('repeat'))!==target)throw Error('반복 설정 확인 실패');
   return '반복 '+target+' 확인';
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
 if(msg.type==='state'){try{respond({ok:true,state:state(),url:location.href})}catch(e){respond({ok:false,state:{error:'플레이어 상태 읽기 실패: '+String(e.message||e).slice(0,120)},url:location.href})}return}
 if(msg.type==='execute'){execute(msg).then(data=>respond({ok:true,...data}),e=>respond({ok:false,error:String(e.message||e).slice(0,200)}));return true}
});
function tick(){try{chrome.runtime.sendMessage({type:'tick'}).catch(()=>{})}catch(e){}}
tick();setInterval(tick,800);
})();
