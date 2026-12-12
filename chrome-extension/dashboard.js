'use strict';
// A dashboard heartbeat wakes the extension while the music tab is hidden.
// It never reads credentials, sends commands, or changes unrelated pages.
(()=>{if(location.pathname!=='/'||!document.querySelector('meta[name="ecl-monitor"][content="1"]'))return;
const tick=()=>{try{chrome.runtime.sendMessage({type:'dashboard-tick'}).catch(()=>{})}catch(e){}};
tick();setInterval(tick,800);
document.addEventListener('visibilitychange',tick);
})();
