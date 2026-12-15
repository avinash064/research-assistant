"""Live Mac gateway check. Issue and revoke one temporary key for five public requests."""
import time

import httpx

from ris.scimem import db
from ris.llm import gateway


def main():
    with db.connect(autocommit=True) as c, httpx.Client(base_url='http://127.0.0.1:8780/v1/',timeout=140) as h:
        assert h.get('models').status_code==401
        kid,key=gateway.add_key(c,'temporary deployment check',daily_requests=5)
        try:
            h.headers.update({'Authorization':'Bearer '+key})
            m=h.get('models').json()['data'][0]['id']
            p=dict(model=m,messages=[dict(role='user',content='Explain self-attention for object detection in three sentences.')],temperature=0.2,max_tokens=64)
            for i in range(2):
                t=time.monotonic()
                r=h.post('chat/completions',json=p)
                print(i,m,r.status_code,round(time.monotonic()-t,2),r.json().get('usage'),flush=True)
                assert r.is_success and r.json()['choices']
            for cancel in (False,True):
                with h.stream('POST','chat/completions',json=dict(p,stream=True)) as s:
                    assert s.is_success
                    for line in s.iter_lines():
                        if cancel and line.startswith('data:') and 'content' in line: break
                        if '[DONE]' in line:break
                    assert ('[DONE]' in line) != cancel
                    print('Client disconnected early' if cancel else 'Stream complete', flush=True)
            time.sleep(3)
            rows=c.execute('select status,stream,ttft_ms,total_ms from llm_usage where key_id=%s',(kid,)).fetchall()
            print(rows)
            assert any(r['status']=='cancelled' for r in rows)
            assert h.post('chat/completions',json=dict(p,max_tokens=8)).is_success
            print('Queue recovered after client disconnect')
        finally:
            if not gateway.revoke_key(c,kid):
                raise RuntimeError('Temporary key revocation failed')
            assert h.get('models').status_code==401
            print('Revocation verified')


if __name__ == "__main__":
    main()
