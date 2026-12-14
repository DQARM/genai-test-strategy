(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const {data:d, advice, labels} = JSON.parse($('payload').textContent);
  const m = d.model, rules = new Map(m.transitions.map(r => [r.id, r]));
  const key = (...args) => JSON.stringify(args);
  const transitions = new Map(d.groups.transitions.map(t => {
    const r = rules.get(t.rule);
    return [key(t.context, r.from, r.event), t];
  }));
  const excluded = new Map(d.excluded.map(x => [key(x.context, x.state, x.event), x]));
  const reachable = new Set(d.groups.states.map(t => key(t.context, t.state)));
  const kinds = {normal:'操作', reject:'拒絕', failure:'失效', recovery:'復原'};
  const changes = {OPEN:'兩案皆缺', LOST:'流失', RETAINED:'保留', GAINED:'新增'};
  const cases = {original:new Map(Object.entries(d.cases.original)), proposed:new Map(Object.entries(d.cases.proposed))};
  let stage = 'proposed', page = 0, totalPages = 1;
  const size = 30;
  function elem(tag, text, cls) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function button(text, fn, cls='light') {
    const b = elem('button', text, cls);
    b.onclick = fn;
    return b;
  }
  function options(node, pairs) {
    node.textContent = '';
    for (const [v,n] of pairs) node.add(new Option(n, v));
  }
  function details(node, name, value) {
    const box = elem('details');
    box.append(elem('summary', name), elem('pre', JSON.stringify(value, null, 2)));
    node.append(box);
  }
  function jump(node) { node.scrollIntoView({block:'start'}); }
  const ratio = v => v.denominator ? v.numerator + '/' + v.denominator : '0/0';
  const path = t => t.path == null ? 'UNKNOWN' : [m.initial, ...t.path.map(k => rules.get(k).event)].join(' → ');
  const status = e => e.complete ? '完整' : e.hit ? '核對不足' : '未選到';
  const rowClass = t => t[stage].complete ? 'good' : t[stage].hit ? 'warn' : 'loss';
  function showCase(id, start=0, end=start, scroll=false) {
    const dest = $('trail'), trace = cases[stage].get(id);
    $('case').value = id || '';
    dest.textContent = $('recovery').textContent = '';
    $('caption').textContent = trace ? trace.context + ' · ' + (trace.complete ? '檢查完整' : '需補驗') : '沒有案例 · UNKNOWN';
    if (!trace) return;
    function checkpoint(i, heading, problems, raw) {
      const item = elem('li');
      item.dataset.step = i;
      if (problems.length) item.classList.add('bad');
      if (i >= start && i <= end) item.classList.add('focus');
      item.append(elem('strong', '#' + i + '　' + heading));
      for (const text of problems) item.append(elem('p', text));
      details(item, '核對輸入、判準與來源', raw);
      dest.append(item);
    }
    checkpoint(0, '初態 · ' + m.initial, trace.initial_issues.map(c => advice[c]),
      {setup:trace.setup, expected:{source:m.state_source, value:m.initial}});
    for (const s of trace.steps) {
      const issues = [];
      if (s.reason) issues.push(advice[s.reason]);
      for (const code of s.time_issues || []) issues.push('復原計時 · ' + advice[code]);
      if (s.entry === false) issues.push('前序檢查不足，無法確認進入此步的條件');
      for (const [field, codes] of Object.entries(s.issues || {})) {
        issues.push(field + ' · ' + codes.map(c => advice[c]).join('、'));
      }
      const label = [s.state || 'UNKNOWN', s.event, s.to || 'UNKNOWN'].join(' → ');
      checkpoint(s.step, label + '　' + (s.complete ? '完整' : '待查'), issues,
        {rule:rules.get(s.rule), planned:s.checks, recovery_time:s.recovery_time, issues:s.issues || s.reason});
    }
    for (const r of trace.recoveries) {
      $('recovery').append(elem('p', r.rule + ' #' + r.start + (r.end ? ' → #' + r.end : '') +
        '　' + advice[r.status], r.status === 'CHECKED' ? 'trace' : 'notice'));
    }
    if (scroll) jump(start > 1 ? dest.children[start] : $('walk'));
  }
  function refs(node, t) {
    if (!t[stage].refs.length) {
      node.append(elem('p', '這份設計中沒有對應步驟。請依參考路徑補案，規格未定時先釐清。'));
      return;
    }
    const list = t[stage].refs;
    let offset = 0;
    const more = button('再列 20 個步驟', add);
    function add() {
      more.remove();
      for (const r of list.slice(offset, offset+20)) {
        node.append(button(r.case + ' #' + r.start + (r.end > r.start ? '–' + r.end : '') +
          (r.complete ? ' 完整' : ' 待查'), () => showCase(r.case,r.start,r.end,true), 'ref'));
      }
      offset += 20;
      if (offset < list.length) node.append(more);
    }
    add();
  }
  function inspect(t, node) {
    const r = rules.get(t.rule);
    node.textContent = '';
    node.hidden = false;
    node.append(elem('h3', t.id + '　' + t.context + '　' + status(t[stage]) +
      ' · 完整檢查' + changes[t.check_change] + ' · 選案' + changes[t.input_change]));
    node.append(elem('p', '從初態出發　' + path(t)));
    if (r) {
      node.append(elem('p', r.id + ' · ' + kinds[r.kind] + ' · ' + r.basis));
      if (r.impact) node.append(elem('p', '可能影響　' + r.impact));
      if (r.restore && r.restore.clock) node.append(elem('p','從失效起算　' + r.restore.by_ms + ' ms 內，時鐘 ' + r.restore.clock));
      if (r.restore) node.append(elem('p', '復原條件　' + r.restore.within + ' 步內到達 ' + r.restore.via));
    }
    refs(node,t);
    details(node, '查看模型與兩案定位', {target:t, rules:(t.rules || (r ? [r.id] : [])).map(k => rules.get(k))});
  }
  function grid() {
    const c = $('context').value, table = $('grid');
    table.textContent = '';
    const head = elem('tr');
    for (const title of ['初態 / 事件', ...m.events]) head.append(elem('th',title));
    table.append(head);
    for (const state of m.states) {
      const tr = elem('tr');
      tr.append(elem('th',state));
      for (const ev of m.events) {
        const id = key(c,state,ev), t = transitions.get(id), omit = excluded.get(id);
        const td = elem('td'), r = t && rules.get(t.rule);
        if (t) {
          const text = kinds[r.kind] + ' → ' + r.to + '\n' + status(t[stage]) + ' · ' + changes[t.check_change];
          const b = button(text, () => { inspect(t, $('inspect')); jump($('inspect')); }, rowClass(t));
          b.dataset.rule = r.id;
          td.append(b);
        } else {
          const reason = omit ? '已排除' : reachable.has(key(c,state)) ? '規格未定' : '不可達';
          const b = button(reason, () => {
            $('inspect').textContent = state + ' × ' + ev + '　' + (omit ? omit.rule + ' · ' + omit.basis :
              advice[reason === '不可達' ? 'UNREACHABLE' : 'NO_RULE']);
            jump($('inspect'));
          }, omit ? 'excluded' : 'blank');
          b.dataset.reason = reason;
          td.append(b);
        }
        tr.append(td);
      }
      table.append(tr);
    }
    $('inspect').textContent = '請選擇矩陣中的狀態與事件組合。';
  }
  function cards() {
    const totals = d.totals[stage];
    $('cards').textContent = '';
    for (const [group,label] of Object.entries(labels)) {
      const {hit,complete} = totals[group];
      const b = button(label, () => choose(group), 'card');
      b.dataset.group = group;
      const bar = elem('div',undefined,'bar'), fill = elem('span');
      fill.style.width = (complete.percent || 0) + '%';
      bar.append(fill);
      b.append(elem('strong', ratio(complete)), bar, elem('small',
        (complete.percent === null ? 'UNKNOWN' : complete.percent + '%') + ' · 選到 ' + ratio(hit)));
      $('cards').append(b);
    }
    $('gaps').textContent = '規格缺口 ' + d.spec_gaps.length;
    $('aliases').textContent = '同回覆異狀態 ' + d.aliases.length;
    $('weak').textContent = '待補案例 ' + totals.weak.length + ' / ' + totals.cases;
  }

  function listing() {
    const view = $('view').value, query = $('search').value.trim().toLowerCase();
    const mode = $('filter').value, table = $('list'), target = d.groups[view];
    const extra = {gaps:d.spec_gaps, aliases:d.aliases, weak:d.totals[stage].weak.map(id => ({id}))};
    $('filter').disabled = !target;
    $('selected').hidden = true;
    document.querySelectorAll('#cards button').forEach(b =>
      b.setAttribute('aria-pressed', String(b.dataset.group === view)));
    const rows = (target || extra[view]).filter(t => {
      if (target && mode === 'missing' && t[stage].complete) return false;
      if (target && mode === 'weak' && (!t[stage].hit || t[stage].complete)) return false;
      if (target && ['OPEN','LOST','RETAINED','GAINED'].includes(mode) && t.check_change !== mode) return false;
      if (!query) return true;
      const route = (t.path || []).map(k => rules.get(k));
      return JSON.stringify([t,route]).toLowerCase().includes(query);
    });
    totalPages = Math.max(1,Math.ceil(rows.length/size));
    page = Math.min(page,totalPages-1);
    table.textContent = '';
    const head = elem('tr');
    for (const text of target ? ['定位','目標','參考路徑','目前設計','完整檢查變化'] : ['查看','條件','問題或線索']) {
      head.append(elem('th',text));
    }
    table.append(head);
    for (const t of rows.slice(page*size,page*size+size)) {
      const tr = elem('tr'), td = elem('td');
      tr.append(td);
      if (target) {
        td.append(button(t.id, () => { inspect(t,$('selected')); jump($('selected')); }));
        const subject = t.rules ? t.rules.join(' → ') : t.rule || t.state;
        tr.dataset.loss = t.check_change === 'LOST';
        tr.append(elem('td',t.context + ' · ' + subject + (t.signal ? ' / ' + t.signal : '')),
          elem('td',path(t)),elem('td',status(t[stage]),t[stage].complete?'hit':'gap'),
          elem('td',changes[t.check_change]));
      } else if (view === 'weak') {
        const record = cases[stage].get(t.id);
        td.append(button(t.id, () => showCase(t.id,0,0,true)));
        tr.append(elem('td',record.context),elem('td',record.steps.map(s => s.event).join(' → ')));
      } else {
        const title = view === 'gaps' ? [t.state,t.event,t.rule,t.signal].filter(Boolean).join(' · ') :
          t.signal + ' = ' + JSON.stringify(t.value) + '　' + t.states.join(' / ');
        const reason = view === 'gaps' ? advice[t.kind] : '相同回覆不足以區分狀態，請核對各步實際效果';
        td.append(button('依據', () => {
          const sel = $('selected');
          sel.hidden = false;
          sel.textContent = reason;
          sel.append(elem('pre',JSON.stringify({item:t,rules:(t.rules || [t.rule]).map(k =>
            rules.get(k)).filter(Boolean)},null,2)));
          jump(sel);
        }));
        tr.append(elem('td',t.context + ' · ' + title),elem('td',reason));
      }
      table.append(tr);
    }
    $('shown').textContent = rows.length + ' 筆';
    $('prev').disabled = page === 0;
    $('next').disabled = page+1 === totalPages;
    $('page').textContent = (page+1) + ' / ' + totalPages;
  }
  function reset() {
    $('filter').value = 'all';
    $('search').value = '';
    page = 0;
    listing();
  }
  function choose(v) { $('view').value = v; reset(); jump($('results')); }
  function change(s) {
    stage = s;
    $('old').setAttribute('aria-pressed',String(stage === 'original'));
    $('new').setAttribute('aria-pressed',String(stage === 'proposed'));
    const selected = $('case').value;
    options($('case'),Array.from(cases[stage].keys(), k => [k,k]));
    showCase(cases[stage].has(selected) ? selected : $('case').value);
    cards(); grid(); reset();
  }
  $('scope').textContent = m.scope + ' · ' + m.product;
  $('verdict').textContent = '提案 ' + d.status;
  $('meta').textContent = '初態 ' + m.initial + '　/　連續深度 ' + d.depth + '　/　明列排除 ' + d.excluded.length + ' 格';
  $('model').textContent = JSON.stringify({model:m,source:d.source},null,2);
  options($('view'),Object.entries({...labels,gaps:'規格缺口',aliases:'相同回覆',weak:'待補案例'}));
  options($('filter'),Object.entries({all:'全部',missing:'未完整',weak:'選到但核對不足',...changes}));
  options($('context'),m.contexts.map(c => [c,c]));
  $('view').value = 'sequences';
  $('context').onchange = grid;
  $('case').onchange = () => showCase($('case').value);
  $('view').onchange = $('clear').onclick = reset;
  $('filter').onchange = $('search').oninput = () => { page = 0; listing(); };
  $('prev').onclick = () => { page--; listing(); };
  $('next').onclick = () => { page++; listing(); };
  $('old').onclick = () => change('original');
  $('new').onclick = () => change('proposed');
  for (const v of ['weak','gaps','aliases']) $(v).onclick = () => choose(v);
  change(stage);
})();
