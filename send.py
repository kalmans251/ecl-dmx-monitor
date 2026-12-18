"""Standalone RP-52P smoke test. Stop ECL and IPServer before using this CLI."""
import argparse
import json
from pathlib import Path
import time

from speaker import Speaker


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--volume',type=int)
    group.add_argument('--stop',action='store_true')
    group.add_argument('--live',action='store_true')
    group.add_argument('--check',action='store_true')
    parser.add_argument('--seconds',type=int,default=15)
    parser.add_argument('--level',type=int,default=15)
    parser.add_argument('--gain',type=int,default=10)
    parser.add_argument('--config',type=Path,default=Path(__file__).with_name('config.json'))
    args=parser.parse_args()
    if not 1<=args.seconds<=120:
        parser.error('seconds 범위 1~120')
    cfg=json.loads(args.config.read_text(encoding='utf-8')) if args.config.exists() else {}
    speaker=Speaker(cfg)
    if args.check:
        from speaker import adapter_mac
        from rp52p import Link
        link=Link(speaker.pc,speaker.ip,adapter_mac(speaker.pc,speaker.mac))
        try:
            link.open()
            print('로컬 UDP 48888 사용 가능 · 네트워크 송신 없음')
        finally:
            link.close()
        return
    action='stop' if args.stop else 'volume' if args.volume is not None else 'live' if args.live else 'test'
    print(speaker.ip,action,'· 같은 멀티캐스트 그룹에 전달됩니다. live는 PC 전체 소리를 전송합니다.')
    if input('실행하려면 yes 입력: ').strip().lower()!='yes':
        return
    speaker.permit(True,1)
    speaker.apply(dict(action=action,level=args.volume if action=='volume' else args.level,gain=args.gain))
    speaker.thread.start()
    capture=None
    try:
        if args.live:
            from audio import Spectrum
            import threading
            capture=Spectrum()
            capture.speaker=speaker
            threading.Thread(target=capture.run,daemon=True).start()
        until=time.monotonic()+ (args.seconds if args.live else 5 if action=='test' else 2)
        last=None
        while time.monotonic()<until:
            speaker.permit(True,1)
            time.sleep(.08)
            state=speaker.state()
            info=(state['status'],state['reported'],state['ack'])
            if info!=last:
                print('상태 / 보고 음량 / ACK:',*info)
                last=info
            if state['error']:
                raise SystemExit(state['error'])
            if action in ('volume','stop') and state['ack'] is not None:
                break
            if action=='test' and state['mode']=='off' and state['status'].startswith('정지'):
                break
    except KeyboardInterrupt:
        print('중지 요청')
    finally:
        if capture is not None:
            capture.stop.set()
            if capture.error: print(capture.error)
        speaker.close()
        state=speaker.state()
        print(state['status'],state['packets'],'프레임',state['error'])


if __name__=='__main__':
    main()
