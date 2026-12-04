// Bind Lucy to native Bactologix controls. The model never supplies DOM selectors or event code.
function lucyPrivateObservation(value) {
 return /(?:[A-Z]:[\\/]|\\\\|(?:^|[\s(])(?:~?|\.{1,2})\/[\w.]|https?:\/\/|[\w.+-]+@[\w.-]+\.[a-z]{2,}|\b(?:bearer\s+\S|sk-[\w-]+|gh[pousr]_\w+|api[ _-]?key|password|passwd|passphrase|credentials?|secret|token|private[ _-]?key)\b)/i.test(value);
}

// Section titles owned by the workspace. Other headings can be record labels, paths or pasted content.
const lucyObservationHeadings=new Set([
 'Recent runs','Needs your attention','Pipeline setup','Storage','Registered samples','Isolate exports',
 'Recorded sample history','Isolates and inputs','Pipeline order','Step settings','Review sequence',
 'Recent workstation checks','Prepare your tools','Registered installations and runners','Versions and compatibility',
 'GPU & CUDA','This computer','Default compute resources','Database Builder','Find installed databases',
 'Full saved configurations','Run checks','Run activity','Data flow for this run','Results by run','Results & downloads',
 'Reports','Run-specific Methods','Reference coverage','Job history','Active jobs','Job recovery','Workspace storage stop',
 'Job progress','Observed activity','System memory','Free disk space','Job measurements','Measurement timing',
 'Storage capacity','Workflow locks to review','Reclaim disk space','Built databases','Latest saved measurement',
 'Bactologix application','Local environment manager','Desktop alerts','Results delivery','Saved items','Technical details',
]);

// Only workspace-owned display columns enter the reader. A dynamic column can carry a
// custom setting, user-entered path, or credential. Headers outside this list stay local.
const lucyTableColumns=new Set([
 'Sample','Read mode','Sample / run','Saved run','Run','Report','Execution','Assessment coverage',
 'Evidence coverage','Pipeline','Kraken mode','Polishing','Assembly route','Group','Retained units',
 'Libraries','Mode','Software','Recorded version','Scope','State','Status','Line / sample','Bytes',
 'Name','Type','Size','Family','Comparator references','Seed tree','Placement panel','Rank',
 'Taxon','TaxID','Illumina %','ONT %','PacBio %',
]);

function lucyVisibleTables(content, visible, request) {
 if(Array.from(content.querySelectorAll('input[type=password],input[autocomplete=one-time-code]')).some(visible))
  return {count:0,items:[],sensitive:true};
 const tables=Array.from(content.querySelectorAll('table')).filter(table=>
  !table.parentElement.closest('table') && visible(table) && table.tHead?.rows.length===1 &&
  !table.closest('form[data-sensitive], [data-private], [data-sensitive]') &&
  !table.querySelector('input[type=password],input[autocomplete=one-time-code]'));
 const omit='input,select,textarea,button,summary,script,style,pre,code,iframe,object,embed,svg,canvas,'+
            '[contenteditable],.path-cell,[data-private],[data-sensitive]';
 function cellText(cell){
  if(!cell||!visible(cell)||cell.closest(omit))return '';
  const walker=cell.ownerDocument.createTreeWalker(cell,NodeFilter.SHOW_TEXT);
  const parts=[];
  let length=0, n=0;
  while(walker.nextNode()){
   if(++n>200)return '';
   const node=walker.currentNode, parent=node.parentElement, text=node.textContent.trim();
   if(!text||parent.closest(omit)||!visible(parent))continue;
   if((length+=text.length)>200)return '';
   parts.push(text);
  }
  const text=parts.join(' ').replace(/\s+/g,' ').trim();
  return lucyPrivateObservation(text)?'':text;
 }
 const snapshot={count:tables.length,items:[]};
 for(const [offset,table] of tables.entries()){
  const index=offset+1;
  if(index>20 && index!==request.index)continue;
  const head=table.tHead.rows[0];
  // Preserve real column positions. A merged header or body row cannot be paired by index.
  if(head.cells.length>16||Array.from(head.cells).some(cell=>cell.colSpan!==1||cell.rowSpan!==1)){
   snapshot.items.push({index,columns:[],unreadable:true});continue;
  }
  const columns=[];
  for(const cell of head.cells){
   const name=cellText(cell);
   if(lucyTableColumns.has(name) || (table.closest('.usage-intervals')&&['Interval','Elapsed (s)','Reading'].includes(name)))
    columns.push({name,position:cell.cellIndex});
  }
  const item={index,columns:columns.map(col=>col.name)};
  if(table.closest('.usage-intervals')){
   const title=cellText(table.closest('.usage-chart')?.querySelector('h3'));
   if(title)item.title=title;
  }
  snapshot.items.push(item);
  const selected=request.index===index||!request.index&&tables.length===1;
  if(!selected || !columns.length || request.headersOnly)continue;
  const rows=Array.from(table.tBodies).flatMap(body=>Array.from(body.rows)).filter(visible);
  if(rows.some(row=>Array.from(row.cells).some(cell=>cell.rowSpan!==1))){
   item.unreadable=true;continue;
  }
  item.count=rows.length;
  item.start=request.start;
  item.rows=[];
  for(const row of rows.slice(request.start-1,request.start-1+request.limit)){
   // A key/value row with a sensitive label must never release its other cell.
   const restricted=row.matches('[data-private],[data-sensitive]') ||
      Array.from(row.cells).some(cell=>cell.colSpan!==1||cell.rowSpan!==1) ||
      Array.from(row.cells).some(cell=>visible(cell) && /\b(?:credentials?|password|token|secret|api[ _-]?key|passphrase|private[ _-]?key|otp)\b/i.test(cell.innerText));
   item.rows.push(restricted?[]:columns.map(({position})=>cellText(row.cells[position])));
  }
 }
 return snapshot;
}

function createLucyControls(root, getLocation, getActionRevision, savedDraftLink, runContext, getPage) {
 const state = root._lucyControlsState ||= {captures:new Map(), approvals:new Map(), serial:0};
 const doc = root.ownerDocument;
 const literalUserInput=Symbol('direct human input');
 const excluded = '#lucy-root,.lucy-chat,[data-action="assistant-open"],iframe,object,embed,canvas,#report-frame-container,[contenteditable],script,style,template';
 const selector = 'button,a[href],summary,select,input:not([type="hidden"]),textarea,[role="button"][data-action],[role="tab"][data-action]';
 const fieldKinds = new Set(['checkbox','radio','select','text','textarea','number','search','date','datetime-local','email','month','range','tel','time','url','week','color']);
 // Native review buttons open a dialog; only committing the reviewed action has an effect.
 const reviewActions=new Set(('remove-sample delete-sequence stop-sequence discard-wizard close-desktop clear-job-history '+
  'download-database redownload-database copy-results preview-uninstall open-factory-reset windows-maintenance').split(' '));
 const consequentialActions=new Set((
  'run prepare dry-run bootstrap smoke check-install repair-install use-install setup-install connect-local '+
  'continue-aware continue-identification continue-reviewed unlock-workflow resume-empty-queue recover-jobs release-storage-stop '+
  'hold-job release-job pause-queue resume-queue queue-up queue-down cancel-job resume-disk-job resume-download '+
  'check-run-environments check-environments install-environments repair-environments install-version uninstall-version install-app-release '+
  'build build-reference basis-catalog-run basis-catalog-verify create-basis-extension select-built-reference use-downloaded '+
  'replace-conflicting-editor apply-vfdb-repair apply-run-databases save-current-draft save-config save-env-cache save-databases '+
  'save-identification save-pipeline-compute save-conda save-sample import-aware import-manifest import-samples basis-review-collect basis-review-save '+
  'pipeline-power-preset apply-power-preset notifications-save notifications-desktop-off notifications-desktop-on notifications-test '+
  'notifications-clear-all restart-as-browser support-chat email-results export-workspace open-original open-analysis-folder open-output-folder '+
  'open-report-folder open-isolate-analysis open-isolate-export open-isolate-folder open-isolate-inputs copy-maintenance-note '+
  'archive-run archive-selected restore-run citation result-config result-manifest result-report basis-review-export basis-review-export-scope'
 ).split(/\s+/));
 const clean = (text, cap=220) => String(text ?? '').replace(/\s+/g,' ').trim().slice(0,cap);
 function visible(element) {
  if (element.closest('svg') && !element.matches('svg.isolate-graph g.history-node[data-action="isolate-node"]')) return false;
  if (element.closest(excluded+', [hidden], [inert], [aria-hidden="true"]') || !element.getClientRects().length) return false;
  for (let parent=element.parentElement; parent && parent!==root; parent=parent.parentElement) {
   if (parent.tagName==='DETAILS' && !parent.open && !parent.querySelector(':scope > summary')?.contains(element)) return false;
  }
  return element.checkVisibility ? element.checkVisibility({visibilityProperty:true}) : getComputedStyle(element).visibility==='visible';
 }
 function scope() {
  const modal=root.querySelector('#modal-root [role="dialog"]');
  return modal && !modal.closest(excluded) ? modal : root.querySelector('.app-shell');
 }
 function surface(area) {
  return JSON.stringify([getLocation(),area.dataset.modalKind||'',root.querySelector('#workspace-name')?.title||'']);
 }
 function title(area) {
  return clean(area.querySelector('[id="modal-title"]')?.textContent || root.querySelector('#crumb')?.textContent || area.querySelector('h1')?.textContent || 'Workspace');
 }
 function kindOf(node) {
  if(node.hasAttribute('data-nav'))return 'nav';
  if(node.matches('[role=tab],button.tab,button.settings-tab')||/-tab$/.test(node.dataset.action||''))return 'tab';
  if (node.matches('input[type=button],input[type=submit],button,[role=button],[role=tab]')) return 'button';
  if (node.tagName==='A') return 'link';
  if (node.tagName==='SUMMARY') return 'disclosure';
  return node.tagName==='INPUT' ? node.type : node.tagName.toLowerCase();
 }
 function labelOf(node, kind) {
  const labels=Array.from(node.labels||[],label=>label.innerText).join(' ');
  const labelledBy=(node.getAttribute('aria-labelledby')||'').split(/\s+/).filter(Boolean)
   .map(id=>root.querySelector('#'+CSS.escape(id))?.innerText||'').join(' ');
  return clean(node.getAttribute('aria-label')||labelledBy||labels||
   (kind==='button' && node.tagName==='INPUT'?node.value:null)||
   (!fieldKinds.has(kind) && !['password','file'].includes(kind)?node.innerText:null)||
   node.title||node.placeholder||node.name||node.id);
 }
 function humanControl(node,kind,label) {
  const description=[label,node.id,node.name,node.autocomplete].join(' ');
  if(kind==='password'||kind==='file'||node.matches('[autocomplete="one-time-code"]')||
     fieldKinds.has(kind) && /pass(?:word|phrase)|api[ _-]?key|token|credential|secret|verification code/i.test(description))return 'manual';
  if(['text','textarea','checkbox'].includes(kind) && /confirm(?:ation)?|acknowledge|reviewed|type .+ to (?:delete|reset|continue)|i (?:understand|have reviewed)/i.test(description))return 'acknowledgement';
  if(node.tagName==='A' && !/^(?:#|https?:\/\/|mailto:)/i.test(node.getAttribute('href')||''))return 'manual';
  return '';
 }
 function consequence(node, kind) {
  if(node.tagName==='A' && (!node.getAttribute('href').startsWith('#') || node.hasAttribute('download') || node.target==='_blank'))return true;
  const action=node.dataset.action||'';
  if(reviewActions.has(action))return false;
  if(action==='save-sequence')return node.textContent.trim()!=='Save sequence draft';
  return consequentialActions.has(action) || /^(?:confirm-|execute-|batch-|start-|(?:methods-|usage-|support-)?download-|sequence-(?:start|release|retry|hold|resume)$)/.test(action);
 }
 function targetOf(node, area) {
  const row=node.closest('[data-run-row],[data-job-id],[data-run-id],tr,article,.sample-choice,.version-choice,.pipeline-row,.job-card,[data-waiting-job]');
  const owner=row||node.closest('section,fieldset,.card');
  const identity=row?.dataset.runRow||row?.dataset.jobId||row?.dataset.runId||row?.dataset.waitingJob||node.dataset.id||node.dataset.select||node.dataset.sample||'';
  const heading=clean(owner?.querySelector('h1,h2,h3,h4,legend,.sample-name,.job-title,.pipeline-info strong,td:first-child')?.innerText,140);
  const detail=area.matches('[role=dialog]')?clean(area.querySelector('.modal-head p')?.innerText,160):'';
  const external=node.tagName==='A' && !node.getAttribute('href').startsWith('#')?node.getAttribute('href'):'';
  return clean([...new Set([identity,heading,external,detail].filter(Boolean))].join(' · ') || title(area),280);
 }
 function read(node, area) {
  const kind=kindOf(node), label=labelOf(node,kind);
  const manual=humanControl(node,kind,label);
  const row={kind,label,target:targetOf(node,area),
   disabled:!!(node.matches(':disabled,[readonly]')||node.closest('[aria-disabled="true"],[aria-busy="true"],.is-busy')),
   requires_confirmation:consequence(node,kind)};
  if(node.dataset.action){row.native_action=node.dataset.action;row.native_target_id=node.dataset.id||'';}
  if(node.dataset.action==='sequence-start' && node.dataset.id)row.sequence_id=node.dataset.id;
  if (manual) row.manual=true;
  if (manual==='acknowledgement')row.acknowledgement=true;
  if (node.dataset.nav) {row.nav=true;row.native_page=node.dataset.nav;}
  if (fieldKinds.has(kind) && node.id) row.native_field=node.id;
  if(node.dataset.action==='run-detail' && node.dataset.id) {
   row.run_action='open';row.run_id=node.dataset.id;
  }
  const action = node.dataset.action;
  if (['archive-run','restore-run','email-results'].includes(action) && node.dataset.id) {
   row.run_id=node.dataset.id;
   row.run_action={'archive-run':'archive','restore-run':'restore','email-results':'email'}[action];
  }
  if (action==='execute-cleanup' && area.dataset.modalKind==='cleanup-preview') {
   const context=runContext?.();
   if(context?.cleanup_plan_id && context.run_id) {
    row.run_action='delete';row.run_id=context.run_id;row.plan_id=context.cleanup_plan_id;
    row.target=context.run_id+' · '+row.target;
   }
  }
  const checks=node.closest('.run-readiness');
  if(checks && ['run','dry-run','check-run-environments','start-checked-run'].includes(node.dataset.action)){
   row.run_action=node.dataset.action==='check-run-environments'?'check-environments':node.dataset.action;
   row.run_id=node.dataset.id;
  }
  if(checks && node.matches('.more-run-actions > summary')){
   row.run_action='more';row.run_id=checks.querySelector('[data-action="refresh-run-checks"]')?.dataset.id;
  }
  if (node.hasAttribute('aria-current')) row.current=node.getAttribute('aria-current');
  if (node.hasAttribute('aria-pressed')) row.pressed=node.getAttribute('aria-pressed')==='true';
  if (node.hasAttribute('aria-selected')) row.selected=node.getAttribute('aria-selected')==='true';
  if (kind==='disclosure') row.expanded=!!node.parentElement?.open;
  else if (node.hasAttribute('aria-expanded')) row.expanded=node.getAttribute('aria-expanded')==='true';
  if (!manual && fieldKinds.has(kind)) {
   row.value=kind==='checkbox'||kind==='radio'?node.checked:node.value.slice(0,512);
   if (kind==='select') row.options=Array.from(node.options,opt=>({value:opt.value,label:clean(opt.label),disabled:opt.disabled||!!opt.closest('optgroup:disabled')}));
  }
  return row;
 }
 function identity(node, row) {
  const data=Array.from(node.attributes,a=>[a.name,a.value]).filter(([name])=>name.startsWith('data-') && name!=='data-pending-disabled');
  return JSON.stringify([row.kind,row.label,row.target,data,node.id,node.name,node.getAttribute('href'),
   row.kind==='radio'?node.value:null]);
 }
 function entries(area) {
  const nodes=Array.from(area.querySelectorAll(selector)).filter(node=>!node.closest('pre, code') && visible(node));
  // The one assistant control that can navigate on behalf of the chat is the
  // saved-draft receipt. Never include a composer, Send or arbitrary chat link.
  const link=savedDraftLink?.();
  if(link && !area.matches('[role=dialog]') && link.matches('#lucy-root button[data-action="run-detail"]') &&
     !nodes.some(node=>node.dataset.action==='run-detail' && node.dataset.id===link.dataset.id))nodes.push(link);
  return nodes.map(node=>{
   const row=read(node,area);
   return {node,row,key:identity(node,row)};
  }).filter(entry=>entry.row.label);
 }
 function readable(area) {
  const fragments=[];
  // The log renderer escapes text into a native pre. Read its latest lines as inert data.
  const log=area.matches('[data-modal-kind="log"]') && area.querySelector('pre');
  if(log && visible(log))fragments.push('Job log\n'+log.innerText.slice(-3000));
  const walker=doc.createTreeWalker(area,NodeFilter.SHOW_ELEMENT,{
   acceptNode:n=>{
    if (n.matches(excluded+',.usage-intervals,svg,input,textarea,select,button,summary,[hidden],[inert],[aria-hidden="true"]')) return NodeFilter.FILTER_REJECT;
    if (n.matches('h1,h2,h3,h4,p,dt,dd,td,th,pre,code,[role=status],[role=alert]') && visible(n)) return NodeFilter.FILTER_ACCEPT;
    return NodeFilter.FILTER_SKIP;
   }
  });
  let length=0;
  while (length<6000 && walker.nextNode()) {
   const node=walker.currentNode;
   if (node.querySelector('textarea,input[type=password],iframe')) continue;
   const line=clean(node.innerText,400);
   if(line){fragments.push(line);length+=line.length+1;}
  }
  return fragments.join('\n').slice(0,6000);
 }
 function boundedSet(map,key,value,max) {
  if (map.size>=max) map.delete(map.keys().next().value);
  map.set(key,value);
 }
 function observations(area,page,dialog,start,limit,tableRequest,question,controls) {
  const facts=[],headings=[],excerpts=[],result={page,dialog,facts,headings,excerpts,truncated:false};
  if(dialog==='report')return result; // Report content belongs to the explicit report reader.
  const content=dialog?area:area.querySelector('#main')||area;
  if(tableRequest)result.tables=lucyVisibleTables(content,visible,tableRequest);
  const privateParts='input,select,textarea,[contenteditable],.path-cell,iframe,object,embed,pre,code,[aria-hidden="true"],[hidden],[inert]';
  function shown(node){
   if(!node||!visible(node)||node.closest(privateParts)||node.querySelector(privateParts))return '';
   const value=clean(node.innerText,201);
   return value.length>200||lucyPrivateObservation(value)?'':value;
  }
  // Include only the labels and descriptions the interface supplies. Do not
  // send field values, guess a missing reason, or copy these into model context.
  if(/\b(?:disabled|unavailable|gr[ae]yed|read[ -]only)\b/i.test(question)){
   const disabled=[];
   for(const {node,row} of controls){
    if(!row.disabled||row.manual||!area.contains(node)||node.closest('[data-private],[data-sensitive]')||
       lucyPrivateObservation(row.label))continue;
    const notes=[];
    if(node.matches('[readonly]'))notes.push('Read-only field.');
    if(node.closest('[aria-busy="true"],.is-busy'))notes.push('This part of the screen is busy.');
    const descriptions=(node.getAttribute('aria-describedby')||'').split(/\s+/).filter(Boolean).slice(0,4)
     .map(id=>area.querySelector('#'+CSS.escape(id)))
     .map(el=>el&&!el.closest('[data-private],[data-sensitive]')&&
       !el.querySelector('[data-private],[data-sensitive]')?shown(el):'');
    for(const source of [node.getAttribute('aria-description'),...descriptions,node.title]){
     const note=clean(source,201);
     if(note&&note.length<=200&&note!==row.label&&!lucyPrivateObservation(note))notes.push(note);
    }
    disabled.push({label:row.label,note:[...new Set(notes)].join(' ').slice(0,400)});
    if(disabled.length===100)break;
   }
   result.disabled=disabled;
  }
  function add(section,label,value){
   if(!label||!value||[section,label,value].some(lucyPrivateObservation))return;
   if(facts.length>=40){result.truncated=true;return;}
   facts.push({section,label,value});
  }
  function sectionFor(node){
   const section=node.closest('section,article.card');
   return section?.getAttribute('aria-label')||shown(section?.querySelector('h2,h3'))||'';
  }
  for(const node of content.querySelectorAll('h1,h2,h3')){
   const heading=shown(node);
   if(lucyObservationHeadings.has(heading)&&!headings.includes(heading))headings.push(heading);
   if(headings.length===8)break;
  }
  if(!dialog){
   for(const node of content.querySelectorAll('.page-heading .subtitle,.card-head > div > p,.empty > p')){
    const excerpt=shown(node);
    if(excerpt&&!excerpts.includes(excerpt))excerpts.push(excerpt);
    if(excerpts.length===5)break;
   }
  }
  for(const node of content.querySelectorAll('.home-summary > span')){
   const match=/^(\d+) (samples|active jobs|runs need attention)$/.exec(shown(node));
   if(match)add('Workspace summary',match[2],match[1]);
  }
  for(const build of content.querySelectorAll('article.reference-build')){
   const title=shown(build.querySelector('h3')),id=shown(build.querySelector('.reference-build-id'));
   const status=Array.from(build.querySelectorAll(':scope > .pill')).map(shown).filter(Boolean).join(' · ');
   if(title&&id)add('Built databases',title+' · '+id,status);
   if(result.truncated)break;
  }
  if(dialog==='usage'){
   for(const chart of content.querySelectorAll('.usage-charts > .usage-chart')){
    const label=shown(chart.querySelector('h3'));
    if(!['CPU use (%)','Sampled RAM (MiB)','Download rate','Upload rate'].includes(label))continue;
    const image=chart.querySelector('svg[role="img"]');
    const description=image?.getAttribute('aria-label')||'';
    const prefix=label+' over elapsed job time; peak ';
    const displayed=image&&!image.closest('[hidden],[aria-hidden="true"]')&&image.getClientRects().length&&
     (image.checkVisibility?image.checkVisibility({visibilityProperty:true}):getComputedStyle(image).visibility==='visible');
    if(displayed&&description.startsWith(prefix)){
     const peak=description.slice(prefix.length);
     add('Job resource charts',label,['Peak '+peak+'.',shown(chart.querySelector('small'))].filter(Boolean).join(' '));
    }else if(shown(chart.querySelector('p'))==='No usable measurements recorded.'){
     add('Job resource charts',label,'No usable measurements recorded.');
    }else continue;
    result.chart_job_id=chart.closest('.usage-charts').dataset.resourceJob;
    if(!/\b(?:interval|point|bucket|bar)s?\b/i.test(question))continue;
    // Each visible chart has a native text equivalent. Its disclosure can
    // stay closed. Preserve gaps and row numbers exactly as drawn.
    const details=chart.querySelector(':scope > details.usage-intervals');
    const summary=details?.querySelector(':scope > summary');
    if(!summary||!visible(summary))continue;
    const rows=details.querySelector('table')?.tBodies[0]?.rows;
    if(!rows||rows.length>100)continue;
    (result.chart_points||={})[label]=Array.from(rows,(row,i)=>{
     if(row.cells.length!==3||row.cells[0].textContent!==String(i+1)||
        row.closest('[data-private],[data-sensitive],[hidden],[inert],[aria-hidden="true"]')||
        row.querySelector('td *,th *,[data-private],[data-sensitive],[hidden],[inert],[aria-hidden="true"]'))return null;
     const elapsed=row.cells[1].textContent,reading=row.cells[2].textContent;
     // Only the numeric, localized units emitted by usageChart may be read
     // from a closed disclosure. Never use arbitrary hidden text as a value.
     if(elapsed.length>80||reading.length>80||
        !/^[\p{Nd}.,’'\s\u066b\u066c]+–[\p{Nd}.,’'\s\u066b\u066c]+$/u.test(elapsed)||
        !/^(?:Unavailable|<?[\p{Nd}.,’'\s\u066b\u066c]+ (?:%|MiB|(?:[KMGT]i)?B\/s)(?: \(partial\))?)$/u.test(reading))return null;
     return [elapsed,reading];
    });
   }
  }
  const components='.hardware-stats > article,.usage-capacity-grid > div,.usage-facts > div,.review-stats > div,.isolate-facts > div,.stats-grid > .stat';
  for(const node of content.querySelectorAll(components)){
   if(!visible(node))continue;
   const label=shown(node.querySelector(':scope > span,:scope > small,:scope > .stat-label'));
   const value=shown(node.querySelector(':scope > strong,:scope > .stat-value'));
   add(sectionFor(node),label,value);
  }
  // Measurement labels retain the UI's live/historical distinction and job identity.
  for(const node of content.querySelectorAll('.job-progress[data-job-progress] .usage-inline > span')){
   const label=clean(node.firstChild?.nodeType===3?node.firstChild.textContent:'',80);
   const job=node.closest('[data-job-progress]').dataset.jobProgress;
   add('Job '+job,label,shown(node.querySelector(':scope > strong')));
  }
  const phase=content.querySelector('.usage-phase > strong');
  if(phase)add('Monitoring cycle','Observed activity',shown(phase));
  for(const node of content.querySelectorAll('.result-status-card[aria-label]')){
   add('Results',node.getAttribute('aria-label'),shown(node.querySelector('h3')));
  }
  // These tables also contain paths and actions. Only read the explicitly named display cells.
  for(const row of content.querySelectorAll('.home-runs tr[data-home-run],.registered-samples tr[data-sample-row]')){
   if(!visible(row))continue;
   const cells=row.cells;
   if(row.hasAttribute('data-home-run')){
    const subject=shown(cells[0]?.querySelector('.sample-name'));
    if(subject)add('Recent runs',subject+' · '+row.dataset.homeRun,shown(cells[2]));
   }else{
    const subject=shown(cells[0]?.querySelector('strong'));
    if(subject)add('Registered samples',subject,shown(cells[1]));
   }
   if(result.truncated)break;
  }
  if(page==='runs'&&!dialog){
   const runs=lucyRunsObservation(area,start,limit);
   if(runs)result.runs=runs;
  }
  return result;
 }
 function capture({includeObservations=true,runStart=1,runLimit=30,tableRequest=null,question=''}={}) {
  const area=scope(), snapshot=String(++state.serial);
  if (!area) return {snapshot,surface:'',location:'Workspace unavailable',text:'',controls:[]};
  const rows=entries(area), controls=[], bindings=new Map();
  for (const {row,key,node} of rows) {
   const id='c'+(controls.length+1);
   controls.push({...row,id});bindings.set(id,{key,before:JSON.stringify(row),revision:revisionOf(node)});
  }
  const location=title(area), screen=surface(area);
  boundedSet(state.captures,snapshot,{screen,bindings},12);
  const activeView=getPage?.()||'';
  // Detail and draft screens share their sidebar parent. Activity has no sidebar link.
  const pageId=root.querySelector('.nav-item[aria-current="page"]')?.dataset.nav||activeView,dialog=area.dataset.modalKind||'';
  return {snapshot,surface:screen,...(runContext?.()||{}),location,dialog_kind:dialog,page_id:pageId,
          ...(includeObservations?{observations:observations(area,activeView||pageId,dialog,runStart,runLimit,tableRequest,question,rows)}:{}),
          text:readable(area),controls};
 }
 function revisionOf(node){
  const owner=node.closest('[data-revision],[data-signature],[data-generation]');
  return JSON.stringify([getActionRevision?.(node.dataset.action,node.dataset.id)??null,
   owner?.dataset.revision,owner?.dataset.signature,owner?.dataset.generation]);
 }
 function reviewFields(node,area,rows){
  if(node.closest('.selection-bar'))return rows.filter(({node:n})=>n.matches('input[data-select]:checked'));
  const group=area.matches('[role=dialog]')?area:node.closest('form,[data-job-id],[data-waiting-job],[data-run-row],.run-wizard,.sequence-editor,section,fieldset,.card');
  return group?rows.filter(entry=>group.contains(entry.node)):[];
 }
 function selection(rows) {
  const selected=rows.filter(({node,row})=>!row.manual && (node.checked||row.kind==='select'||(fieldKinds.has(row.kind) && /(?:path|folder|destination|sample-id|isolate|version)/.test(node.id) && node.value)));
  return clean(selected.map(({node,row})=>row.kind==='select'?row.label+' '+node.selectedOptions[0]?.label:
   node.checked?row.label:row.label+' '+node.value).join(', '),350);
 }
 function failed(message) {return {ok:false,message};}
 function applyBound(proposal, captured, confirmation, inputSource) {
  const binding=state.captures.get(captured?.snapshot), area=scope();
  const expected=binding?.bindings.get(proposal?.id);
  if (!expected || !area || surface(area)!==binding.screen) return failed('The workspace page changed. Read the current controls again.');
  const rows=entries(area);
  const matches=rows.filter(entry=>entry.key===expected.key);
  if(matches.length!==1) return failed('That control changed or has multiple matching targets. Read the current page again.');
  const {node,row}=matches[0];
  if(row.manual && !(row.acknowledgement && inputSource===literalUserInput)){
   if(row.acknowledgement){
    const directive=row.kind==='checkbox'?'check "'+row.label+'"':'type "<your exact text>" into "'+row.label+'"';
    return failed('This field needs your own input. In chat, enter: '+directive);
   }
   return failed('Complete “'+row.label+'” yourself in the workspace.');
  }
  if(row.disabled || JSON.stringify(row)!==expected.before || revisionOf(node)!==expected.revision) return failed('“'+row.label+'” changed or is unavailable. Read the current page again.');
  const editing=fieldKinds.has(row.kind);
  if((editing && proposal.op!=='set')||(!editing && proposal.op!=='click')) return failed('That control does not support this operation.');
  let value=proposal.value;
  if(editing){
   if(row.kind==='radio'||row.kind==='checkbox'){
    if(typeof value!=='boolean'||(row.kind==='radio' && !value))return failed('Choose an enabled option or checkbox state.');
   }else if(row.kind==='select'){
    const options=Array.from(node.options).filter(opt=>!opt.disabled && !opt.closest('optgroup:disabled'));
    const hits=options.filter(opt=>opt.value===value);
    const choice=hits.length?hits:options.filter(opt=>opt.label===value);
    if(choice.length!==1 || node.multiple)return failed('Choose one of the current enabled options.');
    value=choice[0].value;
   }else{
    if(!['string','number'].includes(typeof value) || String(value).length>100000) return failed('Enter a valid field value.');
    value=String(value);
    const check=node.cloneNode(false);check.value=value;
    if(check.value!==value||!check.checkValidity()||(node.maxLength>=0 && value.length>node.maxLength)) return failed('The value does not meet the field requirements.');
   }
  }
  const target=row.label+' · '+row.target;
  if(row.requires_confirmation){
   if(node.closest('.selection-bar')?.innerText.includes('outside this filter')) return failed('Some selected runs are hidden by a filter. Show all selected runs before confirming this action.');
   const related=reviewFields(node,area,rows);
   const selected=selection(related);
   // Bind approval to the proposal, all current form values, and the native review text.
   const form=related.filter(({row:r})=>fieldKinds.has(r.kind)).map(({key,node, row:r})=>[key,r.manual?!!(node.checked||node.value):r.kind==='checkbox'||r.kind==='radio'?node.checked:node.value]);
   const review=area.dataset.modalKind && (/^confirm-|^execute-/.test(node.dataset.action)||row.manual) ? readable(area) : '';
   const signature=JSON.stringify([binding.screen,expected.key,proposal.op,value,form,expected.revision,review]);
   const saved=state.approvals.get(confirmation);
   if(!saved || saved.signature!==signature || saved.expires<Date.now()){
    if(confirmation){state.approvals.delete(confirmation);return failed('The reviewed target or settings changed. Read the page and review the action again.');}
    const token=Array.from(crypto.getRandomValues(new Uint32Array(4)),word=>word.toString(16).padStart(8,'0')).join('');
    boundedSet(state.approvals,token,{signature,expires:Date.now()+300000},12);
    return {ok:false,confirmation:token,message:'Confirm “'+target+'”'+(selected?' with '+selected:'')+'?'};
   }
   state.approvals.delete(confirmation);
  }
  if(!editing){
   if(typeof node.click==='function')node.click();
   else node.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:doc.defaultView}));
  }
  else if(row.kind==='radio'||row.kind==='checkbox'){if(node.checked!==value)node.click();}
  else if(node.value!==value){
   node.value=value;
   node.dispatchEvent(new Event('input',{bubbles:true}));
   if(node.isConnected)node.dispatchEvent(new Event('change',{bubbles:true}));
  }
  return {ok:true,message:(editing?'Set “':'Activated “')+target+'”.'};
 }
 // Only the caller handling original user messages invokes this method; model steps always use apply().
 function humanInput(message,captured) {
  if(typeof message!=='string')return null;
  const text=message.trim(), binding=state.captures.get(captured?.snapshot);
  const typed=text.match(/^type\s+"((?:\\.|[^"\\])*)"\s+into\s+"((?:\\.|[^"\\])*)"$/i);
  const toggle=text.match(/^(check|uncheck)\s+"((?:\\.|[^"\\])*)"$/i);
  const setting=/^set\s+/i.test(text) && /\s+to\s+/i.test(text);
  if(!typed && !toggle && !setting){
   if(/^(?:type|fill|enter|set|my)\b.*\b(?:password|passphrase|otp|one.time (?:code|password)|api[ _-]?key|secret|credential)\b/i.test(text))return {...failed('Enter credentials yourself in the native workspace field.'),sensitive:true};
   return null;
  }
  const decode=value=>value.replace(/\\(["\\])/g,'$1');
  const field=typed?decode(typed[2]):toggle?decode(toggle[2]):'';
  const fields=Array.from(binding?.bindings||[],([id,item])=>({id,row:JSON.parse(item.before)}));
  const matches=fields.filter(({row})=>{
   if(!setting)return row.label.toLowerCase()===field.toLowerCase();
   const q=text.toLowerCase(), label=row.label.toLowerCase();
   return q.startsWith('set '+label+' to ')||q.startsWith('set "'+label+'" to ');
  });
  const manual=matches.filter(({row})=>row.manual);
  if(!manual.length){
   if(/(?:password|passphrase|otp|one.time (?:code|password)|api[ _-]?key|secret|credential|file upload)/i.test(field||text))return {...failed('Enter sensitive information yourself in the native workspace field.'),sensitive:true};
   if(!matches.length && (typed || toggle))return failed('Use the exact label of a visible acknowledgement field. No input was applied.');
   return null;
  }
  if(manual.length!==1 || matches.length!==1)return failed('More than one field matches. Select the intended field in the workspace.');
  const {id,row}=manual[0];
  if(!row.acknowledgement)return {...failed('Complete this field directly in the workspace.'),sensitive:true};
  let value;
  if(row.kind==='checkbox'){
   if(!toggle)return failed('Enter check or uncheck followed by the exact checkbox label in double quotes.');
   value=toggle[1].toLowerCase()==='check';
  }else if(typed)value=decode(typed[1]);
  else if(setting){
   const prefix=text.toLowerCase().startsWith('set "')?'set "'+row.label+'" to ':'set '+row.label+' to ';
   value=text.slice(prefix.length);
   if(value.startsWith('"') && value.endsWith('"'))value=decode(value.slice(1,-1));
  }else return failed('Type the exact confirmation text into the named field.');
  return applyBound({id,op:'set',value},captured,null,literalUserInput);
 }
 function apply(proposal,captured,confirmation){return applyBound(proposal,captured,confirmation,null);}
 return {capture,apply,humanInput};
}

// The Runs list renders filtered rows, while its tab badges count all runs in each tab.
function lucyRunsObservation(area, start = 1, limit = 30) {
 start = Number.isSafeInteger(start) && start > 0 ? start : 1;
 limit = Number.isSafeInteger(limit) && limit > 0 ? Math.min(limit, 30) : 30;
 const list = area.querySelector('.saved-runs');
 if (!list || list.closest('[hidden],[inert],[aria-hidden="true"]') || !list.getClientRects().length) return null;
 const tabs = list.querySelector('.run-list-toolbar .tabs');
 const tab = tabs?.querySelector('[data-action="run-list"].active')?.dataset.id;
 if (tab !== 'current' && tab !== 'archived') return null;
 function shownValue(raw) {
  const value = (raw || '').trim();
  return lucyPrivateObservation(value) ? '[value omitted]' : value.slice(0, 240);
 }
 const text = node => shownValue(node?.innerText);
 function tabCount(id) {
  const value = text(tabs.querySelector('[data-action="run-list"][data-id="'+id+'"] span'));
  return /^\d+$/.test(value) ? Number(value) : null;
 }
 const current = tabCount('current'), archived = tabCount('archived');
 if (current === null || archived === null) return null;
 function appliedChoice(id) {
  const field = list.querySelector('#'+id);
  return field && field.value !== 'all' ? text(field.selectedOptions[0]) : '';
 }
 const filters = {
  search: shownValue(list.querySelector('#run-search')?.value),
  pipeline: appliedChoice('run-filter-tool'), status: appliedChoice('run-filter-status'),
  sample: text(list.querySelector('.filter-context strong'))
 };
 const counts = new Map(), rows = [];
 let shown = 0;
 for (const row of list.querySelectorAll('tbody > tr[data-run-row]')) {
  if (row.hidden || !row.getClientRects().length) continue;
  shown++;
  const status = text(row.querySelector('[data-run-execution]'));
  if (status) counts.set(status, (counts.get(status) || 0) + 1);
  if (shown < start || rows.length === limit) continue;
  const progress = row.querySelector('.run-progress-label');
  rows.push({
   id: text(row.querySelector('.run-identity')), label: text(row.querySelector('.sample-name')),
   sample: text(row.querySelector('[data-run-sample]')), pipeline: text(row.querySelector('[data-run-pipeline]')),
   status, progress: [text(progress?.querySelector('strong')), text(progress?.querySelector('span'))].filter(Boolean).join(' · '),
   assessment: text(row.querySelector('[data-run-assessment]')),
   kraken: text(row.querySelector('[data-run-kraken]')), polishing: text(row.querySelector('[data-run-polishing]'))
  });
 }
 return {tab, current, archived, shown, start, filters, statuses: Object.fromEntries(counts), rows, truncated: shown > rows.length};
}
