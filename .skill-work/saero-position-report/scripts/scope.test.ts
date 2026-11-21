import {test} from 'node:test';import assert from 'node:assert/strict';import * as scope from '../assets/engine/scope.ts';
test('new allocation chain cannot silently produce a complete Base/Arc APR',()=>{
 assert.equal(typeof scope.checkScope,'function');
 assert.throws(()=>scope.checkScope([{eventName:'GaugesAllocated',args:{_tokenId:'70001',_chainId:'10'}}],[]),/10/);
 assert.throws(()=>scope.checkScope([],[{tokenId:'70002',chains:['1']}]),/1/);
 assert.doesNotThrow(()=>scope.checkScope([{args:{_tokenId:'99999',_chainId:'5042'}}],[{tokenId:'99999',chains:['8453','5042']}]));
});
test('selling and reacquiring an NFT does not inherit uninterrupted ownership APR',()=>{
 assert.equal(typeof scope.checkOwnership,'function');const wallet='0x1111111111111111111111111111111111111111',other='0x2222222222222222222222222222222222222222',zero='0x0000000000000000000000000000000000000000';const rows=[{transactionHash:'mint',args:{tokenId:'7',from:zero,to:wallet}},{transactionHash:'sale',args:{tokenId:'7',from:wallet,to:other}},{transactionHash:'buy',args:{tokenId:'7',from:other,to:wallet}}];
 assert.throws(()=>scope.checkOwnership(rows,{wallet,positions:[{id:'7'}]}),/ownership|sold|acquir/i);
});
