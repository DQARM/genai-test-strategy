(async report => {
  const results = [];
  const one = selector => document.querySelector(selector);
  const all = selector => Array.from(document.querySelectorAll(selector));
  function expect(value, label) {
    if (!value) throw new Error('Release dashboard: ' + label);
    results.push(label);
  }
  expect(location.protocol === 'file:' && document.readyState === 'complete', 'standalone document');
  expect(decodeURIComponent(location.pathname).includes('放行 #1 & 50%'), 'special characters');
  expect(one('#verdict').textContent === report.status, 'verdict');
  const reasons = ['blocker', 'unknown', 'gap'].map(level => report.issues.find(i => i.level === level));
  const main = reasons.find(Boolean);
  expect(main ? one('#reason').textContent === main.reason : one('#reason').textContent.includes('人工審查'), 'main reason');
  expect(all('script').length === 1 && !window.inserted && !one('img'), 'safe project text');
  for (const [k, v] of Object.entries(report.execution)) {
    expect(one('#execution-' + k + ' strong').textContent === String(v), k + ' count');
  }
  for (const [k, v] of Object.entries(report.coverage)) {
    const el = one('#coverage-' + k);
    expect(el.querySelector('strong').textContent === v.numerator + ' / ' + v.denominator &&
      el.querySelector('b').textContent === (v.percent == null ? 'UNKNOWN' : v.percent + '%'), k + ' coverage');
  }
  const items = all('[data-tags]');
  const shown = () => items.filter(el => !el.hidden && getComputedStyle(el).display !== 'none');
  for (const kind of ['blocker', 'high', 'gap']) {
    const control = one('#kind');
    control.value = kind;
    control.dispatchEvent(new Event('change'));
    const count = report.issues.filter(row => kind === 'high' ?
      row.ids.some(id => report.high_risk_unverified.includes(id)) :
      (row.level === 'unknown' ? 'gap' : row.level) === kind).length;
    expect(shown().length === count && shown().every(el => el.dataset.tags.split(' ').includes(kind)), kind + ' filter');
  }
  one('#search').value = 'no-such-result';
  one('#search').dispatchEvent(new Event('input'));
  expect(shown().length === 0, 'empty result');
  one('#clear').click();
  expect(shown().length === report.issues.length && !one('#kind').value && !one('#search').value, 'clear filters');
  expect(all('#history article').length === report.history.length, 'history count');
  for (const row of report.history) {
    expect(all('#history article').some(el => el.innerText.includes(row.id) && el.innerText.includes(row.status)),
           'run ' + row.id);
  }
  expect(all('a').every(a => a.hash && document.getElementById(a.hash.slice(1))), 'all anchors');
  for (const prefix of ['REQ-', 'AC-', 'RISK-', 'TC-', 'RUN-']) {
    if (!report.trace.length) break;
    const a = all('a').find(el => el.textContent.startsWith(prefix));
    expect(a, 'link ' + prefix);
    a.click();
    await new Promise(r => setTimeout(r, 40));
    expect(one(':target') && one(':target').innerText.includes(a.textContent), 'jump ' + prefix);
  }
  return results;
})
