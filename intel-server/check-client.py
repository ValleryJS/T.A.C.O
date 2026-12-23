"""Cross-language loopback smoke test. Uses only synthetic IDs and temporary keys."""
from pathlib import Path
import os
import socket
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from betty.intel_network import request, scope, parse_intel


def main():
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, SENTINEL_DB=str(Path(folder)/'test.sqlite'))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            env['PORT'] = str(sock.getsockname()[1])
        cmd = ['node', str(Path(__file__).with_name('server.mjs'))]
        key = subprocess.check_output(cmd+['issue-key'], env=env, text=True).strip()
        service = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        try:
            assert 'listening' in service.stdout.readline()
            host = 'http://127.0.0.1:'+env['PORT']
            query = scope('synthetic-shard','NyxSolarSystem','RR_JP_NyxCastra').body()
            assert parse_intel(request(host,'','intel',query)).system.level=='UNKNOWN'
            try:request(host,'','incidents',{**query,'kind':'missile'})
            except ValueError:pass
            else:raise AssertionError('Unauthenticated contribution was allowed')
            assert request(host,key,'heartbeat',{'shard':query['shard'],'system':query['system']})['accepted']
            assert parse_intel(request(host,'','intel',query)).system.contributors==1
            assert parse_intel(request(host,'','intel',query)).system.effective_level=='UNKNOWN'
            assert request(host,key,'incidents',{**query,'kind':'missile'})['accepted']
            assert parse_intel(request(host,'','intel',query)).location.level=='ELEVATED'
            assert request(host,key,'manual-incidents',{**query,'kind':'gate_camping'})['accepted']
            manual=parse_intel(request(host,'','intel',query)).location
            assert manual.manual_total==1 and manual.total==1 and manual.manual_level=='ELEVATED'
            print('Python client ↔ Node API loopback integration passed')
        finally:
            service.terminate()
            service.wait(timeout=10)


if __name__=='__main__':
    main()
