'use strict';
const $=id=>document.getElementById(id);
(async()=>{const s=await chrome.storage.local.get(['port','token','player']);$('port').value=s.port||8080;$('token').value=s.token||'';$('status').textContent=s.player?'연결 대상 탭 지정됨':'미연결'})();
$('connect').onclick=async()=>{try{const r=await chrome.runtime.sendMessage({type:'pair',port:Number($('port').value),token:$('token').value.trim()});$('status').textContent=r.error||'연결 요청 완료. 모니터링 화면에서 상태 확인.'}catch(e){$('status').textContent=e.message}};
$('disconnect').onclick=async()=>{await chrome.runtime.sendMessage({type:'unpair'});$('status').textContent='연결 해제됨'};
