'use strict';
const $ = s => document.querySelector(s);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons={home:'<path d="m3 10 9-7 9 7v10H14v-7h-4v7H3z"/>',file:'<path d="M14 2H5v20h14V7zM14 2v5h5"/>',list:'<path d="m3 5 2 2 3-4m-5 9 2 2 3-4m-5 9 2 2 3-4M11 5h10M11 12h10M11 19h10"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 3"/>',folder:'<path d="M3 7V4h6l2 3h10v13H3z"/>',refresh:'<path d="M20 7v-4m0 4h-4M4 17v4m0-4h4M20 7a9 9 0 0 0-15-2M4 17a9 9 0 0 0 15 2"/>',play:'<path d="m7 4 13 8-13 8z" fill="currentColor" stroke="none"/>',pause:'<path d="M8 4v16M16 4v16"/>',search:'<circle cx="10" cy="10" r="6.5"/><path d="m15 15 5 5"/>',download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>'};
document.querySelectorAll('[data-icon]').forEach(el=>{el.innerHTML=`<svg viewBox="0 0 24 24" aria-hidden="true">${icons[el.dataset.icon]||icons.file}</svg>`});
const titles = {studies: 'Included studies', overview: 'Extraction progress', history: 'Run history', workspace: 'Workspace'};
const studyLabels = {
  pending: 'Waiting',
  check_details: 'Needs review',
  written: 'Complete',
  failed: 'Extraction failed'
};
const studyFilter = $('#study-filter');
for (const [value, label] of Object.entries(studyLabels)) {
  studyFilter.insertAdjacentHTML('beforeend', `<option value="${value}">${label}</option>`);
}
const labels={...studyLabels,batch_failed:'Failed',batch_running:'Running',completed:'Completed',paused:'Paused',pausing:'Pausing',interrupted:'Interrupted',ready:'Ready',imported:'Imported',queued:'Queued'};
let state=null, studies=[], runs=[], view='studies', refreshing=false, toastTimer;
const selectedStudies = new Set();
let batchStudies = [];
let batchSession;
let preferencesTimer, preferencesChain=Promise.resolve(), draftVersion=0;
let resetPreview=null,resetBusy=false;
const badge=s=>`<span class="badge ${escapeHTML(s)}">${escapeHTML(labels[s]||s||'Pending')}</span>`;
const date=v=>v?new Date(v).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'—';
const array=v=>Array.isArray(v)?v:v?.items||v?.studies||v?.issues||v?.runs||[];
function showError(message){$('#error').textContent=message;$('#error').hidden=false}
function toast(message){$('#toast').textContent=message;$('#toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>{$('#toast').hidden=true},4500)}
async function api(path, body, signal){const options={cache:'no-store',headers:{},signal};if(body!==undefined){options.method='POST';options.headers={'Content-Type':'application/json','X-Dashboard-Token':state?.csrf_token||''};options.body=JSON.stringify(body)}const response=await fetch(path,options);const data=await response.json();if(!response.ok)throw new Error(data.error||data.detail||'The request could not be completed.');return data}
function setView(name){if(name==='review'){studyFilter.value='check_details';name='studies'}if(name==='settings')name='workspace';if(!titles[name])name='studies';view=name;$('#download-extraction').hidden=!['studies','overview'].includes(name);$('.header-actions').hidden=name==='workspace';$('#page-title').textContent=titles[name];if(name==='workspace'||name==='history')$('.nav-more').open=true;document.querySelectorAll('.view').forEach(el=>el.hidden=el.id!==`${name}-view`);document.querySelectorAll('nav [data-view]').forEach(el=>{el.classList.toggle('active',el.dataset.view===name);if(el.dataset.view===name)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current')});if(location.hash!==`#${name}`)history.replaceState(null,'',`#${name}`);renderView()}
function renderView(){if(view==='studies')renderStudies();if(view==='history')renderRuns();if(view==='workspace')renderWorkspace()}
function stageNumber(stage){const value=String(stage||'').toLowerCase();if(value==='checking the paper')return 0;if(value.includes('agent a'))return 1;if(value.includes('agent b'))return 2;if(value.includes('agent c')||value.includes('comparison'))return 3;if(value.includes('validating')||value.includes('saving')||value==='finished')return 4;return ({matching:0,source:0,agent_a:1,agent_b:2,agent_c:3,validation:4,write:4,save:4,completed:4})[value]??-1}
function statusFor(study, card) {
  if (['pending', 'redo_queued', 'running'].includes(study.status)) return 'pending';
  if (study.status === 'failed') return 'failed';
  if (card?.needs_attention || card?.display_status === 'check_details' || study.status === 'needs_review') return 'check_details';
  if (['written', 'user_resolved'].includes(study.status)) return 'written';
  return card?.display_status || study.status;
}
function studyStatus(study) {
  return statusFor(study);
}
function studyBadge(study) { return badge(studyStatus(study)); }
function redoButton(study){
  if(['pending','redo_queued','running'].includes(study.status))return '';
  const active=state?.active_run?.worker_alive;
  return `<button class="text-button redo-button" data-redo="${escapeHTML(study.id)}" ${active?'disabled':''} title="${active?'Pause the batch before queuing another extraction.':'Queue a fresh extraction for the next batch. Paid requests start only when you start that batch.'}" aria-label="Redo extraction for ${escapeHTML(study.study)}">Redo extraction</button>`;
}
const checkpoints=['Checking the paper','First extraction','Independent second extraction','Verifying the results','Saving to CSV'];
const checkpointDetails=['Locate the linked PDF and check the extraction row.','Read the paper and extract the requested information.','Make a separate extraction without seeing the first results.','Check both extractions against the paper and identify any uncertainty.','Save supported values and explain any fields that need checking.'];
function renderActivity(working){
  const item=state.current||state.latest;
  $('#activity-study').textContent=item?`${item.study} · ${item.id}`:'No study started yet';
  const events=state.study_events||[];
  const finished=item?.stage==='finished'&&['written','needs_review','user_resolved'].includes(item.status);
  const redoQueued=item?.status==='redo_queued';
  const failed=item?.status==='failed'||(item?.status==='needs_review'&&!finished);
  const index=item&&!redoQueued?Math.max(0,stageNumber(item.stage)):-1;
  const active=working&&state.current&&item?.status==='running';
  $('#activity-label').textContent=redoQueued?'WAITING':active?'WORKING':finished?'FINISHED':failed?'STOPPED':item?'PAUSED':'READY';
  $('#activity').innerHTML=checkpoints.map((name,i)=>{
    const done=finished||i<index,now=active&&i===index;
    const event=events.find(e=>/^(Agent [ABC](?:[: ]|$)|Validating and saving)/.test(e.message)&&stageNumber(e.message)===i);
    const status=now?'Working now':done?'Finished':failed&&i===index?'Stopped':i===index&&item?'Paused':'Waiting';
    return `<li class="${now?'active':done?'done':''}" ${now?'aria-current="step"':''}><strong>${escapeHTML(name)}</strong><p class="activity-detail">${escapeHTML(checkpointDetails[i])}</p><small>${status}${event?' · '+escapeHTML(date(event.created_at)):''}</small></li>`;
  }).join('');
  $('#activity-note').textContent=redoQueued?'A fresh extraction is queued. Start a batch to run it.':item?(finished?'Extraction finished. This panel follows the next study automatically.':failed?'Extraction stopped. Open the study for details.':active?'':'Progress is saved. Resume the batch to continue.'):'This panel will follow each study through extraction.';
}
function selectionLocked(snapshot) {
  const run = snapshot?.active_run;
  return !!run?.worker_alive || ['paused', 'interrupted'].includes(run?.status);
}
function batchAction(snapshot) {
  const run = snapshot.active_run;
  if (run?.worker_alive) return 'running';
  if (['paused', 'interrupted'].includes(run?.status)) return 'resume';
  const summary = snapshot.summary || {};
  return selectedStudies.size || summary.pending || summary.redo_queued ? 'start' : 'choose';
}
function renderState(){
  if(!state)return;
  $('.brand strong').textContent = state.demo ? 'Childhood Asthma' : 'Study Extraction';
  $('.brand small').textContent = state.demo ? 'offline demonstration' : 'systematic reviews';
  const active=state.active_run,working=!!active?.worker_alive;
  const action = batchAction(state);
  const start = $('#start');
  start.disabled = working || (action === 'choose' && !state.summary?.total);
  start.lastChild.textContent = action === 'choose' ? 'Choose studies' : action === 'resume' ? 'Resume batch' : 'Start batch';
  start.title = action === 'choose' ? 'Select studies using the checkboxes.' : '';
  $('#pause').hidden=!working;$('#pause').disabled=!!active?.pause_requested;
  const stopped=(active?.not_started_count||0)+(active?.failed_count||0);
  const status=active?.status||'ready';$('#batch-status').outerHTML=`<span id="batch-status" class="badge ${escapeHTML(status==='completed'&&stopped?'check_details':status)}">${escapeHTML(status==='completed'&&stopped?'Finished with incomplete extractions':status==='running'?'Batch running':status==='failed'?'Failed':labels[status]||status)}</span>`;
  const completed = status === 'completed';
  const processed = active?.processed ?? 0;
  const limit = active?.limit_count ?? 0;
  const extracted = active?.extracted_count ?? processed;
  const percent = completed ? 100 : limit ? Math.min(100, Math.round(100 * processed / limit)) : 0;
  $('#batch-progress').value = percent;
  $('#batch-percent').textContent = percent + '%';
  const current = state.current;
  $('#current-study').textContent = completed
    ? extracted + (extracted === 1 ? ' study extracted' : ' studies extracted')
    : active ? processed + ' of ' + limit + ' studies processed' : 'No batch started';
  let detail = 'Choose a batch size to begin.';
  if (completed) {
    detail = '';
  } else if (working) {
    detail = active.pause_requested ? 'The batch will pause after the current study.' : 'Extraction is running.';
  } else if (active) {
    detail = status === 'failed' ? 'Batch failed.' : 'Batch paused. Saved progress is retained.';
  }
  $('#current-stage').textContent = detail;
  $('#current-stage').hidden = completed;
  $('#checkpoint-study').hidden = completed;
  const checkpoint = completed ? null : current || state.latest;
  $('#checkpoint-study').textContent=checkpoint ? [checkpoint.study, checkpoint.id, working ? (checkpoints[stageNumber(checkpoint.stage)] || 'Preparing') : ''].filter(Boolean).join(' · ') : '';
  const reasons=state.readiness?.reasons||[];$('#notice').hidden=!reasons.length;$('#notice').textContent=reasons.length?'Before extraction can start: '+reasons.join(' '):'';
  renderActivity(working);
  renderView();
}
function renderStudies(){
  const q=$('#study-search').value.toLowerCase().trim(),filter=$('#study-filter').value;
  const list=studies.filter(s=>(filter==='all'||studyStatus(s)===filter)&&`${s.id} ${s.study} ${s.title}`.toLowerCase().includes(q));
  const locked = selectionLocked(state);
  const checked = locked ? new Set(state.active_run.selected_ids || []) : selectedStudies;
  $('#study-total').textContent = `${list.length} of ${studies.length} studies` +
    (checked.size ? ` · ${checked.size} selected` : '');
  $('#study-list').innerHTML=list.length?list.map(s=>`<tr><td><input type="checkbox" data-pick="${escapeHTML(s.id)}" aria-label="Select ${escapeHTML(s.study)} ${escapeHTML(s.id)}" ${checked.has(s.id)?'checked':''} ${locked?'disabled':''}></td><td class="muted">${escapeHTML(s.id)}</td><td><button class="study-link" data-study="${escapeHTML(s.id)}">${escapeHTML(s.study)}</button><div class="study-description">${escapeHTML(s.title)}</div></td><td>${studyBadge(s)}</td><td>${s.pdf_available?'<a href="/api/pdf/'+encodeURIComponent(String(s.id).replace(/^#/,''))+'" target="_blank" rel="noopener" aria-label="Open PDF for '+escapeHTML(s.study)+'">PDF ↗</a>':'<span class="muted">Missing PDF</span>'}</td></tr>`).join(''):'<tr><td class="empty" colspan="5"><strong>No matching studies</strong>Try a different search or status.</td></tr>';
}
function renderRuns(){$('#run-list').innerHTML=runs.length?runs.map(r=>`<tr><td>#${escapeHTML(r.id)}</td><td>${escapeHTML(date(r.started_at))}</td><td>${escapeHTML(r.model)}</td><td>${r.processed||0}</td><td>${badge(['running','failed'].includes(r.status) ? 'batch_'+r.status : r.status)}</td></tr>`).join(''):'<tr><td colspan="5" class="empty"><strong>No dashboard batches yet</strong>Your first batch will appear here when you start it.</td></tr>'}
function renderWorkspace() {
  const settings = state?.settings || {};
  const running = !!state?.active_run?.worker_alive;
  $('#reset-open').disabled = !state?.summary?.total || running || resetBusy;
  $('#reset-availability').textContent = running ? 'Pause the batch before starting over.' : '';
  for (const [kind, value] of Object.entries({rules:settings.instructions,pdf:settings.pdf_dir,sheet:settings.output})) {
    $('#workspace-'+kind).textContent = value || '';
  }
}

async function refresh(manual=false){if(refreshing)return;refreshing=true;try{const results=await Promise.all([api('/api/state'),api('/api/studies'),api('/api/runs')]);if (state && state.settings.session !== results[0].settings.session) {
  selectedStudies.clear();
  $('#batch-dialog').close();
}
[state,studies,runs]=[results[0],array(results[1]),array(results[2])];renderState();$('#connection').classList.remove('offline');$('#connection').innerHTML='<span class="status-dot"></span><span>Local workspace</span>';$('#error').hidden=true;if(manual)toast('Workspace refreshed.')}catch(e){$('#connection').classList.add('offline');$('#connection').innerHTML='<span class="status-dot"></span><span>Disconnected</span>';showError('Cannot reach the local dashboard. Reopen Start Dashboard.cmd to reconnect. '+e.message)}finally{refreshing=false}}
function verifiedValue(field){
  const status=field?.verification_status,value=field?.verified_value;
  if(value!==null&&value!==undefined&&value!=='')return String(value);
  if(status==='AMBIGUOUS'||status==='DISAGREEMENT')return 'Unresolved';
  if(status==='NOT_REPORTED')return 'Not reported';
  return status==='CONFIRMED'?'No supported value':'No verification available';
}
const verificationLabels={CONFIRMED:'Verified',NOT_REPORTED:'Not reported',AMBIGUOUS:'Unresolved',DISAGREEMENT:'Conflicting evidence'};
function verificationTable(report, study) {
  const fields = report.audits?.agent_c?.fields || {};
  if (!Object.keys(fields).length) return '';
  const context = report.presentation?.audit_context || study.presentation?.audit_context || {};
  const column = study.previous_extraction || context.historical || context.mismatch ? 'Earlier report value' : 'Verified value';
  const rows = Object.entries(fields).map(([field, item]) => {
    const value = verifiedValue(item);
    const status = verificationLabels[item.verification_status] || 'Unverified';
    const page = Number(item.pdf_page);
    const link = study.pdf_url && Number.isInteger(page) && page > 0
      ? `<a href="${escapeHTML(study.pdf_url + '#page=' + page)}" target="_blank" rel="noopener">PDF page ${page} ↗</a>` : '';
    return `<tr><td>${escapeHTML(field)}</td><td>${escapeHTML(value)}${status === value ? '' : '<div class="study-id">' + escapeHTML(status) + '</div>'}</td><td class="evidence">${escapeHTML(item.evidence_text || 'No quotation saved.')}${item.explanation ? '<div>'+escapeHTML(item.explanation)+'</div>' : ''}<small>${link}</small></td></tr>`;
  });
  return `<div class="table-scroll"><table class="detail-table"><thead><tr><th>Field</th><th>${column}</th><th>What the paper reports</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
}

function comparisonTable(report, study) {
  const first = report.audits?.agent_a?.fields || {};
  const second = report.audits?.agent_b?.fields || {};
  const fields = Object.keys({...first, ...second});
  if (!fields.length) return '';
  const caption = study.previous_extraction ? '<caption>Previous extraction</caption>' : '';
  const rows = fields.map(field => `<tr><td>${escapeHTML(field)}</td><td>${escapeHTML(first[field]?.proposed_value ?? 'No value proposed')}</td><td>${escapeHTML(second[field]?.proposed_value ?? 'No value proposed')}</td></tr>`);
  return `<div class="table-scroll"><table>${caption}<thead><tr><th>Field</th><th>Agent A</th><th>Agent B</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
}

function reportSection(title, study, renderTable, empty) {
  const reports = study.measurements?.length ? study.measurements : [study];
  const tables = reports.map(report => {
    const table = renderTable(report, study);
    if (!table) return '';
    const label = report.measurement === 'overall'
      ? (reports.length > 1 ? 'Whole study' : '') : report.label;
    return (label ? `<h3 class="measurement-heading">${escapeHTML(label)}</h3>` : '') + table;
  }).join('');
  return `<details class="measurement-report"><summary>${title}</summary>${tables || '<p class="field-hint">' + empty + '</p>'}</details>`;
}

async function showStudy(id) {
  $('#detail-title').textContent = 'Loading study…';
  $('#detail-content').textContent = '';
  if (!$('#study-dialog').open) $('#study-dialog').showModal();
  try {
    const study = await api('/api/studies/' + encodeURIComponent(id.replace(/^#/, '')));
    $('#detail-title').textContent = `${study.study} · ${study.id}`;
    const status = badge(statusFor(study, study.presentation));
    const pdf = study.pdf_url ? `<a class="button secondary" href="${escapeHTML(study.pdf_url)}" target="_blank" rel="noopener">Open paper PDF ↗</a>` : '';
    $('#detail-content').innerHTML = [
      `<div class="detail-meta">${status}${pdf}${redoButton(study)}</div>`,
      ...(study.notes || []).map(note => '<p class="field-hint">'+escapeHTML(note)+'</p>'),
      study.error ? '<p class="field-hint">'+escapeHTML(study.error)+'</p>' : '',
      reportSection('Verification results', study, verificationTable, 'No verification results yet.'),
      reportSection('Agent A and B comparison', study, comparisonTable, 'No agent extractions yet.')
    ].join('');
  } catch (error) {
    $('#detail-title').textContent = 'Could not open study';
    $('#detail-content').textContent = error.message;
  }
}



async function openReset(){
  resetPreview=null;$('#reset-submit').disabled=true;$('#reset-error').hidden=true;$('#reset-counts').textContent='Checking the study list…';$('#reset-dialog').showModal();
  try {
    resetPreview=await api('/api/session-preview');
    $('#reset-counts').textContent=resetPreview.studies+' studies will start in a new dated folder with blank extraction fields. Your current CSV and reports will be kept.';
    $('#reset-submit').disabled=false;
  }
  catch(error){$('#reset-error').textContent=error.message;$('#reset-error').hidden=false;}
}

document.addEventListener('click',async e=>{const nav=e.target.closest('[data-view]');if(nav)setView(nav.dataset.view);const close=e.target.closest('[data-close]');if(close){if(close.dataset.close==='batch-dialog'){clearTimeout(preferencesTimer);await saveBatchPreferences().catch(()=>{});}$(`#${close.dataset.close}`).close();}const study=e.target.closest('[data-study]');if(study)showStudy(study.dataset.study);const retry=e.target.closest('[data-redo]');if(retry){retry.disabled=true;try{await api('/api/redo',{id:retry.dataset.redo});$('#study-dialog').close();toast('Fresh extraction queued. Start a batch to run it.');await refresh()}catch(error){retry.disabled=false;showError(error.message)}}});
$('#reset-open').addEventListener('click',openReset);
$('#reset-dialog').addEventListener('cancel',event=>{if(resetBusy)event.preventDefault()});
$('#reset-form').addEventListener('submit',async event=>{
  event.preventDefault();if(!resetPreview||resetBusy)return;
  resetBusy=true;$('#reset-submit').disabled=true;$('#reset-dialog').querySelectorAll('[data-close]').forEach(button=>button.disabled=true);$('#reset-error').hidden=true;
  try{const result=await api('/api/new-session',{session:resetPreview.session});$('#reset-dialog').close();selectedStudies.clear();state.settings=result.settings;await refresh();toast('Created '+result.settings.session+' for '+result.studies+' studies.');}
  catch(error){$('#reset-error').textContent=error.message;$('#reset-error').hidden=false;resetPreview=null;}
  finally{resetBusy=false;$('#reset-dialog').querySelectorAll('[data-close]').forEach(button=>button.disabled=false);renderWorkspace();}
});
$('#study-list').addEventListener('change', e => {
  const box = e.target.closest('[data-pick]');
  if (!box || selectionLocked(state)) return;
  if (box.checked) selectedStudies.add(box.dataset.pick);
  else selectedStudies.delete(box.dataset.pick);
  renderState();
  for (const input of $('#study-list').querySelectorAll('[data-pick]')) {
    if (input.dataset.pick === box.dataset.pick) { input.focus(); break; }
  }
});
$('#refresh').addEventListener('click',()=>refresh(true));$('#study-search').addEventListener('input',renderStudies);$('#study-filter').addEventListener('change',renderStudies);
function preferencesStatus(message,unsaved=false){$('#preference-status').textContent=message;$('#preference-status').classList.toggle('unsaved',unsaved)}
function batchPreferences(){
  const limit=batchStudies.length ? (state.settings.batch_limit || 10) : Number($('#batch-limit').value),model=$('#batch-model').value.trim();
  if(!Number.isInteger(limit)||limit<1||!model||model.length>80||!/^[a-zA-Z0-9._-]+$/.test(model))throw new Error('Choose a positive batch size and a valid API model name.');
  const value={limit,model};
  return value;
}
function saveBatchPreferences(){
  let value;try{value=batchPreferences()}catch(error){preferencesStatus(error.message,true);return Promise.reject(error)}
  const version=draftVersion;
  preferencesStatus('Saving selections…');
  const task=preferencesChain.catch(()=>{}).then(()=>api('/api/preferences',value)).then(result=>{
    state.settings=result.settings;
    if(version===draftVersion){preferencesStatus('Saved for your next session.');$('#batch-error').hidden=true;}
    return result;
  }).catch(error=>{if(version===draftVersion){preferencesStatus('Selections not saved.',true);$('#batch-error').textContent=error.message;$('#batch-error').hidden=false;}throw error;});
  preferencesChain=task;return task;
}
function schedulePreferences(){draftVersion++;clearTimeout(preferencesTimer);preferencesStatus('Unsaved changes',true);preferencesTimer=setTimeout(()=>saveBatchPreferences().catch(()=>{}),500)}
$('#batch-limit').addEventListener('input',schedulePreferences);
$('#batch-model').addEventListener('input',schedulePreferences);
$('#batch-dialog').addEventListener('cancel',event=>{event.preventDefault();clearTimeout(preferencesTimer);saveBatchPreferences().catch(()=>{}).finally(()=>$('#batch-dialog').close())});
$('#start').addEventListener('click',()=>{
  if (!state || batchAction(state) === 'running') return;
  if (batchAction(state) === 'choose') {
    $('#study-filter').value = 'all';
    $('#study-search').value = '';
    setView('studies');
    $('#study-search').focus();
    toast('Select the studies you want to extract.');
    return;
  }
  $('#batch-error').hidden=true;clearTimeout(preferencesTimer);draftVersion++;
  const saved=state?.settings||{},active=state?.active_run,resuming=active&&['paused','interrupted'].includes(active.status);
  batchSession = saved.session;
  batchStudies = resuming ? [...(active.selected_ids || [])] : [...selectedStudies];
  $('#batch-limit').readOnly = batchStudies.length > 0;
  $('#batch-limit').max = Math.max(studies.length, Number(saved.batch_limit) || 10, batchStudies.length);
  $('#batch-limit').value = batchStudies.length || (saved.batch_limit ?? (resuming ? active.limit_count : 10));
  $('#batch-scope').textContent = batchStudies.length
    ? 'Only the selected studies will run. Previously extracted studies receive a fresh extraction.'
    : 'Queued re-extractions run first, followed by waiting studies. Existing CSV values are preserved when a new result conflicts with them.';
  $('#batch-model').value=(resuming?active.model:saved.model)||'gpt-4.1';
  $('#access-note').textContent = state.demo ? 'Offline demonstration using fictional responses.' : 'Live extraction uses OPENAI_API_KEY from your local environment.';
  $('#batch-dialog .callout').textContent = state.demo ? 'This demonstration runs locally without API requests.' : 'Start extraction sends the papers to OpenAI and begins paid requests.';
  $('#resume-note').hidden=!resuming;$('#resume-note').textContent=resuming?'Resuming the paused batch requires its original model: '+active.model+'.':'';
  preferencesStatus('Your selections are saved automatically.');$('#batch-dialog').showModal();
});
$('#batch-form').addEventListener('submit',async e=>{
  e.preventDefault();clearTimeout(preferencesTimer);$('#batch-submit').disabled=true;$('#batch-error').hidden=true;
  try{await saveBatchPreferences();const selection=batchPreferences();await api('/api/run',{limit:batchStudies.length || selection.limit,model:selection.model,selected_ids:batchStudies,session:batchSession});selectedStudies.clear();$('#batch-dialog').close();toast('Batch started. You can close this browser and return later.');await refresh();}
  catch(error){$('#batch-error').textContent=error.message;$('#batch-error').hidden=false;}
  finally{$('#batch-submit').disabled=false;}
});
$('#pause').addEventListener('click',async()=>{$('#pause').disabled=true;try{await api('/api/pause',{});toast('Pause requested. The current study will finish first.');await refresh()}catch(error){showError(error.message);$('#pause').disabled=false}});
window.addEventListener('hashchange',()=>setView(location.hash.slice(1)));setView(location.hash.slice(1)||'studies');refresh();setInterval(()=>{if(!document.hidden)refresh()},4000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
