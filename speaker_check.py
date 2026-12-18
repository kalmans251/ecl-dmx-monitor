"""Describe RP-52P traffic offline. Does not save audio or print payloads."""
import argparse
import ipaddress
import shutil
import statistics
import subprocess
from collections import Counter, defaultdict
from pathlib import Path


def summarize(rows, pc, speaker):
    streams = defaultdict(list)
    for row in rows:
        fields = row.rstrip('\r\n').split('\t')
        if len(fields) != 8:
            continue
        stamp, src, dst, udp_src, udp_dst, tcp_src, tcp_dst, size = fields
        try:
            target = ipaddress.ip_address(dst)
            if speaker not in (src, dst) and not (
                    src == pc and (target.is_multicast or dst.endswith('.255'))):
                continue
            kind = 'UDP' if udp_src else 'TCP'
            key = (kind, src, udp_src or tcp_src, dst, udp_dst or tcp_dst)
            streams[key].append((float(stamp), int(size)))
        except ValueError:
            continue
    for key, packets in sorted(streams.items(), key=lambda item: -len(item[1])):
        kind, src, sport, dst, dport = key
        times, sizes = zip(*packets)
        gaps = [1000*(b-a) for a, b in zip(times, times[1:])]
        median = f'{statistics.median(gaps):.2f}ms' if gaps else '-'
        yield (f'{kind} {src}:{sport} -> {dst}:{dport}  n={len(times)} '
               f'median={median}  frame bytes={Counter(sizes).most_common(3)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    parser.add_argument('--pc', type=ipaddress.IPv4Address, default='192.168.1.31')
    parser.add_argument('--speaker', type=ipaddress.IPv4Address, default='192.168.1.104')
    args = parser.parse_args()
    exe = shutil.which('tshark') or r'C:\Program Files\Wireshark\tshark.exe'
    if not Path(exe).is_file():
        parser.error('Wireshark의 TShark 구성 요소를 설치하세요.')
    cmd = [exe, '-n', '-r', str(args.capture.resolve()), '-Y', 'ip && (udp || tcp)',
           '-T', 'fields', '-E', 'occurrence=f']
    for field in ('frame.time_relative', 'ip.src', 'ip.dst', 'udp.srcport',
                  'udp.dstport', 'tcp.srcport', 'tcp.dstport', 'frame.len'):
        cmd.extend(['-e', field])
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as process:
        lines = list(summarize(process.stdout, str(args.pc), str(args.speaker)))
        if process.wait():
            parser.error('캡처 파일을 읽지 못했습니다.')
    print('\n'.join(lines) or '해당 통신 없음. 캡처 어댑터와 IP를 확인하세요.')


if __name__ == '__main__':
    main()
