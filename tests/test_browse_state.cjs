const {test} = require('node:test');
const assert = require('node:assert/strict');
const state = require('../assets/browse-state.js');

test('library return paths preserve filters and pagination without exposing arbitrary destinations', () => {
  const path = state.libraryPath({q:'LDL & risk', topic:'Lipids & Atherosclerosis', volume:'30', year:'2026', format:'audio', sort:'title'},36);
  assert.equal(state.safeReturnPath(path),path);
  const url = new URL(path,'https://example.org/ajpc/');
  assert.equal(url.searchParams.get('q'),'LDL & risk');
  assert.equal(url.searchParams.get('limit'),'36');
  for (const unsafe of ['https://evil.example/index.html#library','//evil.example/index.html#library','javascript:alert(1)','../index.html#library','index.html#jobs','article.html#library']) assert.equal(state.safeReturnPath(unsafe),null);
  assert.equal(state.safeReturnPath('index.html?redirect=https://evil.example#library'),'index.html#library');
  assert.equal(state.resultLimit('1000000'),100000);
  assert.equal(state.resultLimit('NaN'),18);
});

test('scroll positions are isolated by result filters and expire safely', () => {
  const data = new Map();
  const storage = {getItem:key=>data.get(key),setItem:(key,value)=>data.set(key,value)};
  const path = state.libraryPath({q:'hypertension'});
  state.remember(storage,path,3200,1000);
  assert.equal(state.position(storage,path,2000),3200);
  assert.equal(state.position(storage,state.libraryPath({q:'lipids'}),2000),null);
  assert.equal(state.position(storage,path,86402000),null);
  assert.equal(state.position(storage,path,900),null);
  storage.setItem(`ajpc-library:${path}`,'invalid json');
  assert.equal(state.position(storage,path),null);
  const blocked={getItem(){throw new Error('Blocked');},setItem(){throw new Error('Blocked');}};
  assert.doesNotThrow(()=>state.remember(blocked,path,10));
  assert.equal(state.position(blocked,path),null);
});
