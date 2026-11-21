import {createPublicClient,http,formatUnits} from 'viem';
import {readFileSync,writeFileSync} from 'node:fs';
const client=createPublicClient({transport:http(process.env.BASE_RPC_URL||'https://base-rpc.publicnode.com',{timeout:20000})});
const escrow='0xbf7977e1521e9a3032bf7243ee4712f311f13915';const abi=JSON.parse(readFileSync(new URL('./cache/'+escrow+'.abi.json',import.meta.url),'utf8'));
if(await client.getChainId()!==8453)throw Error('BASE_RPC_URL is not Base (8453)');
const block=await client.getBlock({blockTag:'latest'});const number=block.number;const wallet='0x330d2a845d2df4e329034d72719c7c53f9c1f87a';
const read=(address,abi,functionName,args=[])=>client.readContract({address,abi,functionName,args,blockNumber:number});
const count=await read(escrow,abi,'balanceOf',[wallet]);const ids=await Promise.all(Array.from({length:Number(count)},(_,i)=>read(escrow,abi,'tokenOfOwnerByIndex',[wallet,BigInt(i)])));
const positions=await Promise.all(ids.map(async id=>({id:String(id),staked:await read(escrow,abi,'staked',[id]),owner:await read(escrow,abi,'ownerOf',[id])})));
const evidence={blockNumber:String(number),timestamp:Number(block.timestamp),wallet,count:String(count),positions};writeFileSync(new URL('./cache/initial.json',import.meta.url),JSON.stringify(evidence,(_,v)=>typeof v==='bigint'?String(v):v,2));console.log(evidence);
const voter='0x49d7d4f17ec56ef8fa04e464af5d1a4942cc31e6';const va=JSON.parse(readFileSync(new URL('./cache/'+voter+'.abi.json',import.meta.url),'utf8'));console.log('token',await read(escrow,abi,'TOKEN'),'voter',await read(escrow,abi,'VOTER'),'chains',await read(voter,va,'chains'));
// Deployment block from Basescan's verified creation transaction, cached with the source HTML.
const creationTx='0xa4865731b13f21b465e04a27b800cca41a032df150d44319b12bae9211a286ad';
const creation=await client.getTransactionReceipt({hash:creationTx});
if(creation.blockNumber!==52688150n||creation.status!=='success')throw Error('Unexpected escrow deployment');
console.log('deployed',String(creation.blockNumber));writeFileSync(new URL('./cache/deployment.json',import.meta.url),JSON.stringify({blockNumber:String(creation.blockNumber),creationTx}));
