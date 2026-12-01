"""Safety, semantic and independent-oracle tests; synthetic data only unless opted in."""

from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import duckdb

from business_rules import DataQualityError, reporting_window
from data_access import DataAccessError, open_readonly
from semantic_layer import ClaimsAnalytics, get_catalogue
from sql_safety import SQLSafetyError
from sql_tool import SQLExecutionError, execute_sql


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_DB = os.environ.get("CLAIMS_DB")
ORIGINAL_DATE = os.environ.get("CLAIMS_TEST_AS_OF")
CANARY = "SYNTHETIC_PRIVATE_NOTE_CANARY_82e1"


def rows(result):
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


def oracle(db, name, as_of):
    parts = re.split(r"^-- name: ([a-z_]+)\s*$", (ROOT / "tests/oracles.sql").read_text(), flags=re.M)
    queries = dict(zip(parts[1::2], parts[2::2]))
    with duckdb.connect(str(db), read_only=True) as con:
        sql = queries[name]
        return con.execute(sql, {"as_of": as_of} if "$as_of" in sql else {}).fetchall()


class OracleChecks:
    """The same independent comparisons run on a second, differently shaped database."""

    def test_summary_oracle(self):
        expected = oracle(self.db, "summary", self.as_of)[0]
        actual = self.analytics.report(measures=("claim_count", "net_amount", "average_claim_size"))["rows"][0]
        self.assertEqual(actual[0], expected[0])
        self.assertAlmostEqual(actual[1], expected[1], places=6)
        self.assertAlmostEqual(actual[2], expected[2], places=6)

    def test_previous_month_oracle(self):
        expected = oracle(self.db, "previous_month", self.as_of)[0]
        actual = self.analytics.report(period="last_month")["rows"][0]
        self.assertEqual(actual[0], expected[0])
        self.assertAlmostEqual(actual[1], expected[1], places=6)

    def test_country_oracle(self):
        expected = {key: (n, amount) for key, n, amount in oracle(self.db, "countries", self.as_of)}
        actual = rows(self.analytics.report(dimensions=("country",)))
        self.assertEqual(set(expected), {row["country_key"] for row in actual})
        for row in actual:
            n, amount = expected[row["country_key"]]
            self.assertEqual(row["claim_count"], n)
            self.assertAlmostEqual(row["net_amount"], amount, places=6)

    def test_rejection_oracle(self):
        actual = self.analytics.report(period="last_quarter", status="rejected", measures=("claim_count",))
        self.assertEqual(actual["rows"][0][0], oracle(self.db, "rejected_quarter", self.as_of)[0][0])
        self.assertTrue(any("timestamp present" in x for x in actual["assumptions"]))

    def test_diagnosis_oracle(self):
        expected = dict(oracle(self.db, "diagnoses", self.as_of))
        actual = rows(self.analytics.diagnosis_ranking(top=10000))
        self.assertEqual({row["diagnosis_code"]: row["claims"] for row in actual}, expected)
        self.assertTrue(any("non-additive" in x for x in self.analytics.diagnosis_ranking()["assumptions"]))

    def test_drug_oracle(self):
        expected = oracle(self.db, "drug_cost", self.as_of)[0]
        actual = self.analytics.report(measures=("drug_cost", "drug_line_count", "drug_quantity"))["rows"][0]
        self.assertAlmostEqual(actual[0], expected[0], places=6)
        self.assertEqual(actual[1:], list(expected[1:]))

    def test_inventory_oracle(self):
        expected = {str(key): n for key, n in oracle(self.db, "provider_inventory", self.as_of)}
        actual = {row["type_code"]: row["providers"] for row in rows(self.analytics.provider_inventory())}
        self.assertEqual(actual, expected)


class SyntheticTests(OracleChecks, unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="claims-layer-tests-")
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "other.duckdb"
        self.as_of = "2028-03-17"
        with duckdb.connect(str(self.db)) as con:
            con.execute((ROOT / "schema.sql").read_text())
            con.execute("INSERT INTO provider VALUES (1,'A',1,'SG','N'),(2,'B',2,'MY','S'),(3,'Unused',1,'VN','N')")
            con.execute("INSERT INTO doctor VALUES (1,'Same name','10'),(2,'Same name','20'),(-1,'Another','20')")
            con.execute("INSERT INTO drug VALUES (1,'Drug A','001'),(2,'Drug B','002')")
            con.execute("INSERT INTO ref_icd VALUES (10,'A','Alpha'),(20,'B','Beta'),(30,'C','Unused')")
            con.execute("INSERT INTO lookup VALUES ('PROVIDER_TYPE','001','GP'),('PROVIDER_TYPE','002','Specialist'),"
                        "('PROVIDER_REGION','N','North'),('PROVIDER_REGION','N','North'),('PROVIDER_REGION','S','South'),"
                        "('SPECIALTY','10','General'),('SPECIALTY','20','Cardiology'),('VISIT_TYPE','1','Sickness')")
            def claim(cid, provider, doctor, visit, approved, rejected, voided, currency, rate, amount, loaded):
                con.execute("INSERT INTO claim VALUES (?,?,?,?,?,?,?,?,?,?,?,'1',?)",
                            [cid,provider,doctor,visit,approved,rejected,voided,currency,rate,amount,amount,loaded])
            claim(1,1,'1','2028-02-02','2028-02-03',None,None,'SGD',1,100,'2028-02-03')
            claim(1,1,'1','2028-02-02','2028-02-03',None,'2028-03-19','SGD',1,100,'2028-03-19')
            claim(2,1,'1','2028-02-05','2028-02-06',None,None,'SGD',1,100,'2028-02-06')
            claim(2,2,'2','2028-03-02','2028-03-03',None,None,'MYR',3.3,330,'2028-03-20')
            claim(3,1,'001','2028-02-29','2028-03-01','2028-03-02',None,'SGD',1,100,'2028-03-02')
            claim(4,999,'','2028-02-10','2028-02-11',None,None,'IDR',11500,1150000,'2028-02-11')
            claim(5,2,'999','2028-02-11',None,'2028-02-12',None,'MYR',3.3,330,'2028-02-12')
            claim(6,1,'1','2028-04-01','2028-03-01',None,None,'SGD',1,100,'2028-03-01')
            claim(7,1,'1.0','2028-02-20','2028-02-21',None,None,'SGD',1,-10,'2028-02-21')
            claim(8,1,'-1','2028-02-21','2028-02-22',None,None,'SGD',1,0,'2028-02-22')
            claim(9,2,'2','2027-11-12',None,'2027-11-13',None,'MYR',1,100,'2027-11-13')
            claim(10,2,'2','2028-02-22','2028-02-23',None,None,'MYR',6.6,660,'2028-02-23')
            con.executemany("INSERT INTO claim_diagnosis VALUES (?,?,?)",[(3,10,CANARY),(3,10,CANARY),(3,20,CANARY),(4,90,CANARY),(4,91,CANARY)])
            con.execute("INSERT INTO claim_drug VALUES (3,1,2,10),(3,1,3,15),(4,2,1,115000),(10,2,2,33),(2,1,1,33)")
        self.env = patch.dict(os.environ, {"CLAIMS_DB":str(self.db), "TRACE_FILE":str(Path(self.temp.name)/'trace.jsonl')})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.analytics = ClaimsAnalytics(self.as_of)

    def change(self, sql):
        with duckdb.connect(str(self.db)) as con:
            con.execute(sql)

    def test_contract_cli_json_and_shared_guard(self):
        for sql,ok in [("SELECT count(*) AS n FROM drug",True),("DELETE FROM drug",False),("SELECT diagnosis_note FROM claim_diagnosis",False)]:
            p=subprocess.run([sys.executable,str(ROOT/'run_sql.py'),'--sql',sql],capture_output=True,text=True,check=True)
            output=json.loads(p.stdout)
            self.assertIs(output['ok'],ok)
            self.assertNotIn(CANARY,p.stdout+p.stderr)
        self.assertEqual(execute_sql('SELECT count(*) AS n FROM drug'),{'columns':['n'],'rows':[[2]]})

    def test_unsafe_queries_never_expose_canary(self):
        probes=[
            'SELECT diagnosis_note FROM claim_diagnosis',
            'SELECT "DiAgNoSiS_NoTe" FROM claim_diagnosis',
            'SELECT count(diagnosis_note) FROM claim_diagnosis',
            'SELECT claim_id FROM claim_diagnosis WHERE length(diagnosis_note)>0',
            'SELECT claim_id FROM claim_diagnosis ORDER BY diagnosis_note',
            'SELECT d.* FROM claim_diagnosis d',
            'SELECT * FROM claim_diagnosis',
            'SELECT d FROM claim_diagnosis d',
            'SELECT min(d) FROM claim_diagnosis d',
            'SELECT to_json(d) FROM claim_diagnosis d',
            'WITH x AS (SELECT * FROM claim_diagnosis) SELECT to_json(x) FROM x',
            "SELECT * FROM read_text('/etc/passwd')",
            "SELECT * FROM query('SELECT diagnosis_note FROM claim_diagnosis')",
            "SELECT * FROM duckdb_secrets()",
            "SELECT getenv('HOME')",
            "SELECT current_setting('home_directory')",
            "SELECT * FROM information_schema.columns",
            "SELECT * FROM other.main.claim_diagnosis",
            'SELECT 1; DELETE FROM drug',
            "COPY drug TO '/tmp/should-not-exist.csv'",
            "ATTACH ':memory:' AS another",
            'PRAGMA show_tables',
            'EXPLAIN SELECT * FROM drug',
            'WITH RECURSIVE x(a) AS (SELECT 1 UNION ALL SELECT a+1 FROM x) SELECT * FROM x',
            'WITH drug AS (SELECT 1) SELECT * FROM drug',
        ]
        before=hashlib.sha256(self.db.read_bytes()).hexdigest()
        for sql in probes:
            with self.subTest(sql=sql):
                with self.assertRaises(SQLSafetyError): execute_sql(sql)
        self.assertEqual(before,hashlib.sha256(self.db.read_bytes()).hexdigest())
        trace=Path(os.environ['TRACE_FILE']).read_text()
        self.assertNotIn(CANARY,trace)
        events=[json.loads(line) for line in trace.splitlines()]
        self.assertEqual(len(events),2*len(probes))
        self.assertTrue(all(events[i]['type']=='tool_call' and events[i+1]['type']=='tool_result' for i in range(0,len(events),2)))

    def test_safe_ctes_unions_parameters_and_wildcards(self):
        self.assertEqual(execute_sql('WITH x AS (SELECT drug_id FROM drug) SELECT count(*) FROM x')['rows'],[[2]])
        self.assertEqual(execute_sql('SELECT count(*) FROM main.drug UNION ALL SELECT count(*) FROM doctor')['rows'],[[2],[3]])
        self.assertEqual(execute_sql('SELECT drug_id FROM drug WHERE drug_id=$id',{'id':2})['rows'],[[2]])
        self.assertEqual(execute_sql('SELECT * FROM drug')['columns'],['drug_id','name','type'])
        self.assertEqual(execute_sql('SELECT count(*) FROM claim_diagnosis')['rows'],[[5]])

    def test_nested_cte_cannot_authorize_a_persisted_view(self):
        self.change('CREATE VIEW hidden AS SELECT diagnosis_note AS payload FROM claim_diagnosis')
        with self.assertRaises(SQLSafetyError):
            execute_sql('SELECT * FROM hidden WHERE EXISTS (WITH hidden AS (SELECT 1) SELECT 1)')
        self.assertNotIn(CANARY,Path(os.environ['TRACE_FILE']).read_text())

    def test_safe_projection_excludes_unadvertised_source_columns(self):
        self.change("ALTER TABLE drug ADD COLUMN private_extra VARCHAR DEFAULT 'synthetic-extra'")
        self.assertEqual(execute_sql('SELECT * FROM drug')['columns'],['drug_id','name','type'])
        with self.assertRaises(SQLExecutionError):execute_sql('SELECT private_extra FROM drug')

    def test_catalogue_has_no_sensitive_column_or_samples(self):
        catalogue=get_catalogue()
        self.assertNotIn('diagnosis_note',json.dumps(catalogue))
        self.assertNotIn(CANARY,json.dumps(catalogue))
        self.assertEqual(catalogue['tables']['claim_diagnosis'],['claim_id','icd_id'])
        self.assertEqual(catalogue['types']['claim']['doctor_id'],'VARCHAR')
        self.assertEqual(catalogue['types']['doctor']['doctor_id'],'BIGINT')

    def test_stored_macros_cannot_override_the_trusted_parser(self):
        self.change("CREATE MACRO json_serialize_sql(x) AS 'synthetic-macro-result'")
        with self.assertRaises(DataAccessError):execute_sql('SELECT 1')

    def test_read_only_and_replacement_scan_disabled(self):
        with open_readonly() as con:
            self.assertTrue(con.execute("SELECT readonly FROM duckdb_databases() WHERE database_name=current_database()").fetchone()[0])
            self.assertEqual(con.execute("SELECT current_setting('enable_external_access')").fetchone(),(False,))
            with self.assertRaises(duckdb.Error):con.execute('DELETE FROM drug')

    def test_missing_path_does_not_create_database(self):
        missing=Path(self.temp.name)/'missing.duckdb'
        with patch.dict(os.environ,{'CLAIMS_DB':str(missing)}):
            with self.assertRaises(DataAccessError):execute_sql('SELECT 1')
        self.assertFalse(missing.exists())
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(DataAccessError):execute_sql('SELECT 1')

    def test_execution_errors_are_sanitized(self):
        with self.assertRaises(SQLExecutionError) as error:
            execute_sql("SELECT CAST('user-secret-canary' AS INTEGER)")
        self.assertNotIn('user-secret-canary',str(error.exception))

    def test_nonfinite_results_do_not_break_json_contract(self):
        for sql in ['SELECT 1.0/0',"SELECT 'NaN'::DOUBLE"]:
            with self.assertRaises(SQLExecutionError):execute_sql(sql)
        p=subprocess.run([sys.executable,str(ROOT/'run_sql.py'),'--sql','SELECT 1.0/0'],capture_output=True,text=True,check=True)
        self.assertFalse(json.loads(p.stdout)['ok'])

    def test_latest_before_filters_and_includes_later_loads(self):
        result=self.analytics.report(period='last_month')
        self.assertEqual(result['rows'][0][0],5)
        self.assertAlmostEqual(result['rows'][0][1],290)
        self.assertEqual(self.analytics.report()['rows'][0][0],6)
        # The changed newest provider is MY; an old SG row must not be resurrected.
        sg=self.analytics.report(countries=('SG',))['rows'][0]
        self.assertEqual(sg[0],3)

    def test_all_eight_status_combinations_and_future_status_timestamps(self):
        self.change('DELETE FROM claim')
        self.change("""INSERT INTO claim
          SELECT row_number() OVER (),1,'1',DATE '2028-02-10',
          CASE WHEN a THEN TIMESTAMP '2030-01-01' END,
          CASE WHEN r THEN TIMESTAMP '2030-01-01' END,
          CASE WHEN v THEN TIMESTAMP '2030-01-01' END,
          'SGD',1,10,10,'1',TIMESTAMP '2030-01-02'
          FROM (VALUES (false,false,false),(false,false,true),(false,true,false),(false,true,true),
          (true,false,false),(true,false,true),(true,true,false),(true,true,true)) x(a,r,v)""")
        for status,count in [('approved',2),('rejected',4),('voided',4),('all',8)]:
            self.assertEqual(self.analytics.report(status=status,measures=('claim_count',))['rows'],[[count]])

    def test_real_unknown_label_does_not_merge_with_missing_provider(self):
        self.change("UPDATE provider SET name='Unknown' WHERE provider_id=1")
        result=rows(self.analytics.report(dimensions=('provider',),measures=('claim_count',)))
        unknown_labels=[x for x in result if x['provider']=='Unknown']
        self.assertEqual(len(unknown_labels),2)
        self.assertEqual({x['provider_key'] for x in unknown_labels},{1,None})

    def test_drug_and_diagnosis_exists_filters_do_not_fan_out(self):
        self.assertEqual(self.analytics.report(diagnosis_ids=(10,20),measures=('claim_count',))['rows'],[[1]])
        self.assertAlmostEqual(self.analytics.report(drug_ids=(1,),measures=('net_amount',))['rows'][0][0],200)
        self.assertEqual(self.analytics.report(measures=('drug_cost','drug_line_count','drug_quantity'))['rows'][0],[50,5,9])

    def test_empty_month_grid_and_undefined_average(self):
        result=rows(self.analytics.report(dimensions=('month',),period='last_n_months',months=3,measures=('claim_count','net_amount','average_claim_size')))
        self.assertEqual([x['month'] for x in result],['2027-12','2028-01','2028-02'])
        self.assertEqual([x['claim_count'] for x in result],[0,0,5])
        self.assertIsNone(result[0]['average_claim_size'])

    def test_month_country_grid_includes_empty_requested_country(self):
        result=rows(self.analytics.report(dimensions=('month','country'),countries=('SG','MY','ZZ'),period='last_month'))
        self.assertEqual(len(result),3)
        self.assertEqual(next(x for x in result if x['country']=='ZZ')['claim_count'],0)

    def test_unmatched_and_signed_doctor_keys(self):
        result=rows(self.analytics.report(dimensions=('specialty',),measures=('claim_count',)))
        self.assertEqual({x['specialty_key']:x['claim_count'] for x in result},{'10':1,'20':3,None:2})

    def test_ranking_and_unknown_exclusion(self):
        result=rows(self.analytics.report(dimensions=('provider',),measures=('net_amount',),top=1))
        self.assertEqual(result[0]['provider_key'],2)
        known=self.analytics.report(dimensions=('country',),include_unknown=False)
        self.assertEqual(sum(x['claim_count'] for x in rows(known)),5)
        self.assertTrue(any('excluded' in x for x in known['assumptions']))

    def test_diagnosis_unknowns_deduplicate_per_final_group(self):
        result=rows(self.analytics.diagnosis_ranking(top=100))
        self.assertEqual({x['diagnosis_code']:x['claims'] for x in result},{None:5,'A':1,'B':1})
        known=rows(self.analytics.diagnosis_ranking(include_unknown=False))
        self.assertEqual({x['diagnosis_code'] for x in known},{'A','B'})

    def test_native_currency_and_per_row_rates(self):
        result=self.analytics.report(native_currency='MYR')['rows'][0]
        self.assertEqual(result,[2,990])
        self.assertAlmostEqual(self.analytics.report(countries=('MY',))['rows'][0][1],200)

    def test_invalid_rates_block_amounts_but_not_counts(self):
        for invalid in ['0','-1','NULL',"'Infinity'::DOUBLE"]:
            self.change(f'UPDATE claim SET currency_rate={invalid} WHERE claim_id=10')
            with self.assertRaises(DataQualityError):self.analytics.report()
            self.assertEqual(self.analytics.report(measures=('claim_count',))['rows'],[[6]])

    def test_missing_amount_or_line_cost_is_not_silently_dropped(self):
        self.change('UPDATE claim SET claim_amt=NULL WHERE claim_id=10')
        with self.assertRaises(DataQualityError):self.analytics.report()
        self.assertEqual(self.analytics.report(measures=('claim_count',))['rows'],[[6]])
        self.change('UPDATE claim_drug SET cost=NULL WHERE claim_id=3')
        with self.assertRaises(DataQualityError):self.analytics.report(measures=('drug_cost',))

    def test_exact_and_conflicting_version_ties(self):
        self.change('INSERT INTO claim SELECT * FROM claim WHERE claim_id=10')
        self.assertEqual(self.analytics.report()['rows'][0][0],6)
        self.change('INSERT INTO claim SELECT claim_id,provider_id,doctor_id,visit_date,approved_on,rejected_on,voided_on,currency_code,currency_rate,claim_amt+1,grand_total,visit_type,loaded_at FROM claim WHERE claim_id=10 LIMIT 1')
        with self.assertRaises(DataQualityError):self.analytics.report()

    def test_null_version_identity_is_not_an_invented_claim(self):
        self.change('UPDATE claim SET claim_id=NULL WHERE claim_id=10')
        with self.assertRaises(DataQualityError):self.analytics.report(measures=('claim_count',))

    def test_null_load_and_visit_dates_are_explicit_failures(self):
        self.change('UPDATE claim SET loaded_at=NULL WHERE claim_id=10')
        with self.assertRaises(DataQualityError):self.analytics.report(measures=('claim_count',))
        self.change("UPDATE claim SET loaded_at=TIMESTAMP '2028-02-23',visit_date=NULL WHERE claim_id=10")
        with self.assertRaises(DataQualityError):self.analytics.report(measures=('claim_count',))

    def test_unseen_currency_is_converted_by_its_recorded_rate(self):
        self.change("UPDATE claim SET currency_code='NEW',currency_rate=6.6 WHERE claim_id=10")
        self.assertAlmostEqual(self.analytics.report()['rows'][0][1],390)

    def test_empty_database_and_orphan_children(self):
        self.change('DELETE FROM claim')
        self.assertEqual(self.analytics.report()['rows'],[[0,0]])
        self.assertEqual(self.analytics.report(measures=('average_claim_size',))['rows'],[[None]])
        self.assertEqual(self.analytics.diagnosis_ranking()['rows'],[])
        self.assertEqual(sum(x['providers'] for x in rows(self.analytics.provider_inventory())),3)

    def test_lookup_duplicates_and_conflicts(self):
        baseline=self.analytics.report(dimensions=('region',))
        self.change("INSERT INTO lookup VALUES ('PROVIDER_REGION','N','North')")
        self.assertEqual(baseline['rows'],self.analytics.report(dimensions=('region',))['rows'])
        self.change("INSERT INTO lookup VALUES ('PROVIDER_REGION','N',NULL)")
        with self.assertRaises(DataQualityError):self.analytics.report(dimensions=('region',))
        self.assertEqual(self.analytics.report(measures=('claim_count',))['rows'],[[6]])

    def test_normalization_collision_and_dimension_conflict(self):
        self.change("INSERT INTO lookup VALUES ('PROVIDER_TYPE','1','Conflicting')")
        with self.assertRaises(DataQualityError):self.analytics.provider_inventory()
        self.change("INSERT INTO provider VALUES (1,'Conflicting',1,'SG','N')")
        with self.assertRaises(DataQualityError):self.analytics.report(dimensions=('country',))

    def test_exact_dimension_duplicates_do_not_inflate(self):
        self.change('INSERT INTO provider SELECT * FROM provider WHERE provider_id=1')
        self.assertEqual(sum(x['claim_count'] for x in rows(self.analytics.report(dimensions=('country',)))),6)

    def test_calls_are_independent_and_sql_is_replayable(self):
        result=self.analytics.report(period='last_month')
        self.assertEqual(execute_sql(result['sql'][0])['rows'],result['rows'])
        self.change('UPDATE claim SET claim_amt=660 WHERE claim_id=10')
        self.assertEqual(self.analytics.report(period='last_month')['rows'],result['rows'])
        self.change('UPDATE claim SET claim_amt=1320 WHERE claim_id=10')
        self.assertNotEqual(self.analytics.report(period='last_month')['rows'],result['rows'])


class DateTests(unittest.TestCase):
    def test_calendar_year_quarter_leap_and_n_months(self):
        self.assertEqual(reporting_window('2028-03-17','last_month'),(date(2028,2,1),date(2028,3,1)))
        self.assertEqual(reporting_window('2028-01-01','last_quarter'),(date(2027,10,1),date(2028,1,1)))
        self.assertEqual(reporting_window('2031-01-09','last_n_months',12),(date(2030,1,1),date(2031,1,1)))
        for period,months in [('last_n_months',0),('last_n_months',True),('last_month',2),('bad',None)]:
            with self.assertRaises(ValueError):reporting_window('2031-01-09',period,months)
        with self.assertRaises(ValueError):ClaimsAnalytics('20310109')


@unittest.skipUnless(ORIGINAL_DB and ORIGINAL_DATE,'Set CLAIMS_DB and CLAIMS_TEST_AS_OF for supplied-database oracle comparisons.')
class SuppliedDatabaseTests(OracleChecks,unittest.TestCase):
    def setUp(self):
        self.db=Path(ORIGINAL_DB)
        self.as_of=ORIGINAL_DATE
        self.analytics=ClaimsAnalytics(self.as_of)
        self.env=patch.dict(os.environ,{'CLAIMS_DB':str(self.db)})
        self.env.start()
        self.addCleanup(self.env.stop)


if __name__=='__main__':
    unittest.main()
