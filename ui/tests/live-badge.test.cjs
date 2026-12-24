const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const { renderToStaticMarkup } = require('react-dom/server');

const source = fs.readFileSync(path.join(__dirname, '../src/LiveBadge.tsx'), 'utf8');
const js = ts.transpileModule(source, { compilerOptions: {
  target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX,
} }).outputText;
const badge = {};
new Function('require', 'exports', js)(id => id === './i18n' ? { tr: key => key } : require(id), badge);
const render = props => renderToStaticMarkup(badge.LiveBadge({ area: '', error: '', ...props }));

test('only the current area is visible, including during network recovery', () => {
  for (const network of [undefined, { state: 'retrying', tries: 2 }, { state: 'recovered', at: 1 }]) {
    const html = render({ area: 'Hydra', network });
    assert.equal(html.replace(/<[^>]*>/g, ''), 'Hydra');
    if (network) assert.match(html, /title="Hydra · app.network\./);
  }
});

test('no placeholder for unknown areas and no stale area on disconnect', () => {
  assert.equal(render({}), '');
  const offline = render({ area: 'Chimera', error: 'disconnected' });
  assert.doesNotMatch(offline, /Chimera/);
  assert.match(offline, /offline/);
});
