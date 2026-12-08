const {test} = require('node:test');
const assert = require('node:assert/strict');
const state = require('../assets/audio-state.js');
const memory = () => { const values = new Map(); return {getItem:key => values.get(key) ?? null, setItem:(key,value) => values.set(key,value)}; };

test('recordings resume independently across page instances using their stable source URL', () => {
  const storage = memory();
  state.save(storage,'https://github.com/recording-a.mp3',42,180);
  state.save(storage,'https://github.com/recording-b.mp3',87,300);
  assert.equal(state.position(storage,'https://github.com/recording-a.mp3',180),42);
  assert.equal(state.position(storage,'https://github.com/recording-b.mp3',300),87);
  assert.equal(state.position(storage,'https://github.com/replaced-a.mp3',180),null);
  assert.equal(require('../assets/audio-state.js').position(storage,'https://github.com/recording-a.mp3',180),42);
});

test('finished recordings restart and invalid duration does not erase progress', () => {
  const storage = memory();
  state.save(storage,'episode',42,180);
  state.save(storage,'episode',0,NaN);
  assert.equal(state.position(storage,'episode',180),42);
  state.save(storage,'episode',179,180);
  assert.equal(state.position(storage,'episode',180),0);
  state.save(storage,'episode',180,180,true);
  assert.equal(state.position(storage,'episode',180),0);
});

test('playback remains usable with blocked, absent, or corrupt browser storage', () => {
  for (const storage of [null, {getItem:()=>'{broken',setItem:()=>{throw Error('blocked');}}, {getItem:()=>{throw Error('blocked');},setItem:()=>{throw Error('blocked');}}]) {
    assert.equal(state.position(storage,'episode',180),null);
    assert.equal(state.rate(storage),1);
    assert.doesNotThrow(()=>state.save(storage,'episode',42,180));
    assert.doesNotThrow(()=>state.saveRate(storage,1.5));
  }
});

test('speed persists with a bounded default', () => {
  const storage = memory();
  assert.equal(state.rate(storage),1);
  state.saveRate(storage,1.5);
  assert.equal(state.rate(storage),1.5);
  state.saveRate(storage,8);
  assert.equal(state.rate(storage),1.5);
});
