(data => {
  const checks = [];
  function expect(ok, label) {
    if (!ok) throw new Error('Calibration: ' + label);
    checks.push(label);
  }
  const all = (q, el = document) => [...el.querySelectorAll(q)];
  const trials = data.before ? [data.before, data.after] : [data];
  const sections = all('.trial');
  const rows = all('article');
  const filter = document.querySelector('#filter');
  expect(location.protocol === 'file:' && document.readyState === 'complete', 'offline load');
  expect(!document.querySelector('img') && document.querySelectorAll('script').length === 1, 'escape');
  expect(document.querySelector('header').innerText.includes(data.status), 'status');
  expect(sections.length === trials.length && data.rows.length === rows.length, 'size');
  for (const [index, trial] of trials.entries()) {
    const cards = all('[data-metric]', sections[index]);
    const metrics = Object.keys(trial.summary).filter(k => 'percent' in Object(trial.summary[k]));
    expect(cards.length === metrics.length, 'indicators ' + index);
    expect(cards.every(card => {
      const metric = trial.summary[card.dataset.metric];
      const pct = metric.percent === null ? 'UNKNOWN' : metric.percent + '%';
      return card.querySelector('strong').textContent === metric.numerator + '/' + metric.denominator + ' · ' + pct;
    }), 'rates, denominators and UNKNOWN ' + index);
    sections[index].querySelector('summary').click();
    expect(all('tbody tr', sections[index]).length === Object.keys(trial.categories).length, 'categories ' + index);
  }
  if (data.before) {
    const panel = document.querySelector('#comparison');
    expect(panel.innerText.includes(data.agreement.numerator + '/' + data.agreement.denominator), 'agreement');
    expect(panel.innerText.includes('BOTH_WRONG ' + data.changes.BOTH_WRONG), 'stable mistakes');
  }
  for (const state of Object.keys(data.changes || data.summary.counts)) {
    filter.value = state;
    filter.dispatchEvent(new Event('change'));
    const expected = data.rows.filter(row => (row.change || row.result) === state);
    const shown = rows.filter(row => getComputedStyle(row).display !== 'none');
    expect(shown.length === expected.length && shown.every(row => row.dataset.status === state), 'filter ' + state);
  }
  document.querySelector('#reset').click();
  expect(!filter.value && rows.every(row => !row.hidden), 'reset');
  rows[0].querySelector('summary').click();
  expect(rows[0].querySelector('details').open && all('pre', rows[0]).length === trials.length, 'open evidence');
  expect(rows.every((row, i) => all('pre', row).every((pre, j) =>
    JSON.stringify(JSON.parse(pre.textContent)) === JSON.stringify(trials[j].rows[i]))), 'all evidence');
  return checks;
})
