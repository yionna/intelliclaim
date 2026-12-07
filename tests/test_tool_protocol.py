"""Offline tool-protocol regressions for the human's Round 005.4 live trace."""

from copy import deepcopy
import json
import os
from pathlib import Path
import time
import tempfile
import unittest
from unittest.mock import patch

from agent import answer_question
from agent_tools import TOOLS
from llm_client import ChatClient, ModelConfig, ModelError, ModelHTTPError
from sql_tool import sql_session
from test_agent import FakeClient, call, final
import test_layers


FINAL_CHOICE = {"type":"function", "function":{"name":"final_answer"}}


class ProtocolTests(unittest.TestCase):
    setUp = test_layers.SyntheticTests.setUp

    def result(self, script):
        client = FakeClient(script)
        result = answer_question('An analytical question',self.as_of,client=client)
        return result,client

    def test_wire_level_auto_stop_then_named_final_uses_actual_ledger(self):
        """Endpoint intentionally stops under auto, and uses the named final otherwise."""
        payloads=[]
        def endpoint(payload, timeout):
            payloads.append(deepcopy(payload))
            if len(payloads)==1:
                message=call('report_claims',{'measures':['claim_count'],'status':'all','temporal_scope':'inventory'})
            elif payload['tool_choice']=='auto':
                return {'choices':[{'message':{'role':'assistant','content':'Unvalidated draft: 999999 claims.',
                                              'reasoning':'private-reasoning-marker'},'finish_reason':'stop'}]}
            else:
                self.assertEqual(payload['tool_choice'],FINAL_CHOICE)
                self.assertEqual(payload['tools'],TOOLS)
                self.assertEqual(payload['messages'][-2],{'role':'assistant','content':'Unvalidated draft: 999999 claims.'})
                records=[json.loads(m['content']) for m in payload['messages'] if m['role']=='tool']
                identifier=next(r['result_id'] for r in records if 'result_id' in r)
                message=call('final_answer',{'status':'answered','answer':'The executed inventory follows.',
                    'result_ids':[identifier],'assumptions':[],
                    'facts':[{'result_id':identifier,'row':0,'column':'claim_count'}]})
            return {'choices':[{'message':message,'finish_reason':'tool_calls'}]}
        client=ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        with patch.object(client,'_bounded_post',side_effect=endpoint):
            result=answer_question('Count all stored claim IDs across all dates and statuses.',self.as_of,client=client)
        self.assertEqual(result['status'],'answered')
        self.assertEqual(result['tables'][0]['rows'],[[10]])
        self.assertIn('10 claims',result['answer'])
        self.assertTrue(result['sql'])
        self.assertTrue(any('all visit dates' in a for a in result['assumptions']))
        self.assertEqual([p['tool_choice'] for p in payloads],['auto','auto',FINAL_CHOICE])
        self.assertNotIn('999999',json.dumps(result))
        trace=Path(os.environ['TRACE_FILE']).read_text()
        self.assertNotIn('Unvalidated draft',trace)
        self.assertNotIn('private-reasoning-marker',trace)
        self.assertNotIn('private-reasoning-marker',json.dumps(payloads))
        events=[json.loads(line) for line in trace.splitlines()]
        model_calls=[e for e in events if e['type']=='tool_call' and e['name']=='model_request']
        self.assertEqual(model_calls[-1]['args'],{'stage':'model_finalize','tool_choice':'final_answer'})
        stopped=[e['content']['diagnostics'] for e in events if e['type']=='tool_result' and e['name']=='model_request'
                 and e['content']['diagnostics'].get('finish_reason')=='stop']
        self.assertEqual(stopped[0]['content_present'],True)
        self.assertEqual(stopped[0]['reasoning_present'],True)

    def test_multiple_investigations_stay_auto_until_the_model_completes(self):
        result,client=self.result([call('get_catalogue',{}),call('report_claims',{'measures':['claim_count']}),
                                  call('report_claims',{'measures':['claim_count'],'status':'all'}),
                                  final('There are {{r2:0:claim_count}} claims.',ids=['r2'])])
        self.assertEqual(result['status'],'answered')
        self.assertEqual(result['tables'][0]['rows'],[[9]])
        self.assertEqual(client.tool_choices,['auto']*4)

    def test_failed_forced_final_can_investigate_missing_evidence(self):
        result,client=self.result([call('report_claims',{'measures':['claim_count']}),
            {'role':'assistant','content':'The result is ready.'},final('There are 999999 claims.'),
            call('report_claims',{'measures':['claim_count'],'status':'all'}),
            final('There are {{r2:0:claim_count}} claims.',ids=['r2'])])
        self.assertEqual(result['status'],'answered')
        self.assertEqual(result['tables'][0]['rows'],[[9]])
        self.assertEqual(client.tool_choices,['auto','auto',FINAL_CHOICE,'auto','auto'])
        errors=[json.loads(line) for line in Path(os.environ['TRACE_FILE']).read_text().splitlines()]
        self.assertTrue(any(e.get('content',{}).get('issue') for e in errors))

    def test_no_tool_before_evidence_forces_an_honest_nonanswer(self):
        result,client=self.result([{'role':'assistant','content':'Which scope do you mean?'},
                                  final('Do you mean inventory or historical claims?',[],status='clarify')])
        self.assertEqual(result['status'],'clarify')
        self.assertEqual(result['sql'],[])
        self.assertEqual(client.tool_choices,['auto',FINAL_CHOICE])

    def test_provider_ignoring_named_choice_stops_without_reusing_sql(self):
        result,client=self.result([call('report_claims',{'measures':['claim_count']}),
                                  {'role':'assistant','content':'Done.'},
                                  {'role':'assistant','content':'Still no function call.'},
                                  {'role':'assistant','content':'No call after correction either.'}])
        self.assertEqual(result['status'],'unanswerable')
        self.assertIn('required final_answer',result['answer'])
        self.assertEqual(result['tables'],[])
        self.assertEqual(len(client.requests),4)

    def test_named_choice_cannot_silently_execute_another_tool(self):
        result,_=self.result([call('report_claims',{'measures':['claim_count']}),
                             {'role':'assistant','content':'Done.'},call('report_claims',{'measures':['net_amount']})])
        self.assertEqual(result['status'],'unanswerable')
        events=[json.loads(line) for line in Path(os.environ['TRACE_FILE']).read_text().splitlines()]
        self.assertEqual(sum(e['type']=='tool_call' and e['name']=='report_claims' for e in events),1)

    def test_reasoning_only_stop_is_not_replayed_or_used_as_an_answer(self):
        for content in [None,'']:
            with self.subTest(content=content):
                result,client=self.result([{'role':'assistant','content':content,'reasoning':'private-reasoning-marker'},
                    final('No executed evidence is available.',[],status='unanswerable')])
                self.assertEqual(result['status'],'unanswerable')
                self.assertEqual(client.tool_choices,['auto',FINAL_CHOICE])
                self.assertNotIn('private-reasoning-marker',json.dumps(client.requests))

    def test_public_content_and_tool_history_are_preserved_without_provider_extras(self):
        message=call('report_claims',{'measures':['claim_count']})
        message.update(content='Public investigation context.',reasoning='private-reasoning-marker')
        message['tool_calls'][0]['function']['provider_extra']='unrecognized-provider-marker'
        result,client=self.result([message,final('There are {{r1:0:claim_count}} claims.')])
        self.assertEqual(result['status'],'answered')
        assistant=client.requests[1][-2]
        self.assertEqual(assistant['content'],'Public investigation context.')
        self.assertEqual(assistant['tool_calls'][0]['id'],client.requests[1][-1]['tool_call_id'])
        self.assertEqual(set(assistant['tool_calls'][0]['function']),{'name','arguments'})
        self.assertNotIn('reasoning',assistant)

    def test_forced_calls_still_obey_the_existing_final_validation_cap(self):
        script=[call('report_claims',{'measures':['claim_count']})]
        for _ in range(3):
            script.extend([{'role':'assistant','content':'Done.'},final('There are 999999 claims.')])
        result,client=self.result(script)
        self.assertEqual(result['status'],'unanswerable')
        self.assertIn('repair limit',result['answer'])
        self.assertEqual(len(client.requests),7)
        self.assertEqual(result['tables'],[])

    def test_truncated_or_filtered_no_tool_responses_do_not_loop(self):
        client=ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        for finish in ['length','content_filter']:
            with self.subTest(finish=finish),patch.object(client,'_bounded_post',return_value={
                    'choices':[{'message':{'role':'assistant','content':None},'finish_reason':finish}]}) as post:
                result=answer_question('A question',self.as_of,client=client)
                self.assertEqual(result['status'],'unanswerable')
                self.assertEqual(post.call_count,1)


class ChoiceTransportTests(unittest.TestCase):
    def test_only_the_explicit_tool_choice_changes_the_transport_payload(self):
        client=ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        payloads=[]
        def endpoint(payload,timeout):
            payloads.append(deepcopy(payload))
            return {'choices':[{'message':final()}]}
        with patch.object(client,'_bounded_post',side_effect=endpoint):
            for choice in ['auto',FINAL_CHOICE]:
                client.complete([{'role':'user','content':'Synthetic input'}],TOOLS,time.monotonic()+5,tool_choice=choice)
        self.assertEqual(payloads[0].pop('tool_choice'),'auto')
        self.assertEqual(payloads[1].pop('tool_choice'),FINAL_CHOICE)
        self.assertEqual(payloads[0],payloads[1])
        self.assertEqual(payloads[0]['tools'],TOOLS)

    def test_unknown_named_choice_is_rejected_before_http_and_400_is_not_retried(self):
        client=ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        with patch.object(client,'_bounded_post') as post:
            with self.assertRaises(ModelError):
                client.complete([],TOOLS,time.monotonic()+5,tool_choice={'type':'function','function':{'name':'unknown'}})
            post.assert_not_called()
        with patch.object(client,'_bounded_post',side_effect=ModelHTTPError(400,provider_code='tool_use_failed')) as post:
            with self.assertRaises(ModelHTTPError):client.complete([],TOOLS,time.monotonic()+5,tool_choice=FINAL_CHOICE)
            self.assertEqual(post.call_count,1)


@unittest.skipUnless(test_layers.ORIGINAL_DB and test_layers.ORIGINAL_DATE,
                     'Set CLAIMS_DB and CLAIMS_TEST_AS_OF for the supplied-data protocol regression.')
class SuppliedProtocolTests(unittest.TestCase):
    def test_live_inventory_shape_with_sql_oracle_and_mocked_no_tool_completion(self):
        with tempfile.TemporaryDirectory() as scratch,patch.dict(os.environ,{
                'CLAIMS_DB':test_layers.ORIGINAL_DB,'TRACE_FILE':str(Path(scratch)/'trace.jsonl')}):
            with sql_session() as session:
                expected=session.execute('SELECT count(DISTINCT claim_id) FROM claim')['rows']
            client=FakeClient([call('report_claims',{'measures':['claim_count'],'status':'all','temporal_scope':'inventory'}),
                {'role':'assistant','content':'The inventory is ready.'},
                call('final_answer',{'status':'answered','answer':'The executed inventory follows.',
                    'result_ids':['r1'],'assumptions':[],
                    'facts':[{'result_id':'r1','row':0,'column':'claim_count'}]})])
            result=answer_question('Count distinct stored claim IDs across all visit dates and all statuses.',
                                   test_layers.ORIGINAL_DATE,client=client)
            self.assertEqual(result['status'],'answered')
            self.assertEqual(result['tables'][0]['rows'],expected)
            self.assertEqual(client.tool_choices,['auto','auto',FINAL_CHOICE])


if __name__=='__main__':unittest.main()
