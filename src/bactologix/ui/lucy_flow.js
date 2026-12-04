// Match one mistyped character in a named object, after the whole command has matched.
function lucyReportWord(word, expected){
 if(word===expected)return true;
 if(Math.abs(word.length-expected.length)>1)return false;
 let i=0;
 while(i<word.length&&i<expected.length&&word[i]===expected[i])i++;
 const typed=word.slice(i), correct=expected.slice(i);
 if(word.length>expected.length)return typed.slice(1)===correct;
 if(word.length<expected.length)return typed===correct.slice(1);
 return typed[0]===correct[1]&&typed[1]===correct[0]&&typed.slice(2)===correct.slice(2);
}

function lucyReportReviewBlock(chat){
 return chat.planPreview||chat.recoverId||chat.controlConfirmation?'Finish the current review before reading the open report.':'';
}

// A typed request can perform the same local read as the button. Questions and
// negated or compound statements do not grant permission to attach a report.
function lucyTypedReportTurn(chat,message){
 if(chat.origin?.dialog!=='report')return {};
 const text=message.toLowerCase().trim().replace(/[.!?]+$/,'').replace(/[,\s]+/g,' ').trim()
  .replace(/^lucy(?: aware)? /,'').replace(/^please /,'')
  .replace(/^(?:(?:can|could|would|will) you|i(?: want|'d like| would like) you to) (?:please )?/,'')
  .replace(/ (?:please|thanks)$/,'');
 const match=/^(?:read|attach) (?:(?:this|that|the|my) )?(?:(?:open|current|selected) )?([a-z]+)(?: ([a-z]+) me)?$/.exec(text);
 const reading=match&&match[1]!=='reports'&&lucyReportWord(match[1],'report')&&
  (!match[2]||match[2]==='to'||lucyReportWord(match[2],'for'));
 const pending=lucyReportReviewBlock(chat);
 if(reading&&chat.origin.report){
  if(pending)return {reportOp:'read',localBlock:pending};
  return {reportOp:'read'};
 }
 return pending||chat.reportDetached||chat.guidedSession?{}:{reportOp:'ask'};
}

// Coordinate one chat goal with the ordinary workspace UI, across host rerenders.
// Planner replies describe a single proposed control. The browser rechecks and
// activates it, then the next step receives the actual resulting workspace.
function createLucyFlow({state, controls, busy, send, pendingId, activity, render,
                         chatFocused, restoreFocus, isCurrent, reviewRun, cancelRunReview, rememberPlan}) {
 const limit = 12;
 const current = () => state.turns.find(turn => turn.status === 'working');
 const bounded = (value, length) => String(value ?? '').slice(0, length);
 const nextId = () => Array.from(crypto.getRandomValues(new Uint32Array(4)),
                                  n => n.toString(16).padStart(8, '0')).join('');
 const confirm = /^(?:yes(?:[, ]+(?:please|proceed|confirm|do it|go ahead))?|confirm(?:ed)?|go ahead|proceed|do it)[.!]?$/i;
 const approvePlan = /^(?:approved|approve(?: (?:the |this )?(?:plan|revision))?|yes(?: please)?|confirm(?: plan)?|go ahead|proceed)[.! ]*$/i;
 const deleteAck = /^DELETE reference-[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/;
 const approvalMessage = text => approvePlan.test(text) || deleteAck.test(text);
 const cancelPlan = /^(?:cancel(?: (?:the |this )?(?:plan|review))?|discard (?:the |this )?plan|no|never ?mind)[.!? ]*$/i;
 const cancel = /^(?:no(?: thanks)?|cancel(?: it)?|stop|never ?mind)[.!]?$/i;

 function finish(turn, text, status = 'done') {
  turn.reply = text;
  turn.status = status;
  delete turn.flow;
  if (state.open) render();
 }
 function fail(turn, text) {
  // Transport failure can happen after an approval reached the coordinator.
  // Query its durable status before another approval button can appear.
  if (turn.planMode && turn.reviewId && state.planPreview?.id===turn.reviewId && approvalMessage(turn.message.trim())) {
   state.recoverId=turn.reviewId;
   delete state.planPreview;
   rememberPlan?.(turn.reviewId);
  }
  finish(turn, text, 'error');
  for (const queued of state.turns.filter(item => item.status === 'queued')) {
   finish(queued, 'The previous request failed. Send this message again to continue.', 'error');
  }
 }

 // The caller rebuilds this factory on every Streamlit response. Always resume
 // via the latest instance, after native click/change listeners have returned.
 state.controlTick = tick;
 function wake(delay = 0) {
  setTimeout(() => {
   if (!isCurrent || isCurrent(state)) state.controlTick();
  }, delay);
 }

 // Keep complete recent exchanges when possible. Credentials and unfinished
 // messages must never enter a subsequent request through the transcript.
 function recentDialogue(turn) {
  const before = state.turns.slice(0, state.turns.indexOf(turn));
  const pairs = [];
  let remaining = 8000;
  for (let i=before.length-1; i>=0 && pairs.length<6 && remaining>64; --i) {
   const prior=before[i];
   if (prior.conversationId!==turn.conversationId || prior.localBlock || prior.sensitive || prior.cloudQuestion || prior.reportOp || prior.screenObservation || prior.sampleScan ||
       !prior.message || !prior.reply || !['done','error'].includes(prior.status)) continue;
   const details=prior.preview?.steps.map((step,index)=>(index+1)+'. '+step).join('\n');
   const user=bounded(prior.message,Math.min(2000,remaining));
   const references=prior.sources?.map(source=>[source.id,source.title,source.version,source.path].filter(Boolean).join(' · ')).join('\n');
   const assistant=bounded([prior.reply,details,references].filter(Boolean).join('\n'),Math.min(2400,remaining-user.length));
   if (!assistant) break;
   pairs.unshift([{role:'user',content:user},{role:'assistant',content:assistant}]);
   remaining-=user.length+assistant.length;
  }
  return pairs.flat();
 }

 function plan(turn) {
  const flow = turn.flow;
  const provider=turn.expectedProvider?{expected_provider:turn.expectedProvider}:{};
  if(turn.reportOp){
   turn.transportId=turn.id;flow.phase='planning';
   send({...provider,message:turn.message,request_id:turn.id,origin_turn_id:turn.id,conversation_id:turn.conversationId,
         ...(turn.reportOp==='ask' && state.context?.catalogue_page ? {context:{catalogue_page:state.context.catalogue_page}} : {}),
         aware_origin:turn.origin,report_op:turn.reportOp});
   if(state.open)render();
   return;
  }
  // Request just this window of the visible table. The backend validates the range again.
  const window=turn.message.trim().match(/^(?:(?:lucy|please|(?:can|could|would) you)[, ]+)*(?:read|list|show)(?: me)? (?:the )?(?:visible )?(?:runs?|rows?)(?: (?:starting (?:at|from)|from))? ([0-9]{1,9})(?:\s*(?:to|through|[-–])\s*([0-9]{1,9}))?[?!.]*$/i);
  const runStart=window?Number(window[1]):1;
  const runLimit=window?.[2]?Math.min(30,Math.max(1, Number(window[2])-runStart+1)):30;
  let tableRequest=null;
  if(/\btables?\b/i.test(turn.message)){
   const tableText=turn.message.trim().replace(/\s+/g,' ');
   const index=tableText.match(/\btable (\d{1,9})\b/i);
   const rows=tableText.match(/\b(row|rows) (?:starting (?:at |from )?|from )?(\d{1,9})(?:\s*(?:to|through|[-–])\s*(\d{1,9}))?/i);
   const start=rows?Math.max(1,Number(rows[2])):1;
   const limit=rows?.[3]?Math.max(1,Math.min(20,Number(rows[3])-start+1)):rows?.[1].toLowerCase()==='row'?1:10;
   tableRequest={index:index?Number(index[1]):0,start,limit,headersOnly:/\btables\b/i.test(tableText)};
  }
  const snapshot = controls.capture({includeObservations:!flow.history.length&&!turn.guided,runStart,runLimit,tableRequest,question:turn.message});
  flow.captured = snapshot;
  turn.transportId = flow.history.length ? nextId() : turn.id;
  flow.phase = 'planning';
  send({...provider,message:flow.goal, context:state.context || {}, request_id:turn.transportId, origin_turn_id:turn.id,
        snapshot, history:flow.history, ...(turn.origin?{aware_origin:turn.origin,conversation_id:turn.conversationId}:{}), ...(turn.planMode ? {
         plan_mode:true, workspace_guided:true, conversation_id:turn.conversationId, turns:recentDialogue(turn),
         ...(turn.guided ? {guided:turn.guided} : {}),
         ...(turn.reviewId ? {plan_id:turn.reviewId} : {})
        } : {})});
  if (state.open) render();
 }

 // Only the message as entered by the user may fill a native acknowledgement.
 // Bind these words to what was visible when Send was pressed, before planning.
 function prepareUserTurn(turn) {
  // The catalogue button reads the built-in index. It cannot approve or revise
  // the conversation's plan, and the model need not reproduce its contents.
  turn.planMode=(state.reviewPlans===true||state.guidedSession===true||!!state.planPreview||!!state.recoverId) && !turn.catalogueHelp && !turn.reportOp && !turn.cloudQuestion;
  turn.conversationId=state.conversationId;
  // Bind the decision at Send. Another turn can replace a preview while queued.
  if (turn.planMode && state.planPreview) turn.reviewId=state.planPreview.id;
  if (turn.planMode && turn.recoverReview && state.recoverId) turn.reviewId=state.recoverId;
  const text = turn.message.trim();
  if (turn.planMode && approvePlan.test(text) && state.planPreview?.id===turn.reviewId &&
      state.planPreview?.actions?.at(-1)?.action==='use_native_control')
   turn.nativeApproval=turn.reviewId;
  if (/\bsk-[A-Za-z0-9_-]{12,}/.test(text)){
   turn.message='[Sensitive input omitted]';turn.localBlock='Enter your API key in Lucy settings.';return;
  }
  if (/^(?:type|fill|enter|set|my)\b/i.test(text) &&
      /\b(?:password|passphrase|otp|one.time (?:code|password)|api[ _-]?key|secret|credentials?)\b/i.test(text)) {
   turn.message = '[Sensitive input omitted]';
   turn.localBlock = 'Enter credentials directly in the workspace.';
   return;
  }
  if (!turn.cloudQuestion && !turn.reportOp && controls.humanInput && /^(?:type|set|check|uncheck)\s/i.test(text)) {
   const snapshot = controls.capture({includeObservations:false});
   if (snapshot.controls.some(row => row.manual || row.acknowledgement)) {
    if (turn.planMode) {
     turn.message='[Manual input omitted]';
     turn.localBlock='Enter that value directly in the workspace field.';
    } else turn.userCapture=snapshot;
   }
  }
 }
 function start(turn) {
  turn.status = 'working';
  if (turn.localBlock) { finish(turn, turn.localBlock); wake(); return; }
  if (turn.cloudQuestion){
   // The user reviewed exactly this text. Cloud help cannot continue a pending
   // action, attach a report, or collect the normal workspace snapshot.
   turn.transportId=turn.id;
   send({message:turn.message,request_id:turn.id,cloud_question:true});
   if(state.open)render();
   return;
  }
  if(turn.reportOp){
   if(turn.originKey!==state.originKey||turn.conversationId!==state.conversationId){finish(turn,'The selected report changed. Choose the current report to continue.');wake();return;}
   const blocked=turn.reportOp==='read'&&lucyReportReviewBlock(state);
   if(blocked){finish(turn,blocked);wake();return;}
   turn.flow={goal:turn.message,history:[],keys:[],phase:'ready'};
   plan(turn);return;
  }
  const pending = state.controlConfirmation;
  if (turn.planMode && state.recoverId && !state.planPreview && !turn.recoverReview &&
      (approvalMessage(turn.message.trim()) || cancelPlan.test(turn.message.trim()))) {
   finish(turn,'Use Recover last review to see the saved plan before you approve or cancel it.');
   wake();return;
  }
  const displayed=turn.recoverReview ? state.recoverId : state.planPreview?.id;
  if (turn.planMode && (turn.reviewId!==displayed) &&
      (turn.reviewId || approvalMessage(turn.message.trim()) || cancelPlan.test(turn.message.trim()))) {
   finish(turn,'The plan changed after you sent this message. Review the current plan and reply again.');
   wake();return;
  }
  if (pending && turn.planMode) delete state.controlConfirmation;
  if (pending && !turn.planMode && !turn.catalogueHelp) {
   const message = turn.message.trim();
   if (confirm.test(message)) {
    // A "yes" already waiting in the chat queue predates this specific preview.
    if (state.turns.indexOf(turn) < pending.after) {
     finish(turn, pending.prompt + ' Please confirm now.');
     wake();
     return;
    }
    state.controlConfirmation = null;
    turn.flow = pending.flow;
    turn.flow.approval = pending.token;
    applyStep(turn);
    return;
   }
   state.controlConfirmation = null;
   if (cancel.test(message)) {
    const review=state.context?.run_management;
    if(review){cancelRunReview?.(review);delete state.context.run_management;}
    finish(turn, 'Cancelled.'); wake(); return;
   }
  }
  if (!turn.planMode && turn.userCapture) {
   const result = controls.humanInput(turn.message, turn.userCapture);
   delete turn.userCapture;
   if (result) {
    if (result.sensitive) {turn.message='[Sensitive input omitted]';turn.sensitive=true;}
    if (result.ok) { finish(turn, result.message); wake(); }
    else fail(turn, result.message);
    return;
   }
  }
  turn.flow = {goal:turn.message, history:[], keys:[], phase:'ready'};
  plan(turn);
 }

 function receive(turn, reply) {
  turn.route=reply.route||turn.route;
  turn.offerCloud=reply.offer_cloud===true;
  turn.retryable=reply.retryable===true||turn.offerCloud||['sleeping','busy'].includes(turn.route);
  if(turn.cloudQuestion){
   if(reply.control||reply.run_review||reply.plan_review){
    finish(turn,'The cloud response included an unexpected action. Please ask again.','error');
    return;
   }
   turn.cloudSuggestion=reply.cloud_suggestion;
   finish(turn,reply.text||'OpenAI returned no answer.');
   return;
  }
  // A catalogue page is public help. Reading it leaves any report or approval bound.
  if(reply.reading_catalogue===true){
   if(reply.control||reply.run_review||reply.plan_review){fail(turn,'Invalid catalogue response.');return;}
   if(turn.conversationId===state.conversationId){
    state.context ||= {};
    if(reply.catalogue_page)state.context.catalogue_page=reply.catalogue_page;
    else delete state.context.catalogue_page;
   }
   finish(turn,reply.text);return;
  }
  if(turn.reportOp){
   if(turn.conversationId!==state.conversationId||turn.originKey!==state.originKey||turn.selectionChanged){
    finish(turn,'The report changed before the reply arrived. Select Read this report for the current report.');return;
   }
   if(reply.control||reply.run_review||reply.plan_review){fail(turn,'I could not verify this report reply.');return;}
   state.reportAttached=reply.report_attached===true;
   state.reportDetached=turn.reportOp==='detach'&&!state.reportAttached;
   if(Array.isArray(reply.sources))turn.sources=reply.sources.filter(row=>typeof row?.title==='string'&&typeof row.id==='string');
   finish(turn,reply.text||'No report answer was returned.');return;
  }
  if(reply.sample_scan===true){
   turn.sampleScan=true;
   if(turn.conversationId!==state.conversationId||turn.originKey!==state.originKey||turn.selectionChanged){
    finish(turn,'The screen changed before the sample-folder reply arrived. Reopen Add samples to continue.');return;
   }
   if(reply.control||reply.run_review||reply.plan_review||!reply.context){fail(turn,'The sample-folder reply could not be verified.');return;}
   state.context={...state.context};
   if(reply.context.sample_scan)state.context.sample_scan=reply.context.sample_scan;
   else {
    delete state.context.sample_scan;
    if(typeof reply.context.sample==='string')state.context.sample=reply.context.sample;
   }
   finish(turn,reply.text);return;
  }
  if(reply.screen_observation===true){
   turn.screenObservation=true;
   if(turn.conversationId!==state.conversationId||turn.originKey!==state.originKey||turn.selectionChanged){
    finish(turn,'The screen changed before the reply arrived. Ask again from the current view.');return;
   }
   if(reply.control||reply.run_review||reply.plan_review){fail(turn,'The screen observation could not be verified.');return;}
   finish(turn,reply.text||'No readings were available from the current view.');return;
  }
  if(reply.aware_orientation===true&&!reply.control&&!reply.run_review&&!reply.plan_review){
   finish(turn,reply.text||'This is the current Bactologix screen.');return;
  }
  // An exact local command can open the same review as a model plan. The first
  // reply may display a preview only. A new user turn is required to approve it.
  if(reply.workspace_command_review===true && !turn.planMode){
   if(reply.control||reply.run_review||!reply.plan_review||turn.selectionChanged||turn.conversationId!==state.conversationId){
    fail(turn,'The workspace changed before this review was displayed. Ask again from the current view.');return;
   }
   turn.planMode=true;
  }
  const pendingReview=state.context?.run_management;
  if(reply.cancel_run_review)cancelRunReview?.(pendingReview);
  if (!turn.catalogueHelp && reply.context && typeof reply.context === 'object') state.context = reply.context;
  // Never let a model proposal itself click a control. An issued native step
  // belongs only to an approval that was composed against the displayed plan.
  const authorizedNative=turn.planMode && reply.control && !reply.run_review && turn.nativeApproval &&
   turn.nativeApproval===reply.native_plan_id && turn.nativeApproval===state.planPreview?.id;
  if ((turn.planMode || turn.catalogueHelp) && (reply.control || reply.run_review) && !authorizedNative) {
   delete state.planPreview;delete state.recoverId;rememberPlan?.(null);
   fail(turn,'The plan review returned an unexpected workspace control. Ask Lucy to propose the plan again.');
   return;
  }
  if (authorizedNative) turn.flow.nativePlanId=turn.nativeApproval;
  if (turn.planMode && !authorizedNative && !turn.selectionChanged) {
   state.guided=reply.guided;
   if(!reply.plan_review&&reply.guided?.actions?.some(action=>action.id==='assembly')&&!state.context?.last_run)delete state.guidedSession;
   const preview=reply.plan_review;
   if (preview && typeof preview.id==='string' && preview.id && Array.isArray(preview.steps) &&
       preview.steps.length && preview.steps.every(step=>typeof step==='string')) {
    const actions=Array.isArray(preview.actions) && preview.actions.length===preview.steps.length &&
         preview.actions.every(item=>item && typeof item.action==='string') ? preview.actions : [];
    turn.preview={id:preview.id,steps:preview.steps.slice(),actions};
    if(typeof preview.acknowledgement==='string'&&deleteAck.test(preview.acknowledgement))
     turn.preview.acknowledgement=preview.acknowledgement;
    state.planPreview=turn.preview;
    delete state.recoverId;rememberPlan?.(preview.id);
   } else if (reply.plan_recovery===true && turn.reviewId) {
    delete state.planPreview;
    state.recoverId=turn.reviewId;
    rememberPlan?.(turn.reviewId);
   } else {
    delete state.planPreview;delete state.recoverId;rememberPlan?.(null);
   }
   if (Array.isArray(reply.sources))
    turn.sources=reply.sources.filter(row=>row && typeof row.id==='string' && typeof row.title==='string');
  }
  if (reply.run_review) {
   const {id,action}=reply.run_review;
   if(!turn.flow?.captured || !reviewRun || typeof id!=='string' || !id || !['archive','restore','delete','email','start-checked-run'].includes(action) ||
      turn.flow?.history.some(row=>row.run_action==='review-'+action && row.run_id===id)) {
    fail(turn,'Bactologix could not open this run review.');return;
   }
   turn.flow.review={id,action};turn.flow.phase='open-review';return;
  }
  if (!reply.control) {
   // IDs come from the native save receipt. A proposed or failed plan
   // may still mention an unrelated draft in its text or context.
   if (turn.reviewId && reply.result_plan_id===turn.reviewId && Array.isArray(reply.plan_outcomes)) {
    turn.createdDrafts=reply.plan_outcomes.filter(row=>row && row.status==='completed' &&
     ['save_assembly_draft','save_downstream_draft'].includes(row.action) && typeof row.created_draft==='string')
     .map(row=>row.created_draft);
   }
   turn.runId = reply.run_id;
   turn.savedRunLink=!!pendingReview && pendingReview.id===turn.runId;
   turn.receiptId=reply.receipt_id;
   finish(turn, reply.text || 'The workspace returned no message.');
   return;
  }
  // Execution waits until the incoming native workspace snapshot is rendered
  // and the previous transport lock has been released.
  turn.flow.step = reply.control;
  turn.flow.phase = 'proposed';
 }

 function beginReview(turn) {
  const flow=turn.flow;
  if(controls.capture({includeObservations:false}).surface!==flow.captured.surface){
   fail(turn,'The workspace changed before the run review opened. Ask again from the current page.');return;
  }
  flow.phase='opening-review';
  const focus=!!chatFocused?.();
  const error=reviewRun(flow.review);
  if(focus)restoreFocus?.();
  if(error){fail(turn,error);return;}
  flow.nativeId=flow.review.action==='delete'?pendingId?.():null;
  flow.phase='reviewing';wake();
 }

 function reviewed(turn) {
  const flow=turn.flow, {id,action}=flow.review;
  if(flow.waitingTask)return;
  if(flow.receipt?.ok===false){fail(turn,flow.receipt.message||'The run review failed.');return;}
  const snapshot=controls.capture({includeObservations:false});
  const target=snapshot.controls.find(row=>row.run_id===id && (row.run_action===action && row.requires_confirmation ||
     action==='start-checked-run' && row.run_action==='more'));
  if(!target || action==='delete' && (!flow.nativeId || !flow.receipt?.planId ||
      snapshot.cleanup_plan_id!==flow.receipt.planId || target.plan_id!==snapshot.cleanup_plan_id)){
   fail(turn,'The native review for '+id+' is unavailable or changed. Check the workspace before continuing.');return;
  }
  flow.history.push({op:'click',run_action:'review-'+action,run_id:id,
   ...(target.plan_id?{plan_id:target.plan_id}:{}),outcome:'Opened '+action+' review for '+id+'.'});
  delete flow.review;delete flow.receipt;delete flow.nativeId;
  plan(turn);
 }

 // A reviewed native action may have already reached the desktop. Failure to
 // observe it must reach the coordinator as an outcome, never as a retry.
 function stopStep(turn, message) {
  const flow=turn.flow;
  if (!flow?.nativePlanId || !flow.step || !flow.captured) {fail(turn,message);return;}
  const control=flow.captured.controls.find(c=>c.id===flow.step.id);
  if (!control) {fail(turn,message);return;}
  const entry={op:flow.step.op,id:flow.step.id,label:control.label,target:control.target||'',
   native_plan_id:flow.nativePlanId,ok:false,outcome:bounded(message,500)};
  for(const key of ['native_page','native_action','native_field','native_target_id'])
   if(key in control)entry[key]=control[key];
  if('value' in flow.step)entry.value=flow.step.value;
  flow.history.push(entry);
  delete flow.step;delete flow.captured;
  plan(turn);
 }
 function applyStep(turn) {
  const flow = turn.flow, step = flow.step, before = flow.captured;
  const control = before.controls.find(row => row.id === step.id);
  if (!control || !['click','set'].includes(step.op)) {
   fail(turn, 'That control is no longer available. Ask again from the current page.'); return;
  }
  // Capture IDs are positional. Compare the grounded control across renders.
  const key = JSON.stringify([control.requires_confirmation ? null : before.location,
                              control.kind, control.label, control.target, step.op, step.value]);
  if (flow.keys.includes(key)) {
   if(flow.nativePlanId){stopStep(turn,'The same native action was already issued.');return;}
   finish(turn, 'I already tried ' + control.label + '. ' + flow.history.at(-1).outcome);
   wake(); return;
  }
  if (flow.history.length >= limit) {
   finish(turn, 'I reached the step limit for this request. ' + flow.history.at(-1).outcome); wake(); return;
  }
  const focus = !!chatFocused?.();
  flow.phase = 'applying'; // native events can immediately rerender the workspace
  flow.previousActivity = activity?.();
  if (flow.nativePlanId && (control.manual || control.acknowledgement || control.requires_confirmation)) {
   stopStep(turn,'Use the native workspace control to review this action.');return;
  }
  const result = controls.apply(step, before, flow.nativePlanId ? undefined : flow.approval);
  delete flow.approval;
  if (focus) restoreFocus?.();
  if (!result.ok) {
   if (result.confirmation && flow.nativePlanId) {
    stopStep(turn,'A native confirmation is required. Review this action in Bactologix.');return;
   }
   if (result.confirmation) {
    flow.phase = 'confirming';
    const prompt = result.message + ' Reply yes to proceed or cancel to stop.';
    state.controlConfirmation = {flow, token:result.confirmation, prompt, after:state.turns.length};
    finish(turn, prompt); wake(); return;
   }
   stopStep(turn, result.message || 'Bactologix could not use that control.'); return;
  }
  flow.keys.push(key);
  flow.nativeId = pendingId?.();
  flow.receipt = null;
  flow.phase = 'observing';
  flow.observeUntil = Date.now() + 1200;
  turn.reply = 'Checking the result of ' + control.label + '…';
  if (state.open) render();
  wake();
 }

 // Observe only replies from the native action that this specific turn issued.
 // A queued or running workflow is an accepted submission, not a finished run.
 function observe(response) {
  const turn = current(), flow = turn?.flow;
  if (!['observing','reviewing'].includes(flow?.phase) || !flow.nativeId) return;
  const task = response.async_task;
  if (task?.request_id === flow.nativeId) {
   if (task.status === 'running') { flow.waitingTask = true; return; }
   flow.waitingTask = false;
   flow.receipt = {ok:task.status === 'completed', message:task.message || task.result?.message || '',
                   planId:task.result?.cleanup_plan?.id};
  } else if (response.id === flow.nativeId) {
   flow.receipt = {ok:response.ok !== false, message:response.message || '', jobId:response.workflow_job_id,
    cleanupJob:response.job_id, planId:response.cleanup_plan?.id,
    archived:response.archived_runs, restored:response.restored_runs, email:response.email_draft,
    fileName:response.download?.name, fileType:response.download?.type};
  }
 }

 function observed(turn) {
  const flow = turn.flow;
  if (flow.waitingTask) return;
  if (flow.nativeId && !flow.receipt) {
   stopStep(turn, 'Bactologix has not confirmed the result of that action. Check the workspace before trying it again.');
   return;
  }
  if (flow.receipt && !flow.receipt.ok) {
   stopStep(turn, flow.receipt.message || 'Bactologix could not finish that action.'); return;
  }
  const after = controls.capture({includeObservations:false}), before = flow.captured, step = flow.step;
  const control = before.controls.find(item => item.id === step.id);
  const live = after.controls.find(item => item.kind === control.kind && item.label === control.label && item.target === control.target);
  const toast = activity?.();
  let outcome = flow.receipt?.message || (toast && toast !== flow.previousActivity ? toast : '');
  if (!outcome && step.op === 'set' && live &&
      String(live.value) === String(step.value)) {
   outcome = control.label + ' now shows ' + bounded(live.value, 200) + '.';
  }
  if (!outcome && (after.surface !== before.surface || after.location !== before.location)) {
   outcome = 'Bactologix now shows ' + after.location + '.';
  }
  if (!outcome && flow.receipt) outcome = 'Bactologix accepted ' + control.label + '.';
  if (!outcome && (after.text !== before.text ||
                   JSON.stringify(after.controls) !== JSON.stringify(before.controls))) {
   outcome = 'The controls in ' + after.location + ' changed after ' + control.label + '.';
  }
  if (!outcome && Date.now() < flow.observeUntil) { wake(100); return; }
  if (!outcome) {
   if(flow.nativePlanId){stopStep(turn,'The workspace showed no observable result for '+control.label+'.');return;}
   finish(turn, 'I activated ' + control.label + ', but the workspace showed no change or confirmation.');
   wake(); return;
  }
  const entry = {op:step.op, id:step.id, label:bounded(control.label, 200), target:bounded(control.target, 240),
                 location:bounded(after.location, 120), outcome:bounded(outcome, 500)};
  if(before.page_id)entry.from_page=before.page_id;
  if(control.native_page)entry.native_page=control.native_page;
  if(control.native_action)entry.native_action=control.native_action;
  if(control.sequence_id)entry.sequence_id=control.sequence_id;
  if(control.native_field)entry.native_field=control.native_field;
  if(flow.nativePlanId) {
   entry.native_plan_id=flow.nativePlanId;entry.label=control.label;entry.target=control.target||'';
   if('native_target_id' in control)entry.native_target_id=control.native_target_id;
  }
  if(control.run_action && control.run_id){
   entry.run_action=control.run_action;entry.run_id=control.run_id;
   const receipt=flow.receipt, id=control.run_id;
   if (['archive','restore','delete','email'].includes(control.run_action)) {
    const ids=control.run_action==='archive'?receipt?.archived:receipt?.restored;
    if(['archive','restore'].includes(control.run_action) && ids?.length===1 && ids[0]===id)entry.receipt_id=id;
    else if(control.run_action==='delete' && control.plan_id && receipt?.cleanupJob){
     entry.plan_id=control.plan_id;entry.job_id=receipt.cleanupJob;
    }else if(control.run_action==='email' && receipt?.email?.run_id===id && receipt.email.mode==='eml' &&
             receipt.fileName===id+'.eml' && receipt.fileType==='message/rfc822'){
     entry.receipt_id=id;entry.email_mode='eml';
    }else if(control.run_action==='email' && receipt?.email?.run_id===id && receipt.email.mode==='outlook'){
     entry.receipt_id=id;entry.email_mode='outlook';
    }else{fail(turn,'Bactologix did not return the expected '+control.run_action+' receipt for '+id+'. Check the workspace before retrying.');return;}
   }else if(receipt?.jobId)entry.job_id=receipt.jobId;
  }
  if (step.op === 'set' && (flow.nativePlanId || String(step.value).length <= 240)) entry.value = step.value;
  flow.history.push(entry);
  delete flow.step;
  delete flow.captured;
  if (flow.history.length >= limit) {
   finish(turn, 'I reached the step limit for this request. ' + entry.outcome); wake(); return;
  }
  plan(turn);
 }

 function tick() {
  if (busy()) return;
  const turn = current() || state.turns.find(item => item.status === 'queued');
  if (!turn) return;
  try {
   if (turn.status === 'queued') start(turn);
   else if (turn.flow?.phase === 'open-review') beginReview(turn);
   else if (turn.flow?.phase === 'reviewing') reviewed(turn);
   else if (turn.flow?.phase === 'proposed') applyStep(turn);
   else if (turn.flow?.phase === 'observing') observed(turn);
  } catch (error) {
   fail(turn, error.message || 'Bactologix could not finish this step.');
  }
 }
 return {prepareUserTurn, tick, receive, fail, observe};
}
