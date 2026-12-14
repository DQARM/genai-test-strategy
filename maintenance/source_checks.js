(async result => {
  const d = result.same_source || result;
  const results = [];
  const one = s => document.querySelector(s);
  const all = s => Array.from(document.querySelectorAll(s));
  function expect(ok, label) {
    if (!ok) throw new Error('Source analysis: ' + label);
    results.push(label);
  }
  const rows = all('[data-source-state]');
  const shown = () => rows.filter(el => !el.hidden && getComputedStyle(el).display !== 'none');
  expect(location.protocol === 'file:' && document.readyState === 'complete', 'local document');
  expect(decodeURIComponent(location.pathname).includes('同源 #1 & 50%'), 'Unicode and special characters');
  expect(all('script').length === 1 && !one('img') && !window.unsafe, 'escaped markup');
  expect(rows.length === d.assertions.length && rows.length === 4, 'assertion count');
  for (const [key, count] of Object.entries(d.counts)) {
    expect(one('[data-origin="' + key + '"] strong').textContent === String(count), key + ' count');
    one('#source-filter').value = key;
    one('#source-filter').dispatchEvent(new Event('change'));
    expect(shown().length === count && shown().every(el => el.dataset.sourceState === key), key + ' filter');
  }
  one('#source-reset').click();
  expect(shown().length === rows.length && !one('#source-filter').value, 'show all');
  for (const [i, row] of d.assertions.entries()) {
    const el = rows[i];
    expect(el.dataset.sourceState === row.status && el.innerText.includes(row.action), 'row ' + i);
    const details = Array.from(el.querySelectorAll('details'));
    for (const panel of details) panel.querySelector('summary').click();
    expect(details.length === 3 && details.every(p => p.open), 'open evidence ' + i);
    const records = details.map(p => JSON.parse(p.querySelector('pre').textContent));
    expect(JSON.stringify(records[0].pairs) === JSON.stringify(row.pairs), 'ancestry ' + i);
    expect(JSON.stringify(records[1]) === JSON.stringify(row.reviews), 'reviewer ' + i);
    expect(JSON.stringify(records[2]) === JSON.stringify(row.observations.length ? row.observations : 'UNKNOWN'),
           'actual observation ' + i);
  }
  expect(rows[0].innerText.includes('SRC-GEN ← SRC-API ← SRC-MANUAL'), 'direction of shared upstream');
  expect(rows[0].innerText.includes('規範候選 SRC-SPEC'), 'separate specification');
  expect(rows[2].innerText.includes('DEFAULT-OFF'), 'assumption');
  if (result.same_source) {
    expect(one('#verdict').textContent === 'READY_FOR_REVIEW', 'advisory only');
    const a = all('#source-analysis article a').find(el => el.textContent === 'RUN-001');
    a.click();
    await new Promise(resolve => setTimeout(resolve, 60));
    expect(one(':target') && one(':target').innerText.includes('RUN-001'), 'jump to run');
    expect(one('#kind').value === '', 'independent filters');
  }
  return results;
})
