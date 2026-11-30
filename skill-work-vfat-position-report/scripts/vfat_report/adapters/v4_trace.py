"""Verified Uniswap V4 modifyLiquidity return values from Parity execution traces.

PoolManager returns (callerDelta, feesAccrued); principal = callerDelta - feesAccrued.
BalanceDelta packs signed int128 currency0 then currency1. Never use net ERC20
settlement as gross LP principal. No hook adjustments are accepted by the caller.
"""
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from ..contracts import TokenAmount, Valuation
from ..events import _data_words, _hex_int, _topic_address

MODIFY_SELECTOR = '0x5a6bcfda'

def _signed128(value):
    return value - (1 << 128) if value & (1 << 127) else value

def _delta(word):
    raw = int(word, 16)
    return (_signed128(raw >> 128), _signed128(raw & ((1 << 128)-1)))

def _signed256(word):
    value = int(word,16)
    return value - (1 << 256) if value & (1 << 255) else value

def _verified_tree(trace, receipt):
    if not isinstance(trace, list) or not trace:
        raise ValueError('trace_missing')
    nodes = {}
    for node in trace:
        if not isinstance(node, Mapping) or not isinstance(node.get('action'), Mapping):
            raise ValueError('trace_node_shape_invalid')
        action = node['action']
        if (not isinstance(node.get('traceAddress'), list)
                or not isinstance(node.get('subtraces'), int) or node['subtraces'] < 0):
            raise ValueError('trace_tree_shape_invalid')
        if node.get('type') == 'call':
            if any(not isinstance(action.get(k), str) for k in ('from','to','input','value','callType')):
                raise ValueError('trace_call_shape_invalid')
            result = node.get('result')
            if (not isinstance(result, Mapping) or not isinstance(result.get('output'), str)
                    or not result['output'].startswith('0x')):
                raise ValueError('trace_result_shape_invalid')
        path = tuple(node['traceAddress'])
        if (path in nodes or any(not isinstance(i,int) or i < 0 for i in path)
                or str(node['transactionHash']).lower() != receipt['transactionHash'].lower()
                or str(node['blockHash']).lower() != receipt['blockHash'].lower()
                or _hex_int(node['blockNumber']) != _hex_int(receipt['blockNumber'])):
            raise ValueError('trace_identity_or_duplicate')
        nodes[path] = node
    if () not in nodes:
        raise ValueError('trace_root_missing')
    for path,node in nodes.items():
        if path and path[:-1] not in nodes:
            raise ValueError('trace_parent_missing')
        children = {p[-1] for p in nodes if len(p)==len(path)+1 and p[:-1]==path}
        if children != set(range(node['subtraces'])):
            raise ValueError('trace_incomplete')
        # Fail closed for reverted internal branches, even if the receipt succeeded.
        # A later version can explicitly reconcile their absence from receipt logs.
        if node.get('error'):
            raise ValueError('trace_reverted_branch')
    root = nodes[()]['action']
    if root.get('from','').lower() != receipt.get('from','').lower():
        raise ValueError('trace_sender_mismatch')
    if root.get('to','').lower() != receipt.get('to','').lower():
        raise ValueError('trace_target_mismatch')
    return nodes

def enrich_compound(adapter, decoded, receipt, token_ids, profile, logs):
    trace = receipt.get('_execution_trace')
    if trace is None or decoded.action_type.lower() not in ('compound', 'compounded'):
        return decoded
    try:
        return _enrich(adapter, decoded, receipt, token_ids, profile, logs, trace)
    except (KeyError, TypeError, IndexError, ValueError) as error:
        return replace(decoded, warnings=tuple((*decoded.warnings,
                         'trace_evidence_rejected:'+str(error))))

def _enrich(adapter, decoded, receipt, token_ids, profile, logs, trace):
    from .ethereum_uniswap_v4 import MODIFY_LIQUIDITY_TOPIC, NATIVE
    nodes = _verified_tree(trace,receipt)
    expected = Counter()
    for log in logs:
        topics = [t.lower() for t in log.get('topics',[])]
        if log.get('address','').lower() == adapter.pool_manager and topics and topics[0] == MODIFY_LIQUIDITY_TOPIC:
            words = _data_words(log['data'])
            if (len(topics)!=3 or topics[1] != adapter.pool_id or
                _topic_address(topics[2]) != adapter.position_manager or
                len(words)!=4 or int(words[3],16) not in token_ids):
                raise ValueError('trace_foreign_liquidity_operation')
            expected[tuple(int(w,16) for w in words)] += 1
    actual = Counter()
    principal = [0,0]
    gross = [0,0]
    credits = [0,0]
    positive_count = zero_count = 0
    native_fee = 0
    for node in nodes.values():
        a = node.get('action',{})
        if node.get('type') != 'call' or a.get('callType') != 'call':
            continue
        sender,recipient = a.get('from','').lower(),a.get('to','').lower()
        if sender in profile.tracked_sickle_addresses and recipient in profile.automation_fee_recipients:
            native_fee += _hex_int(a.get('value','0x0'))
        data = a.get('input','')
        if recipient != adapter.pool_manager or not data.startswith(MODIFY_SELECTOR):
            continue
        words = _data_words('0x'+data[10:])
        if len(words)<11:
            raise ValueError('trace_modify_input_invalid')
        key = ('0x'+words[0][-40:], '0x'+words[1][-40:], int(words[2],16), int(words[3],16), '0x'+words[4][-40:])
        if key != adapter.pool_key or sender != adapter.position_manager or int(words[8],16) not in token_ids:
            raise ValueError('trace_foreign_liquidity_operation')
        actual[tuple(int(w,16) for w in words[5:9])] += 1
        liquidity = _signed256(words[7])
        if liquidity < 0:
            raise ValueError('trace_compound_contains_withdrawal')
        output = _data_words(node['result']['output'])
        if len(output)!=2:
            raise ValueError('trace_modify_output_invalid')
        caller,fees = _delta(output[0]),_delta(output[1])
        if any(f<0 for f in fees):
            raise ValueError('trace_negative_fee_credit')
        gross = [x+y for x,y in zip(gross,fees)]
        if liquidity == 0:
            zero_count += 1
            if caller != fees:
                raise ValueError('trace_zero_liquidity_principal')
        else:
            positive_count += 1
            added = [f-c for c,f in zip(caller,fees)]
            if any(x<0 for x in added):
                raise ValueError('trace_positive_liquidity_sign')
            principal = [x+y for x,y in zip(principal,added)]
            credits = [x+y for x,y in zip(credits,fees)]
    if not expected or actual != expected or not positive_count or not zero_count:
        raise ValueError('trace_receipt_operation_mismatch')
    # ERC20 fee transfers were independently attributed by the receipt decoder.
    # This extension supplies native transfers and both currency deltas.
    def amounts(values):
        return tuple(TokenAmount(token,profile.tokens[token].symbol,profile.tokens[token].decimals,raw)
                     for token,raw in sorted(values.items()) if raw)
    pair = profile.pools[adapter.pool_id]
    fees = {x.token_address:x.raw_amount for x in decoded.automation_fees}
    if native_fee:
        fees[NATIVE] = native_fee
    complete = Valuation(None,reason='historical_usd_unavailable',evidence_complete=True)
    removed = {'native_claim_unavailable','native_fee_unavailable','lp_settlement_unavailable'}
    return replace(decoded,
        gross_claims=amounts(dict(zip(pair,gross))),
        lp_additions=amounts(dict(zip(pair,principal))),
        lp_fee_credits=amounts(dict(zip(pair,credits))),
        automation_fees=amounts(fees),
        gross_claim_usd=complete, net_compound_usd=complete,
        automation_fee_usd=complete if fees else Valuation(Decimal(0),source='verified_trace_no_fee'),
        amount_evidence_source='ethereum_trace_modifyLiquidity_and_receipt',
        warnings=tuple(w for w in decoded.warnings if w not in removed))
