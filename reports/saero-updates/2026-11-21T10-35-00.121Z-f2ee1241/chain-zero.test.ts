import test from 'node:test';import assert from 'node:assert/strict';import {checkScope} from './scope.ts';
test('protocol CHAIN0 is an unallocated root bucket rather than another payout network',()=>{assert.doesNotThrow(()=>checkScope([],[{chains:['8453','0']}]));});
test('claims or gauge allocations dispatched to virtual CHAIN0 remain an error',()=>{assert.throws(()=>checkScope([{eventName:'RewardsClaimDispatched',args:{_chainId:'0'}}],[]));assert.throws(()=>checkScope([{eventName:'GaugesAllocated',args:{_chainId:'0'}}],[]));});
test('unknown real payout networks remain unsupported',()=>{assert.throws(()=>checkScope([{eventName:'RewardsClaimDispatched',args:{_chainId:'999'}}],[]));});
