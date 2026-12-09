// Read-only proof verification: no account, signer, private key or transaction send.
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {createClient,abi} from 'genlayer-js';
import {studionet,studioDevnet} from 'genlayer-js/chains';
import {TransactionHashVariant} from 'genlayer-js/types';

const root=new URL('../',import.meta.url);
const config=JSON.parse(await readFile(new URL('deployments/manifest.json',root)));
const selected=config.chain_id===61997?studioDevnet:studionet;
assert.equal(selected.id,config.chain_id);
const chain={...selected,rpcUrls:{default:{http:[config.rpc]}}};
const client=createClient({chain});
const sleep=()=>new Promise(resolve=>setTimeout(resolve,2400));
const normalize=s=>s.replace(/\r\n/g,'\n').trimEnd();
const sha=s=>createHash('sha256').update(s,'utf8').digest('hex');
const sorted=v=>Array.isArray(v)?v.map(sorted):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,sorted(v[k])])):typeof v==='bigint'?Number(v):v;
const canon=v=>JSON.stringify(sorted(v)).replace(/[\u007f-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
const source=normalize(await readFile(new URL('contracts/evidence_retraction_receipt.py',root),'utf8'));
assert.equal(normalize(await client.getContractCode(config.address)),source,'Full deployed source differs');
async function read(name,id){await sleep();return JSON.parse(await client.readContract({address:config.address,functionName:name,args:[id],transactionHashVariant:TransactionHashVariant.LATEST_FINAL}));}
const record=await read('get_record',config.record_id);
assert.equal(record.id,'err_'+sha(canon(record.config)));
assert.equal(record.config.chain_id,config.chain_id);
assert.equal(record.config.contract,config.address.toLowerCase());
assert.equal(record.baseline.sha256,sha(record.baseline.body));
const receipts=[];
for(const id of config.receipt_ids){
  const r=await read('get_receipt',id);
  assert.equal(id,'ern_'+sha(canon(r)));
  assert.equal(r.context.record_id,record.id);
  assert.equal(r.context.config_hash,sha(canon(record.config)));
  assert.deepEqual(r.context.baseline,record.baseline);
  assert.equal(r.assessment.context_hash,sha(canon(r.context)));
  assert.equal(r.assessment.notice.sha256,sha(r.assessment.notice.body));
  assert.equal(r.context.notice_sha256,r.assessment.notice.sha256);
  assert.equal(r.context.revision,receipts.length+1);
  assert.equal(r.context.previous_receipt,receipts.length?config.receipt_ids[receipts.length-1]:'');
  receipts.push(r);
}
assert.equal(receipts[0].assessment.finding.classification,'corrected');
assert.equal(receipts.at(-1).assessment.finding.classification,'withdrawn');
assert.equal(record.status,'withdrawn');
assert.equal(record.latest_receipt,config.receipt_ids.at(-1));
const txs=[];
for(const entry of config.transactions){
  await sleep();
  const tx=await client.waitForTransactionReceipt({hash:entry.hash,waitUntil:'finalized',fullTransaction:true,retries:4,interval:5000});
  assert.equal(tx.statusName,'FINALIZED');
  assert.equal(tx.lifecycle.state,'finalized');
  assert.equal(tx.lifecycle.outcome,'accepted');
  assert.equal(tx.txExecutionResultName,'FINISHED_WITH_RETURN');
  assert.equal(tx.execution_mode,'NORMAL');
  assert.equal(tx.leader_only,false);
  assert.equal(BigInt(tx.fees.userValue),0n);
  if(entry.method!=='deploy'){
    assert.equal(tx.to_address.toLowerCase(),config.address.toLowerCase());
    assert.equal(tx.from_address.toLowerCase(),record.config.owner);
    const call=abi.calldata.decode(Uint8Array.from(tx.data.calldata.raw));
    assert.equal(call.get(''),entry.method);
    if(entry.args)assert.equal(canon(call.get('args')),canon(entry.args));
    const leaders=tx.consensus_data.leader_receipt.filter(r=>r.mode==='leader'&&(!tx.last_leader||r.node_config.address.toLowerCase()===tx.last_leader.toLowerCase()));
    assert.equal(leaders.length,1);
    assert.equal(leaders[0].execution_result,'SUCCESS');
    assert.equal(leaders[0].result.status,'return');
    assert.equal(abi.calldata.decode(Uint8Array.from(leaders[0].result.payload.raw)),entry.returned_id);
  }
  txs.push({hash:entry.hash,method:entry.method,status:tx.statusName,execution:tx.txExecutionResultName,fees:tx.fees});
}
const failures=[];
for(const entry of config.failed_attempts||[]){
  await sleep();
  const tx=await client.getTransaction({hash:entry.hash});
  assert.equal(tx.statusName,'FINALIZED');
  assert.notEqual(tx.lifecycle.outcome,'accepted');
  assert.equal(tx.to_address.toLowerCase(),config.address.toLowerCase());
  assert.equal(BigInt(tx.fees.userValue),0n);
  if(entry.uncommitted_receipt_id){
    await sleep();
    const absent=await client.readContract({address:config.address,functionName:'get_receipt',args:[entry.uncommitted_receipt_id],transactionHashVariant:TransactionHashVariant.LATEST_FINAL});
    assert.equal(absent,'','Rejected leader receipt must not be persisted');
  }
  failures.push({...entry,outcome:tx.lifecycle.outcome,status:tx.statusName,fees:tx.fees});
}
const proof={checked_at:new Date().toISOString(),...config,source_matched:true,
  source_sha256:sha(source),source_normalization:'CRLF to LF, trimEnd',record,receipts,transactions:txs,failed_attempts:failures,
  limitation:'Synthetic public fixture lifecycle, not organic usage, real publisher authentication, factual truth, payment or continuous monitoring.'};
await writeFile(new URL('deployments/live-proof.json',root),JSON.stringify(proof,(_,v)=>typeof v==='bigint'?v.toString():v,2)+'\n');
console.log('Source, commitments, receipt chain and finalized full-consensus workflow verified.');
