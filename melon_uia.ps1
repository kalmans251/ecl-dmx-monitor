param([ValidateSet('status','play','pause','stop','next','previous')][string]$Action='status')
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
function Output($obj) { ConvertTo-Json -InputObject $obj -Depth 7 -Compress }
$result=@{provider='Melon';backend='UI Automation';connected=$false;capabilities=@{};state='UNKNOWN';sessions=@();controls=@();position=$null;duration=$null}
try {
    $wins=@(Get-Process -Name 'Melon Player' -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle })
    $result.sessions=@($wins | ForEach-Object { "$($_.Id): $($_.MainWindowTitle)" })
    if($wins.Count -ne 1){throw 'Melon Player 메인 창이 하나만 열려 있어야 합니다.'}
    $proc=$wins[0]
    $result.connected=$true
    $result.app='Melon Player.exe'
    $result.window_title=$proc.MainWindowTitle
    $parts=$proc.MainWindowTitle -split ' - '
    if($parts.Count -ge 2) {
        $result.title=($parts[0..($parts.Count-2)] -join ' - ')
        $result.artist=$parts[-1]
    } else { $result.title=$proc.MainWindowTitle }
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
    $root=[System.Windows.Automation.AutomationElement]::FromHandle($proc.MainWindowHandle)
    if($root.Current.ProcessId -ne $proc.Id){throw '대상 프로세스가 변경되었습니다.'}
    $condition=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Button)
    $nodes=$root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)
    $names=@{
        play=@('재생','Play');pause=@('일시정지','일시 정지','일시중지','일시 중지','Pause')
        stop=@('정지','Stop');next=@('다음 곡','다음곡','다음 트랙','Next','Next track')
        previous=@('이전 곡','이전곡','이전 트랙','Previous','Previous track')
    }
    $matches=@{}
    foreach($key in $names.Keys){$matches[$key]=@()}
    $dump=@()
    foreach($node in $nodes){
        try {
            $cur=$node.Current
            $name=$cur.Name.Trim()
            $invoke=$null
            $invokable=$node.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$invoke)
            if($dump.Count -lt 100){$dump+=@{name=$name;id=$cur.AutomationId;help=$cur.HelpText;enabled=$cur.IsEnabled;offscreen=$cur.IsOffscreen;invoke=$invokable}}
            if($cur.ProcessId -ne $proc.Id -or -not $cur.IsEnabled -or $cur.IsOffscreen -or -not $invokable){continue}
            foreach($key in $names.Keys){if($names[$key] -contains $name){$matches[$key]+=@($node)}}
        }catch{}
    }
    $result.controls=$dump
    foreach($key in $names.Keys){$result.capabilities[$key]=($matches[$key].Count -eq 1)}
    # No guessing from title or audio activity: only mutually exclusive named controls.
    if($result.capabilities.pause -and $matches.play.Count -eq 0){$result.state='PLAYING';$result.state_source='visible pause button'}
    elseif($result.capabilities.play -and $matches.pause.Count -eq 0){$result.state='PAUSED';$result.state_source='visible play button'}
    $result.control_ready=($result.capabilities.play -or $result.capabilities.pause)
    if(-not $result.control_ready){$result.error='멜론 창 인식 성공. 재생/일시정지 접근성 버튼 미확인. 진단 결과를 확인하세요.'}
    if($Action -ne 'status'){
        if(-not $result.capabilities[$Action]){throw '해당 명령의 접근성 버튼을 유일하게 확인하지 못했습니다.'}
        # Re-check process and element immediately before a single invoke.
        $target=$matches[$Action][0]
        $now=$target.Current
        if($now.ProcessId -ne $proc.Id -or -not $now.IsEnabled -or $now.IsOffscreen -or $names[$Action] -notcontains $now.Name.Trim()){throw '버튼 상태가 변경되었습니다.'}
        $pattern=$target.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
        $pattern.Invoke()
        Output @{accepted=$true;message='멜론 접근성 버튼 호출 완료 · 실제 재생 상태 확인 필요'}
    }else{Output $result}
}catch{
    if($Action -ne 'status'){Output @{error=$_.Exception.Message};exit 1}
    $result.error=$_.Exception.Message
    Output $result
}
