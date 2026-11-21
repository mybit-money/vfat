import {writeFileSync} from 'node:fs';
const root=new URL('./cache/',import.meta.url);
for(const repo of ['metadex-public','metadex-slipstream-public']){
 const r=await(await fetch('https://api.github.com/repos/dromos-labs/'+repo+'/git/trees/main?recursive=1')).json();writeFileSync(new URL(repo+'-tree.json',root),JSON.stringify(r,null,2));console.log(repo,r.tree?.filter(x=>/VotingEscrow.sol|VotingRewardsManager.sol|LeafVoter.sol|Voter.sol|base.*json|8453|deployment/i.test(x.path)).map(x=>x.path));
}
for(const path of ['V3/src/core/VotingEscrow.sol','V3/src/rewards/VotingRewardsManager.sol','V3/src/voter/LeafVoter.sol','V3/src/voter/Voter.sol','deployment-addresses/root-base.json','deployment-addresses/leaf-base.json','deployment-addresses/gaugestack-base.json']){
 const text=await(await fetch('https://raw.githubusercontent.com/dromos-labs/metadex-public/main/'+path)).text();writeFileSync(new URL(path.split('/').at(-1),root),text);console.log(path,text.length);
}
