"""Permanent offline regressions for Round 005.3; no hosted model or credentials."""

from copy import deepcopy
from datetime import date, timedelta
from email.utils import format_datetime
from io import BytesIO
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from agent import answer_question
from agent_tools import AgentTools
from answer_validation import AnswerError, ResultLedger
from business_rules import DataQualityError, reporting_window
from evidence_dates import normalize_date
from llm_client import ChatClient, ModelConfig, ModelError, ModelHTTPError, _safe_http_error
from semantic_layer import ClaimsAnalytics
from sql_tool import sql_session
from sql_safety import SQLSafetyError
from test_agent import FakeClient, call, final
import test_layers as layers


COUNT = {"kind": "count", "metric": "claim_count", "unit": "claims", "label": "Claim count"}
MONEY = {"kind": "money", "metric": "net_amount", "unit": "SGD", "label": "Net claim amount"}


class EvidenceTests(unittest.TestCase):
    setUp = layers.SyntheticTests.setUp
    change = layers.SyntheticTests.change

    def ledger(self, result):
        ledger = ResultLedger(self.as_of)
        ledger.add(result, [c for c in ("net_amount", "average_claim_size", "drug_cost") if c in result["columns"]])
        return ledger

    def executed(self, sql, columns=None, groups=()):
        with sql_session() as session:
            result = session.execute(sql)
            result.update(sql=session.statements.copy(), assumptions=[], evidence={
                "columns": deepcopy(columns or {}), "groups": list(groups),
                "scope": {"status": "all", "temporal_scope": "historical"}})
        return result

    def finish(self, ledger, answer, *, assumptions=(), status="answered", facts=None, ids=None):
        args = dict(status=status, answer=answer, result_ids=list(ledger.results) if ids is None else ids,
                    assumptions=list(assumptions))
        if facts is not None:
            args["facts"] = facts
        return ledger.finalize(args)

    def test_round_0053_regression_matrix(self):
        """All 28 old-behavior cases plus the new contextual reference capability."""
        report = self.analytics.report(measures=("claim_count",), status="all")
        h = self.ledger(report)
        n = report["rows"][0][0]
        monthly = self.ledger(self.analytics.report(dimensions=("month",), measures=("claim_count",),
                              period="last_n_months", months=12, status="all"))
        x = self.ledger(self.executed('SELECT 7 AS claim_count,59629.00::DECIMAL(18,2) AS net_amount',
                                      {"claim_count": COUNT, "net_amount": MONEY}))
        i = self.ledger(self.executed('SELECT 59629 AS provider_id,7 AS claim_count',
                                      {"claim_count": COUNT}, ["provider_id"]))
        g = self.ledger(self.executed("SELECT 'SG' AS country,10 AS claim_count", {"claim_count": COUNT}, ["country"]))
        g.add(self.executed("SELECT 'MY' AS country,7 AS claim_count", {"claim_count": COUNT}, ["country"]))
        d = self.ledger(self.executed("SELECT DATE '2028-03-18' AS latest_visit_date,59629 AS claim_count", {"claim_count": COUNT}))
        r = self.ledger(self.executed('SELECT 123.456::DECIMAL(18,3) AS net_amount', {"net_amount": MONEY}))
        empty = ResultLedger(self.as_of)
        cases = [
            (h, f'There are {n:,} claims.', True, {}),
            (h, f'As of {self.as_of}, there are {n:,} claims.', True, {}),
            (h, f'As of March 17th, 2028, there are {n:,} claims.', True, {}),
            (h, f'As of 17 Mar 2028, there are {n:,} claims.', True, {}),
            (h, f'As of March 18th, 2028, there are {n:,} claims.', False, {}),
            (h, 'There are 70,000 claims.', False, {}),
            (h, 'One latest version is selected per claim.', True, {}),
            (h, f'There are {n:,} claims.', True, {'assumptions': [report['assumptions'][0]]}),
            (h, f'There are {n:,} claims.', True, {'assumptions': ['The reference date is '+self.as_of+'.']}),
            (h, f'As of December 1st, there are {n:,} claims.', False, {}),
            (h, 'There are {{r1:0:claim_count}} claims.', True, {}),
            (monthly, 'These are the counts for the last 12 complete months.', True, {}),
            (monthly, 'The visit window starts on 2027-03-01 and ends before 2028-03-01.', True, {}),
            (monthly, 'These are the counts for the last 10 complete months.', False, {}),
            (monthly, 'The visit window starts on 2027-04-01 and ends before 2028-03-01.', False, {}),
            (x, 'There are 59,629 claims.', False, {}),
            (x, 'There are {{r1:0:net_amount}} claims.', False, {}),
            (x, 'Net claim amount is SGD 7.', False, {}),
            (i, 'Provider 59629 has 7 claims.', True, {}),
            (i, 'There are 59,629 claims.', False, {}),
            (g, 'SG has 7 claims.', False, {}),
            (d, 'The returned latest visit date is 2028-03-18.', True, {}),
            (d, 'As of 2028-03-18, there are 59,629 claims.', False, {}),
            (d, 'There are 2028 claims.', False, {}),
            (r, 'Net claim amount is SGD 123.46.', True, {}),
            (r, 'Net claim amount is SGD 123.456.', False, {}),
            (empty, 'Should this be inventory or history as of 2028-03-17?', True, {'status': 'clarify'}),
            (empty, 'There are 70,000 claims but data is unavailable.', False, {'status': 'unanswerable'}),
            (h, 'As of {{context:reference_date}}, there are {{r1:0:claim_count}} claims.', True, {}),
        ]
        for index, (ledger, answer, accepted, kwargs) in enumerate(cases, 1):
            with self.subTest(case=index, accepted=accepted):
                if accepted:
                    self.finish(ledger, answer, **kwargs)
                else:
                    with self.assertRaises(AnswerError):
                        self.finish(ledger, answer, **kwargs)

    def test_complete_date_normalization_and_authoritative_clock(self):
        for text in ['2026-11-30', 'November 30th, 2026', '30 Nov 2026', 'November 30, 2026']:
            self.assertEqual(normalize_date(text, '2026-11-30'), date(2026, 11, 30))
        self.assertEqual(normalize_date('today', '2012-03-01'), date(2012, 3, 1))
        self.assertEqual(normalize_date('yesterday', '2012-03-01'), date(2012, 2, 29))
        self.assertEqual(reporting_window('2026-11-30', 'last_month'), (date(2026,10,1), date(2026,11,1)))
        self.assertEqual(reporting_window('2026-11-30', 'last_quarter'), (date(2026,7,1), date(2026,10,1)))
        for text in ['February 30th, 2026', 'November 31st, 2026', 'November 1th, 2026', '30 Nov', '11/30/2026', '2026-99-30']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                normalize_date(text, self.as_of)

    def test_wall_clock_identifiers_cannot_bypass_the_shared_guard(self):
        with sql_session() as session:
            for expression in ['CURRENT_DATE','CURRENT_TIME','CURRENT_TIMESTAMP','LOCALTIME','LOCALTIMESTAMP','now()']:
                with self.subTest(expression=expression),self.assertRaises(SQLSafetyError):
                    session.execute('SELECT '+expression)
            # This is syntax-tree validation, not rejection of harmless text/aliases.
            self.assertEqual(session.execute("SELECT count(*) AS current_date FROM drug WHERE name!='current_date'")['rows'],[[2]])
        tools=AgentTools(self.as_of,time.monotonic()+10)
        ok,error=tools.call('run_sql',{'sql':'SELECT count(*) FROM claim WHERE visit_date<=CURRENT_DATE',
                                     'assumptions':['Historical claims.']})
        self.assertFalse(ok)
        self.assertEqual(error['error_type'],'SQLSafetyError')
        self.assertFalse(tools.ledger.results)

    def test_original_english_examples_through_ledger_with_a_different_clock(self):
        result=ClaimsAnalytics('2026-11-30').report(measures=('claim_count',),status='all')
        ledger=ResultLedger('2026-11-30'); ledger.add(result)
        for text in ['2026-11-30','November 30th, 2026','30 Nov 2026','November 30, 2026']:
            self.finish(ledger,'As of '+text+', there are {{r1:0:claim_count}} claims.')

    def test_contextual_dates_in_all_statuses_and_assumptions(self):
        for status in ['clarify', 'unanswerable', 'declined']:
            ledger = ResultLedger('2012-03-01')
            result = self.finish(ledger, 'The reference date is {{context:reference_date}}.', status=status,
                                 assumptions=['Yesterday was February 29th, 2012.'])
            self.assertEqual(result['tables'], [])
            self.assertIn('2012-03-01', result['answer'])
            self.finish(ledger,'Do you mean last month or last quarter as of 2012-03-01?',status=status)
            for answer in ['As of 2028-03-17.', 'Yesterday was 2012-02-28.', 'As of March 1st.']:
                with self.assertRaises(AnswerError): self.finish(ledger, answer, status=status)

    def test_explicit_reference_origin_retains_type_even_when_values_coincide(self):
        result = self.executed("SELECT 7 AS claim_count,7.0 AS net_amount,DATE '2028-03-17' AS visit_date",
                               {'claim_count': COUNT, 'net_amount': MONEY})
        ledger = self.ledger(result)
        for answer in ['There are {{r1:0:net_amount}} claims.',
                       'As of {{r1:0:visit_date}}, there are 7 claims.',
                       'The returned visit date is {{context:reference_date}}.',
                       'Net claim amount is USD 7.', 'There are {{r900:0:claim_count}} claims.']:
            with self.subTest(answer=answer), self.assertRaises(AnswerError): self.finish(ledger, answer)
        other=self.executed("SELECT DATE '2028-03-17' AS first_date,DATE '2028-03-17' AS last_date")
        with self.assertRaises(AnswerError):
            self.finish(self.ledger(other),'The returned last date is {{r1:0:first_date}}.')

    def test_groups_status_and_unknown_numeric_columns_cannot_borrow_evidence(self):
        ledger=self.ledger(self.executed("SELECT 'SG' AS country,7 AS claim_count", {'claim_count':COUNT}, ['country']))
        self.finish(ledger,'SG has 7 claims.')
        for answer in ['MY has 7 claims.', 'Approved claims: 7.', 'There are 7 claims.',
                       'Claim count is 7 dollars.', 'Claim count is 7 SGD.']:
            with self.subTest(answer=answer),self.assertRaises(AnswerError): self.finish(ledger,answer)
        composite=self.ledger(self.executed("SELECT 'SG' AS country,'General' AS specialty,7 AS claim_count",
                                            {'claim_count':COUNT}, ['country','specialty']))
        with self.assertRaises(AnswerError): self.finish(composite,'SG has 7 claims.')
        unknown=self.ledger(self.executed('SELECT 7 AS arbitrary'))
        with self.assertRaises(AnswerError): self.finish(unknown,'There are 7 widgets.')
        for text in ['There are 70000claims.', 'As of Dec1st, there are 7 claims.']:
            with self.assertRaises(AnswerError): self.finish(ledger,text)

    def test_multiple_money_columns_keep_units_and_metric_origins(self):
        metadata={'claim_count':COUNT,'net_amount':MONEY,
                  'average_claim_size':dict(MONEY,metric='average_claim_size',label='Average claim size')}
        ledger=self.ledger(self.executed('SELECT 7 AS claim_count,7.00 AS net_amount,7.00 AS average_claim_size',metadata))
        self.finish(ledger,'Net claim amount is SGD {{r1:0:net_amount}}.')
        self.finish(ledger,'Net claim amount is {{r1:0:net_amount}} SGD.')
        self.finish(ledger,'Average claim size is SGD {{r1:0:average_claim_size}}.')
        for text in ['Net claim amount is SGD {{r1:0:average_claim_size}}.',
                     'Net claim amount is 7 USD.', 'Net claim amount is SGD 7 USD.',
                     'Average claim size is MYR {{r1:0:average_claim_size}}.']:
            with self.assertRaises(AnswerError): self.finish(ledger,text)
        self.change("UPDATE claim SET currency_code='x_y' WHERE claim_id=10")
        native=self.analytics.report(native_currency='x_y',measures=('net_amount',))
        with sql_session() as s:
            expected=s.execute("SELECT sum(claim_amt) FROM claim WHERE claim_id=10")['rows'][0][0]
        self.assertEqual(native['rows'][0][0],expected)
        rendered=self.finish(self.ledger(native),'Results follow.',facts=[{'result_id':'r1','row':0,'column':'net_amount'}])
        self.assertIn('"x_y"',rendered['answer'])

    def test_window_boundaries_cannot_mix_results_and_empty_results_keep_context(self):
        ledger=self.ledger(self.analytics.report(period='last_month',measures=('claim_count',)))
        ledger.add(self.analytics.report(period='last_quarter',measures=('claim_count',)))
        with self.assertRaises(AnswerError):
            self.finish(ledger,'The visit window starts on 2028-02-01 and ends before 2028-01-01.')
        self.change('DELETE FROM claim')
        empty=self.ledger(self.analytics.report(dimensions=('country',),period='last_month',measures=('claim_count',)))
        self.finish(empty,'The visit window starts on 2028-02-01 and ends before 2028-03-01.')

    def test_assumption_issue_path_and_scope_disclosures(self):
        tools=AgentTools(self.as_of,time.monotonic()+10)
        tools.call('report_claims',{'measures':['claim_count']})
        ok,error=tools.call('final_answer',{'status':'answered','answer':'Results follow.','result_ids':['r1'],
                                          'assumptions':['There are 999999 claims.']})
        self.assertFalse(ok)
        self.assertEqual(error['issue']['path'],'assumptions[0]')
        for args,expected in [({'status':'rejected'},'timestamp present'),
                              ({'temporal_scope':'inventory','status':'all'},'all visit dates')]:
            result=self.finish(self.ledger(self.analytics.report(measures=('claim_count',),**args)),'Results follow.')
            self.assertTrue(any(expected in a for a in result['assumptions']))

    def test_structured_facts_bind_groups_units_scope_and_rounding(self):
        data = self.analytics.report(dimensions=('country',), measures=('claim_count','net_amount'), period='last_month')
        ledger = self.ledger(data)
        result = self.finish(ledger, 'The executed results follow.', facts=[
            {'result_id':'r1','row':0,'column':'claim_count'}, {'result_id':'r1','row':0,'column':'net_amount'}])
        self.assertIn('group:', result['answer'])
        self.assertIn('SGD', result['answer'])
        self.assertIn('approved claims', result['answer'])
        self.assertIn('visits from 2028-02-01 through 2028-02-29', result['answer'])
        self.assertEqual(result['sql'],data['sql'])
        self.assertEqual(result['tables'][0]['columns'],data['columns'])
        for descriptor in [{'result_id':'r1','row':-1,'column':'claim_count'},
                           {'result_id':'r1','row':0,'column':'claim_count','value':999},
                           {'result_id':'r2','row':0,'column':'claim_count'}]:
            with self.assertRaises(AnswerError): self.finish(ledger,'Results follow.',facts=[descriptor])

    def test_custom_aliases_and_model_assumptions_are_not_authority(self):
        tools = AgentTools(self.as_of, time.monotonic()+10)
        ok, result = tools.call('run_sql', {'sql':'SELECT sum(qty) AS claim_count FROM claim_drug',
                                         'assumptions':['All recorded lines.']})
        self.assertTrue(ok)
        with self.assertRaises(AnswerError): self.finish(tools.ledger,'There are {{r1:0:claim_count}} claims.')
        final_result = self.finish(tools.ledger,'The executed value follows.', facts=[{'result_id':'r1','row':0,'column':'claim_count'}])
        self.assertIn('business meaning unverified',final_result['answer'])
        ok, _ = tools.call('run_sql', {'sql':'SELECT count(*) AS drugs FROM drug',
                                     'assumptions':['There are 70000 claims.']})
        self.assertTrue(ok)
        with self.assertRaises(AnswerError): self.finish(tools.ledger,'Results follow.',ids=['r2'])

    def test_methodology_is_owned_deduplicated_and_not_a_blanket_word_exemption(self):
        report = self.analytics.report(measures=('claim_count',))
        ledger = self.ledger(report)
        result = self.finish(ledger,'One latest version is selected per claim.', assumptions=[report['assumptions'][0]])
        self.assertEqual(result['assumptions'].count(report['assumptions'][0]), 1)
        for text in ['One million claims were found.', 'One latest version is selected per claim. There are 70000 claims.']:
            with self.assertRaises(AnswerError): self.finish(ledger,text)
        generic = self.ledger(self.executed('SELECT 1 AS n'))
        with self.assertRaises(AnswerError): self.finish(generic,'One latest version is selected per claim.')

    def test_compact_results_keep_full_trace_provenance_and_no_mutable_aliases(self):
        tools = AgentTools(self.as_of,time.monotonic()+10)
        ok, result = tools.call('report_claims',{'measures':['claim_count']})
        self.assertTrue(ok)
        self.assertNotIn('sql',result); self.assertNotIn('assumptions',result)
        result['rows'][0][0]=99999
        copy=tools.ledger.results; copy['r1']['table']['rows'][0][0]=88888
        final_result=self.finish(tools.ledger,'Results follow.')
        self.assertEqual(final_result['tables'][0]['rows'],[[6]])
        trace=Path(os.environ['TRACE_FILE']).read_text()
        self.assertIn('"sql"',trace)
        self.assertNotIn(layers.CANARY,trace)
        self.assertNotIn('per_row_fx',result['evidence']['methods'])
        excluded=self.analytics.report(dimensions=('country',),measures=('claim_count',),include_unknown=False)
        self.assertIn('exclude_unknown',excluded['evidence']['methods'])
        self.assertNotIn('preserve_unknown',excluded['evidence']['methods'])

    def test_scope_inventory_independent_oracle_and_no_hidden_future_cutoff(self):
        with sql_session() as session:
            expected=session.execute('SELECT count(DISTINCT claim_id) FROM claim')['rows']
        self.assertEqual(self.analytics.report(temporal_scope='inventory',status='all',measures=('claim_count',))['rows'],expected)
        self.assertEqual(self.analytics.report(status='all',measures=('claim_count',))['rows'],[[9]])
        self.assertEqual(self.analytics.report(measures=('claim_count',))['rows'],[[6]])
        self.assertEqual(self.analytics.report(temporal_scope='inventory',measures=('claim_count',))['rows'],[[7]])
        explicit=self.analytics.report(start_date='2028-04-01',end_date='2028-04-01',measures=('claim_count',))
        self.assertEqual(explicit['rows'],[[1]])
        for kwargs in [dict(temporal_scope='inventory',period='last_month'),dict(start_date='2028-04-01'),
                       dict(start_date='2028-04-02',end_date='2028-04-01')]:
            with self.assertRaises(ValueError): self.analytics.report(**kwargs)
        self.change('UPDATE claim SET visit_date=NULL WHERE claim_id=6')
        self.assertEqual(self.analytics.report(temporal_scope='inventory',status='all',measures=('claim_count',))['rows'],expected)
        with self.assertRaises(DataQualityError): self.analytics.report()

    def test_repair_cap_cannot_be_reset_by_new_results_or_malformed_final(self):
        invalid=final('There are 999999 claims.')
        script=[call('report_claims',{'measures':['claim_count']}),invalid,
                call('provider_inventory',{}),invalid,invalid,final()]
        fake=FakeClient(script)
        result=answer_question('A question',self.as_of,client=fake)
        self.assertEqual(result['status'],'unanswerable')
        self.assertIn('repair limit',result['answer'])
        self.assertEqual(len(fake.requests),5)
        self.assertEqual(result['tables'],[])
        malformed=call('final_answer',{})
        malformed['tool_calls'][0]['function']['arguments']='{'
        fake=FakeClient([malformed]*4)
        self.assertEqual(answer_question('A question',self.as_of,client=fake)['status'],'unanswerable')
        self.assertEqual(len(fake.requests),3)

    def test_explicit_inventory_and_ambiguous_questions_in_mocked_tool_loop(self):
        client=FakeClient([call('report_claims',{'measures':['claim_count'],'temporal_scope':'inventory','status':'all'}),
                          call('final_answer',{'status':'answered','answer':'The inventory follows.','result_ids':['r1'],
                                              'assumptions':[],'facts':[{'result_id':'r1','row':0,'column':'claim_count'}]})])
        result=answer_question('How many distinct claim IDs are stored across all dates and statuses?',self.as_of,client=client)
        self.assertEqual(result['status'],'answered')
        self.assertEqual(result['tables'][0]['rows'],[[10]])
        self.assertEqual(len(client.requests),2)
        client=FakeClient([final('Do you mean all stored IDs or approved historical claims as of {{context:reference_date}}?',[],status='clarify')])
        result=answer_question('How many distinct claims are in the database?',self.as_of,client=client)
        self.assertEqual(result['status'],'clarify')
        self.assertEqual(result['sql'],[])

    def test_structured_validation_errors_do_not_echo_candidate_payload(self):
        tools=AgentTools(self.as_of,time.monotonic()+10)
        tools.call('report_claims',{'measures':['claim_count']})
        ok,error=tools.call('final_answer',{'status':'answered','answer':'private-marker 999999 claims.',
                                          'result_ids':['r1'],'assumptions':[]})
        self.assertFalse(ok)
        self.assertEqual(error['issue']['path'],'answer')
        self.assertNotIn('private-marker',json.dumps(error)+Path(os.environ['TRACE_FILE']).read_text())


class CooldownTests(unittest.TestCase):
    def error(self, headers, url='https://api.groq.com/openai/v1/chat/completions', status=429):
        return HTTPError(url,status,'private-description',headers,BytesIO(b'{"error":{"code":"rate_limit_exceeded"}}'))

    def test_cooldown_headers_parsed_without_retaining_raw_strings(self):
        for headers,expected in [({'Retry-After':'30'},30),
            ({'x-ratelimit-remaining-tokens':'0','x-ratelimit-reset-tokens':'7.66s'},7.66),
            ({'x-ratelimit-remaining-requests':'0','x-ratelimit-reset-requests':'2m59.56s'},179.56),
            ({'x-ratelimit-remaining-requests':'0','x-ratelimit-reset-requests':'2m',
              'x-ratelimit-remaining-tokens':'0','x-ratelimit-reset-tokens':'7s'},120),
            ({'x-ratelimit-remaining-tokens':'5','x-ratelimit-reset-tokens':'7s'},None),
            ({'Retry-After':'NaN private-header'},None),({'Retry-After':'-1'},None)]:
            with self.subTest(headers=headers): self.assertEqual(_safe_http_error(self.error(headers)).retry_after,expected)
        self.assertIsNone(_safe_http_error(self.error({'x-ratelimit-remaining-tokens':'0','x-ratelimit-reset-tokens':'7s'},url='https://other.invalid')).retry_after)
        with patch('llm_client.time.time',return_value=1000):
            from datetime import datetime, timezone
            header=format_datetime(datetime.fromtimestamp(1030,timezone.utc),usegmt=True)
            self.assertEqual(_safe_http_error(self.error({'Retry-After':header})).retry_after,30)

    def test_cooldown_is_not_shortened_and_deadline_stops_early(self):
        client=ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        good={'choices':[{'message':{'role':'assistant','tool_calls':[]},'finish_reason':'stop'}]}
        error=ModelHTTPError(429,retry_after=30)
        with patch.object(client,'_bounded_post',side_effect=[error,good]) as post,patch('llm_client.time.sleep') as sleep:
            client.complete([],[],time.monotonic()+60)
            sleep.assert_called_once_with(30)
            self.assertEqual(post.call_count,2)
        with patch.object(client,'_bounded_post',side_effect=error) as post,patch('llm_client.time.sleep') as sleep:
            with self.assertRaisesRegex(ModelError,'deadline'): client.complete([],[],time.monotonic()+5)
            self.assertEqual(post.call_count,1); sleep.assert_not_called()

    def test_fallback_retries_are_bounded_and_400_is_not_retried(self):
        client=ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        with patch.object(client,'_bounded_post',side_effect=ModelHTTPError(429)) as post,patch('llm_client.time.sleep') as sleep,patch('llm_client.random.uniform',return_value=0):
            with self.assertRaises(ModelHTTPError): client.complete([],[],time.monotonic()+60)
            self.assertEqual(post.call_count,3)
            self.assertEqual([c.args[0] for c in sleep.call_args_list],[2,4])
        with patch.object(client,'_bounded_post',side_effect=ModelHTTPError(400,provider_code='tool_use_failed')) as post:
            with self.assertRaises(ModelHTTPError): client.complete([],[],time.monotonic()+60)
            self.assertEqual(post.call_count,1)

    def test_diagnostics_only_keep_allowlisted_finish_and_integer_usage(self):
        client=ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        response={'choices':[{'message':{'role':'assistant','content':None},'finish_reason':'length'}],
                  'usage':{'prompt_tokens':100,'completion_tokens':2048,'total_tokens':2148,
                           'private':'secret-marker'}}
        with patch.object(client,'_bounded_post',return_value=response): client.complete([],[],time.monotonic()+5)
        self.assertEqual(client.last_diagnostics['finish_reason'],'length')
        self.assertEqual(client.last_diagnostics['usage']['total_tokens'],2148)
        self.assertNotIn('secret-marker',json.dumps(client.last_diagnostics))
        response['choices'][0]['finish_reason']='private-marker'
        response['usage']={'prompt_tokens':True,'completion_tokens':'private-marker','total_tokens':-1}
        with patch.object(client,'_bounded_post',return_value=response): client.complete([],[],time.monotonic()+5)
        self.assertNotIn('private-marker',json.dumps(client.last_diagnostics))
        self.assertEqual(client.last_diagnostics.get('usage'),{})


@unittest.skipUnless(layers.ORIGINAL_DB and layers.ORIGINAL_DATE,'Set CLAIMS_DB and CLAIMS_TEST_AS_OF for supplied-data regressions.')
class SuppliedScopeTests(unittest.TestCase):
    def test_supplied_populations_are_recomputed_not_hardcoded(self):
        analytics=ClaimsAnalytics(layers.ORIGINAL_DATE)
        with sql_session() as s:
            expected=s.execute('SELECT count(DISTINCT claim_id) FROM claim')['rows']
        self.assertEqual(analytics.report(temporal_scope='inventory',status='all',measures=('claim_count',))['rows'],expected)
        # Existing oracle remains independently handwritten and unchanged.
        self.assertEqual(analytics.report(measures=('claim_count',))['rows'][0][0],
                         layers.oracle(layers.ORIGINAL_DB,'summary',layers.ORIGINAL_DATE)[0][0])


if __name__=='__main__': unittest.main()
