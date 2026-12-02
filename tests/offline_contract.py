"""Run the original contract checker with a local HTTP mock, never a hosted model.

Usage: .venv/bin/python -B tests/offline_contract.py --db claims.duckdb
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True)
    parser.add_argument('--as-of', default='2026-11-30')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            last = payload['messages'][-1]
            if payload['tool_choice'] == {'type':'function','function':{'name':'final_answer'}}:
                records = [json.loads(m['content']) for m in payload['messages'] if m['role']=='tool']
                identifier = next(r['result_id'] for r in reversed(records) if 'result_id' in r)
                name = 'final_answer'
                arguments = {'status':'answered','answer':'The executed inventory follows.',
                    'result_ids':[identifier],'assumptions':[],
                    'facts':[{'result_id':identifier,'row':0,'column':'drugs'}]}
            elif last['role'] == 'tool' and 'result_id' in json.loads(last['content']):
                # Reproduce the live provider's legal auto completion. The next
                # request must select the named final tool, not repeat auto.
                body = json.dumps({'choices':[{'message':{'role':'assistant','content':'The inventory is ready.'},
                                               'finish_reason':'stop'}]}).encode()
                self.send_response(200)
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            else:
                name = 'run_sql'
                arguments = {'sql':'SELECT count(*) AS drugs FROM drug',
                             'assumptions':['All stored drug rows are counted.']}
            message = {'role':'assistant','tool_calls':[{'id':'offline_'+name,'type':'function',
                       'function':{'name':name,'arguments':json.dumps(arguments)}}]}
            body = json.dumps({'choices':[{'message':message,'finish_reason':'tool_calls'}]}).encode()
            self.send_response(200)
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1',0), Handler)
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        # Override inherited provider settings; load no private configuration file.
        child_env = dict(os.environ, MODEL_NAME='offline-contract', MODEL_API_KEY='',
            MODEL_BASE_URL=f'http://127.0.0.1:{server.server_port}/v1', MODEL_SEND_STORE='false',
            PYTHONDONTWRITEBYTECODE='1', PATH=str(Path(sys.executable).parent)+os.pathsep+os.environ.get('PATH',''))
        result = subprocess.run([sys.executable,str(root/'check_contract.py'),'--db',str(Path(args.db).resolve()),
                                 '--as-of',args.as_of],cwd=root,env=child_env,timeout=30)
        return result.returncode
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    sys.exit(main())
