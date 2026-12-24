const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

const source = fs.readFileSync(path.join(__dirname, '../src/Tournaments.tsx'), 'utf8');
const js = ts.transpileModule(source, { compilerOptions: {
  target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX,
} }).outputText;
const api = {};
const catalog = require('../src/i18n/messages/zh-CN.json');
const modules = {
  './i18n': { useI18n: () => ({ t: key => catalog[key] }), hasMessage: key => !!catalog[key] },
  './Reward': {}, './tournamentTime': {},
};
new Function('require', 'exports', js)(id => modules[id] ?? require(id), api);
const render = props => renderToStaticMarkup(React.createElement(api.ScoreForm, { normal: true, blocked: false, ...props }));

test('plain battles can start with an empty limit, no score, no paid refills', () => {
  const html = render({});
  assert.match(html, /placeholder="不限次数"/);
  assert.doesNotMatch(html, /目标总分|required=""|checked=""|disabled=""/);
  assert.equal(html.match(/value="0"/g).length, 2);
  assert.match(html, /开始战斗/);
  assert.match(render({ blocked: true }), /disabled=""/);
});

test('requesting a score without an eligible selection never falls back to unlimited battles', () => {
  const html = render({ scoring: true, options: [] });
  assert.match(html, /暂无可用的积分目标/);
  assert.match(html, /disabled=""/);
});

test('score mode also leaves the battle limit optional', () => {
  const html = render({ normal: false, event: { id: 1, points: 900, milestones: [{points: 1200}] } });
  assert.match(html, /目标总分/);
  assert.match(html, /value="1200"/);
  assert.equal(html.match(/required=""/g).length, 1);
  assert.match(html, /placeholder="不限次数"/);
});
