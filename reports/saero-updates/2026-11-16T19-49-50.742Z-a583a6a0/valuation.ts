import {existsSync,readFileSync,writeFileSync} from 'node:fs';import {createHash} from 'node:crypto';import {parseAbi,formatUnits} from 'viem';
import {ROOT,read,abi,M,initial,end,save} from './collect.ts';import {arcRead} from './arc.ts';import {chainRead} from './cross-chains.ts';
export const AERO='0x3f5bf3edac59d650d8fdf9657a71f2f904a3a4ee',USDC='0x833589fcd6edb6e08f4c7c32d4f71b54bda02913';
const tokenAbi=parseAbi(['function symbol() view returns (string)','function decimals() view returns (uint8)']);
const poolAbi=parseAbi(['function slot0() view returns (uint160,int24,uint16,uint16,uint16,bool)','function token0() view returns (address)','function token1() view returns (address)','function pool() view returns (address)','function stakingToken() view returns (address)','function getReserves() view returns (uint256,uint256,uint256)','function stable() view returns (bool)']);
const metadata=new Map(),markets=new Map(),priceCache=new Map();
export async function meta(chain:number,token:string){const key=chain+':'+token.toLowerCase();if(metadata.has(key))return metadata.get(key);const readFn=(...args:any[])=>chainRead(chain,...args);const result={chainId:chain,address:token.toLowerCase(),symbol:await readFn(token,tokenAbi,'symbol'),decimals:Number(await readFn(token,tokenAbi,'decimals'))};metadata.set(key,result);return result;}
export async function llama(token:string,timestamp:number){
 const url=`https://coins.llama.fi/prices/historical/${timestamp}/${token}?searchWidth=4h`;
 const path=new URL('cache/price-'+createHash('sha256').update(url).digest('hex')+'.json',ROOT);let data;
 if(existsSync(path))data=JSON.parse(readFileSync(path,'utf8'));else{const r=await fetch(url,{signal:AbortSignal.timeout(20000)});if(!r.ok)throw Error('Price HTTP '+r.status);data=await r.json();writeFileSync(path,JSON.stringify({url,requestedAt:timestamp,...data}));}
 const p=data.coins?.[token];if(!p||!Number.isFinite(p.price)||p.price<=0||Math.abs(p.timestamp-timestamp)>4*3600||p.confidence<0.5)return null;
 return {usd:p.price,source:url,quoteTimestamp:p.timestamp,offsetSeconds:p.timestamp-timestamp,confidence:p.confidence};
}
export async function registerManager(chain:number,manager:string){const key=chain+':'+manager.toLowerCase();if(markets.has(key))return markets.get(key);const rd=(...args:any[])=>chainRead(chain,...args);const gauge=await rd(manager,abi(M),'gauge');let pool;try{pool=await rd(gauge,poolAbi,'pool')}catch(e){pool=await rd(gauge,poolAbi,'stakingToken')}const token0=(await rd(manager,abi(M),'token0')).toLowerCase(),token1=(await rd(manager,abi(M),'token1')).toLowerCase();const row={chain,manager,gauge,pool,token0,token1};markets.set(key,row);await meta(chain,token0);await meta(chain,token1);return row;}
async function poolRatio(chain:number,pool:string,block:bigint){const rd=(...args:any[])=>chainRead(chain,...args);const token0=(await rd(pool,poolAbi,'token0')).toLowerCase(),token1=(await rd(pool,poolAbi,'token1')).toLowerCase();const a=await meta(chain,token0),b=await meta(chain,token1);let ratio;try{const s=await rd(pool,poolAbi,'slot0',[],block);ratio=(Number(s[0])/2**96)**2*10**(a.decimals-b.decimals);}catch(e){if(await rd(pool,poolAbi,'stable'))throw Error('Stable pool pricing requires its invariant');const r=await rd(pool,poolAbi,'getReserves',[],block);ratio=Number(r[1])/Number(r[0])*10**(a.decimals-b.decimals);}return {token0,token1,ratio};}
export async function price(chain:number,token:string,timestamp:number,block:bigint,manager?:string,depth=0):Promise<any>{
 token=token.toLowerCase();const key=[chain,token,timestamp,String(block)].join(':');if(priceCache.has(key))return priceCache.get(key);if(depth>2)return null;
 let p=chain===8453&&token===AERO?null:await llama(({8453:'base',5042:'arc',42161:'arbitrum',4663:'robinhood'}[chain])+':'+token,timestamp);
 if(chain===8453&&token===AERO){
  const pool='0xD0Acf293547457Fb4fE9eE32CA93e89497626816';const ratio=await poolRatio(8453,pool,block);const usdc=await llama('base:'+USDC,timestamp);
  if(usdc&&ratio.token0===AERO&&ratio.token1===USDC)p={usd:ratio.ratio*usdc.usd,source:`Base pool ${pool} slot0 at block ${block}; USDC: ${usdc.source}`,quoteTimestamp:timestamp,offsetSeconds:0,confidence:null,quoteUsd:usdc.usd};
 }
 if(!p&&manager){const m=await registerManager(chain,manager);if(token!==m.token0&&token!==m.token1)return null;const other=m.token0===token?m.token1:m.token0;if(other!==token){const quote=await price(chain,other,timestamp,block,undefined,depth+1);if(quote){const r=await poolRatio(chain,m.pool,block);p={usd:(r.token0===token?r.ratio:1/r.ratio)*quote.usd,source:`${chain} pool ${m.pool} slot0 at block ${block}; quote: ${quote.source}`,quoteTimestamp:timestamp,offsetSeconds:0,confidence:null};}}}
 if(p)priceCache.set(key,p);return p;
}
export function saveValuationEvidence(){save('output/token-metadata.json',[...metadata.values()]);save('output/markets.json',[...markets.values()]);save('output/prices.json',Object.fromEntries(priceCache));}
