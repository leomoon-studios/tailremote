const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = process.argv[2];
const html = fs.readFileSync(path.join(root, 'web/index.html'), 'utf8');
const form = html.slice(html.indexOf('<form id="authForm"'), html.indexOf('<form id="unlockForm"'));
assert.equal((form.match(/<input /g) || []).length, 1);
assert.match(form, /type="password"/);
assert.match(form, /autocomplete="current-password"/);
assert.doesNotMatch(form, /maxlength|authDigit/);
const source = fs.readFileSync(path.join(root, 'web/panels.js'), 'utf8');
const code = source.slice(source.indexOf('export function initConnectionAuth'))
  .replace('export function', 'function');
const nodes = new Map();
function node(id) {
  if (!nodes.has(id)) nodes.set(id, {
    value: '', hidden: id === 'authForm', disabled: false, textContent: '',
    classList: { toggle() {}, add() {}, remove() {} },
    style: { removeProperty() {}, getPropertyValue() { return '0'; }, setProperty() {} },
    setAttribute() {}, removeAttribute() {}, focus() {},
    reset() { node('authToken').value = ''; },
  });
  return nodes.get(id);
}
const css = fs.readFileSync(path.join(root, 'web/style.css'), 'utf8');
assert.match(css, /#authToken,\s*#unlockInput\s*\{/);
const submissions = [];
const context = {
  $: node,
  document: { getElementById: node },
  window: { addEventListener() {}, visualViewport: null },
  MutationObserver: class { observe() {} },
  AbortController,
  onLanguageChange() {}, t: key => key, setTimeout() {},
  api: async (url, method, payload) => submissions.push({url, method, payload}),
};
vm.createContext(context);
vm.runInContext(code, context);
(async () => {
  const auth = context.initConnectionAuth({showConnection() {}, getHost: () => ({}), load: async () => {}});
  auth.showAuth(true);
  await Promise.resolve();
  assert.equal(submissions.length, 0, 'opening the login page must not request host approval');
  for (const token of ['ABC123', 'MixedCaseWith123', 'Case!$%&*+0123', ' leading and trailing ', 'abcdef0123456789abcdef0123456789']) {
    auth.showAuth();
    node('authToken').value = token;
    node('authToken').oninput();
    assert.equal(node('authSubmit').disabled, false);
    await node('authForm').onsubmit({preventDefault() {}});
    assert.equal(submissions.at(-1).url, '/api/auth');
    assert.equal(submissions.at(-1).payload.method, 'code');
    assert.equal(submissions.at(-1).payload.code, token);
  }
  const count = submissions.length;
  auth.showAuth();
  await node('authForm').onsubmit({preventDefault() {}});
  assert.equal(submissions.length, count);
  console.log('Token input preserves complete values, case and punctuation.');
})().catch(error => { console.error(error); process.exit(1); });
