"""Synthetic process-level consumer regression. No model or real user data."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import tempfile


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--binary', required=True, type=Path)
    p.add_argument('--contract', required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    a = p.parse_args()
    checks = []
    with tempfile.TemporaryDirectory(prefix='edge-node-synthetic-') as temp:
        root = Path(temp)
        for dimension in (1024, 4096):
            cfg = dict(state_dir=str(root / f'state-{dimension}'), contract_file=str(a.contract.resolve()),
                       projection_key='synthetic-node-projection', sketch_key='synthetic-node-sketch',
                       owner_key='synthetic-node-owner', raw_dimension=dimension)
            config = root / 'owner.json'

            def write_config(value):
                config.write_text(json.dumps(value))
                config.chmod(0o600)

            def invoke(lines, ok=True):
                result = subprocess.run([str(a.binary.resolve()), '--config', str(config)],
                                        input='\n'.join(json.dumps(x) if isinstance(x, dict) else x for x in lines)+'\n',
                                        capture_output=True, text=True, timeout=30)
                assert (result.returncode == 0) == ok, (result.returncode, result.stderr)
                if ok:
                    assert result.stderr == '', result.stderr
                else:
                    assert 'synthetic-node-' not in result.stderr and str(root) not in result.stderr
                return [json.loads(s) for s in result.stdout.splitlines()]

            write_config(cfg)
            event = dict(Source='owner', Timestamp='2026-11-16T10:00:00Z', Topic='architecture-review',
                         Text='星海七号架构评审在B座402室举行。')
            query = dict(Text='星海七号架构评审在哪个房间举行？', RouteMode=0)
            malformed = ['{"op":"plan","query":{"RouteMode":'+v+'}}' for v in ('B125','-21.5','021.5','21.')]
            first = invoke([dict(op='status'), dict(op='learn',event=event), *malformed,
                            dict(op='plan',query=query), dict(op='status')])
            assert first[1]['result']['Committed'] and first[1]['result']['Generation']==1
            assert all(not v['ok'] for v in first[2:6])
            plan = first[-2]['result']; after = first[-1]['result']
            assert plan['RoutedSlots']>0 and '402' in plan['Capsule']
            assert hashlib.sha256(plan['Capsule'].encode()).hexdigest()==plan['CapsuleHash']
            assert after['HotDigest']!=first[0]['result']['HotDigest']
            fresh = invoke([dict(op='plan',query=query),dict(op='status'),
                            dict(op='plan',query=dict(Text='2 + 2 = ?',RouteMode=0))])
            # Native StateVersion is an instance-local stale-plan fence, not a
            # persisted generation number. Compare every durable field and the
            # actual capsule, and require matching fences within the new instance.
            def without_instance_version(value):
                return {k:v for k,v in value.items() if k!='StateVersion'}
            assert without_instance_version(fresh[0]['result'])==without_instance_version(plan)
            assert without_instance_version(fresh[1]['result'])==without_instance_version(after)
            assert fresh[0]['result']['StateVersion']==fresh[1]['result']['StateVersion']>0
            assert fresh[2]['result']['RoutedSlots']==0
            checks.append(f'{dimension}: learn/commit/EOF/restart/readout/hash/ZERO_GATE/malformed')
            # One process owns this state directory until its native holder exits.
            holder = subprocess.Popen([str(a.binary.resolve()),'--config',str(config)],
                                      stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                holder.stdin.write('{"op":"status"}\n');holder.stdin.flush()
                assert json.loads(holder.stdout.readline())['ok']
                invoke([dict(op='status')],ok=False)
                holder.send_signal(signal.SIGTERM)
                _,stderr=holder.communicate(timeout=10)
                assert holder.returncode==0 and stderr==''
            finally:
                if holder.poll() is None:
                    holder.kill();holder.wait()
            assert without_instance_version(invoke([dict(op='status')])[0]['result'])==without_instance_version(after)
            checks.append(f'{dimension}: exclusive process owner/SIGTERM/reopen')
            wrong=dict(cfg,owner_key='synthetic-other-owner');write_config(wrong)
            invoke([dict(op='status')],ok=False)
            write_config(cfg)
            assert without_instance_version(invoke([dict(op='plan',query=query)])[0]['result'])==without_instance_version(plan)
            # Continue learning after restoring into a new OS process.
            clue=dict(event,Timestamp='2026-11-16T11:00:00Z',Text='新的会议记录补充说明：星海七号架构评审在B座402室举行。')
            replay=invoke([dict(op='reinterpret',event=clue)])
            assert replay[0]['result']['Committed'] and replay[0]['result']['Generation']==2
            assert invoke([dict(op='status')])[0]['result']['Generation']==2
            checks.append(f'{dimension}: wrong-owner rejection/reinterpret/restart')
            config.chmod(0o644)
            invoke([dict(op='status')],ok=False)
            write_config(dict(cfg,contract_file=str(root/'bad-contract.json')))
            (root/'bad-contract.json').write_text(a.contract.read_text().replace('9.3.0-native-ca','9.3.0-wrong'))
            invoke([dict(op='status')],ok=False)
            checks.append(f'{dimension}: config permissions/exact contract rejection')
    report=dict(schema='edgestudio.daemon.synthetic-process-smoke.v1',passed=True,
                model_executed=False,device_deployment='OPEN',checks=checks)
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))


if __name__=='__main__':
    main()
