'use strict';
(()=>{
const $=id=>document.getElementById(id);
const ID=/^[A-Za-z0-9_-]{11}$/;
const LIST=/^[A-Za-z0-9_-]{2,150}$/;
function parseLink(raw){
 const v=raw.trim();if(ID.test(v))return {video:v};
 let u;try{u=new URL(v)}catch(e){throw Error('YouTube 영상 또는 재생목록 URL을 입력하세요.')}
 if(u.protocol!=='https:'||u.username||u.password||u.port||!['youtube.com','www.youtube.com','m.youtube.com','music.youtube.com','youtu.be'].includes(u.hostname))throw Error('공식 YouTube HTTPS 링크만 지원합니다.');
 const list=u.searchParams.get('list');
 if(list!==null){
  if(!LIST.test(list))throw Error('재생목록 ID 오류');
  if(/^(RD|UL|LL|WL)/.test(list))throw Error('자동 믹스·개인 목록은 지원하지 않습니다. 공개 고정 재생목록 링크를 사용하세요.');
  return {list};
 }
 const video=u.hostname==='youtu.be'?u.pathname.slice(1):u.pathname==='/watch'?u.searchParams.get('v'):/^\/(?:shorts|live|embed)\//.test(u.pathname)?u.pathname.split('/')[2]:null;
 if(!ID.test(video||''))throw Error('영상 또는 재생목록 ID가 없습니다.');
 return {video};
}
let player=null,ready=false,selected=null,shuffle=false,loop=false,loaded=false,visible=true,failed=false,initTimer=null;
const message=s=>$('ytMessage').textContent=s;
const status=s=>$('ytStatus').textContent=s;
const buttons=[...document.querySelectorAll('[data-yt]')];
function last(){try{return localStorage.getItem('eclYouTubeLink')||''}catch(e){return ''}}
function save(raw){try{localStorage.setItem('eclYouTubeLink',raw)}catch(e){}}
function renderButtons(){
 const can=ready&&!!selected&&!failed;
 for(const b of buttons){
   const a=b.dataset.yt;
   b.disabled=!can||(['previous','next','shuffle','loop','first'].includes(a)&&!selected?.list);
   b.classList.toggle('media-active',a==='shuffle'?shuffle:a==='loop'?loop:false);
   if(a==='shuffle')b.textContent='셔플 '+(shuffle?'ON':'OFF');
   if(a==='loop')b.textContent='전체 반복 '+(loop?'ON':'OFF');
 }
 $('ytLoad').disabled=!ready;$('ytRestore').disabled=!ready||!last();
}
function cue(raw){
 try{
  if(!ready)throw Error('공식 플레이어 초기화 중입니다.');
  const src=parseLink(raw);
  selected=src;failed=false;loaded=false;shuffle=false;loop=false;
  player.setLoop(false);
  if(src.list)player.cuePlaylist({listType:'playlist',list:src.list,index:0,startSeconds:0});
  else player.cueVideoById(src.video);
  save(raw);$('ytUrl').value=raw;
  $('ytOriginal').href=src.list?'https://www.youtube.com/playlist?list='+encodeURIComponent(src.list):'https://www.youtube.com/watch?v='+encodeURIComponent(src.video);
  $('ytOriginal').hidden=false;
  status('목록 로딩');message('공식 플레이어에서 불러오는 중입니다. 준비되면 재생을 누르세요.');
  renderButtons();
 }catch(e){message(e.message)}
}
function onScreen(){return !document.hidden&&visible&&(!document.fullscreenElement||document.fullscreenElement.contains($('ytFrame')))}
function enforceVisibility(){if(ready&&!onScreen())try{if([1,3].includes(player.getPlayerState()))player.pauseVideo()}catch(e){}}
function stateChange(e){
 const st=e.data;
 status(({[-1]:'재생 대기',0:'재생 완료',1:'재생 중',2:'일시정지',3:'버퍼링',5:'재생 준비'})[st]||'상태 확인');
 if(st===5||st===1){loaded=true;failed=false;message('공식 YouTube 플레이어 · 재생 제어 가능');renderButtons()}
 if(st===1||st===3)enforceVisibility();
}
function onError(e){
 const reasons={2:'잘못된 영상 또는 재생목록 ID',5:'HTML5 재생 오류',100:'삭제되었거나 비공개인 영상',101:'외부 삽입 금지',150:'외부 삽입 금지',153:'Referer 또는 플레이어 식별 오류'};
 failed=true;status('재생 오류 '+e.data);message((reasons[e.data]||'공식 플레이어 재생 실패')+' · 원본에서 확인하거나 다른 공개 목록을 불러오세요.');renderButtons();
}
window.onYouTubeIframeAPIReady=()=>{
 try{
  player=new YT.Player('ytPlayer',{width:'100%',height:'100%',playerVars:{autoplay:0,controls:1,playsinline:1,origin:location.origin},events:{onReady:e=>{clearTimeout(initTimer);ready=true;const iframe=e.target.getIframe();iframe.title='YouTube 공식 영상 플레이어';iframe.referrerPolicy='strict-origin-when-cross-origin';status('연결됨');message('영상·공개 재생목록 링크를 입력하세요.');renderButtons()},onStateChange:stateChange,onError,onAutoplayBlocked:()=>message('브라우저 자동재생 제한: 공식 플레이어의 재생 버튼을 직접 누르세요.')}});
 }catch(e){clearTimeout(initTimer);status('초기화 실패');message(e.message)}
};
$('ytForm').onsubmit=e=>{e.preventDefault();cue($('ytUrl').value.trim())};
$('ytRestore').onclick=()=>{const raw=last();if(raw)cue(raw)};
for(const b of buttons)b.onclick=()=>{
 if(!ready||!selected||failed)return;
 try{
  const a=b.dataset.yt;
  if(a==='play'){if(!onScreen())throw Error('영상 플레이어가 보이는 상태에서 재생하세요.');player.playVideo()}
  else if(a==='pause')player.pauseVideo();
  else if(a==='stop')player.stopVideo();
  else if(a==='previous'||a==='next'||a==='first'){
   if(!loaded||!player.getPlaylist()?.length)throw Error('재생목록 로딩이 끝난 후 사용하세요.');
   if(!onScreen())throw Error('영상 플레이어가 보이는 상태에서 재생하세요.');
   if(a==='previous')player.previousVideo();else if(a==='next')player.nextVideo();else player.playVideoAt(0);
  }else if(a==='shuffle'){if(!loaded||!player.getPlaylist()?.length)throw Error('목록을 먼저 불러오세요.');player.setShuffle(!shuffle);shuffle=!shuffle;}
  else if(a==='loop'){player.setLoop(!loop);loop=!loop;}
  renderButtons();
 }catch(e){message(e.message)}
};
const fmt=n=>Number.isFinite(n)&&n>=0?Math.floor(n/60).toString().padStart(2,'0')+':'+Math.floor(n%60).toString().padStart(2,'0'):'--:--';
$('ytSeek').onchange=()=>{if(ready&&loaded&&onScreen())try{player.seekTo(Number($('ytSeek').value),true)}catch(e){message(e.message)}};
setInterval(()=>{
 if(!ready)return;
 try{
  const duration=player.getDuration()||0,pos=player.getCurrentTime()||0;
  $('ytProgress').max=duration||1;$('ytProgress').value=pos;$('ytPosition').textContent=fmt(pos);$('ytDuration').textContent=duration?fmt(duration):'--:--';
  const seek=$('ytSeek');seek.disabled=!loaded||failed||duration<=0;if(document.activeElement!==seek){seek.max=duration||1;seek.value=pos}
  const list=selected?.list?player.getPlaylist():null,idx=player.getPlaylistIndex();
  $('ytQueue').textContent=list?.length?'재생목록 '+(idx>=0?idx+1:'—')+' / '+list.length:'재생목록 —';
  enforceVisibility();
 }catch(e){}
},500);
document.addEventListener('visibilitychange',enforceVisibility);
document.addEventListener('fullscreenchange',enforceVisibility);
window.addEventListener('pagehide',()=>{if(ready)try{player.pauseVideo()}catch(e){}});
if('IntersectionObserver' in window)new IntersectionObserver(entries=>{visible=entries[0].isIntersecting&&entries[0].intersectionRatio>=.25;enforceVisibility()},{threshold:[0,.25]}).observe($('ytFrame'));
if(last())$('ytUrl').value=last();
const script=document.createElement('script');script.src='https://www.youtube.com/iframe_api';script.async=true;
script.onerror=()=>{clearTimeout(initTimer);status('연결 실패');message('YouTube API 로딩 실패 · 인터넷 연결 확인 후 페이지를 새로고침하세요.')};
initTimer=setTimeout(()=>{if(!ready){status('연결 지연');message('YouTube API 초기화가 지연됩니다. 네트워크 및 브라우저 설정을 확인하세요.')}},15000);
document.head.append(script);
})();
