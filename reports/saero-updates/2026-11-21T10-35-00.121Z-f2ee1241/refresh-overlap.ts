import {readdirSync,readFileSync,writeFileSync,unlinkSync} from 'node:fs';
const root=new URL('./',import.meta.url),cache=new URL('./cache/rpc/',root);
const baseline=JSON.parse(readFileSync(new URL('baseline-report.json',root),'utf8'));
const overlap=baseline.snapshot.at.slice(0,10)+'T00:00:00.000Z',seconds=Date.parse(overlap)/1000;
const rows=readdirSync(cache).map(file=>({file,chain:file.startsWith('chain-')?Number(file.split('-')[1]):file.startsWith('arc-')?5042:8453,...JSON.parse(readFileSync(new URL(file,cache),'utf8'))}));
const before={8453:0n,5042:0n,42161:0n,4663:0n};
for(const row of rows){if(row.method==='eth_getBlockByNumber'&&row.result?.number&&row.result?.timestamp&&Number(BigInt(row.result.timestamp))<seconds){const n=BigInt(row.result.number);if(n>before[row.chain])before[row.chain]=n;}}
const invalidated=[];
for(const row of rows){let high;if(row.method==='eth_getLogs')high=BigInt(row.params[0].toBlock);else if(row.method==='eth_getTransactionReceipt'&&row.result?.blockNumber)high=BigInt(row.result.blockNumber);else continue;if(high>=before[row.chain]){unlinkSync(new URL(row.file,cache));invalidated.push({file:row.file,chainId:row.chain,method:row.method});}}
const audit={overlapUtc:overlap,policy:'Re-read from no later than last report UTC midnight; rebuild normalized histories and deduplicate by chain/transactionHash/logIndex.',conservativeFromBlocks:Object.fromEntries(Object.entries(before).map(([k,v])=>[k,String(v)])),invalidated,invalidatedCount:invalidated.length,at:new Date().toISOString()};
writeFileSync(new URL('activity-refresh.json',root),JSON.stringify(audit,null,2));console.log(JSON.stringify({overlapUtc:overlap,fromBlocks:audit.conservativeFromBlocks,invalidated:invalidated.length}));
