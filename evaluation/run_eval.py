"""One-command evaluation: historical observations (default), saved output, or opt-in live CLI.

No provider is contacted unless --mode live is explicitly selected.
"""
import argparse
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import duckdb

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
ALIASES = {'claim_count': {'claim_count','claims','count','n'},
           'net_myr': {'net_myr','total_myr','total_net_myr','total_net_amount_myr'},
           'net_sgd': {'net_sgd','net_amount','total_sgd','total_net_sgd'}}


def read_json(path):
    return json.loads(path.read_text(), parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=lambda v: float(v) if isinstance(v, Decimal) else str(v))+'\n')


def compute_expected(db, cases):
    parts = re.split(r'^-- name: (T[0-9]+)\s*$', (HERE/'oracles.sql').read_text(), flags=re.M)
    queries = dict(zip(parts[1::2],parts[2::2]))
    expected = {}
    with duckdb.connect(str(db), read_only=True) as connection:
        for case in cases:
            query = queries[case['id']]
            cursor = connection.execute(query, {'as_of':case['as_of']} if '$as_of' in query else {})
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchall()
            if len(rows) != 1:
                raise ValueError('Expected scalar oracle row.')
            expected[case['id']] = dict(zip(columns,rows[0]))
    return expected


def numbers_match(metrics, expected):
    for name, target in expected.items():
        value = metrics.get(name)
        if type(value) not in (int,float) or not math.isfinite(value):
            return False
        tolerance = Decimal('0.01') if name.startswith('net_') else Decimal(0)
        if abs(Decimal(str(value))-Decimal(str(target))) > tolerance:
            return False
    return True


def grade_observation(observation, expected, case):
    if observation.get('status') is None:
        return False, 'unavailable'
    if observation.get('status') != case['expected_status']:
        return False, 'wrong_status'
    if not numbers_match(observation.get('metrics',{}),expected):
        return False, 'wrong_or_missing_figures'
    if observation.get('validated_native_final') is not True:
        return False, 'no_verified_native_final'
    if any(observation.get('scope',{}).get(k) != v for k,v in case['scope'].items()):
        return False, 'scope_requires_review'
    return True, 'passed'


def grade_answer(answer, events, expected, case):
    """Conservative numerical/contract/scope check, not an LLM prose judge."""
    if not isinstance(answer,dict) or answer.get('status') != case['expected_status']:
        return False, 'wrong_status'
    if (not isinstance(answer.get('answer'),str) or not answer['answer'].strip()
            or not isinstance(answer.get('tables'),list) or not answer.get('sql') or not answer.get('assumptions')):
        return False, 'missing_contract_or_provenance'
    metrics = {}
    scalars = []
    for table in answer['tables']:
        if not isinstance(table,dict) or not isinstance(table.get('columns'),list) or not isinstance(table.get('rows'),list):
            return False, 'invalid_table'
        for row in table['rows']:
            if not isinstance(row,list) or len(row) != len(table['columns']):
                return False, 'invalid_row'
            for column,value in zip(table['columns'],row):
                if type(value) in (int,float):
                    scalars.append(value)
                    for name, aliases in ALIASES.items():
                        if isinstance(column,str) and column.lower().replace(' ','_') in aliases:
                            if name in metrics and metrics[name] != value:
                                return False, 'conflicting_figures'
                            metrics[name] = value
    if len(expected) == 1 and len(scalars) == 1:
        metrics = {next(iter(expected)):scalars[0]}
    if not numbers_match(metrics,expected):
        return False, 'wrong_or_missing_figures'
    accepted = [e.get('content') for e in events if e.get('name') == 'final_answer' and e.get('type') == 'tool_result']
    if answer not in accepted:
        return False, 'no_verified_native_final'
    scopes = [e.get('content',{}).get('evidence',{}).get('scope',{}) for e in events
              if e.get('type') == 'tool_result' and 'result_id' in e.get('content',{})]
    if not any(all(scope.get(k) == v for k,v in case['scope'].items()) for scope in scopes):
        return False, 'scope_requires_review'
    # T03 also requests a reference-date disclosure. The validator checks role;
    # accepted facts render the visit window. Rich alternative prose needs review.
    if case['id'] == 'T03' and case['as_of'] not in answer['answer']:
        return False, 'reference_date_requires_review'
    return True, 'passed'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['historical','replay','live'],default='historical')
    parser.add_argument('--db',default=os.environ.get('CLAIMS_DB'))
    parser.add_argument('--input-dir',type=Path)
    parser.add_argument('--output-dir',type=Path,default=HERE/'results')
    parser.add_argument('--summary',type=Path,default=ROOT/'eval_summary.json')
    parser.add_argument('--write-expected',action='store_true')
    args = parser.parse_args()
    if not args.db or not Path(args.db).is_file():
        parser.error('Set CLAIMS_DB or --db to an existing DuckDB file.')
    if args.mode == 'replay' and args.input_dir is None:
        parser.error('--mode replay requires --input-dir.')
    cases = read_json(HERE/'cases.json')
    expected = compute_expected(Path(args.db),cases)
    # JSON-normalize decimals to the same representation used in answer tables.
    expected = json.loads(json.dumps(expected,default=float))
    gold = HERE/'expected_answers.json'
    if args.write_expected:
        write_json(gold, {'database_sha256':hashlib.sha256(Path(args.db).read_bytes()).hexdigest(),
                          'expected':expected})
    if not gold.exists() or read_json(gold)['expected'] != expected:
        parser.error('Independent SQL differs from expected_answers.json; review the database/oracles, then explicitly use --write-expected.')
    historical = read_json(HERE/'historical_observations.json')
    if args.mode == 'historical' and hashlib.sha256(Path(args.db).read_bytes()).hexdigest() != historical['database_sha256']:
        parser.error('Historical observations belong to a different database; use replay/live with new expectations.')
    observations = historical['cases']
    if args.mode == 'live' and any((args.output_dir/(c['id']+suffix)).exists() for c in cases for suffix in ['.answer.json','.trace.jsonl']):
        parser.error('Live output files already exist; select a fresh --output-dir to preserve previous attempts.')
    reports = []
    for case in cases:
        identifier = case['id']
        observation = observations.get(identifier,{})
        if args.mode == 'historical':
            passed, reason = grade_observation(observation,expected[identifier],case)
        else:
            directory = args.input_dir if args.mode == 'replay' else args.output_dir
            if args.mode == 'live':
                directory.mkdir(parents=True,exist_ok=True)
                # Explicit user-selected live mode only; credentials never printed.
                child_env = dict(os.environ, CLAIMS_DB=str(Path(args.db).resolve()),
                                 TRACE_FILE=str((directory/(identifier+'.trace.jsonl')).resolve()))
                try:
                    proc = subprocess.run([sys.executable,str(ROOT/'run_agent.py'),'--question',case['question'],
                                           '--as-of',case['as_of']],cwd=ROOT,env=child_env,
                                          capture_output=True,text=True,timeout=120)
                    (directory/(identifier+'.answer.json')).write_text(proc.stdout)
                    (directory/(identifier+'.exit-code.txt')).write_text(str(proc.returncode)+'\n')
                    if proc.returncode != 0:
                        reports.append({'id':identifier,'passed':False,'reason':'command_exit'})
                        print('FAIL',identifier,'command_exit')
                        continue
                    # Do not persist arbitrary stderr/provider text into submission artifacts.
                except subprocess.TimeoutExpired:
                    reports.append({'id':identifier,'passed':False,'reason':'timeout'})
                    print('FAIL',identifier,'timeout')
                    continue
            try:
                answer = read_json(directory/(identifier+'.answer.json'))
                events = [json.loads(s) for s in (directory/(identifier+'.trace.jsonl')).read_text().splitlines()]
                passed, reason = grade_answer(answer,events,expected[identifier],case)
            except (OSError,ValueError,TypeError,KeyError):
                passed, reason = False, 'unavailable_or_invalid_artifact'
        report = {'id':identifier,'passed':passed,'reason':reason,'expected':expected[identifier]}
        if args.mode == 'historical':
            report['historical_observation'] = observation
        reports.append(report)
        print('PASS' if passed else 'FAIL',identifier,reason)
    summary = {'questions':len(cases),'passed':sum(r['passed'] for r in reports),
               'mode':args.mode,'evaluated':sum(r['reason'] not in {'unavailable','unavailable_or_invalid_artifact'} for r in reports),
               'note':('Historical log observations, not a fresh current-model benchmark; unavailable results are not passes.'
                       if args.mode == 'historical' else 'Conservative numerical/scope checks; manually review money SQL, prose and business assumptions.')}
    write_json(args.summary,summary)
    write_json(args.output_dir/(args.mode+'_report.json'),{'summary':summary,'cases':reports})
    return 0  # Evaluation completion is successful even when model cases fail.


if __name__ == '__main__':
    sys.exit(main())
