"use strict";
// Search only visible information. Each character holds suit * 16 + rank,
// with zero for a hidden card. Search stops at reveals and deals.
class SpiderSolver {
  constructor(budget=Infinity){
    this.budget=budget;
    this.positions=0;
  }

  moveKey(src,dst,count){
    return (src*10+dst)*16+count; // zero is reserved for a deal
  }

  column(cards){
    let run=0,score=0;
    for(let i=0;i<cards.length;i++){
      const rank=cards.charCodeAt(i);
      if(!rank)continue;
      if(cards.charCodeAt(i-1)===rank+1){
        run++;
        score+=16+run;
      }else{
        run=1;
        if((cards.charCodeAt(i-1)&15)===(rank&15)+1)score+=3;
      }
    }
    return {cards,run,score:cards.length?score:42,top:cards.charCodeAt(cards.length-1)};
  }

  columns(state){
    return state.cols.map(col=>this.column(String.fromCharCode(...col.map(c=>c.up?16*c.s+c.r:0))));
  }

  // For tactical moves ignore permutations of exposed piles. However,
  // identical-looking hidden piles can reveal different cards.
  key(cols,stock){
    const keys=cols.map((c,i)=>c.cards.startsWith("\0")?i+":"+c.cards:c.cards);
    keys.sort();
    return stock+"|"+keys.join("|");
  }

  *expand(node,canClear,seen,visited,stock,tried){
    const {cols,path,score}=node;
    const empty=cols.findIndex(c=>!c.cards);
    for(const [src,a] of cols.entries()){
      for(const [dst,b] of cols.entries()){
        if(src===dst||(!b.cards&&dst!==empty))continue;
        // A nonempty target accepts exactly one length of the movable run.
        const first=b.cards?(b.top&15)-(a.top&15):1;
        const last=b.cards?Math.min(first,a.run):a.run;
        if(first<1)continue;
        for(let count=first;count<=last;count++){
          if(!b.cards&&count===a.cards.length)continue;
          if(!path.length&&tried.has(this.moveKey(src,dst,count)))continue;
          let left=this.column(a.cards.slice(0,-count));
          let right=this.column(b.cards+a.cards.slice(-count));
          const clear=right.run===13||left.run===13;
          if(clear){
            if(!canClear)continue;
            if(left.run===13)left=this.column(left.cards.slice(0,-13));
            if(right.run===13)right=this.column(right.cards.slice(0,-13));
          }
          const next=cols.slice();
          next[src]=left;
          next[dst]=right;
          const key=this.key(next,stock);
          if(seen.has(key)||visited.has(key))continue;
          if(this.positions>=this.budget)return;
          this.positions++;
          seen.add(key);
          const reveal=left.top===0||right.top===0;
          const gain=left.score+right.score-a.score-b.score;
          yield {cols:next,path:[...path,{src,dst,count}],clear,reveal,
            score:score+gain+(clear?500:0)+(reveal?95:0)};
        }
      }
    }
  }

  *plan(state,visited,tried=new Set(),cols=this.columns(state)){
    const stock=state.stock.length;
    const key=this.key(cols,stock);
    visited.add(key);
    // A deal needs ten occupied columns even after removing a suit.
    const canClear=!stock||cols.reduce((n,c)=>n+c.cards.length,0)>=13+10;
    const seen=new Set([key]);
    let choices=[];
    let beam=[{cols,path:[],score:0}];
    // Take productive moves quickly. Search deeper when stock runs out,
    // allowing temporary splits to uncover a card or finish a suit.
    for(let depth=1;beam.length&&depth<=(stock?5:32);depth++){
      const layer=[];
      for(const node of beam)for(const child of this.expand(node,canClear,seen,visited,stock,tried))layer.push(child);
      if(this.positions>=this.budget)return [];
      layer.sort((a,b)=>b.score-a.score);
      if(depth===1)choices=layer;
      const best=layer[0];
      if(!best)break;
      if(best.clear||best.reveal||best.score>=15+depth*2)return best.path;
      const goal=layer.find(c=>c.clear||c.reveal);
      if(goal)return goal.path;
      beam=layer.slice(0,stock?24:80);
      yield null; // let the browser process input during longer searches
    }
    if(!stock)return [];
    // Commit to filling the holes and dealing. Replanning between fills
    // would tend to recreate the empty column for its score bonus.
    const path=[];
    for(const [dst,hole] of cols.entries()){
      if(hole.cards)continue;
      let src=-1;
      cols.forEach((c,i)=>{
        if(!path.length&&tried.has(this.moveKey(i,dst,1)))return;
        if(c.cards.length>1&&(src<0||c.run<cols[src].run))src=i;
      });
      if(src<0)return choices[0]?.path??[];
      path.push({src,dst,count:1});
      cols[src]=this.column(cols[src].cards.slice(0,-1));
    }
    if(!path.length&&tried.has(0))return choices[0]?.path??[];
    return [...path,{deal:true}];
  }

  // Verify a finish with the real move rules on an isolated board. Each
  // yield gives the UI an opportunity to abandon a stale search.
  *winningLine(state){
    if(state.end||state.stock.length||state.cols.some(col=>col.some(c=>!c.up)))return null;
    return yield* this.trialLine(state);
  }

  *trialLine(state,limit){
    const trial=Object.create(Spider.prototype);
    trial.state=structuredClone(state);
    // The trial needs its own undo history and event log.
    trial.history=[];trial.future=[];trial.log=[];

    const line=[];
    for(const action of this.play(trial,limit)){
      if(action){
        if(action.undo){
          trial.undo();
          line.pop();
        }else{
          if(action.deal)trial.deal();
          else trial.move(action.src,action.dst,action.count);
          line.push(action);
        }
      }
      yield;
    }
    return trial.state.end?line:null;
  }

  // The caller applies each action through the normal game API before resuming.
  // Keep the choices tried at each position, including deals and flips whose
  // outcomes cannot be predicted from visible cards. Never undo player moves.
  *play(game,limit=1200){
    const visited=new Set();
    const start=game.history.length;
    const attempts=new Map();
    let path=[];
    for(let steps=0;steps<limit&&!game.state.end;steps++){
      // Keep column order here because a deal lands on specific piles.
      const cols=this.columns(game.state);
      const stock=game.state.stock.length;
      const position=stock+"|"+cols.map(c=>c.cards).join("|");
      if(!attempts.has(position))attempts.set(position,new Set());
      const tried=attempts.get(position);
      // Two different sequences of fills can reach the same deal.
      const next=path[0];
      if(next&&tried.has(next.deal?0:this.moveKey(next.src,next.dst,next.count)))path=[];
      if(!path.length)path=yield* this.plan(game.state,visited,tried,cols);
      else visited.add(this.key(cols,stock));
      if(this.positions>=this.budget)return;
      if(!path.length){
        if(game.history.length<=start)return;
        yield {undo:true};
        continue;
      }
      const action=path.shift();
      tried.add(action.deal?0:this.moveKey(action.src,action.dst,action.count));
      const completed=game.state.sets.length;
      yield action;
      if(game.state.sets.length!==completed)path=[];
    }
  }
}

// Opt-in analysis. Play legal moves on private copies, including alternate
// deals and flips. Never infer a face-down rank from the seed or a card ID.
class SpiderAnalysis {
  copy(state){
    const board=Object.create(Spider.prototype);
    board.save=()=>{};
    board.state={...state,sets:state.sets.slice(),
      cols:state.cols.map(col=>col.map(c=>({...c}))),
      stock:state.stock.map(c=>({...c}))};
    return board;
  }

  position(board){
    const {cols,stock,sets}=board.state;
    let score=sets.length*400;
    const keys=cols.map((col,i)=>{
      if(!col.length)score+=55;
      let hidden=0,run=1,key="";
      for(const [j,c] of col.entries()){
        if(!c.up){hidden++;score-=85;continue}
        key+=String.fromCharCode(16*c.s+c.r);
        const prev=col[j-1];
        if(prev?.up&&prev.r===c.r+1){
          if(prev.s===c.s)score+=16+(++run);
          else {score+=3;run=1}
        }else run=1;
      }
      // Hidden prefixes stay in their original columns. After the last
      // deal only columns without a hidden prefix are interchangeable.
      return hidden?i+"\0"+hidden+"\0"+key:key;
    });
    if(!stock.length)keys.sort();
    return {key:stock.length+"|"+keys.join("|"),score};
  }

  *moves(board){
    const {cols,stock}=board.state;
    const empty=cols.findIndex(c=>!c.length);
    if(stock.length&&empty<0)yield {deal:true};
    for(const [src,col] of cols.entries()){
      const run=board.run(src);
      if(!run)continue;
      for(const [dst,target] of cols.entries()){
        if(src===dst)continue;
        if(target.length){
          const count=target.at(-1).r-col.at(-1).r;
          if(count>=1&&count<=run)yield {src,dst,count};
        }else if(stock.length||dst===empty){
          // With stock left even moving a whole pile changes future deals.
          for(let count=1;count<=run;count++)yield {src,dst,count};
        }
      }
    }
  }

  after(state,action){
    const child=this.copy(state);
    if(action.deal)child.deal();
    else child.move(action.src,action.dst,action.count);
    return child;
  }

  // Try different tradeoffs between building runs and reaching a short
  // solution. Only an exhausted frontier proves that no line exists.
  *search(state,limit=1_000_000){
    let total=0;
    const games=new Set();
    // Try the live strategy first. Its verified line omits undone branches
    // so the guide can replay it using just moves and deals.
    const solver=new SpiderSolver(Math.min(limit,100000));
    const trial=solver.trialLine(state,300);
    let result=trial.next();
    while(!result.done){
      yield {count:solver.positions,games:0};
      result=trial.next();
    }
    total=solver.positions;
    if(result.value)return {status:"won",line:result.value,count:total,games:1};
    if(total>=limit)return {status:"limit",count:total,games:0};
    // Keep the quick passes first. Bound memory by releasing each frontier
    // before trying a new preference for short paths versus long runs.
    const penalties=[18,24,4,12,28,8,21,0,15,32,6,26,10,20,2,30,14,23,36,16,5,27];
    for(const [i,penalty] of penalties.entries()){
      const budget=Math.min(limit-total,[8000,8000,34000][i]??50000);
      const pass=this.explore(state,budget,penalty,games);
      let step=pass.next();
      while(!step.done){
        yield {count:total+step.value,games:games.size};
        step=pass.next();
      }
      total+=step.value.count;
      if(step.value.status!=="limit"||total>=limit||i===penalties.length-1)
        return {...step.value,count:total,games:games.size};
    }
  }

  // A playthrough ends at a win or when every continuation has already
  // been explored or queued. Encode each move in one character, reserving
  // zero for a deal. Identical paths in different passes count only once.
  recordGame(games,path){
    const moves=[];
    for(let p=path;p;p=p.prev){
      const a=p.action;
      moves.push(String.fromCharCode(a.deal?0:(10*a.src+a.dst)*16+a.count));
    }
    games.add(moves.join(""));
  }

  *explore(state,limit,penalty,games){
    const root=this.copy(state);
    const seen=new Set([this.position(root).key]);
    if(limit<=1)return {status:"limit",count:limit};
    // Highest score first, retaining lower-scoring branches for backtracking.
    // Buckets avoid sorting the entire frontier after each expansion.
    const frontier=new Map();
    let best=-Infinity;
    function enqueue(node,priority){
      if(!frontier.has(priority))frontier.set(priority,[]);
      frontier.get(priority).push(node);
      best=Math.max(best,priority);
    }
    enqueue({parent:root,path:null,depth:0},0);
    while(frontier.size){
      const bucket=frontier.get(best);
      // Siblings share one parent board to keep the frontier compact.
      const {parent,path,depth}=bucket.pop();
      const board=path?this.after(parent.state,path.action):parent;
      if(!bucket.length){
        frontier.delete(best);
        if(frontier.size)best=Math.max(...frontier.keys());
        else best=-Infinity;
      }
      const before=seen.size;
      for(const action of this.moves(board)){
        const child=this.after(board.state,action);
        const {key,score}=this.position(child);
        if(seen.has(key))continue;
        seen.add(key);
        const next={action,prev:path};
        if(child.state.end){
          this.recordGame(games,next);
          const line=[];
          for(let p=next;p;p=p.prev)line.push(p.action);
          return {status:"won",line:line.reverse(),count:seen.size};
        }
        if(seen.size>=limit)return {status:"limit",count:seen.size};
        enqueue({parent:board,path:next,depth:depth+1},score-penalty*depth);
      }
      if(seen.size===before)this.recordGame(games,path);
      yield seen.size;
    }
    return {status:"exhausted",count:seen.size};
  }
}
