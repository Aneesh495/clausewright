const $ = selector => document.querySelector(selector);
const token = $('meta[name="cw-token"]').content;
const labels = {
  roommate: ['Roommate cost-sharing agreement', 'co-occupants'],
  service: ['Services scope and payment agreement', 'independent-business'],
  nda: ['Mutual confidentiality agreement', 'mutual-business'],
  'property-loan': ['Personal property loan agreement', 'private-personal-property'],
  'property-purchase': ['Personal property purchase agreement', 'private-personal-property'],
};
const states = [['CA', 'California'], ['NY', 'New York'], ['TX', 'Texas']];
const contexts = [['co-occupants','Co-occupants sharing costs'], ['lease-change','Lease or landlord change'],
  ['sublease','Sublease'], ['independent-business','Independent business services'], ['employment','Employment'],
  ['mutual-business','Mutual business disclosure'], ['private-personal-property','Private movable property'],
  ['real-estate','Real estate'], ['regulated','Regulated or unusual arrangement']];
const roles = {
  roommate: ['occupant'], service: ['provider','client'], nda: ['participant'],
  'property-loan': ['owner','borrower'], 'property-purchase': ['seller','buyer'],
};
const sectionOf = {roommate:'housing', service:'service', nda:'nda', 'property-loan':'property','property-purchase':'property'};
const human = text => text.replaceAll('-', ' ').replace(/^./, c => c.toUpperCase());
const blank = () => ({schema_version:2, document_id:'new-agreement', template:'roommate',
  jurisdiction:null, effective:null, context:null, parties:[], housing:{periods:[]}, observations:[],
  attachments:[], edits:{}});
let model = blank(), compiledCase = null, result = null, vaultHead = null;
let vaultRecord = null;
let activeSection = 'setup', activeView = 'document', busy = false, catalog = null;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(text, handler, className) {
  const control = node('button', text, className);
  control.type = 'button';
  control.addEventListener('click', handler);
  return control;
}

function message(text, error = false) {
  const status = $('#status');
  status.textContent = text;
  status.classList.toggle('error', error);
}

async function api(action, payload) {
  const options = payload === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json','X-Clausewright':token}, body:JSON.stringify(payload),
  };
  const response = await fetch('/api/' + action, options);
  if (!response.ok) {
    const details = await response.json();
    const fields = details.fields?.map(field => field.loc.join('.') + ' · ' + field.msg).join(' • ');
    throw new Error(fields || details.message || 'Workspace request failed');
  }
  return response.headers.get('content-type').includes('json') ? response.json() : response.blob();
}

function edited() {
  message('Facts changed. Compile to refresh the draft.');
  exportsState();
}

function modelChanged() {
  $('#title').textContent = labels[model.template]?.[0] || 'New agreement';
  const state = states.find(entry => entry[0] === model.jurisdiction)?.[1];
  $('#subtitle').textContent = [state || 'State unconfirmed', model.effective || 'Effective date unconfirmed'].join('  /  ');
}

function chooseTemplate(kind) {
  if (kind === model.template) return;
  const oldKey = sectionOf[model.template];
  if (sectionOf[kind] !== oldKey) delete model[oldKey];
  for (const path of Object.keys(model.fact_origins ?? {})) {
    if (path === 'template' || path.startsWith(oldKey + '.')) delete model.fact_origins[path];
  }
  model.template = kind;
  model.context = null;
  model.edits = {};
  model[sectionOf[kind]] ??= {};
  modelChanged();
  renderFacts();
}

function field(parent, label, target, key, options = {}) {
  const wrap = node('label', label, options.wide ? 'wide' : '');
  const input = node(options.items ? 'select' : options.type === 'area' ? 'textarea' : 'input');
  input.name = options.name || key;
  if (options.items) {
    input.append(new Option('Select…', ''));
    for (const [value, description] of options.items) input.append(new Option(description, value));
  } else if (options.type !== 'area') {
    input.type = options.type || 'text';
    if (input.type === 'number') { input.min = options.min ?? 0; input.max = options.max ?? 100000000; input.step = 1; }
    if (input.type === 'text') input.maxLength = options.max ?? 160;
  } else {
    input.rows = 2;
    input.maxLength = options.max ?? 900;
  }
  input.value = target[key] ?? '';
  input.addEventListener('input', () => {
    const previous = target[key];
    target[key] = input.value === '' ? null : options.type === 'number' ? Number(input.value)
      : options.boolean ? input.value === 'true' : input.value;
    const path = options.originPath ?? (target === model ? key : null);
    if (path && target[key] !== previous) delete model.fact_origins?.[path];
    if (options.change) options.change(target[key]);
    edited();
  });
  wrap.append(input);
  parent.append(wrap);
  return input;
}

function partyForm(panel) {
  const container = node('div', undefined, 'wide');
  model.parties.forEach((party, index) => {
    const row = node('div', undefined, 'repeat');
    field(row, 'Name', party, 'name', {name:'party-name-' + index});
    field(row, 'Role', party, 'role', {items:roles[model.template].map(r => [r,human(r)])});
    field(row, 'Party ID', party, 'id', {name:'party-id-' + index});
    row.append(button('Remove party', () => { model.parties.splice(index,1); renderFacts(); edited(); }, 'danger'));
    container.append(row);
  });
  panel.append(container, button('Add party', () => {
    let i = model.parties.length + 1;
    while (model.parties.some(p => p.id === 'party-' + i)) i++;
    model.parties.push({id:'party-' + i, name:'', role:roles[model.template][model.parties.length % roles[model.template].length]});
    renderFacts(); edited();
  }));
}

function housingForm(panel, housing) {
  const people = model.parties.map(p => [p.id, p.name || p.id]);
  field(panel,'Street address and unit',housing,'address',{wide:true});
  field(panel,'City',housing,'city');
  field(panel,'Premises state',housing,'address_state',{items:states});
  field(panel,'Lease and permissions checked',housing,'lease_checked',{wide:true,boolean:true,items:[['true','Yes'],['false','No']]});
  panel.append(node('h3','Occupancy periods','subhead'));
  housing.periods ??= [];
  const periods = node('div',undefined,'wide');
  housing.periods.forEach((period,index) => {
    const row = node('div',undefined,'repeat');
    field(row,'Occupant',period,'party',{items:people});
    field(row,'Starts',period,'start',{type:'date'});
    field(row,'Ends (exclusive)',period,'end',{type:'date'});
    field(row,'Share weight',period,'weight',{type:'number',min:1,max:1000});
    row.append(button('Remove period',() => { housing.periods.splice(index,1); renderFacts(); edited(); },'danger'));
    periods.append(row);
  });
  panel.append(periods,button('Add period',() => {
    housing.periods.push({party:people[0]?.[0] ?? '',start:model.effective,end:null,weight:1});
    renderFacts(); edited();
  }));
  panel.append(node('h3','Utility statement','subhead'));
  field(panel,'Billing start',housing,'utility_start',{type:'date'});
  field(panel,'Billing end (exclusive)',housing,'utility_end',{type:'date'});
  field(panel,'Statement total (cents)',housing,'utility_cents',{type:'number',originPath:'housing.utility_cents'});
  field(panel,'Who paid the bill?',housing,'payer',{items:people});
  field(panel,'Reimburse within (calendar days)',housing,'payment_days',{type:'number',min:1,max:365});
  field(panel,'Daily split',housing,'allocation',{items:[['equal-days','Equal shares'],['weighted-days','Weighted shares']]});
  panel.append(node('h3','Deposit and notices','subhead'));
  field(panel,'Landlord-held deposit (cents)',housing,'deposit_cents',{type:'number',originPath:'housing.deposit_cents'});
  field(panel,'Deposit receipt keeper',housing,'deposit_holder',{items:people});
  field(panel,'Share deposit record by',housing,'deposit_due',{type:'date'});
  field(panel,'Repair contact',housing,'repair_contact');
  field(panel,'Internal notice channel',housing,'notice_channel',{wide:true});
}

function recordsForm(panel) {
  panel.append(node('h3','Competing facts','subhead'));
  model.observations ??= [];
  const observations = node('div',undefined,'wide');
  for (const [index, item] of model.observations.entries()) {
    const card = node('div',undefined,'repeat');
    field(card,'Fact path',item,'field');
    const value = field(card,'Alternative value',item,'proposed',{type:typeof item.proposed === 'number' ? 'number' : 'text'});
    value.required = true;
    field(card,'Where it came from',item,'origin');
    field(card,'Disposition',item,'disposition',{items:[['open','Open'],['dismissed','Dismissed']]});
    field(card,'Resolution reason',item,'reason',{wide:true});
    card.append(button('Remove observation',() => { model.observations.splice(index,1); renderFacts(); edited(); },'danger'));
    observations.append(card);
  }
  panel.append(observations,button('Add competing fact',() => {
    model.observations.push({field:model.template === 'roommate' ? 'housing.deposit_cents' : '',
      proposed:model.template === 'roommate' ? 0 : '', origin:'', disposition:'open'});
    renderFacts(); edited();
  }));
  panel.append(node('h3','Attachment index','subhead'));
  model.attachments ??= [];
  const attachments = node('div',undefined,'wide');
  model.attachments.forEach((item,index) => {
    const card = node('div',undefined,'repeat');
    field(card,'File title',item,'title',{wide:true});
    field(card,'SHA-256',item,'sha256',{wide:true,max:64});
    card.append(button('Remove attachment',() => { model.attachments.splice(index,1); renderFacts(); edited(); },'danger'));
    attachments.append(card);
  });
  panel.append(attachments,button('Add attachment reference',() => {
    model.attachments.push({title:'',sha256:''}); renderFacts(); edited();
  }));
}

function termsForm(panel) {
  const key = sectionOf[model.template];
  const terms = model[key] ??= {};
  if (key === 'housing') return housingForm(panel,terms);
  const fields = key === 'service'
    ? [['Scope and deliverables','scope','area'],['Completion date','completion','date'],
       ['Acceptance procedure','acceptance','area'],['Fixed fee (cents)','price_cents','number'],
       ['Pay within (calendar days)','payment_days','number']]
    : key === 'nda'
      ? [['Purpose','purpose','area'],['Confidential material','material','area'],
         ['End date','end','date'],['Return or delete within (calendar days)','return_days','number']]
      : [['Identify the item','item','area'],['Observed condition','condition','area'],
         ['Handover date','handover_date','date'],['Handover location','handover_place','text'],
         model.template === 'property-loan' ? ['Return date','return_date','date'] : ['Purchase price (cents)','price_cents','number']];
  for (const [label,name,type] of fields) field(panel,label,terms,name,{type,wide:type === 'area'});
}

function renderFacts() {
  const content = node('div',undefined,'fields');
  for (const tab of document.querySelectorAll('[data-section]')) {
    tab.classList.toggle('selected',tab.dataset.section === activeSection);
    tab.setAttribute('aria-pressed',tab.classList.contains('selected'));
  }
  if (activeSection === 'setup') {
    field(content,'Template', {template:model.template},'template',
      {wide:true,items:Object.keys(labels).map(value => [value,labels[value][0]]),change:chooseTemplate});
    field(content,'Document ID',model,'document_id',{wide:true,max:48});
    field(content,'Jurisdiction',model,'jurisdiction',{items:states,change:modelChanged});
    field(content,'Effective date',model,'effective',{type:'date',change:modelChanged});
    field(content,'Context',model,'context',{wide:true,items:contexts});
  } else if (activeSection === 'parties') partyForm(content);
  else if (activeSection === 'terms') termsForm(content);
  else recordsForm(content);
  $('#facts').replaceChildren(content);
}

function exportsState() {
  const current = compiledCase && JSON.stringify(compiledCase) === JSON.stringify(model);
  for (const control of document.querySelectorAll('[data-export]')) control.disabled = !current || busy;
  $('#compile').disabled = busy;
}

function draftSheet(draft) {
  const sheet = node('article',undefined,'sheet');
  sheet.append(node('p','Draft for review','kicker'),node('h3',draft.title),
    node('p',[draft.jurisdiction || 'State unconfirmed',draft.effective || 'Date unconfirmed',
      draft.pack || 'No state pack'].join('  /  '),'meta'));
  if (!draft.clauses.length) sheet.append(node('p','Confirm the applicable facts to generate draft clauses.'));
  for (const clause of draft.clauses) {
    const block = node('div',undefined,'clause');
    const heading = node('h4',clause.title);
    heading.append(button(clause.edited ? 'Edit again' : 'Edit',() => editClause(clause)));
    block.append(heading,node('p',clause.text));
    sheet.append(block);
  }
  return sheet;
}

function issueList(draft) {
  return draft.issues.map(issue => {
    const card = node('article',undefined,'card');
    card.append(node('h3',human(issue.code)),node('p',issue.message));
    if (issue.fields.length) card.append(node('small',issue.fields.join(', '),'muted'));
    return card;
  });
}

function originList(origins) {
  const list = node('ul');
  for (const [path, origin] of Object.entries(origins)) {
    const item = node('li');
    item.append(node('strong',path),node('p',origin.quote),
      node('small','Characters ' + origin.start + ' to ' + origin.end + ' · heuristic '
        + Math.round(origin.confidence * 100) + '%','muted'));
    list.append(item);
  }
  return list;
}

function lineageList(draft) {
  const cards = draft.clauses.map(clause => {
    const card = node('article',undefined,'card');
    const details = node('details');
    details.append(node('summary','Confirmed facts'),node('pre',JSON.stringify(clause.facts,null,2)));
    card.append(node('h3',clause.title),node('p',clause.explanation),details);
    if (clause.fact_origins) {
      const spans = node('details');
      spans.append(node('summary','Description excerpts'),originList(clause.fact_origins));
      card.append(spans);
    }
    for (const id of clause.sources) {
      const source = draft.sources.find(item => item.id === id);
      if (source) {
        const link = node('a',source.citation);
        link.href = source.url;
        link.target = '_blank';
        link.rel = 'noreferrer noopener';
        const line = node('p'); line.append(link); card.append(line);
      }
    }
    if (clause.alternatives.length) card.append(node('p','Alternatives: ' + clause.alternatives.join(' / ')));
    return card;
  });
  if (draft.fact_origins) {
    const origins = node('article',undefined,'card');
    origins.append(node('h3','Confirmed from description'),originList(draft.fact_origins));
    cards.unshift(origins);
  }
  for (const source of draft.sources) {
    const card = node('article',undefined,'card');
    card.append(node('h3',source.citation),node('p',source.scope),
      node('small',source.observed + ' / ' + source.revision,'muted'));
    cards.push(card);
  }
  return cards.length ? cards : [node('p','Draft clauses and source packs will appear here.','card')];
}

function diffView() {
  if (!result.redline) return [node('p','Compile a changed case to compare it with the previous draft.','card')];
  const {redline, reused, computed} = result;
  const overview = node('div',undefined,'card');
  overview.append(node('p',computed.length + ' rules evaluated · ' + reused.length + ' reused clauses'),
    button('Download redline',() => download(redline,'redline.json')));
  const cards = [overview];
  for (const change of redline.changes) {
    if (change.state === 'unchanged') continue;
    const card = node('article',undefined,'card');
    const pair = node('div',undefined,'diff-columns');
    for (const marker of ['before','after']) {
      const side = node('div');
      side.append(node('strong',human(marker)),node('p',change[marker]?.text || 'Clause omitted'));
      pair.append(side);
    }
    card.append(node('h3',human(change.state) + ' · ' + (change.after || change.before).title),pair);
    cards.push(card);
  }
  if (cards.length === 1) cards.push(node('p','Clause text and lineage are unchanged.','card'));
  return cards;
}

function renderResult() {
  for (const tab of document.querySelectorAll('[data-view]')) {
    tab.classList.toggle('selected',tab.dataset.view === activeView);
    tab.setAttribute('aria-pressed',tab.classList.contains('selected'));
  }
  const area = $('#result');
  const draft = result?.draft;
  if (!draft) {
    area.replaceChildren(node('p','Compile the confirmed facts to see the draft and questions.','card'));
    $('#issue-count').textContent = '';
    $('#revision').textContent = 'Awaiting confirmed facts';
    return;
  }
  $('#issue-count').textContent = draft.issues.length;
  $('#revision').textContent = 'Revision ' + draft.revision_id.slice(0,12) + ' · ' + human(draft.readiness);
  const views = {document:() => [draftSheet(draft)], issues:() => issueList(draft),
    lineage:() => lineageList(draft), redline:diffView};
  area.replaceChildren(...views[activeView]());
  area.scrollTop = 0;
}

async function compile() {
  if (busy) return;
  busy = true;
  exportsState();
  const current = structuredClone(model);
  try {
    const before = compiledCase && JSON.stringify(compiledCase) !== JSON.stringify(current) ? compiledCase : null;
    const updated = await api('compile',{case:current,before});
    if (!before && result?.draft.revision_id === updated.draft.revision_id) updated.redline = result.redline;
    compiledCase = current;
    result = updated;
    renderResult();
    message('Draft compiled · ' + result.draft.clauses.length + ' clauses · ' + result.draft.issues.length + ' open issues');
  } catch (error) { message(error.message,true); }
  finally { busy = false; exportsState(); }
}

function openDialog(...elements) {
  $('#dialog-body').replaceChildren(...elements);
  if (!$('#dialog').open) $('#dialog').showModal();
}

function editClause(clause) {
  const state = {term:clause.text};
  const wrap = node('div',undefined,'fields');
  field(wrap,'Clause text',state,'term',{type:'area',wide:true});
  openDialog(node('h2','Edit ' + clause.title),wrap,button('Apply edit',() => {
    model.edits ??= {};
    if (!state.term?.trim()) { message('Enter nonempty clause text.',true); return; }
    model.edits[clause.id] = state.term;
    $('#dialog').close(); edited(); compile();
  }, 'primary'),button('Restore generated terms',() => {
    delete model.edits?.[clause.id];
    $('#dialog').close(); edited(); compile();
  }));
}

function load(value) {
  model = value;
  model.observations ??= [];
  model.attachments ??= [];
  model.edits ??= {};
  compiledCase = null; result = null; vaultHead = null; vaultRecord = null;
  activeSection = 'setup'; activeView = 'document';
  modelChanged(); renderFacts(); renderResult(); exportsState();
}

function download(payload, name) {
  const blob = payload instanceof Blob ? payload : new Blob([JSON.stringify(payload,null,2) + '\n'],{type:'application/json'});
  const url = URL.createObjectURL(blob);
  const link = node('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url),3000);
}

function showCatalog() {
  if (!catalog) return;
  const table = node('table',undefined,'pack-table');
  const head = node('tr');
  for (const name of ['State pack','Template','Readiness']) head.append(node('th',name));
  table.append(head);
  for (const pack of catalog.packs.filter(p => p.jurisdiction !== 'US')) {
    for (const kind of Object.keys(pack.templates)) {
      const row = node('tr');
      for (const part of [pack.id,human(kind),'Unreviewed']) row.append(node('td',part));
      table.append(row);
    }
  }
  openDialog(node('h2','Source packs'),node('p','Federal issue-spotting baseline: us-2026.12.1.'),table);
}

function showVault() {
  if (!catalog?.vault) {
    openDialog(node('h2','Local vault'),node('p','Start the workspace with a vault path to enable encrypted history.'));
    return;
  }
  const local = {secret:'',replacement:'',revision:'',effective:'',changed_terms:''};
  const form = node('div',undefined,'fields');
  const tools = node('div',undefined,'dialog-tools');
  const acknowledgment = node('details',undefined,'acknowledgment');
  const amendmentFields = node('div',undefined,'fields');
  const receiptFields = node('section');
  receiptFields.id = 'receipt-fields';
  const report = node('p',vaultHead ? 'Loaded revision ' + vaultHead.slice(0,12) : 'Document ID ' + model.document_id);
  report.setAttribute('role','status');
  let packet = null;

  const secret = field(form,'Passphrase',local,'secret',{type:'password',wide:true});
  secret.autocomplete = 'off';
  const replacement = field(form,'Replacement passphrase',local,'replacement',{type:'password'});
  field(form,'Read revision ID (optional)',local,'revision',{max:64});
  const effective = field(amendmentFields,'Amendment effective date',local,'effective',{type:'date'});
  const summary = field(amendmentFields,'Amendment summary',local,'changed_terms',{type:'area',wide:true,max:500});
  const prepare = button('Prepare receipt packet',() => operate('prepare'));
  acknowledgment.append(node('summary','Amendments and acknowledgments'),
    node('p','For an amendment, enter the effective date and changed terms. Record consent after you have the external receipts.'),
    amendmentFields,prepare,receiptFields);

  function applyRecord(record) {
    vaultRecord = record;
    vaultHead = record?.id ?? null;
    const pending = record?.receipt_count === 0 ? record.amendment : null;
    local.effective = effective.value = pending?.effective ?? '';
    local.changed_terms = summary.value = pending?.changed_terms ?? '';
    if (record?.receipt_count) report.textContent = 'Revision ' + record.id + ' · '
      + record.receipt_count + ' recorded acknowledgments';
    packet = null;
    receiptFields.replaceChildren();
  }

  function amendmentInput() {
    if (!local.effective && !local.changed_terms) return null;
    if (!vaultHead || !local.effective || !local.changed_terms?.trim()) {
      throw new Error('Load the acknowledged base and enter the amendment date and summary.');
    }
    const pending = vaultRecord?.receipt_count === 0 ? vaultRecord.amendment : null;
    return {prior_revision:pending?.prior_revision ?? vaultHead, effective:local.effective,
      changed_terms:local.changed_terms.trim()};
  }

  function showReceiptPacket(response) {
    const entries = structuredClone(response.receipts);
    packet = {case:JSON.stringify(model), amendment:JSON.stringify(amendmentInput()),
      head:vaultHead, receipts:entries, method:null};
    const origin = node('div',undefined,'fields');
    field(origin,'Receipt origin',packet,'method',{wide:true,items:[
      ['external','External acknowledgment records'],['synthetic','Synthetic demonstration']]});
    const rows = entries.map((entry,index) => {
      const row = node('div',undefined,'repeat');
      const party = response.affected_parties[index];
      row.append(node('h3',party.name,'subhead'));
      field(row,'Receipt reference',entry,'reference',{name:'receipt-reference-' + party.id});
      field(row,'Recorded timestamp (ISO 8601 with offset)',entry,'recorded_at',
        {name:'receipt-time-' + party.id,max:40});
      return row;
    });
    receiptFields.replaceChildren(origin,...rows,
      button('Download receipt packet',() => download(response,'acknowledgment-packet.json')),
      button('Save acknowledgments',() => operate('acknowledge'),'primary'));
    report.textContent = 'Receipt packet prepared for ' + entries.length + ' parties.';
    if (response.redline) {
      const count = response.redline.changes.filter(change => change.state !== 'unchanged').length;
      receiptFields.prepend(node('p',count + ' clause changes against the acknowledged base are in the packet.'));
    }
  }

  async function operate(action) {
    if (action === 'delete' && (!vaultHead || !window.confirm('Delete the loaded document and all revisions from this vault?'))) return;
    const controls = $('#dialog-body').querySelectorAll('button');
    for (const control of controls) control.disabled = true;
    try {
      const body = {secret:local.secret};
      const route = action === 'acknowledge' ? 'save' : action;
      if (action === 'read' || action === 'delete') body.document_id = model.document_id;
      if (action === 'read') body.revision = local.revision || null;
      if (action === 'rotate') body.replacement = local.replacement;
      if (action === 'delete') body.expected = vaultHead;
      if (route === 'save' || action === 'prepare') {
        Object.assign(body,{case:model,expected:vaultHead,amendment:amendmentInput()});
      }
      if (action === 'acknowledge') {
        if (packet.case !== JSON.stringify(model) || packet.amendment !== JSON.stringify(body.amendment)
            || packet.head !== vaultHead) throw new Error('Prepare a fresh packet after changing the case or amendment.');
        if (!packet.method || packet.receipts.some(entry => !entry.reference || !entry.recorded_at)) {
          throw new Error('Choose a receipt origin and enter a reference and timestamp for every party.');
        }
        body.receipts = packet.receipts.map(entry => ({...entry,method:packet.method}));
      }
      const response = await api('vault/' + route,body);
      if (action === 'prepare') { showReceiptPacket(response); return; }
      if (action === 'read') { load(response.case); await compile(); }
      report.textContent = response.status ? human(response.status) : 'Revision ' + response.id;
      if (action === 'read' || route === 'save') applyRecord(response);
      if (action === 'delete') applyRecord(null);
    } catch (error) { report.textContent = error.message; }
    finally {
      local.secret = secret.value = '';
      local.replacement = replacement.value = '';
      for (const control of controls) control.disabled = false;
    }
  }

  for (const [text,action] of [['Create vault','create'],['Save current case','save'],['Read case','read'],
    ['Rotate passphrase','rotate'],['Delete document','delete']]) {
    tools.append(button(text,() => operate(action),action === 'delete' ? 'danger' : ''));
  }
  openDialog(node('h2','Local encrypted vault'),form,tools,acknowledgment,report);
  if (vaultRecord) applyRecord(vaultRecord);
  $('#dialog').addEventListener('close',() => {
    local.secret = secret.value = '';
    local.replacement = replacement.value = '';
  },{once:true});
}

$('#facts').addEventListener('submit',event => event.preventDefault());
for (const tab of document.querySelectorAll('[data-section]')) tab.onclick = () => { activeSection = tab.dataset.section; renderFacts(); };
for (const tab of document.querySelectorAll('[data-view]')) tab.onclick = () => { activeView = tab.dataset.view; renderResult(); };
$('#compile').onclick = compile;
$('#example').onclick = async () => { try { load(await api('example')); await compile(); } catch (error) { message(error.message,true); } };
$('#reset').onclick = () => { load(blank()); message('New agreement.'); };
$('#import').onclick = () => $('#file').click();
$('#file').onchange = async event => {
  const input = event.target, file = input.files[0];
  input.value = '';
  if (!file) return;
  try {
    if (file.size > 262144) throw new Error('Input exceeds 256 KiB.');
    const value = JSON.parse(await file.text());
    if (!value || !Object.hasOwn(labels,value.template)) throw new Error('Unknown template.');
    if (value.schema_version === 1 && Object.hasOwn(value,'as_of') && !Object.hasOwn(value,'effective')) {
      value.effective = value.as_of; delete value.as_of; value.schema_version = 2;
    }
    await api('compile',{case:value});
    load(value); await compile();
  } catch (error) { message(error.message,true); }
};
$('#save-facts').onclick = () => download(model,'case.json');
for (const control of document.querySelectorAll('[data-export]')) control.onclick = async () => {
  const kind = control.dataset.export;
  try { download(await api('export',{case:model,format:kind}),'draft.' + kind); } catch (error) { message(error.message,true); }
};
$('#propose').onclick = async () => {
  try {
    const proposals = await api('intake',{description:$('#description').value});
    const cards = proposals.map(proposal => {
      const card = node('div',undefined,'proposal'), label = node('div',proposal.field + ' = ' + proposal.value);
      label.append(node('small','“' + proposal.quote + '” · heuristic ' + Math.round(proposal.confidence * 100) + '%'));
      card.append(label,button('Confirm',() => {
        if (proposal.field === 'template') chooseTemplate(proposal.value);
        let target = model, key = proposal.field;
        if (key.startsWith('housing.')) {
          if (model.template !== 'roommate') { message('Select the roommate template before adding housing facts.',true); return; }
          key = key.split('.')[1];
          target = model.housing ??= {};
        }
        if (target[key] != null && target[key] !== proposal.value) {
          model.observations ??= [];
          model.observations.push({field:proposal.field,proposed:proposal.value,
            origin:proposal.quote.replaceAll(/\s+/g,' '),disposition:'open'});
        } else {
          target[key] = proposal.value;
          model.fact_origins ??= {};
          const {field: path, ...origin} = proposal;
          model.fact_origins[path] = origin;
        }
        card.remove(); modelChanged(); renderFacts(); edited();
      }));
      return card;
    });
    $('#proposals').replaceChildren(...(cards.length ? cards : [node('p','No structured facts found.')]));
  } catch (error) { message(error.message,true); }
};
$('#packs').onclick = showCatalog;
$('#vault').onclick = showVault;
try { catalog = await api('catalog'); load(await api('example')); await compile(); }
catch (error) { load(blank()); message(error.message,true); }
