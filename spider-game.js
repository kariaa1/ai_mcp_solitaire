"use strict";
// Seeded shuffle for unsigned 32-bit deals.
function shuffle(deck,seed){
  const mt=new Uint32Array(624);
  mt[0]=19650218;
  const mix=(x,n)=>Math.imul(x^(x>>>30),n);
  for(let i=1;i<624;i++) mt[i]=mix(mt[i-1],1812433253)+i;
  let i=1;
  for(let k=0;k<1247;k++){
    const first=k<624;
    mt[i]=(mt[i]^mix(mt[i-1],first?1664525:1566083941))+(first?seed:-i);
    if(++i===624){mt[0]=mt[623];i=1}
  }
  mt[0]=0x80000000;
  i=0;
  function next(){
    const x=(mt[i]&0x80000000)|(mt[(i+1)%624]&0x7fffffff);
    let y=mt[i]=mt[(i+397)%624]^(x>>>1)^((x&1)?0x9908b0df:0);
    i=(i+1)%624;
    y^=y>>>11;
    y^=(y<<7)&0x9d2c5680;
    y^=(y<<15)&0xefc60000;
    return y^(y>>>18);
  }
  for(let n=deck.length;n>1;n--){
    let j;
    do{j=next()>>>Math.clz32(n)}while(j>=n);
    [deck[n-1],deck[j]]=[deck[j],deck[n-1]];
  }
}

const suits="♠♥♣♦";
const label=r=>({1:"A",11:"J",12:"Q",13:"K"}[r]||String(r));
const randomSeed=()=>Math.floor(Math.random()*100000);
class Spider{
  constructor(seed=randomSeed(),mode=1){
    if(!Number.isInteger(seed)||seed<0||seed>4294967295||![1,2,4].includes(mode))
      throw Error("Invalid seed or suit count");
    this.seed=seed;
    this.mode=mode;
    this.start=Date.now();
    const stock=Array.from({length:104},(_,id)=>({id,r:1+(id>>3),s:id%mode,up:false}));
    shuffle(stock,seed);
    const cols=Array.from({length:10},(_,i)=>{
      const col=stock.splice(0,i<4?6:5);
      col.at(-1).up=true;
      return col;
    });
    this.state={cols,stock,sets:[],moves:0,end:null};
    this.history=[];
    this.future=[];
    const rank=c=>mode===1?c.r:[c.r,c.s];
    this.log=[{type:"meta",version:1,game:"spider-solitaire-"+mode+"suit",ts:this.start/1000},
      {type:"game_start",episode:1,seed,table:cols.map(col=>col.map(c=>[rank(c),c.up])),stock:stock.map(rank),deals_left:5}];
  }
  summary(){
    const {sets,moves,stock}=this.state;
    return {score:500-moves+sets.length*100,moves,completed:sets.length,stock:stock.length,won:sets.length===8};
  }
  seconds(){return Math.floor(((this.state.end??Date.now())-this.start)/1000)}
  snapshot(){
    return {...this.summary(),seed:this.seed,seconds:this.seconds(),deals_left:this.state.stock.length/10,
      columns:this.state.cols.map(col=>col.map(c=>({rank:c.r,label:label(c.r),face_up:c.up,suit:suits[c.s]})))};
  }
  run(src){
    const col=this.state.cols[src];
    if(!col?.length)return 0;
    let n=1;
    while(n<col.length){
      const a=col.at(-n-1),b=col.at(-n);
      if(!a.up||a.s!==b.s||a.r!==b.r+1)break;
      n++;
    }
    return n;
  }
  legal(src,dst,n){
    const col=this.state.cols[dst];
    return !!col&&src!==dst&&Number.isInteger(n)&&n>0&&n<=this.run(src)&&
      (!col.length||col.at(-1).r===this.state.cols[src].at(-n).r+1);
  }
  destinations(src,n){
    const cols=this.state.cols;
    return cols.map((_,i)=>i).filter(d=>this.legal(src,d,n))
      .sort((a,b)=>Number(!cols[a].length)-Number(!cols[b].length));
  }
  hints(){
    const choices=[];
    this.state.cols.forEach((col,src)=>{
      for(let n=this.run(src);n>0;n--){
        for(const dst of this.destinations(src,n)){
          const target=this.state.cols[dst].at(-1);
          if(!target&&n===col.length)continue;
          const weight=n+(!col.at(-n-1)?.up?20:0)+(target?.s===col.at(-1).s?15:0)
            -(n<this.run(src)?30:0)+(target&&this.run(dst)+n===13&&target.s===col.at(-1).s?100:0);
          choices.push({src,dst,count:n,weight});
        }
      }
    });
    if(this.state.stock.length&&this.state.cols.every(c=>c.length))choices.push({deal:true,weight:0});
    return choices.sort((a,b)=>b.weight-a.weight);
  }
  save(event){
    this.history.push({state:structuredClone(this.state),event});
    this.future=[];
    this.log.push(event);
  }
  move(src,dst,count=0){
    const n=count===0?this.run(src):count;
    if(!this.legal(src,dst,n))throw Error("Illegal move");
    const {cols,moves}=this.state;
    this.save({type:"move",episode:1,n:moves+1,src,idx:cols[src].length-n,dst});
    cols[dst].push(...cols[src].splice(-n));
    if(cols[src].length)cols[src].at(-1).up=true;
    this.state.moves++;
    this.check();
    return {ok:true,moved:n,from:src,to:dst,...this.summary()};
  }
  deal(){
    const {stock,cols,moves}=this.state;
    if(!stock.length)throw Error("No deals left");
    if(cols.some(c=>!c.length))throw Error("Fill empty columns before dealing");
    this.save({type:"deal",episode:1,n:moves,deals_left:stock.length/10-1});
    cols.forEach(col=>{
      const c=stock.pop();
      c.up=true;
      col.push(c);
    });
    this.check();
    return {ok:true,...this.summary()};
  }
  check(){
    const {cols,sets}=this.state;
    cols.forEach((col,i)=>{
      while(this.run(i)===13){
        sets.push(col.splice(-13));
        if(col.length)col.at(-1).up=true;
      }
    });
    if(sets.length===8)this.state.end=Date.now();
  }
  undo(redo=false){
    const item=(redo?this.future:this.history).pop();
    if(item){
      (redo?this.history:this.future).push({state:this.state,event:item.event});
      this.state=item.state;
      if(this.state.end)this.state.end=Date.now();
      this.log.push(redo?item.event:{type:"undo",episode:1,n:this.state.moves});
    }
    return {ok:!!item,...this.summary()};
  }
  record(){
    return [...this.log,{type:"game_end",episode:1,result:this.state.end?"won":"failed",
      moves:this.state.moves,seconds:this.seconds()}].map(e=>JSON.stringify(e)).join("\n")+"\n";
  }
}
