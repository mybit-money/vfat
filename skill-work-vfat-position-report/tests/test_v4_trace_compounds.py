import copy
import json
import unittest
from datetime import datetime
from pathlib import Path
from vfat_report.events import MergedActivity
from test_ethereum_uniswap_v4 import position, ROOT, ETH, DRV
from vfat_report.adapters.ethereum_uniswap_v4 import EthereumUniswapV4Adapter

FIX = Path(__file__).parent / 'fixtures/ethereum-uniswap-v4/traces'
NETTED = '0x834f4db97866629b0730b289f72ab93d01ae911b1e5343527ce0694665da2a1d'
ROUTED = '0xc38e4732e2bc896efcfa695e2028beb79258340fd22a7e9afa051d93c5f6601b'

class TraceCompoundTests(unittest.TestCase):
    def decode(self, tx, mutate=None):
        d = json.loads((FIX / (tx+'.json')).read_text())
        a = d['activity']
        activity = MergedActivity(1, tx, datetime.fromisoformat(a['timestamp']), 'compounded',
                                  (ROOT,), (ROOT,), a['isAutomation'], a['automationPaymentMethod'])
        r = d['receipt']
        r['_execution_trace'] = d['trace']
        if mutate:
            mutate(r)
        return EthereumUniswapV4Adapter().decode_receipt(activity, r, (position(),))

    def test_netted_fee_credit_is_not_missing_lp_principal(self):
        r = self.decode(NETTED)
        self.assertEqual({t.token_address:t.raw_amount for t in r.lp_additions},
                         {ETH:11793279327311048, DRV:42351039713563427147})
        self.assertTrue(r.net_compound_usd.evidence_complete)
        self.assertEqual({t.token_address:t.raw_amount for t in r.lp_fee_credits},
                         {DRV:7058130940295068})

    def test_other_pool_swap_does_not_hide_selected_pool_lp(self):
        r = self.decode(ROUTED)
        self.assertEqual({t.token_address:t.raw_amount for t in r.lp_additions},
                         {ETH:22513241308466464, DRV:258534427617308032219})
        self.assertEqual({t.token_address:t.raw_amount for t in r.gross_claims},
                         {ETH:33577718463478645, DRV:206759561446854968139})
        self.assertEqual({t.token_address:t.raw_amount for t in r.automation_fees},
                         {ETH:604398932342615, DRV:3721672106043389426})
        self.assertTrue(r.gross_claim_usd.evidence_complete)
        self.assertTrue(r.automation_fee_usd.evidence_complete)

    def test_foreign_or_incomplete_trace_preserves_partial_receipt_evidence(self):
        def wrong_hash(r):
            r['_execution_trace'][0]['transactionHash'] = '0x'+'ff'*32
        def wrong_block(r):
            r['_execution_trace'][0]['blockHash'] = '0x'+'ff'*32
        def truncate(r):
            r['_execution_trace'].pop()
        def failed_parent(r):
            r['_execution_trace'][1]['error'] = 'Reverted'
        def duplicate(r):
            r['_execution_trace'].append(copy.deepcopy(r['_execution_trace'][-1]))
        for mutation in (wrong_hash, wrong_block, truncate, failed_parent, duplicate):
            with self.subTest(mutation=mutation.__name__):
                r = self.decode(ROUTED, mutation)
                self.assertFalse(r.gross_claim_usd.evidence_complete)
                self.assertFalse(r.net_compound_usd.evidence_complete)
                self.assertTrue(r.gross_claims)  # observed DRV is retained
                self.assertTrue(any(w.startswith('trace_evidence_rejected:') for w in r.warnings))

    def test_foreign_nft_or_pool_cannot_supply_selected_principal(self):
        def alter(r, index):
            t = next(t for t in reversed(r['_execution_trace'])
                     if t.get('action',{}).get('input','').startswith('0x5a6bcfda'))
            v = t['action']['input']
            t['action']['input'] = v[:10+64*index] + format(999999,'064x') + v[10+64*(index+1):]
        for index in (2,8):
            r = self.decode(ROUTED, lambda r:alter(r,index))
            self.assertFalse(r.net_compound_usd.evidence_complete)
            self.assertFalse(r.gross_claim_usd.evidence_complete)

    def test_missing_trace_is_explicit_without_erasing_drv(self):
        r = self.decode(ROUTED, lambda r:r.pop('_execution_trace'))
        self.assertFalse(r.net_compound_usd.evidence_complete)
        self.assertEqual({t.token_address:t.raw_amount for t in r.gross_claims},
                         {DRV:206759561446854968139})

class AprAvailabilityTests(unittest.TestCase):
    def test_unknown_gross_claim_does_not_hide_known_lp_apr(self):
        from dataclasses import replace
        from datetime import timedelta
        from decimal import Decimal
        from vfat_report.contracts import Valuation, Report, Diagnostics
        from vfat_report.aggregate import build_daily_aggregates
        from vfat_report.capital import DailyCapital
        from vfat_report.runner import _annotate_unavailable
        tx = TraceCompoundTests().decode(ROUTED)
        tx = replace(tx, gross_claim_usd=Valuation(None,reason='native_claim_unavailable',evidence_complete=False),
                     automation_fee_usd=Valuation(None,reason='native_fee_unavailable',evidence_complete=False),
                     net_compound_usd=Valuation(Decimal(10),source='fixture'))
        start=tx.timestamp.replace(hour=0,minute=0,second=0)
        end=start+timedelta(days=1)
        days=build_daily_aggregates((tx,),{start.date():DailyCapital(Decimal(1000),Decimal(1),'complete')},start,end,end)
        report=Report('1.0',end,{'from':start,'to':end},tuple(days),(tx,),Diagnostics((),(),()))
        actual=_annotate_unavailable(report,False).days[0]
        self.assertEqual(actual.realized_apr_percent,Decimal(365))
        self.assertIsNone(actual.net_claim_usd)

class TraceCacheTests(unittest.TestCase):
    def test_cached_evidence_allows_offline_rerun_and_rpc_failure_keeps_partial(self):
        from tempfile import TemporaryDirectory
        from vfat_report.cache import ReportCache
        d=json.loads((FIX/(ROUTED+'.json')).read_text())
        a=d['activity']
        activity=MergedActivity(1,ROUTED,datetime.fromisoformat(a['timestamp']),'compounded',
                                (ROOT,),(ROOT,),True,'fee')
        class OfflineRpc:
            def call(self,*args):
                raise RuntimeError('offline')
        with TemporaryDirectory() as tmp:
            cache=ReportCache(Path(tmp),1,'wallet')
            adapter=EthereumUniswapV4Adapter()
            receipt=adapter.prepare_receipt(activity,d['receipt'],cache,OfflineRpc())
            r=adapter.decode_receipt(activity,receipt,(position(),))
            self.assertFalse(r.net_compound_usd.evidence_complete)
            cache.put_snapshot('execution_trace_v1_'+ROUTED,{'trace':d['trace']})
            receipt=adapter.prepare_receipt(activity,d['receipt'],cache,OfflineRpc())
            r=adapter.decode_receipt(activity,receipt,(position(),))
            self.assertTrue(r.net_compound_usd.evidence_complete)

class MalformedTraceTests(unittest.TestCase):
    def test_malformed_fetched_or_cached_trace_keeps_receipt_evidence(self):
        from tempfile import TemporaryDirectory
        from vfat_report.cache import ReportCache
        original=json.loads((FIX/(ROUTED+'.json')).read_text())
        a=original['activity']
        activity=MergedActivity(1,ROUTED,datetime.fromisoformat(a['timestamp']),'compounded',
                                (ROOT,),(ROOT,),True,'fee')
        def root_action_null(t): t[0]['action']=None
        def child_action_string(t): t[-1]['action']='broken'
        def child_address_null(t): t[-1]['action']['to']=None
        def result_string(t): t[-1]['result']='broken'
        def output_null(t): t[-1]['result']['output']=None
        def children_null(t): t[0]['subtraces']=None
        def path_null(t): t[-1]['traceAddress']=None
        for mutation in (root_action_null,child_action_string,child_address_null,
                         result_string,output_null,children_null,path_null):
            for cached in (True,False):
                with self.subTest(mutation=mutation.__name__,cached=cached),TemporaryDirectory() as tmp:
                    trace=copy.deepcopy(original['trace']); mutation(trace)
                    class Rpc:
                        def call(self,*args): return trace
                    cache=ReportCache(Path(tmp),1,'wallet')
                    if cached: cache.put_snapshot('execution_trace_v1_'+ROUTED,{'trace':trace})
                    adapter=EthereumUniswapV4Adapter()
                    receipt=adapter.prepare_receipt(activity,original['receipt'],cache,Rpc())
                    result=adapter.decode_receipt(activity,receipt,(position(),))
                    self.assertFalse(result.gross_claim_usd.evidence_complete)
                    self.assertFalse(result.net_compound_usd.evidence_complete)
                    self.assertEqual({x.token_address:x.raw_amount for x in result.gross_claims},
                                     {DRV:206759561446854968139})
                    self.assertTrue(cache.diagnostics or result.warnings)
