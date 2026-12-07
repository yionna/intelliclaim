"""Offline regressions for the human's controlled Cloudflare continuation probe."""

from copy import deepcopy
from io import BytesIO
import json
import duckdb
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from agent import answer_question
from agent_tools import TOOLS
from llm_client import (ChatClient, ModelConfig, ModelHTTPError, _safe_http_error,
                        ERROR_BODY_LIMIT, ERROR_ENTRY_LIMIT)
from test_agent import call, final
import test_layers


PRIVATE = 'synthetic-private-provider-marker'


def http_error(document):
    body = document if isinstance(document, bytes) else json.dumps(document).encode()
    return HTTPError('https://unused.invalid', 400, PRIVATE, {'Authorization':PRIVATE}, BytesIO(body))


class ContinuationTests(unittest.TestCase):
    setUp = test_layers.SyntheticTests.setUp

    def test_tool_history_strings_and_grounded_multistep_continuation(self):
        # Independent latest-version oracle: inventory has no visit-date cutoff.
        with duckdb.connect(str(self.db), read_only=True) as con:
            approved = con.sql('''WITH ranked AS (
                SELECT approved_on, voided_on, row_number() OVER (
                    PARTITION BY claim_id ORDER BY loaded_at DESC) AS rn FROM claim
                ) SELECT count(*) FROM ranked
                WHERE rn=1 AND approved_on IS NOT NULL AND voided_on IS NULL''').fetchall()[0][0]
        self.assertEqual(approved, 7)  # Fixture IDs 2, 3, 4, 6, 7, 8, 10.
        for variant in ['absent', None, '', ' \n\t ', 'Public context.']:
            with self.subTest(content=variant):
                payloads = []
                initial = call('report_claims', {'measures':['claim_count'], 'status':'all', 'temporal_scope':'inventory'}, 'original-long_call-ID')
                if variant != 'absent':
                    initial['content'] = variant
                initial['reasoning'] = PRIVATE
                def endpoint(payload, timeout):
                    # Exercise the same JSON encoding used by the HTTP transport.
                    wire = json.loads(json.dumps(payload, allow_nan=False))
                    payloads.append(wire)
                    for message in wire['messages']:
                        if message['role'] == 'assistant' and message.get('tool_calls'):
                            if not isinstance(message['content'], str):
                                raise ModelHTTPError(400)
                    if len(payloads) == 1:
                        message = initial
                    elif len(payloads) == 2:
                        message = call('report_claims', {'measures':['claim_count'], 'status':'approved', 'temporal_scope':'inventory'}, 'second-ID')
                        message['content'] = None
                    else:
                        message = final('There are {{r2:0:claim_count}} claims.', ids=['r2'])
                    return {'choices':[{'message':message,'finish_reason':'tool_calls'}]}
                client = ChatClient(ModelConfig('synthetic', 'https://unused.invalid'))
                with patch.object(client, '_post', side_effect=endpoint):
                    result = answer_question('Count inventory claims, then approved inventory claims.', self.as_of, client=client)
                self.assertEqual(result['status'], 'answered')
                self.assertEqual(result['tables'][0]['rows'], [[approved]])
                self.assertTrue(result['sql'])
                self.assertEqual([p['tool_choice'] for p in payloads], ['auto']*3)
                assistant, tool = payloads[1]['messages'][-2:]
                self.assertEqual(assistant['content'], '' if variant in ['absent', None] else variant)
                self.assertEqual(assistant['tool_calls'], initial['tool_calls'])
                self.assertEqual(tool['tool_call_id'], 'original-long_call-ID')
                self.assertEqual(set(tool), {'role','tool_call_id','content'})
                self.assertEqual(json.loads(tool['content'])['rows'], [[10]])
                self.assertEqual(json.loads(payloads[2]['messages'][-1]['content'])['result_id'], 'r2')
                self.assertEqual(json.loads(payloads[2]['messages'][-1]['content'])['rows'], [[approved]])
                self.assertEqual(payloads[0]['messages'], payloads[1]['messages'][:2])
                self.assertEqual({k:v for k,v in payloads[0].items() if k != 'messages'},
                                 {k:v for k,v in payloads[1].items() if k != 'messages'})
                self.assertNotIn(PRIVATE, json.dumps(payloads)+json.dumps(result)+Path(os.environ['TRACE_FILE']).read_text())

    def test_multiple_tool_calls_keep_order_ids_and_one_result_each(self):
        message = call('get_catalogue', {}, 'catalogue-ID')
        message['tool_calls'] += call('report_claims', {'measures':['claim_count'], 'status':'all', 'temporal_scope':'inventory'}, 'report-ID')['tool_calls']
        message['content'] = None
        payloads = []
        def endpoint(payload, timeout):
            payloads.append(deepcopy(payload))
            response = message if len(payloads) == 1 else final('There are {{r1:0:claim_count}} claims.')
            return {'choices':[{'message':response,'finish_reason':'tool_calls'}]}
        client = ChatClient(ModelConfig('synthetic', 'https://unused.invalid'))
        with patch.object(client, '_post', side_effect=endpoint):
            result = answer_question('Inspect the catalogue and count inventory.', self.as_of, client=client)
        self.assertEqual(result['status'], 'answered')
        history = payloads[1]['messages']
        self.assertEqual(history[-3]['content'], '')
        self.assertEqual([m['tool_call_id'] for m in history[-2:]], ['catalogue-ID','report-ID'])
        self.assertTrue(all(set(m) == {'role','tool_call_id','content'} for m in history[-2:]))

    def test_malformed_calls_or_nonstring_content_still_stop_before_continuation(self):
        for invalid in ['id', 'content']:
            message = call('get_catalogue', {})
            message['content'] = None
            if invalid == 'id':
                message['tool_calls'][0]['id'] = ''
            else:
                message['content'] = [PRIVATE]
            client = ChatClient(ModelConfig('synthetic','https://unused.invalid'))
            with patch.object(client, '_post', return_value={'choices':[{'message':message}]}) as post:
                result = answer_question('Inspect the catalogue.', self.as_of, client=client)
            self.assertEqual(result['status'], 'unanswerable')
            self.assertEqual(post.call_count, 1)

    def test_provider_error_metadata_reaches_trace_without_private_text(self):
        client = ChatClient(ModelConfig('synthetic','https://unused.invalid'))
        with patch.object(client, '_post', side_effect=http_error({'errors':[{'code':7003,'message':PRIVATE}]})) as post:
            result = answer_question('A synthetic question.', self.as_of, client=client)
        self.assertEqual(result['status'], 'unanswerable')
        self.assertIn('code=7003', result['answer'])
        events = [json.loads(line) for line in Path(os.environ['TRACE_FILE']).read_text().splitlines()]
        model = next(e['content'] for e in events if e.get('name') == 'model_request' and e['type'] == 'tool_result')
        self.assertEqual(model['diagnostics']['provider_code'], 7003)
        self.assertEqual(post.call_count, 1)
        self.assertNotIn(PRIVATE, json.dumps(result)+json.dumps(events))


class DiagnosticTests(unittest.TestCase):
    def test_content_type_metadata_is_safe_and_distinguishes_empty_from_null(self):
        for variant, expected, present in [('absent','absent',False),(None,'null',False),('', 'string',False),
                                           (' \n ', 'string',False),(PRIVATE,'string',True),([PRIVATE],'other',False)]:
            with self.subTest(expected=expected):
                message = {'role':'assistant'}
                if variant != 'absent':
                    message['content'] = variant
                client = ChatClient(ModelConfig('synthetic','https://unused.invalid'))
                with patch.object(client, '_post', return_value={'choices':[{'message':message}]}):
                    client.complete([], TOOLS, time.monotonic()+5)
                self.assertEqual(client.last_diagnostics['content_type'], expected)
                self.assertEqual(client.last_diagnostics['content_present'], present)
                self.assertNotIn(PRIVATE, json.dumps(client.last_diagnostics))

    def test_cloudflare_codes_and_openai_errors_keep_only_known_metadata(self):
        for document, code, parameter in [
            ({'errors':[{'code':7003,'message':PRIVATE}]},7003,None),
            ({'error':{'code':'5004','message':PRIVATE}},5004,None),
            ({'errors':[None,PRIVATE,{'code':{},'param':[]},{'code':3003}]},3003,None),
            ({'error':{'code':'invalid_request_error','type':'invalid_request_error','param':'messages[2].'+PRIVATE}},'invalid_request_error','messages'),
            ({'errors':[{'param':'/messages/2/'+PRIVATE,'message':PRIVATE}]},None,'messages'),
            ({'errors':[{'code':987654,'type':PRIVATE,'param':PRIVATE,'message':PRIVATE,'failed_generation':PRIVATE}]},None,None),
            ({'errors':[{'code':True}]},None,None),
            ({'errors':[{'code':'07003'}]},None,None),
        ]:
            with self.subTest(code=code):
                failure = _safe_http_error(http_error(document))
                self.assertEqual(failure.provider_code, code)
                self.assertEqual(failure.parameter, parameter)
                self.assertNotIn(PRIVATE, str(failure)+repr(failure.__dict__))

    def test_content_mismatch_classification_without_code_or_raw_paths(self):
        for path in ['/messages/2/content', 'messages[2].content']:
            failure = _safe_http_error(http_error({'errors':[{'message':"Type mismatch of '"+path+"', 'null' not in 'string': "+PRIVATE}]}))
            self.assertEqual(failure.parameter, 'messages')
            self.assertIn('assistant message content type', str(failure))
            self.assertNotIn(path, str(failure))
            self.assertNotIn(PRIVATE, str(failure))
        failure = _safe_http_error(http_error({'errors':[{'message':'Type mismatch /messages/2/content_secret '+PRIVATE}]}))
        self.assertIsNone(failure.parameter)

    def test_error_entry_scan_is_bounded_and_does_not_mix_entries(self):
        failure = _safe_http_error(http_error({'errors':[{}]*ERROR_ENTRY_LIMIT+[{'code':7003}]}))
        self.assertIsNone(failure.provider_code)
        failure = _safe_http_error(http_error({'error':{'code':'tool_use_failed'},
                                              'errors':[{'code':7003,'param':'messages'}]}))
        self.assertEqual(failure.provider_code, 'tool_use_failed')
        self.assertIsNone(failure.parameter)

    def test_malformed_oversized_and_extra_error_values_are_withheld(self):
        for document in [b'not-json '+PRIVATE.encode(), b'x'*(ERROR_BODY_LIMIT+1), [], {'errors':PRIVATE},
                         {'errors':[{'code':[PRIVATE],'message':{'secret':PRIVATE}}]},
                         b'{"error":{"code":"'+PRIVATE.encode()+b'","code":7003,"extra":"'+PRIVATE.encode()+b'"}}']:
            failure = _safe_http_error(http_error(document))
            self.assertEqual(failure.status, 400)
            self.assertNotIn(PRIVATE, str(failure)+repr(failure.__dict__))

    def test_read_limit_closure_and_read_failures_remain_safe(self):
        class Body(BytesIO):
            def read(self, size=-1):
                self.requested = size
                raise OSError(PRIVATE)
        body = Body()
        failure = _safe_http_error(HTTPError('https://unused.invalid',400,PRIVATE,{},body))
        self.assertEqual(body.requested, ERROR_BODY_LIMIT+1)
        self.assertTrue(body.closed)
        self.assertNotIn(PRIVATE, str(failure))


if __name__ == '__main__':
    unittest.main()
