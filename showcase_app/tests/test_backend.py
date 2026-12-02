"""Executable source-parity, routing, failure/retry and local HTTP checks."""
from __future__ import annotations

import copy
import csv
import hashlib
import http.client
import io
import json
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

APP_ROOT = Path(__file__).resolve().parents[1]
PORTFOLIO_ROOT = APP_ROOT.parent
sys.path.insert(0, str(APP_ROOT))
from app import BODY_LIMIT, create_server, parse_target
from core import APIError, Repository, ShowcaseService, csv_download, safe_csv_cell


def error_status(call, status):
    try:
        call()
    except APIError as exc:
        assert exc.status == status, (exc.status, status)
        return exc
    raise AssertionError("Expected an APIError")


class DataTests(unittest.TestCase):
    def setUp(self):
        self.service = ShowcaseService(PORTFOLIO_ROOT)
        self.repo = self.service.repository

    def test_summary_five_distinct_outcomes_and_typed_money(self):
        summary = self.repo.summary()
        self.assertEqual([p['id'] for p in summary['projects']], ['01','02','03','04','05'])
        self.assertEqual(len({p['outcome'] for p in summary['projects']}), 5)
        self.assertTrue(all(p['synthetic'] and p['limits'] for p in summary['projects']))
        self.assertEqual(summary['projects'][1]['metrics']['net_revenue_aud'], 9664.0)
        self.assertIsInstance(summary['projects'][4]['metrics']['total_request_amount_usd'], float)

    def test_catalogue_partition_and_display_limit(self):
        for status, expected in [('all',988),('CANDIDATE',963),('REVIEW',25)]:
            data = self.repo.catalogue(status)
            self.assertEqual(data['total'], 988)
            self.assertEqual(data['filtered'], expected)
            self.assertEqual(len(data['rows']), min(expected,100))
        row = self.repo.catalogue()['rows'][0]
        self.assertIsInstance(row['cost_aud'], float)
        self.assertIsInstance(row['sku'], str)

    def test_catalogue_search_and_no_match(self):
        selected = self.repo.catalogue('REVIEW','R041')
        self.assertEqual(selected['filtered'],1)
        self.assertEqual(selected['rows'][0]['issues'],'MISSING_DESCRIPTION')
        self.assertEqual(self.repo.catalogue(q='not-a-real-product-unique')['filtered'],0)

    def test_catalogue_invalid_filters(self):
        error_status(lambda:self.repo.catalogue('approved'),400)
        error_status(lambda:self.repo.catalogue(q='x'*121),400)

    def test_retail_money_recomputed_from_matching_period(self):
        expected = [2581.0,2356.5,2350.5,2376.0]
        for week, net in enumerate(expected,1):
            result = self.repo.retail(str(week))
            self.assertEqual(result['metrics']['net_revenue_aud'],net)
            self.assertEqual(len(result['rows']),50)
            self.assertTrue(all(r['return_week']==week for r in result['returns']))
            self.assertEqual(len(result['weekly']),1)
        self.assertEqual(self.repo.retail('2')['metrics']['refunds_aud'],71.0)
        self.assertEqual(self.repo.retail()['metrics']['gross_profit_aud'],3865.6)

    def test_retail_stock_is_one_snapshot_not_a_period_sum(self):
        for week in ['1','2','3']:
            result=self.repo.retail(week)
            self.assertIsNone(result['metrics']['closing_stock_units'])
            self.assertEqual(result['stock'],[])
        for week in ['all','4']:
            result=self.repo.retail(week)
            self.assertEqual(result['metrics']['closing_stock_units'],438)
            self.assertEqual(len(result['stock']),20)
        self.assertIsNone(self.repo.retail('4')['metrics']['opening_stock_units'])
        error_status(lambda:self.repo.retail('0'),400)

    def test_retail_category_week_and_source_totals_reconcile(self):
        result=self.repo.retail()
        self.assertEqual(sum(r['net_revenue_aud'] for r in result['weekly']),9664.0)
        self.assertEqual(sum(r['net_revenue_aud'] for r in result['category']),9664.0)
        self.assertEqual(result['metrics']['opening_stock_units']+result['metrics']['received_stock_units']-result['metrics']['gross_units_sold']+result['metrics']['returned_units'],438)

    def test_forecast_dimensions_and_selection_disclosure(self):
        result=self.repo.forecast()
        self.assertEqual(len(result['history']),104)
        self.assertEqual(len(result['holdout']),4)
        self.assertEqual(len(result['validation']),60)
        self.assertEqual(len({r['target_week'] for r in result['validation']}),20)
        self.assertEqual([r['predicted_tickets'] for r in result['next_four_weeks']],[322]*4)
        self.assertEqual(result['metrics']['selected_model'],'trend_annual_regression')
        self.assertEqual(result['metrics']['primary_forecast_model'],'last_value_naive')
        self.assertIn('holdout',result['metrics']['retention_evaluation_limit'].lower())

    def test_invoice_partition_preserves_invalid_raw_values(self):
        self.assertEqual(self.repo.invoices()['filtered'],30)
        self.assertEqual(self.repo.invoices('VALIDATED')['filtered'],26)
        self.assertEqual(self.repo.invoices('REVIEW')['filtered'],4)
        bad_tax=self.repo.invoice('SYN-INV-0028')
        self.assertEqual(bad_tax['header']['tax'],'TBD')
        self.assertEqual(bad_tax['header']['status'],'REVIEW')
        self.assertEqual(self.repo.invoice('SYN-INV-0021')['header']['invoice_date'],'2026-13-45')

    def test_invoice_detail_sources_and_exact_ids(self):
        result=self.repo.invoice('SYN-INV-0001')
        self.assertEqual(len(result['lines']),3)
        self.assertIsInstance(result['lines'][0]['quantity'],int)
        self.assertEqual(result['exceptions'],[])
        self.assertEqual(len(self.repo.invoice('SYN-INV-0014')['exceptions']),1)
        self.assertTrue(self.repo.download(result['pdf_url'].removeprefix('/files/')).data.startswith(b'%PDF'))
        for invoice_id in ['SYN-INV-9999','../README.txt','SYN-INV-1']:
            error_status(lambda:self.repo.invoice(invoice_id),404)
        error_status(lambda:self.repo.invoices('OK'),400)

    def test_explicit_source_allowlist(self):
        for project in ['01','02','03','04','05']:
            result=self.repo.code(project)
            self.assertEqual(result['language'],'python')
            self.assertIn('def ',result['source'])
        error_status(lambda:self.repo.code('../core.py'),404)

    def test_file_allowlist_denies_private_traversal_and_encoded_paths(self):
        denied=['deliverables/private_notes.txt','deliverables/private_archive.zip','../private_sources/notes.txt','/etc/passwd','projects/01_catalogue/../../README.txt','projects\\01_catalogue\\README.txt','projects/%2e%2e/private.txt']
        for name in denied:
            error_status(lambda:self.repo.download(name),404)

    def test_allowlisted_file_symlink_is_denied(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            target=base/'projects/01_catalogue/README.txt'
            target.parent.mkdir(parents=True)
            secret=base/'not-public.txt'
            secret.write_text('private fixture')
            target.symlink_to(secret)
            error_status(lambda:Repository(base).download('projects/01_catalogue/README.txt'),404)

    def test_query_parameters_are_allowlisted(self):
        error_status(lambda:self.service.get_json('/api/retail',{'week':'all','file':'private'}),400)
        error_status(lambda:self.service.get_json('/api/summary',{'q':'x'}),400)
        error_status(lambda:self.service.get_json('/api/not-real',{}),404)

    def test_malformed_targets_are_client_errors(self):
        for target in ['/files/%FF','/files/%C0%AF','http://[bad']:
            error_status(lambda:parse_target(target),400)


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.service=ShowcaseService(PORTFOLIO_ROOT)
        self.routing=self.service.routing
        self.session=self.routing.create()['session_id']

    def test_standard_fixture_routes_actual_fifty(self):
        result=self.routing.run(self.session,'standard')
        self.assertEqual((result['new_outcomes'],result['total_processed'],len(result['tasks']),len(result['exceptions']),len(result['events'])),(50,50,45,5,50))
        self.assertEqual(result['metrics']['task_request_amount_usd'],66850.0)
        self.assertEqual(result['metrics']['exception_request_amount_usd'],3800.0)
        self.assertEqual(result['metrics']['purchases_made'],0)
        self.assertFalse(result['can_resume'])

    def test_rerun_is_idempotent_and_exports_unchanged(self):
        self.routing.run(self.session,'standard')
        before={kind:self.routing.export(self.session,kind).data for kind in ['tasks','exceptions','events']}
        again=self.routing.run(self.session,'standard')
        self.assertEqual((again['new_outcomes'],again['already_processed']),(0,50))
        for kind in before:self.assertEqual(before[kind],self.routing.export(self.session,kind).data)

    def test_interruption_commits_seventeen_then_resumes_thirty_three(self):
        partial=self.routing.run(self.session,'standard',17)
        self.assertTrue(partial['interrupted'] and partial['can_resume'])
        self.assertEqual(partial['total_processed'],17)
        self.assertEqual(len(partial['events']),17)
        exports={kind:list(csv.DictReader(io.StringIO(self.routing.export(self.session,kind).data.decode()))) for kind in ['tasks','exceptions','events']}
        self.assertEqual(len(exports['tasks'])+len(exports['exceptions']),17)
        self.assertEqual(len(exports['events']),17)
        resumed=self.routing.run(self.session,'standard')
        self.assertEqual((resumed['new_outcomes'],resumed['already_processed'],resumed['total_processed']),(33,17,50))
        fresh=self.routing.create()['session_id']
        clean=self.routing.run(fresh,'standard')
        for key in ['tasks','exceptions','events','metrics']:self.assertEqual(resumed[key],clean[key])

    def test_sessions_are_isolated(self):
        self.routing.run(self.session,'standard',17)
        other=self.routing.create()['session_id']
        self.assertEqual(len(list(csv.DictReader(io.StringIO(self.routing.export(other,'events').data.decode())))),0)

    def test_reset_clears_only_one_disposable_session(self):
        other=self.routing.create()['session_id']
        self.routing.run(self.session,'standard')
        self.routing.run(other,'standard',17)
        self.assertEqual(self.routing.reset(self.session),{'session_id':self.session})
        self.assertEqual(len(self.routing.get(self.session).events),0)
        self.assertEqual(len(self.routing.get(other).events),17)
        result=self.routing.run(self.session,'boundaries')
        self.assertEqual(result['total_processed'],6)

    def test_amount_threshold_boundaries_use_audited_rules(self):
        result=self.routing.run(self.session,'boundaries')
        self.assertEqual([r['band_id'] for r in result['tasks']],['LEAD','LEAD','MANAGER','MANAGER','MANAGER','DIRECTOR'])

    def test_changed_established_scenario_fails_before_commit(self):
        before=self.routing.run(self.session,'standard',17)
        error_status(lambda:self.routing.run(self.session,'boundaries'),409)
        after=self.routing._snapshot(self.routing.get(self.session))
        for key in ['tasks','exceptions','events']:self.assertEqual(before[key],after[key])

    def test_duplicate_fixture_fails_before_any_commit(self):
        error_status(lambda:self.routing.run(self.session,'duplicate'),422)
        state=self.routing.get(self.session)
        self.assertEqual((len(state.processed),len(state.events),state.fingerprint),(0,0,None))
        self.assertEqual(self.routing.run(self.session,'standard')['new_outcomes'],50)

    def test_malformed_fixture_fails_before_any_commit(self):
        error_status(lambda:self.routing.run(self.session,'malformed'),422)
        state=self.routing.get(self.session)
        self.assertEqual((len(state.processed),len(state.events),state.fingerprint),(0,0,None))

    def test_stop_after_requires_exact_null_or_integer_seventeen(self):
        for value in [True,False,'17',17.0,0,-1,1.5,18]:
            error_status(lambda:self.routing.run(self.session,'standard',value),400)
        self.assertEqual(len(self.routing.get(self.session).events),0)

    def test_invalid_sessions_scenarios_and_unknown_request_fields(self):
        error_status(lambda:self.routing.run('bad','standard'),400)
        error_status(lambda:self.routing.run(str(uuid.uuid4()),'standard'),404)
        error_status(lambda:self.routing.run(self.session,'new-input'),400)
        error_status(lambda:self.service.post_json('/api/routing/run',{'session_id':self.session,'scenario':'standard','data':[]}),400)
        error_status(lambda:self.service.post_json('/api/routing/session',{'name':'x'}),400)
        error_status(lambda:self.service.post_json('/api/routing/run',{'session_id':self.session}),400)
        error_status(lambda:self.service.post_json('/api/routing/reset',{}),400)

    def test_changed_input_or_policy_fails_without_new_commits(self):
        self.routing.run(self.session,'standard',17)
        original=self.routing.fixture
        for policy in [False,True]:
            def changed(scenario):
                rows,rules=original(scenario)
                if policy:rules['owners_by_department']['IT']['manager']='MOCK-OTHER-MANAGER'
                else:rows[-1]['description']='MOCK changed input'
                return rows,rules
            with patch.object(self.routing,'fixture',side_effect=changed):
                error_status(lambda:self.routing.run(self.session,'standard'),409)
            self.assertEqual(len(self.routing.get(self.session).events),17)

    def test_classification_failure_has_no_partial_batch_commit(self):
        original=self.routing.classify
        def fail_last(row,rules):
            if row['request_id']=='REQ-050':raise ValueError('synthetic failure')
            return original(row,rules)
        with patch.object(self.routing,'classify',side_effect=fail_last):
            error_status(lambda:self.routing.run(self.session,'standard'),422)
        self.assertEqual(len(self.routing.get(self.session).processed),0)

    def test_concurrent_reruns_do_not_duplicate_outcomes(self):
        results=[]
        barrier=threading.Barrier(2)
        def run():
            barrier.wait()
            results.append(self.routing.run(self.session,'standard'))
        threads=[threading.Thread(target=run) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(timeout=5)
        self.assertTrue(all(not t.is_alive() for t in threads))
        self.assertEqual(sorted(r['new_outcomes'] for r in results),[0,50])
        self.assertEqual(len(self.routing.get(self.session).events),50)

    def test_exports_use_actual_current_state_and_formula_neutralisation(self):
        original=self.routing.fixture
        def formula_fixture(scenario):
            rows,rules=original(scenario)
            rows[0]['description']='=HYPERLINK("https://invalid.example","MOCK")'
            return rows,rules
        with patch.object(self.routing,'fixture',side_effect=formula_fixture):
            self.routing.run(self.session,'standard',17)
        exported=list(csv.DictReader(io.StringIO(self.routing.export(self.session,'tasks').data.decode())))
        self.assertEqual(len(exported),16)
        self.assertTrue(exported[0]['description'].startswith("'="))
        self.assertEqual(len(list(csv.DictReader(io.StringIO(self.routing.export(self.session,'events').data.decode())))),17)
        for value in ['=1',' +1','-1','@SUM(A1)','\tformula','\rformula','\nformula']:
            self.assertTrue(safe_csv_cell(value).startswith("'"))
        self.assertEqual(safe_csv_cell(12.5),12.5)
        self.assertEqual(safe_csv_cell('MOCK plain'),'MOCK plain')
        error_status(lambda:self.routing.export(self.session,'private'),400)

    def test_requests_never_write_project_sources(self):
        paths=[PORTFOLIO_ROOT/'projects/05_routing'/name for name in ['requests.csv','routing_rules.json','output/routing_state.json','output/mock_tasks.csv','output/exceptions.csv','output/event_log.csv']]
        before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        self.routing.run(self.session,'standard',17)
        self.routing.run(self.session,'standard')
        for kind in ['tasks','exceptions','events']:self.routing.export(self.session,kind)
        self.routing.reset(self.session)
        self.assertEqual(before,{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=create_server(0,PORTFOLIO_ROOT)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.port=cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def request(self,method,path,body=None,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.port,timeout=4)
        connection.request(method,path,body=body,headers=headers or {})
        response=connection.getresponse()
        data=response.read()
        result=(response.status,dict(response.getheaders()),data)
        connection.close()
        return result

    def post(self,path,payload,headers=None):
        status,h,body=self.request('POST',path,json.dumps(payload).encode(),{'Content-Type':'application/json',**(headers or {})})
        return status,json.loads(body)

    def test_loopback_binding_and_json_security_headers(self):
        self.assertEqual(self.server.server_address[0],'127.0.0.1')
        status,headers,body=self.request('GET','/api/summary')
        self.assertEqual(status,200)
        self.assertEqual(len(json.loads(body)['projects']),5)
        self.assertEqual(headers['X-Content-Type-Options'],'nosniff')
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertNotIn('Access-Control-Allow-Origin',headers)

    def test_host_rebinding_and_null_origin_are_rejected(self):
        for host in ['localhost.evil',f'localhost.evil:{self.port}','evil.example',f'127.0.0.1:{self.port+1}','127.0.0.1@evil.example']:
            self.assertEqual(self.request('GET','/api/summary',headers={'Host':host})[0],403)
        for origin in ['null','https://evil.example',f'http://localhost.evil:{self.port}',f'http://127.0.0.1:{self.port+1}']:
            self.assertEqual(self.post('/api/routing/session',{}, {'Origin':origin})[0],403)
        self.assertEqual(self.post('/api/routing/session',{}, {'Origin':f'http://localhost:{self.port}'})[0],200)
        self.assertEqual(self.request('GET','/api/summary',headers={'Sec-Fetch-Site':'cross-site'})[0],403)

    def test_duplicate_host_headers_are_rejected(self):
        connection=http.client.HTTPConnection('127.0.0.1',self.port,timeout=4)
        connection.putrequest('GET','/api/summary',skip_host=True)
        connection.putheader('Host',f'127.0.0.1:{self.port}')
        connection.putheader('Host',f'localhost:{self.port}')
        connection.endheaders()
        response=connection.getresponse()
        self.assertEqual(response.status,403)
        response.read();connection.close()

    def test_fresh_top_level_document_navigation_can_open_public_index(self):
        navigation={'Sec-Fetch-Site':'cross-site','Sec-Fetch-Mode':'navigate','Sec-Fetch-Dest':'document','Sec-Fetch-User':'?1'}
        status,headers,body=self.request('GET','/',headers=navigation)
        self.assertEqual(status,200)
        self.assertIn('text/html',headers['Content-Type'])
        self.assertIn(b'<html',body.lower())
        self.assertEqual(self.request('GET','/api/summary',headers=navigation)[0],403)
        self.assertEqual(self.post('/api/routing/session',{},navigation)[0],403)
        self.assertEqual(self.request('GET','/',headers={**navigation,'Origin':'https://evil.example'})[0],403)

    def test_query_validation_and_path_traversal(self):
        bad=['/api/catalogue?status=bad','/api/catalogue?status=all&status=REVIEW','/api/summary?q=x','/api/retail?week=5','/files/%2e%2e/private.txt','/files/%252e%252e/private.txt','/files/projects/01_catalogue/../../README.txt','/files/%FF','/files/%C0%AF']
        for path in bad:
            status,_,body=self.request('GET',path)
            self.assertEqual(status,400,path)
            self.assertIn('error',json.loads(body))

    def test_private_files_denied_and_known_pdf_code_available(self):
        for path in ['/files/deliverables/private_notes.txt','/files/deliverables/private_archive.zip','/api/code/../../app.py']:
            self.assertIn(self.request('GET',path)[0],{400,404})
        status,headers,body=self.request('GET','/files/projects/04_extraction/inputs/SYN-INV-0001.pdf')
        self.assertEqual(status,200);self.assertTrue(body.startswith(b'%PDF'))
        self.assertIn("frame-ancestors 'self'",headers['Content-Security-Policy'])
        status,_,body=self.request('GET','/api/code/05')
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['filename'],'route_requests.py')

    def test_unsupported_content_types_and_body_limits(self):
        self.assertEqual(self.request('POST','/api/routing/session',b'{}',{'Content-Type':'text/plain'})[0],415)
        self.assertEqual(self.request('POST','/api/routing/session',b'{}')[0],415)
        self.assertEqual(self.request('POST','/api/routing/session',b' '* (BODY_LIMIT+1),{'Content-Type':'application/json'})[0],413)
        for data in [b'{',b'[]',b'{"x":NaN}',b'{"x":1,"x":2}',b'\xff']:
            self.assertEqual(self.request('POST','/api/routing/session',data,{'Content-Type':'application/json'})[0],400)

    def test_http_interruption_resume_rerun_and_state_csv(self):
        status,result=self.post('/api/routing/session',{})
        self.assertEqual(status,200)
        session=result['session_id']
        status,partial=self.post('/api/routing/run',{'session_id':session,'scenario':'standard','stop_after':17})
        self.assertEqual(status,200);self.assertTrue(partial['interrupted'])
        self.assertEqual(partial['total_processed'],17)
        status,headers,data=self.request('GET',f'/api/routing/export?session_id={session}&kind=events')
        self.assertEqual(status,200);self.assertIn('attachment',headers['Content-Disposition'])
        self.assertEqual(len(list(csv.DictReader(io.StringIO(data.decode())))),17)
        status,resumed=self.post('/api/routing/run',{'session_id':session,'scenario':'standard','stop_after':None})
        self.assertEqual((status,resumed['new_outcomes'],resumed['already_processed']),(200,33,17))
        status,again=self.post('/api/routing/run',{'session_id':session,'scenario':'standard','stop_after':None})
        self.assertEqual((status,again['new_outcomes'],again['already_processed']),(200,0,50))
        status,reset=self.post('/api/routing/reset',{'session_id':session})
        self.assertEqual((status,reset['session_id']),(200,session))
        status,_,data=self.request('GET',f'/api/routing/export?session_id={session}&kind=events')
        self.assertEqual(len(list(csv.DictReader(io.StringIO(data.decode())))),0)

    def test_http_invalid_fixtures_and_changed_scenario(self):
        for scenario in ['duplicate','malformed']:
            _,created=self.post('/api/routing/session',{})
            session=created['session_id']
            status,result=self.post('/api/routing/run',{'session_id':session,'scenario':scenario,'stop_after':None})
            self.assertEqual(status,422);self.assertIn('details',result)
            self.assertEqual(len(self.server.service.routing.get(session).events),0)
        _,created=self.post('/api/routing/session',{})
        session=created['session_id']
        self.post('/api/routing/run',{'session_id':session,'scenario':'standard','stop_after':17})
        status,_=self.post('/api/routing/run',{'session_id':session,'scenario':'boundaries','stop_after':None})
        self.assertEqual(status,409)
        self.assertEqual(len(self.server.service.routing.get(session).events),17)

    def test_http_rejects_wrong_types_fields_and_methods(self):
        _,created=self.post('/api/routing/session',{})
        for value in [True,False,'17',17.0,0]:
            self.assertEqual(self.post('/api/routing/run',{'session_id':created['session_id'],'scenario':'standard','stop_after':value})[0],400)
        self.assertEqual(self.post('/api/routing/session',{'upload':'not-supported'})[0],400)
        for method in ['PUT','DELETE','OPTIONS','TRACE','BREW']:
            status,_,body=self.request(method,'/api/summary')
            self.assertEqual(status,405);self.assertIn('error',json.loads(body))

    def test_http_unexpected_error_is_generic_json(self):
        with patch.object(self.server.service,'get_json',side_effect=RuntimeError('/private/host/path secret')):
            status,_,body=self.request('GET','/api/summary')
        self.assertEqual(status,500)
        self.assertEqual(json.loads(body),{'error':'Internal synthetic showcase error'})
        self.assertNotIn(b'/private',body)


class RecordingResult(unittest.TextTestResult):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.records=[]

    def addSuccess(self,test):
        super().addSuccess(test);self.records.append({'test':test.id().split('__main__.')[-1],'status':'PASS'})

    def addFailure(self,test,err):
        super().addFailure(test,err);self.records.append({'test':test.id().split('__main__.')[-1],'status':'FAIL'})

    def addError(self,test,err):
        super().addError(test,err);self.records.append({'test':test.id().split('__main__.')[-1],'status':'ERROR'})


if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner=unittest.TextTestRunner(verbosity=2,resultclass=RecordingResult)
    result=runner.run(suite)
    report={'synthetic':True,'scope':'Loopback-only source adapters, isolated in-memory MOCK routing and local HTTP boundaries; no production certification','test_count':result.testsRun,'passed':sum(r['status']=='PASS' for r in result.records),'failures':len(result.failures),'errors':len(result.errors),'all_passed':result.wasSuccessful(),'tests':result.records,'source_sha256':{name:hashlib.sha256((APP_ROOT/name).read_bytes()).hexdigest() for name in ['app.py','core.py','tests/test_backend.py']}}
    (APP_ROOT/'backend_verification.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
