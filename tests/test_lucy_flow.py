"""Exercise chat approvals and native receipts across simulated host rerenders."""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_queued_yes_revalidation_and_no_double_apply():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the chat flow unit test")
    script = (Path(__file__).resolve().parents[1] / "src/bactologix/ui/lucy_flow.js").read_text()
    subprocess.run([node, "-e", script + r"""
const assert = require('node:assert/strict');
globalThis.crypto ||= require('node:crypto').webcrypto;
const state = {turns:[],open:true}, sent=[], receipts=[];
const row = {id:'c1',label:'Save',target:'this isolate',kind:'button',requires_confirmation:true};
let snapshot=1, pending=null;
function mount(){
 return createLucyFlow({state,controls:{
  capture:()=>({snapshot:String(snapshot),surface:'edit',location:'Edit',text:'form',controls:[{...row}]}),
  apply:(step,capture,approval)=>{
   if(!approval)return {ok:false,confirmation:'specific-approval',message:'Confirm Save for this isolate?'};
   assert.equal(approval,'specific-approval');
   assert.equal(capture.snapshot,'1');
   receipts.push(step); pending='native-save'; return {ok:true};
  }},
  busy:()=>!!pending,pendingId:()=>pending,send:p=>sent.push(p), render:()=>{},
  isCurrent:()=>false});
}
function add(id,message){let turn={id,message,status:'queued'};state.turns.push(turn);return turn}
const first=add('first','Save this isolate');
const tooSoon=add('prequeued','yes');
let flow=mount();flow.tick();
assert.equal(sent.length,1);
flow.receive(first,{text:'',control:{id:'c1',op:'click'}});
flow=mount();flow.tick();
assert.match(first.reply,/Confirm Save/);
flow.tick();assert.match(tooSoon.reply,/Please confirm now/);
assert.equal(receipts.length,0);
const accepted=add('confirmed','yes');flow.tick();
assert.equal(receipts.length,1);assert.equal(accepted.status,'working');
flow=mount();flow.observe({id:'someone-else',ok:true,message:'Wrong response'});flow.tick();
assert.equal(sent.length,1);
flow.observe({id:pending,ok:true,message:'Settings saved.'});pending=null;
row.id='c9';snapshot++;flow=mount();flow.tick();
assert.equal(sent.length,2);assert.equal(sent[1].history[0].outcome,'Settings saved.');
assert.notEqual(sent[1].request_id,'first');
flow.receive(accepted,{control:{id:'c9',op:'click'}});flow.tick();
assert.equal(accepted.status,'done');assert.match(accepted.reply,/already tried/);assert.equal(receipts.length,1);
const secret=add('private','Set password to never-forward-this');
flow.prepareUserTurn(secret);flow.tick();
assert.equal(secret.message,'[Sensitive input omitted]');assert.equal(sent.length,2);
const review=add('review','type "confirm" into "Type the confirmation"');
let original;
flow=createLucyFlow({state,controls:{
 capture:()=>({snapshot:'review-1',controls:[{manual:true,acknowledgement:true}]}),
 humanInput:(message,capture)=>{original=[message,capture.snapshot];return {ok:true,message:'Field set.'};}
}, busy:()=>false,send:()=>assert.fail('A literal acknowledgement must stay in the browser'),render:()=>{},isCurrent:()=>false});
flow.prepareUserTurn(review);flow.tick();assert.deepEqual(original,[review.message,'review-1']);
assert.equal(review.status,'done');assert.equal(review.reply,'Field set.');
"""], check=True, timeout=10)


def test_reviewed_browser_requires_displayed_plan_and_matching_token_for_a_control():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the chat flow unit test")
    script = (Path(__file__).resolve().parents[1] / "src/bactologix/ui/lucy_flow.js").read_text()
    subprocess.run([node, "-e", script + r"""
const assert=require('node:assert/strict');
globalThis.crypto ||= require('node:crypto').webcrypto;
for(const [message, token, expected] of [['skip review','t1',0],['Approve plan','other',0],['Approve plan','t1',1]]){
 const state={reviewPlans:true,conversationId:'chat',turns:[]},sent=[];
 const preview={id:'t1',steps:['Open Runs'],actions:[{action:'use_native_control',args:{catalog_id:'page:runs'}}]};
 let applies=0;
 const flow=createLucyFlow({state,busy:()=>false,send:p=>sent.push(p),render:()=>{},isCurrent:()=>false,controls:{
  capture:()=>({location:'Home',page_id:'overview',controls:[{id:'c1',kind:'nav',label:'Runs',target:'Workspace',native_page:'runs'}]}),
  apply:()=>{applies++;return {ok:true};}},
 });
 function turn(id,message){const t={id,message,status:'queued'};flow.prepareUserTurn(t);state.turns.push(t);flow.tick();return t;}
 flow.receive(turn('request','Open runs'),{text:'I will open Runs.',plan_review:preview});
 const approval=turn('response',message);
 flow.receive(approval,{native_plan_id:token,control:{op:'click',id:'c1'}});
 flow.tick();
 assert.equal(applies,expected);
 if(expected){
  flow.fail(approval,'Connection interrupted.');
  assert.equal(state.planPreview,undefined);
  assert.equal(state.recoverId,preview.id);
  const before=sent.length;
  const again=turn('again','Approve plan');
  assert.equal(sent.length,before);
  assert.match(again.reply,/Recover last review/);
 }
}
"""], check=True, timeout=10)
