import {existsSync,readFileSync,writeFileSync} from 'node:fs';import {resolve} from 'node:path';import {fileURLToPath} from 'node:url';
export function checkScope(voter:any[],pending:any[]){
 const seen=new Set<number>();for(const event of voter)if(event.args?._chainId!==undefined)seen.add(Number(event.args._chainId));for(const position of pending)for(const chain of position.chains??[])seen.add(Number(chain));
 if(voter.some(e=>Number(e.args?._chainId)===0&&['RewardsClaimDispatched','GaugesAllocated'].includes(e.eventName)))throw Error('Unexpected claim or gauge allocation on virtual CHAIN0');
 const unsupported=[...seen].filter(id=>id!==0&&![8453,5042,42161,4663].includes(id));if(unsupported.length)throw Error(`Unsupported allocation chains: ${unsupported.join(', ')}. Extend collection, pricing and verification before reporting a complete APR.`);
 return {supportedChains:[8453,5042,42161,4663],virtualUnallocatedRootBucket:0,observedChains:[...seen].sort((a,b)=>a-b)};
}
export function checkOwnership(transfers:any[],initial:any,acquisitions:any[]=[]){
 const wallet=initial.wallet.toLowerCase();const helper='0xd8dfda6507076350618c3f234890a8cd7f4cb546';
 for(const position of initial.positions){const owned=transfers.filter(t=>String(t.args.tokenId)===String(position.id));const minted=owned.find(t=>BigInt(t.args.from)===0n);const acquiredIndex=owned.findIndex(t=>t.args.to.toLowerCase()===wallet);const acquired=owned[acquiredIndex];if(!minted||!acquired)throw Error('Missing ownership origin '+position.id);if(minted.transactionHash!==acquired.transactionHash){const evidence=acquisitions.find(a=>a.tokenId===position.id&&a.wallet.toLowerCase()===wallet&&a.tx===acquired.transactionHash);if(!evidence||!(evidence.costUsd>0)||BigInt(evidence.rawPayment??0)<=0n||Number(BigInt(acquired.blockTimestamp))!==evidence.timestamp||Number(BigInt(acquired.logIndex))!==evidence.logIndex)throw Error(`NFT ${position.id} was acquired after mint: establish acquisition date/cost and previous-owner income.`);}
  for(const transfer of owned.slice(acquiredIndex+1)){const from=transfer.args.from.toLowerCase(),to=transfer.args.to.toLowerCase();if((from===wallet&&to!==wallet&&to!==helper)||(to===wallet&&from!==wallet&&from!==helper))throw Error(`NFT ${position.id} has unexplained ownership changes: restore economic ownership intervals before reporting APR.`);}
 }
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const root=new URL('./cache/',import.meta.url);const read=(f:string)=>JSON.parse(readFileSync(new URL(f,root),'utf8'));
 const initial=read('initial.json');if(!initial.positions.length)throw Error('No currently owned sAERO NFTs. Report this fact; historical closed positions need a separate analysis.');
 checkOwnership(read('transfers.json'),initial,read('acquisitions.json'));
 const coverage=checkScope(read('voter.json'),read('pending.json'));writeFileSync(new URL('scope.json',root),JSON.stringify(coverage,null,2));console.log('Allocation chain scope verified',coverage);
}
