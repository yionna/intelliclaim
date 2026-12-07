"""Check that reporting failures/missing artifacts cannot inflate evaluation scores."""
import unittest
from evaluation.run_eval import grade_observation, grade_answer, numbers_match


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.case = {'id':'example','expected_status':'answered','scope':{'status':'approved'}}
        self.expected = {'claim_count':7}
        self.observation = {'status':'answered','metrics':self.expected,'scope':{'status':'approved'},
                            'validated_native_final':True}
        self.answer = {'status':'answered','answer':'The executed result follows.',
                       'tables':[{'columns':['n'],'rows':[[7]]}], 'sql':['SELECT count(*) AS n FROM claim'],
                       'assumptions':['Approved latest versions.']}
        self.events = [{'name':'final_answer','type':'tool_result','content':self.answer},
                       {'name':'report_claims','type':'tool_result','content':{
                           'result_id':'r1','evidence':{'scope':{'status':'approved'}}}}]

    def test_missing_is_unavailable_and_generic_failure_never_passes(self):
        self.assertEqual(grade_observation({},self.expected,self.case),(False,'unavailable'))
        self.assertEqual(grade_observation({'status':'unanswerable'},self.expected,self.case),(False,'wrong_status'))
        self.assertEqual(grade_answer({'status':'unanswerable'},[],self.expected,self.case),(False,'wrong_status'))

    def test_historical_observation_requires_numeric_scope_and_final_evidence(self):
        self.assertEqual(grade_observation(self.observation,self.expected,self.case),(True,'passed'))
        for key, value in [('metrics',{'claim_count':8}),('scope',{'status':'all'}),('validated_native_final',False)]:
            changed = {**self.observation,key:value}
            self.assertFalse(grade_observation(changed,self.expected,self.case)[0])

    def test_actual_output_requires_provenance_and_native_final(self):
        self.assertEqual(grade_answer(self.answer,self.events,self.expected,self.case),(True,'passed'))
        self.assertFalse(grade_answer(self.answer,[],self.expected,self.case)[0])
        self.assertFalse(grade_answer({**self.answer,'sql':[]},self.events,self.expected,self.case)[0])
        self.assertFalse(grade_answer(self.answer,self.events,{'claim_count':8},self.case)[0])

    def test_counts_exact_money_tolerance_and_nonfinite_rejected(self):
        self.assertTrue(numbers_match({'net_sgd':1.009},{'net_sgd':1.0}))
        self.assertFalse(numbers_match({'net_sgd':1.02},{'net_sgd':1.0}))
        for value in [7.01,True,float('nan'),float('inf'),'7',None]:
            self.assertFalse(numbers_match({'claim_count':value},self.expected))

    def test_conflicting_aliases_do_not_pass(self):
        answer = {**self.answer,'tables':[{'columns':['n','claims'],'rows':[[7,8]]}]}
        self.assertEqual(grade_answer(answer,self.events,self.expected,self.case),(False,'conflicting_figures'))


if __name__ == '__main__':
    unittest.main()
