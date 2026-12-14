"""Output interlock. Player commands never own the LED or audio endpoint."""
def guard_target(mute_requested,player_hold,output):
    # Do not mute the session while normal fade-out is still audible.
    return bool((mute_requested or player_hold) and output.get("phase") in ("sleep","error"))

def transition_state(operation,output,guard):
    player=output.get("player",{})
    if output.get("error") or guard.get("error"):return "OUTPUT ERROR"
    if player.get("resume_hold"):return "RESUMING" if player.get("phase")!="error" else "RESUME ERROR"
    if output.get("phase")=="fading_out":return "FADING OUT"
    if output.get("phase")=="fading_in":return "FADING IN"
    if operation.get("mute_requested"):
        if not guard.get("ready",True):return "SLEEP LOCKING"
        if player.get("enabled") and player.get("actual")!="PAUSED":return "SLEEP LOCK · PAUSE WAIT"
        return "SLEEP LOCK"
    if operation.get("blackout_requested"):return "SLEEP"
    return operation.get("mode","ACTIVE")
