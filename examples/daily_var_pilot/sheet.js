(() => {
  'use strict';
  const packet = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob('__PACKET__'), c => c.charCodeAt(0))));
  document.currentScript.remove();
  const payloadId = '__DIGEST__';
  const cases = [...packet.cases, packet.correction];
  const header = {
    format:'synthetic-solo-review-1', synthetic_only:true, version:packet.version,
    source_revision:packet.revision, packet_sha256:payloadId,
  };
  const key = 'synthetic-var-review/' + payloadId;
  const $ = id => document.getElementById(id);
  const main = $('main');
  $('revision').textContent = packet.revision.slice(0,7);

  // Text nodes only. In particular, a participant's text or restored backup never becomes markup.
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name,value] of Object.entries(attrs)) node.setAttribute(name,value);
    for (const child of children.flat()) {
      if (child !== null && child !== undefined && child !== false) node.append(child);
    }
    return node;
  }
  function box(cls,...children) { return el('div',{class:cls},...children); }
  function txt(value,cls='') { return el('span',{class:cls},value); }
  function para(value,cls='') { return el('p',{class:cls},value); }
  function bold(value) { return el('strong',{},value); }
  function small(value) { return el('small',{},value); }
  function head(n,value) { return el('h'+n,{},value); }
  function button(label,action,cls='link') {
    const b = el('button',{type:'button',class:cls},label);
    b.addEventListener('click',action);
    return b;
  }
  function details(label,...content) {
    return el('details',{},el('summary',{},label),...content);
  }
  function date(s,year=true) {
    return new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:year?'numeric':undefined}).format(new Date(s));
  }
  function time(iso) { return iso.slice(11,16); }
  function money(n) { return n==null?'Unavailable':'£'+n.toFixed(1)+'m'; }
  function human(value) {
    if (!value) return 'Unavailable';
    if (value==='OK') return value;
    if (value==='NOT_OUTLIER') return 'No outlier';
    if (value==='VOLATILITY_TRENDING') return 'Dispersion trending';
    if (value==='INVESTIGATE_VOLATILITY_CHANGE') return 'Check the change in VaR dispersion';
    if (value==='INVESTIGATE_LARGE_FIRST_ORDER') return 'Check the size of the VaR move';
    return value.slice(0,1)+value.slice(1).replaceAll('_',' ').toLowerCase();
  }
  function name(i) {
    if (i===0) return 'Warm-up';
    if (i===cases.length-1) return 'Follow-up';
    return 'Case '+i+' of 10';
  }

  const choices = ['Proceed','Proceed with caveat','Hold','Insufficient information'];
  const agreement = ['Agree','Partly agree','Disagree','Cannot assess'];
  const usefulness = ['Helpful','No practical difference','Mixed','Misleading','Cannot assess'];
  const limits = {reason:1500,action:900,role:120,feedback:1800,why:800};
  const options = {decision:choices,agreement,usefulness};
  function empty(stage) {
    const common = {decision:'',incomplete:false,why:''};
    return stage==='first'
      ? {...common,reason:'',action:'',role:''}
      : {...common,agreement:'',usefulness:'',feedback:''};
  }
  function start(item) {
    const {as_of,snapshot_id,published,controls_published,cutoff,review_at} = item.source;
    return {id:item.id,as_of,snapshot_id,published,controls_published,cutoff,review_at,
      stage:'first',run_id:null,first:empty('first'),final:null};
  }
  function fresh() { return {...header,records:[start(cases[0])]}; }
  const sameKeys = (a,b) => a!==null && typeof a==='object' && !Array.isArray(a)
    && Object.keys(a).length === Object.keys(b).length && Object.keys(b).every(k=>Object.hasOwn(a,k));
  function validCall(call,stage,locked) {
    if (!sameKeys(call,empty(stage)) || typeof call.incomplete!=='boolean') return false;
    for (const [k,v] of Object.entries(call)) {
      if (k==='incomplete') continue;
      if (typeof v!=='string') return false;
      if (k in options ? v!=='' && !options[k].includes(v) : v.length>limits[k]) return false;
      if (locked && (k==='why' ? call.incomplete : !call.incomplete) && !v.trim()) return false;
    }
    return call.incomplete || call.why==='';
  }
  // A backup may only contain a contiguous prefix of this exact exercise.
  function parseBackup(raw) {
    const p = JSON.parse(raw);
    const invalid = () => { throw new Error('Backup does not match this exercise.'); };
    if (!sameKeys(p,fresh()) || Object.keys(header).some(k=>p[k]!==header[k])) invalid();
    if (!Array.isArray(p.records) || !p.records.length || p.records.length>cases.length) invalid();
    p.records.forEach((r,i) => {
      const item = cases[i];
      const ref = start(item);
      if (!sameKeys(r,ref) || !['first','final','locked'].includes(r.stage)) invalid();
      if (i<p.records.length-1 && r.stage!=='locked') invalid();
      if (i===p.records.length-1 && r.stage==='locked' && i!==cases.length-1) invalid();
      for (const k of ['id','as_of','snapshot_id','published','controls_published','cutoff','review_at']) {
        if (r[k]!==ref[k]) invalid();
      }
      const first = r.stage==='first';
      if (r.run_id !== (first?null:item.run.run_id)) invalid();
      if (!validCall(r.first,'first',!first)) invalid();
      if (first ? r.final!==null : !validCall(r.final,'final',r.stage==='locked')) invalid();
    });
    return p;
  }

  let state=fresh(), saved=null, writable=true, pending=false;
  const current = () => state.records.at(-1);
  const finished = () => current().stage==='locked';
  const blank = () => state.records.length===1 && current().stage==='first' && !Object.values(current().first).some(Boolean);
  const incomplete = r => r.first.incomplete || !!r.final?.incomplete;
  function message(text) {
    $('notice').textContent=text;
    $('notice').hidden=!text;
  }
  function memoryOnly(why) {
    writable=false;
    $('saveState').textContent='Session only';
    $('warning').hidden=false;
    $('warning').textContent=why+' Your changes in this tab are in memory only. Export JSON before leaving and check the download.';
  }
  function persist() {
    pending=true;
    if (!writable) return;
    try {
      if (localStorage.getItem(key)!==saved) {
        memoryOnly('A different review is saved in another tab. Auto-save has stopped to protect it.');
        return;
      }
      const value=JSON.stringify(state);
      localStorage.setItem(key,value);
      saved=value;
      pending=false;
      $('saveState').textContent='Saved in browser';
    } catch {
      memoryOnly('Browser storage is unavailable.');
    }
  }
  try {
    saved=localStorage.getItem(key);
    if (saved!==null) {
      try {state=parseBackup(saved);}
      catch {memoryOnly('The stored review could not be opened. It will stay untouched.');}
    }
    if (writable) persist();
  } catch {memoryOnly('Browser storage is unavailable.');}
  window.addEventListener('storage',ev=>{
    if (writable && (ev.key===key || ev.key===null) && ev.newValue!==saved)
      memoryOnly('Another tab changed the saved review. Auto-save has stopped to protect both copies.');
  });
  window.addEventListener('beforeunload',ev=>{
    if (pending && !blank()) {ev.preventDefault();ev.returnValue=true;}
  });
  function download() {
    const file = new Blob([JSON.stringify(state,null,2)+'\n'],{type:'application/json'});
    const url = URL.createObjectURL(file);
    const a = el('a',{href:url,download:'synthetic-review-'+current().id+'-'+current().stage+'.json'});
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    message('Export requested. Check your Downloads folder before closing. Keep the JSON private.');
    if (!writable) $('saveState').textContent='Session only';
  }
  $('backup').addEventListener('click',download);
  $('restore').addEventListener('click',()=>{
    if (!blank()) {
      message('This review already contains work. To restore a backup, open the worksheet in a fresh browser profile.');
      return;
    }
    $('load').click();
  });
  $('load').addEventListener('change',async ev=>{
    const [file]=ev.target.files;
    ev.target.value='';
    if (!file) return;
    try {
      if (file.size>1024*1024 || !file.name.toLowerCase().endsWith('.json')) throw new Error('Unsupported file.');
      const loaded=parseBackup(await file.text());
      if (!blank()) throw new Error('Review started.');
      state=loaded;
      persist();
      openCurrent();
      message('Restored a backup of this synthetic exercise.');
    } catch {
      message('Could not restore this file. Choose a valid JSON export from this worksheet on a blank review. No records were replaced.');
    }
  });
  $('help').addEventListener('click',()=>$('guide').showModal());
  $('closeGuide').addEventListener('click',()=>$('guide').close());
  $('log').addEventListener('click',showLog);

  // Draw the raw dated observations. Axis geometry and display rounding are the only transformations.
  function svg(tag,attrs,label=null) {
    const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for (const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
    if (label!==null) n.textContent=label;
    return n;
  }
  function chart(history) {
    const values=history.map(pt=>pt.value).filter(v=>v!==null);
    const high=values.length?Math.ceil(Math.max(...values)):1;
    const low=values.length?Math.floor(Math.min(...values)):0;
    const range=high===low?1:high-low;
    const left=49,right=511,top=14,bottom=141;
    const x=i=>left+(right-left)*i/(history.length-1);
    const y=v=>bottom-(bottom-top)*(v-low)/range;
    const plot=svg('svg',{viewBox:'0 0 520 152',role:'img',
      'aria-label':'Reported VaR in GBP millions across 60 business dates. See the history table for dated values and quality.'});
    for (const level of [low,low+range/2,low+range]) {
      plot.append(svg('line',{x1:left,x2:right,y1:y(level),y2:y(level),stroke:'#d4e0e8','stroke-dasharray':'3 3'}));
      plot.append(svg('text',{x:left-9,y:y(level)+5,fill:'#4c6174','text-anchor':'end'},level.toFixed(1)));
    }
    // Avoid drawing across an absent date.
    let path='';
    function endSegment(last) {
      if (!path) return;
      const first=path.match(/^M([^,]+),/)[1];
      plot.append(svg('path',{d:path+' L'+x(last)+','+bottom+' L'+first+','+bottom+' Z',fill:'#eaf3ff'}));
      plot.append(svg('path',{d:path,stroke:'#1651a6','stroke-linejoin':'round',fill:'none','stroke-width':2.4,'vector-effect':'non-scaling-stroke'}));
      path='';
    }
    history.forEach((pt,i)=>{
      if (pt.value===null) {endSegment(i-1);return;}
      path+=(path?' L':'M')+x(i)+','+y(pt.value);
    });
    endSegment(history.length-1);
    history.forEach((pt,i)=>{
      const missing=pt.value===null, flagged=pt.status!=='OK', last=i===history.length-1;
      if (missing) plot.append(svg('line',{x1:x(i),x2:x(i),y1:top,y2:bottom,stroke:'#884609','stroke-width':2,'stroke-dasharray':'4 3'}));
      const visible=flagged||last||history[i+1]?.value===null||history[i-1]?.value===null;
      const dot=svg('circle',{cx:x(i),cy:missing?bottom:y(pt.value),r:visible?5.6:4.1,stroke:visible?'#fff':'none','stroke-width':2,
        fill:flagged?'#a2520d':visible?'#1651a6':'transparent'});
      dot.append(svg('title',{},date(pt.date)+' · '+money(pt.value)+' · '+pt.status));
      plot.append(dot);
    });
    return el('figure',{class:'plot'},plot,el('figcaption',{},txt(date(history[0].date,false)),txt('60 business dates'),txt(date(history.at(-1).date,false))));
  }

  const checkNames={FRESHNESS:'Freshness',COMPLETENESS:'Completeness',LINEAGE:'Lineage',
    RECONCILIATION:'Reconciliation',PUBLICATION_READINESS:'Publication readiness'};
  const tones={PASS:'good',OK:'good',FAIL:'bad',MISSING:'bad',WARN:'caution',DEGRADED:'caution',UNKNOWN:'caution'};
  function indicator(value) { return txt(human(value),'flag '+(tones[value]||'')); }
  function level(point,label) {
    return box('level',small(label+' · '+date(point.date,false)),
      box('money',txt(money(point.value),'amount'),indicator(point.status)));
  }
  function pointTable(history) {
    const header=el('thead',{},el('tr',{},['Close','£m','Status','Release'].map((label,i)=>
      el('th',{scope:'col',class:i===1?'numeric':''},label))));
    const rows=history.slice().reverse().map(row=>el('tr',{},
      el('th',{scope:'row'},date(row.date)),el('td',{class:'numeric'},row.value===null?'Missing':row.value.toFixed(1)),
      el('td',{},indicator(row.status)),el('td',{},row.snapshot_id??'Unavailable')));
    return details('View 60 dated observations',
      box('tableScroll',el('table',{'aria-label':'Reported values, most recent first'},header,el('tbody',{},rows))));
  }
  function evidence(row) {
    const reasons=[...row.reason_codes];
    if (row.is_row_degraded) reasons.push('Row flagged degraded');
    reasons.push(...row.evidence_refs.map(r=>r.evidence_id));
    return reasons.join(' · ');
  }
  function checksTable(source) {
    const rows=packet.check_order.map(k=>{
      const row=source.checks.find(v=>v.check_type===k);
      const info=row?evidence(row):'No source row';
      return el('tr',{},el('th',{scope:'row'},checkNames[k],info?small(info):null),
        el('td',{},indicator(row?.check_state??'MISSING')));
    });
    return el('table',{class:'checks','aria-label':'Five expected source control checks'},el('tbody',{},rows));
  }
  function note(n) {
    return el('article',{class:'note'},
      box('split',bold(n.source),small(n.id+' · '+date(n.time,false)+' '+time(n.time)+' UTC')),para(n.text));
  }
  function sourcePanel(source) {
    const h=source.history;
    const exceptions=h.filter(pt=>pt.status!=='OK');
    return el('section',{class:'source','aria-label':'Source evidence'},
      box('sectionTitle',head(2,'Reported VaR'),small('GBP millions · Positive loss amounts')),
      box('figure',box('levels',level(h.at(-1),'Close'),level(h.at(-2),'Prior')),chart(h)),
      exceptions.length?para(exceptions.map(r=>date(r.date)+' · '+human(r.status)).join(' / '),'qualityNote'):null,
      pointTable(h),
      box('sourceGrid',
        el('section',{},head(3,'Source controls'),
          small('Extract issued '+time(source.controls_published)+' UTC'),checksTable(source)),
        el('section',{},head(3,'Morning file'),small('Additional notes outside v2'),source.notes.map(note))),
      details('View source records',el('pre',{tabindex:'0'},JSON.stringify(source,null,2))));
  }

  // Labels present the saved values. The worksheet does not derive a gate, movement or next action.
  const instructions={
    RESOLVE_CONTROLS:'Ask the controls owner to resolve the checks and provide evidence.',
    VALIDATE_CURRENT:'Ask the owner to verify or replace the current value.',
    VALIDATE_COMPARISON:'Ask the owner to verify or restore the prior value.',
    REVIEW_CONTROL_CAVEATS:'Review the control warnings and the evidence behind them.',
    REVIEW_HISTORY:'Check whether enough reliable history is available.',
    REQUEST_ATTRIBUTION:'Request position and scenario attribution from the desk before closure.',
    REVIEW_MOVE:'Review whether the move, dispersion and caveats warrant investigation.',
  };
  const handoffs={
    READY_FOR_HANDOFF:['Ready for human review','good'],
    HOLD_BLOCKING_TRUST:['Hold for a blocking control','bad'],
    HOLD_UNRESOLVED_TRUST:['Hold for unresolved trust','bad'],
    PROCEED_WITH_CAVEAT:['Proceed with caveat','caution'],
  };
  const signedGBP=new Intl.NumberFormat('en-GB',{style:'currency',currency:'GBP',signDisplay:'exceptZero',
    minimumFractionDigits:1,maximumFractionDigits:1});
  const signedPct=new Intl.NumberFormat('en-GB',{style:'percent',signDisplay:'exceptZero',minimumFractionDigits:2,maximumFractionDigits:2});
  function entry(label,value) {
    return el('div',{class:'entry'},el('dt',{},label),el('dd',{},value));
  }
  function metric(label,value) { return box('metric',el('dt',{},label),el('dd',{},value)); }
  function warnings(t) {
    const a=t.assessment;
    const items=[];
    const add=(name,values)=>{if (values?.length) items.push(el('li',{},bold(name+' '),values.join(' · ')));};
    add('Blocking',a.blocking_reason_codes);
    add('Caution',a.cautionary_reason_codes);
    for (const row of a.check_results) {
      if (row.reason_codes.length || row.evidence_refs.length || row.check_state!=='PASS') {
        items.push(el('li',{},bold(checkNames[row.check_type]+' · '+human(row.check_state)+' '),evidence(row)));
      }
    }
    add('Profile',t.profile.status_reasons);
    add('History',t.history.status_reasons);
    add('Quant',t.quant_interpretation?.caveats);
    add('Time series',t.time_series_assessment?.caveat_codes);
    return items.length?el('ul',{class:'reasons'},items):para('No control or analytical caveats recorded.','muted');
  }
  function readings(t) {
    const q=t.quant_interpretation, s=t.time_series_assessment;
    const missing='No interpretation returned.';
    return box('drivers',
      box('',head(3,'Quant'),
        q?para(human(q.significance)+' significance · '+human(q.change_kind)):para(missing),
        q?para(human(q.confidence)+' confidence in the classification','muted'):null,
        q?.investigation_hints.length?para('Prompts · '+q.investigation_hints.map(human).join(', '),'muted'):null),
      box('',head(3,'Time series'),
        s?para(human(s.trend_assessment)+' · '+human(s.outlier_flag)):para(missing),
        s?para('Z score '+(s.current_z_score===null?'unavailable':s.current_z_score.toFixed(2)),'muted'):null,
        s?para(human(s.volatility_regime)+' dispersion of reported VaR levels · '+human(s.volatility_direction)+' · '+human(s.regime_change_signal),'muted'):null,
        s?para(human(s.confidence)+' confidence in the classification','muted'):null));
  }
  function v2Result(run) {
    const t=run.targets[0], p=t.profile, a=t.assessment;
    const [label,colour]=handoffs[t.handoff_status]??[human(t.handoff_status),''];
    return el('section',{class:'analysis','aria-label':'Saved v2 findings'},
      box('sectionTitle',head(2,'v2 result'),small('Recorded on '+run.snapshot_id)),
      box('hero '+colour,bold(label),para(instructions[t.next_action]??human(t.next_action))),
      el('dl',{class:'results'},
        metric('Signed move',p.delta_abs===null?'Unavailable':signedGBP.format(p.delta_abs)+'m'),
        metric('Change',p.delta_pct===null?'Unavailable':signedPct.format(p.delta_pct)),
        metric('Driver',human(t.driver_status)),
        metric('Control trust',human(a.trust_state)),
        metric('Assessment status',human(a.assessment_status)),
        metric('Comparison',human(t.quality))),
      warnings(t),
      readings(t),
      para('Review only. A classification does not establish the cause of a move or approve it.','muted'),
      details('View profile and decision codes',
        el('dl',{},
          entry('Profile · history used',human(p.status)+' · '+p.history_points_used+' observations'),
          entry('Mean · sample standard deviation',money(p.rolling_mean)+' · '+money(p.rolling_std)),
          entry('Control handoff',t.control_handoff.handoff_status),
          entry('Final handoff',t.handoff_status),entry('Next action',t.next_action),
          entry('Run',run.run_id),run.supersedes_run_id?entry('Supersedes',run.supersedes_run_id):null)),
      details('View complete v2 JSON',
        para('The generated_at field comes from the fixture. Use the source release time for this review.','muted'),
        el('pre',{tabindex:'0'},JSON.stringify(run,null,2))));
  }

  function choicesGroup(value) {
    const group=el('fieldset',{class:'choice'},el('legend',{class:'sr'},'Your decision'));
    const radios=choices.map((option,i)=>{
      const input=el('input',{type:'radio',name:'decision',value:option,id:'decision'+i});
      input.checked=value===option;
      return el('label',{},input,option);
    });
    group.append(box('radioGrid',radios));
    return group;
  }
  function field(call,k,title,help='',rows=1) {
    const attrs={name:k,id:k,maxlength:limits[k],autocomplete:'off',spellcheck:'false',autocorrect:'off'};
    let control;
    if (k in options) {
      control=el('select',{id:k,name:k},el('option',{value:''},'Choose…'),
        options[k].map(v=>el('option',{value:v},v)));
    } else {
      control=rows===1?el('input',{...attrs,type:'text'}):el('textarea',{...attrs,rows});
    }
    control.value=call[k];
    return el('label',{class:'field',for:k},title,help?small(help):null,control);
  }
  function locked(call,title) {
    const block=el('section',{class:'locked'},head(3,title+' · Locked'));
    if (call.incomplete) block.append(para('Incomplete','caution'),para(call.why));
    block.append(para(call.decision||'No decision recorded','call'));
    const labels={reason:'Movement and evidence',action:'Next action',role:'Responsible role',
      agreement:'Agreement with v2',usefulness:'Usefulness',feedback:'Feedback and final action'};
    const values=Object.keys(labels).filter(k=>call[k]).map(k=>entry(labels[k],call[k]));
    if (values.length) block.append(el('dl',{},values));
    return block;
  }
  function decisionForm(record) {
    const first=record.stage==='first';
    const call=record[record.stage];
    const form=el('form',{autocomplete:'off',novalidate:''},choicesGroup(call.decision));
    if (first) {
      form.append(field(call,'reason','Movement and evidence','What moved? Cite a figure, check or note that supports your call.',3),
        field(call,'action','Next action','What would you ask for or do next?',2),
        field(call,'role','Responsible role','Use a role only. Leave out names.'));
    } else {
      form.append(field(call,'agreement','Do you agree with v2?'),
        field(call,'usefulness','How useful was v2?'),
        field(call,'feedback','Your challenge and final action','What helped or was missed? State your final action and owner, or confirm they stand.',4));
    }
    const tick=el('input',{type:'checkbox',name:'incomplete',id:'incomplete'});
    tick.checked=call.incomplete;
    const reason=field(call,'why','Why is this stage incomplete?','The partial entry will be retained.',2);
    reason.hidden=!call.incomplete;
    const submit=first?'Lock & reveal v2':record.id==='D10R'?'Finish review':'Save & continue';
    const alert=para('','warning');
    alert.setAttribute('role','alert');
    alert.hidden=true;
    form.append(el('label',{class:'tick'},tick,'Record as incomplete'),reason,alert,
      el('button',{type:'submit',class:'primary'},submit),
      para(first?'Revealing v2 locks your first call.':'This locks your final call.','after'));
    const fields=first?['reason','action','role']:['agreement','usefulness','feedback'];
    const explain={
      reason:'Record the movement and the evidence you used.',
      action:'Give your next action.',
      role:'Give the accountable role.',
      agreement:'Choose an answer about agreement.',
      usefulness:'Choose an answer about usefulness.',
      feedback:'Record your assessment and final action.',
      why:'Explain why this stage is incomplete.',
    };
    function update() {
      const data=new FormData(form);
      call.decision=data.get('decision')||'';
      for (const k of fields) call[k]=data.get(k);
      call.incomplete=tick.checked;
      call.why=call.incomplete?data.get('why'):'';
      reason.hidden=!call.incomplete;
      alert.hidden=true;
      message('');
      persist();
    }
    form.addEventListener('input',event=>{
      if (event.target===tick && !tick.checked && call.why &&
        !window.confirm('Remove the explanation for the incomplete entry and return to a full call?')) {
        tick.checked=true;
      }
      if (!tick.checked) form.elements.why.value='';
      update();
    });
    form.addEventListener('keydown',event=>{
      if (event.key==='Enter' && event.target.type==='text') event.preventDefault();
    });
    form.addEventListener('submit',event=>{
      event.preventDefault();
      if (record!==current() || record.stage==='locked') return;
      update();
      function invalid(message,control) {
        alert.textContent=message;
        alert.hidden=false;
        control.focus();
      }
      if (!call.incomplete && !call.decision) {
        invalid('Choose a decision or mark this stage incomplete.',form.elements.decision[0]);
        return;
      }
      for (const k of call.incomplete?['why']:fields) {
        if (!call[k].trim()) {invalid(explain[k],form.elements[k]);return;}
      }
      if (first) {
        record.stage='final';
        record.run_id=cases[state.records.length-1].run.run_id;
        record.final=empty('final');
      } else {
        record.stage='locked';
        if (state.records.length<cases.length) state.records.push(start(cases[state.records.length]));
      }
      persist();
      openCurrent();
    });
    return form;
  }
  function pane(r) {
    const content=el('section',{class:'pane','aria-label':'Your review'});
    if (r.stage==='locked') {
      content.append(locked(r.first,'First call'),locked(r.final,'Final call'),
        button('Back to review log',showLog,'primary'));
    } else {
      const first=r.stage==='first';
      if (!first) content.append(locked(r.first,'First call'));
      content.append(head(2,first?'Your first call':'Your final call'),
        para(first?'Can the morning meeting use this movement? Lock your call to compare it with v2.':
          'Make your own decision after reading the result. Disagreement is useful.','muted'),decisionForm(r));
    }
    return content;
  }

  function countable() { return state.records.slice(1,11).filter(r=>r.stage==='locked'); }
  function progress(i) {
    const reached=countable();
    const track=box('track');
    track.setAttribute('aria-hidden','true');
    for (let j=1;j<=10;j++) {
      const r=state.records[j];
      track.append(el('i',{class:r?.stage==='locked'?(incomplete(r)?'partial':'done'):j===i?'now':''}));
    }
    $('progress').replaceChildren(bold(i<0?'Review log':name(i)),track,small(reached.length+' of 10 recorded'));
  }
  function resetView() {
    window.scrollTo(0,0);
    main.focus({preventScroll:true});
  }
  function openCurrent() {
    if (finished()) showLog();
    else openCase(state.records.length-1);
  }
  function openCase(i) {
    if (i<0 || i>=state.records.length) return;
    const item=cases[i], r=state.records[i], s=item.source;
    const followup=item.id==='D10R';
    const identity=box('',box('identity',head(1,s.node.node_name),txt('1-day 99% VaR')),
      para('Rates desk '+s.node.node_id+' · Entity '+s.node.legal_entity_id+' · '+s.snapshot_id,'meta'));
    const title=box('caseHead',identity,box('clock',
      bold(date(s.review_at)+' · '+time(s.review_at)+' UTC '+(followup?'follow-up':'cutoff')),
      small('Close '+date(s.as_of)+' · Published '+time(s.published)+' UTC')));
    const evidence=box('evidence');
    if (r.stage!=='first') evidence.append(v2Result(item.run));
    evidence.append(sourcePanel(s));
    const workspace=box('workspace',evidence,pane(r));
    main.replaceChildren(title);
    if (r.stage==='locked') {
      main.append(box('split reissue',bold('Read-only record'),button('Back to review log',showLog)));
    }
    if (followup) {
      const earlier=cases[i-1].source;
      main.append(box('reissue',bold('Later release · Outside the ten review dates'),
        para('At the '+time(s.cutoff)+' UTC cutoff, '+earlier.snapshot_id+' showed '+money(earlier.history.at(-1).value)+
          '. The first review stays locked. Consider this new release separately.')));
    }
    main.append(workspace);
    progress(i);
    message('');
    resetView();
  }
  function showLog() {
    const done=finished();
    const title=done?'Exercise complete':'Review log';
    const page=box('log',box('split',head(1,title),
      done?button('Export JSON',download,'primary'):button('Return to current case',openCurrent,'primary')));
    const counted=countable();
    const complete=counted.filter(r=>!incomplete(r));
    const challenges=complete.filter(r=>['Partly agree','Disagree'].includes(r.final.agreement));
    const changes=complete.filter(r=>r.first.decision!==r.final.decision);
    const useful=complete.filter(r=>r.final.usefulness==='Helpful');
    page.append(para('The totals include only the ten original review dates.','muted'),
      box('counts',bold(complete.length+' of 10 complete'),txt(' · '+(counted.length-complete.length)+' incomplete · '+(10-counted.length)+' unfinished'),
        complete.length?para('Across complete reviews, '+useful.length+' marked helpful, '+changes.length+' changed calls and '+challenges.length+' partial or full disagreements.'):null));
    if (done) {
      page.append(para('Keep a local JSON copy, then open DEBRIEF.md in the exercise folder. Compare your reasoning and disagreements with the discussion prompts. A change in judgement alone does not establish improvement.'));
    }
    for (const [i,r] of state.records.entries()) {
      if (i===0) page.append(head(2,'Practice'));
      if (i===1) page.append(head(2,'Review dates'));
      if (i===cases.length-1) page.append(head(2,'Later evidence'));
      const fixed=r.stage==='locked';
      const status=fixed?(incomplete(r)?'Incomplete':'Complete'):r.stage==='first'?'First call in progress':'Final call in progress';
      const row=box('logRow',box('row',
        button(name(i)+' · '+date(r.as_of),()=>openCase(i)),small(status),small(r.snapshot_id)));
      if (r.stage!=='first') {
        row.append(para('First call · '+(r.first.decision||'No decision')+(r.first.incomplete?' (incomplete)':'')));
      }
      if (fixed) {
        row.append(para('Final call · '+(r.final.decision||'No decision')+(r.final.incomplete?' (incomplete)':'')+
          ' · '+(r.final.agreement||'Agreement unrecorded')+' · '+(r.final.usefulness||'Usefulness unrecorded')));
        if (r.final.feedback) row.append(para(r.final.feedback));
        for (const c of [r.first,r.final]) if (c.incomplete) row.append(para('Incomplete · '+c.why,'caution'));
      }
      page.append(row);
    }
    if (!done && state.records.length>4) page.append(button('Return to current case',openCurrent));
    main.replaceChildren(page);
    progress(-1);
    message('');
    resetView();
  }
  openCurrent();
})();
