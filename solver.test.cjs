"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const {Spider,SpiderSolver,SpiderAnalysis}=vm.runInThisContext(
  ["spider-game.js","spider-solver.js"].map(file=>fs.readFileSync(__dirname+"/"+file,"utf8")).join("\n")+
  "\n({Spider,SpiderSolver,SpiderAnalysis})"
);

function apply(game,a){
  if(a.undo)assert.ok(game.undo().ok);
  else if(a.deal)game.deal();
  else game.move(a.src,a.dst,a.count);
}

for(const [mode,seed] of [[1,7],[2,7],[4,841]]){
  const game=new Spider(seed,mode);
  for(const a of new SpiderSolver().play(game))if(a)apply(game,a);
  assert.ok(game.summary().won);
  if(mode!==4)assert.ok(game.log.some(e=>e.type==="undo"));

  const replay=new Spider(seed,mode);
  const before=structuredClone(replay.state);
  const search=new SpiderAnalysis().search(replay.state,100000);
  let result;
  do{result=search.next()}while(!result.done);
  assert.deepEqual(replay.state,before);
  assert.equal(result.value.status,"won");
  for(const a of result.value.line){
    assert.ok(!a.undo);
    apply(replay,a);
  }
  assert.ok(replay.summary().won);
}

// Only a deal is possible. Its kings and jacks leave no legal continuation.
// Undo it once and stop before undoing the player's earlier deal.
const blocked=new Spider(0,4);
blocked.deal();
const card=(r,i)=>({r,s:i%4,up:true});
blocked.state.cols=Array.from({length:10},(_,i)=>[card(i<5?5:7,i)]);
blocked.state.stock=Array.from({length:10},(_,i)=>({...card(i<5?13:11,i),up:false}));
const initial=structuredClone(blocked.state);
const actions=[];
for(const a of new SpiderSolver().play(blocked)){
  if(!a)continue;
  actions.push(a);
  apply(blocked,a);
}
assert.deepEqual(actions,[{deal:true},{undo:true}]);
assert.deepEqual(blocked.state,initial);
assert.equal(blocked.history.length,1);
assert.ok(blocked.undo(true).ok);
assert.equal(blocked.state.stock.length,0);
console.log("Solver, Undo, and guide replay passed for 1, 2 and 4 suits.");
