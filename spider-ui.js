"use strict";
const $=id=>document.getElementById(id);
const icons={
  trophy:"M6 3H18V9A6 6 0 0 1 6 9Z M6 5H2Q2 12 7 12M18 5H22Q22 12 17 12M12 15V21M7 21H17",
  clock:"M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M12 6V12L16 14",
  moves:"M3 7H21L16 2M21 17H3L8 22",
  hint:"M9 17C9 13 5 13 5 9A7 7 0 0 1 19 9C19 13 15 13 15 17ZM10 21H14",
  restart:"M4 10A8.5 8.5 0 1 1 5 17M4 4V10H10",
  undo:"M9 4L3 10L9 16M3 10H14Q21 10 21 18",
  redo:"M15 4L21 10L15 16M21 10H10Q3 10 3 18",
  sound:"M3 9H7L12 5V19L7 15H3ZM16 9Q19 12 16 15M19 6Q25 12 19 18",
  mute:"M3 9H7L12 5V19L7 15H3ZM16 10L21 15M21 10L16 15",
  expand:"M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15",
  plus:"M12 4V20M4 12H20",close:"M6 6L18 18M6 18L18 6",down:"M6 9L12 15L18 9",
  settings:"M10 2H14L15 5L17 6L20 5L22 9L20 11V13L22 15L20 19L17 18L15 19L14 22H10L9 19L7 18L4 19L2 15L4 13V11L2 9L4 5L7 6L9 5ZM16 12A4 4 0 1 1 8 12A4 4 0 1 1 16 12"
};
const icon=name=>`<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
document.querySelectorAll("[data-icon]").forEach(el=>el.insertAdjacentHTML("afterbegin",icon(el.dataset.icon)));
const panel=$("panel"),board=$("board");
const reducedMotion=matchMedia("(prefers-reduced-motion: reduce)");
let config={lighting:true,felt:"green",back:"celestial",large:false,animate:!reducedMotion.matches,targets:true,auto:false,sound:false,solvable:false,record:false};
try{Object.assign(config,JSON.parse(localStorage.spiderPrefs||"{}"))}catch{}
let game=new Spider(),drag,selection,lastTap,hint,hintIndex=0,toastTimer,audio;
function message(s){
  clearTimeout(toastTimer);
  $("toast").textContent=s;
  toastTimer=setTimeout(()=>$("toast").textContent="",2400);
}
function tick(){
  const t=game.seconds();
  $("time").textContent=[Math.floor(t/60),t%60].map(n=>String(n).padStart(2,"0")).join(":");
}
// Build short paper sounds locally so file:// play needs no audio downloads.
function cardSounds(context){
  const rate=context.sampleRate;
  function buffer(seconds){
    return context.createBuffer(1,Math.ceil(rate*seconds),rate);
  }
  // Filter the same noise at two cutoffs to isolate the rustle of paper.
  function rustle(clip,start,duration,volume,low,high,attack){
    const data=clip.getChannelData(0),offset=Math.round(start*rate);
    const slow=1-Math.exp(-2*Math.PI*low/rate),fast=1-Math.exp(-2*Math.PI*high/rate);
    let a=0,b=0;
    for(let i=0;i<duration*rate;i++){
      const noise=Math.random()*2-1,t=i/(duration*rate);
      a+=slow*(noise-a);
      b+=fast*(noise-b);
      const envelope=t<attack?t/attack:((1-t)/(1-attack))**2;
      data[offset+i]+=volume*envelope*(b-a);
    }
  }
  function tap(clip,time,volume,pitch){
    rustle(clip,time,.026,volume,850*pitch,5300*pitch,.035);
    rustle(clip,time+.002,.058,volume*1.6,130*pitch,920*pitch,.045);
  }
  function slide(){
    const clip=buffer(.2);
    rustle(clip,0,.15,.13,480,3700,.31);
    rustle(clip,.026,.13,.06,2700,8500,.43);
    tap(clip,.112,.22,1);
    return clip;
  }
  function shuffleDeck(){
    const clip=buffer(1.05);
    rustle(clip,0,.22,.16,280,3200,.28);
    // Two halves interleave, then the deck is pushed together and squared.
    for(let i=0;i<34;i++){
      const t=i/33;
      const time=.13+.51*(t+.06*Math.sin(2*Math.PI*t))+Math.random()*.006;
      tap(clip,time,.12+Math.random()*.09,(i%2 ? .85 : 1.13)+Math.random()*.15);
    }
    rustle(clip,.61,.31,.2,310,4100,.35);
    tap(clip,.87,.35,.64);
    tap(clip,.94,.19,.75);
    return clip;
  }
  const slides=Array.from({length:5},slide),shuffle=shuffleDeck();
  const active=new Set();
  function stop(){
    for(const source of active)source.stop();
    active.clear();
  }
  function play(kind){
    if(kind==="shuffle")stop();
    const count=kind==="deal"?10:kind==="set"?6:1;
    const now=context.currentTime;
    for(let i=0;i<count;i++){
      const source=context.createBufferSource(),gain=context.createGain();
      source.buffer=kind==="shuffle"?shuffle:slides[Math.floor(Math.random()*slides.length)];
      source.playbackRate.value=(count>1?1.32:1)*(.93+Math.random()*.14);
      gain.gain.value=count>1 ? .58 : .85;
      source.connect(gain).connect(context.destination);
      active.add(source);
      source.onended=()=>active.delete(source);
      source.start(now+i*(kind==="deal" ? .07 : .04));
    }
  }
  return {play,stop};
}
let sounds;
function enableAudio(){
  if(!config.sound||!window.AudioContext)return;
  audio??=new AudioContext();
  if(audio.state==="suspended")audio.resume();
  sounds??=cardSounds(audio);
}
document.addEventListener("pointerdown",enableAudio);
document.addEventListener("keydown",enableAudio);
function show(section){
  clearCelebration();
  exitGuide();
  cancel();
  for(const el of panel.children)el.hidden=el.id!=="close"&&el.id!==section;
  if(!panel.open)panel.showModal();
}
const suitFiles=["spade","heart","club","diamond"];
function face(c){
  if(config.large)
    return `<div class="simple ${c.s%2?"red":""}">${label(c.r)}${suits[c.s]}<span>${suits[c.s]}</span></div>`;
  const name=({11:"jack",12:"queen",13:"king"})[c.r]||c.r;
  const index=innerWidth<700?`<span aria-hidden="true" class="index ${c.s%2?"red":""}">${label(c.r)}${suits[c.s]}</span>`:"";
  return `${index}<img draggable="false" class="face" alt="${label(c.r)}${suits[c.s]}" src="cards/${suitFiles[c.s]}_${name}.svg">`;
}
const cardAt=id=>$("card"+id);
function render(){
  const {cols,stock,sets,moves}=game.state;
  $("score").textContent=game.summary().score;
  $("moves").textContent=moves;
  tick();
  $("solve").disabled=!!game.state.end;
  $("undo").disabled=!game.history.length;
  $("redo").disabled=!game.future.length;
  $("mode").innerHTML=game.mode+(game.mode===1?" Suit":" Suits")+icon("down");
  $("restart").innerHTML=icon("restart")+"#"+game.seed;
  const deals=stock.length/10;
  $("pile").innerHTML=Array.from({length:deals},(_,i)=>`<i class="back" style="transform:translate(${i*5}%,${-i*2}%)"></i>`).join("")+`<em>${deals}</em>`;
  $("sets").innerHTML=Array.from({length:8},(_,i)=>`<div class="slot">${sets[i]?face(sets[i][0]):"♠"}</div>`).join("");
  board.innerHTML=cols.map((col,i)=>`<div class="col" data-col="${i}" style="--glint:${20+i*60/9}%">`+col.map((c,j)=>
    `<div class="card ${c.up?"up":"back"}" id="card${c.id}" data-index="${j}">${c.up?face(c):""}</div>`).join("")+"</div>").join("");
  const w=board.firstChild.offsetWidth,h=board.clientHeight;
  const portrait=matchMedia("(max-width:620px) and (orientation:portrait)").matches;
  const upGap=portrait?.58:.30,downGap=portrait?.46:.205;
  cols.forEach((col,i)=>{
    const down=col.filter(c=>!c.up).length;
    const up=Math.max(0,col.length-down-1);
    const step=Math.min(1,(h-w/(portrait?.49:.735))/(w*(down*downGap+up*upGap)||1));
    let y=0;
    col.forEach(c=>{
      cardAt(c.id).style.top=y+"px";
      y+=w*Math.max(.06,step*(c.up?upGap:downGap));
    });
  });
  highlight();
}
function highlight(){
  document.querySelectorAll(".target,.picked").forEach(el=>el.classList.remove("target","picked"));
  const plan=hint||selection||guide?.line[guide.index];
  if(!plan)return;
  if(plan.deal){$("pile").classList.add("target");return}
  const {src,count,dst}=plan;
  const cols=game.state.cols;
  if(!drag?.moving)cols[src].slice(-count).forEach(c=>cardAt(c.id).classList.add("picked"));
  for(const d of dst!=null?[dst]:config.targets?game.destinations(src,count):[]){
    const c=cols[d].at(-1);
    (c?cardAt(c.id):board.children[d]).classList.add("target");
  }
}
function fly(el,from,to,delay,duration){
  const pos=r=>({left:r.left+"px",top:r.top+"px",width:r.width+"px",height:r.height+"px"});
  const clone=el.cloneNode(true);
  clone.removeAttribute("id");
  clone.className="card";
  clone.style.cssText="position:fixed;pointer-events:none;z-index:20;container-type:inline-size";
  document.body.append(clone);
  const a=clone.animate([pos(from),pos(to)],{duration,delay,fill:"both",easing:"ease-out"});
  a.onfinish=()=>clone.remove();
}
function animate(action,previous){
  if(!config.animate||action==="undo")return;
  const {sets,cols}=game.state;
  const pile=$("pile").getBoundingClientRect();
  if(action==="deal")cols.forEach((col,i)=>{
    const c=col.at(-1);
    if(!c||!previous.stock.includes(c))return;
    const el=cardAt(c.id),r=el.getBoundingClientRect();
    const start=tablePoint(pile.left,pile.top),end=tablePoint(r.left,r.top);
    el.animate([{transform:`translate(${start.x-end.x}px,${start.y-end.y}px) scale(.6)`},{transform:"none"}],
      {duration:450,delay:i*70,fill:"backwards",easing:"ease-out"});
  });
  sets.forEach((set,k)=>{
    if(k<previous.sets.length)return;
    const slot=$("sets").children[k],to=slot.getBoundingClientRect();
    const col=board.children[previous.cols.findIndex(col=>col.includes(set[0]))]||board.firstChild;
    const r=col.getBoundingClientRect();
    set.forEach((c,j)=>{
      const el=document.createElement("div");
      el.innerHTML=face(c);
      fly(el,{left:r.left,top:r.top+(col.lastChild?.offsetTop||0)+j*r.width*.14,width:r.width,height:r.width/.735},to,(12-j)*40,500);
    });
  });
}
function clearCelebration(){
  $("celebration")?.remove();
}
panel.addEventListener("close",()=>{if(!panel.open)clearCelebration()});
function celebrate(){
  if(!config.animate||reducedMotion.matches)return;
  const layer=document.createElement("div");
  layer.id="celebration";
  layer.setAttribute("aria-hidden","true");
  document.body.append(layer);
  const cards=game.state.sets.flat();
  const random=(low,high)=>low+Math.random()*(high-low);
  const count=innerWidth<700?18:32;
  const side=Math.random()<.5?-1:1;
  for(let i=0;i<count;i++){
    const el=document.createElement("div");
    el.className="card";
    el.innerHTML=face(cards.splice(Math.floor(Math.random()*cards.length),1)[0]);
    layer.append(el);
    // Launch from both sides in staggered waves. Sample a gravity arc
    // with an independent spin and a slight tilt for each card.
    const direction=i%2?side:-side;
    const origin=direction===1?random(2,18):random(82,98);
    const distance=direction*random(18,89);
    const height=random(64,106);
    const spin=random(-440,440);
    const tilt=random(-52,52);
    const frames=Array.from({length:41},(_,j)=>{
      const t=j/40,x=origin+distance*t,y=112-4*height*t*(1-t);
      return {transform:`translate(${x}vw,${y}vh) translate(-50%,-50%) rotate(${spin*t}deg) rotateY(${tilt*Math.sin(t*7)}deg)`};
    });
    const flight=el.animate(frames,{duration:1850*Math.sqrt(height/100),delay:150+i*54+random(0,90)});
    flight.onfinish=()=>{
      el.remove();
      if(!layer.childElementCount)layer.remove();
    };
  }
}
function clearFlights(){
  clearCelebration();
  document.querySelectorAll("body>.card").forEach(el=>el.remove());
}
let analysis=null,guide=null;
panel.addEventListener("cancel",()=>{analysis=null;giveUpDeal()});
function offerSearch(){
  $("searchStats").hidden=true;
  $("analysisTitle").textContent="Solver stuck";
  $("analysisText").textContent="Search for a win by trying other moves? This runs locally on a copy, including cards revealed by trial moves and deals. Your board stays unchanged.";
  $("searchHere").hidden=false;
  $("searchStart").hidden=!game.history.length;
  $("teach").hidden=true;
  show("analysis");
  // A held Enter key must not activate the dialog's first button (Close).
  $("analysisTitle").focus();
}
function closePanel(){
  analysis=null;
  giveUpDeal();
  panel.close();
}
$("dismissSearch").onclick=closePanel;
$("searchHere").onclick=()=>searchForWin(false);
$("searchStart").onclick=()=>searchForWin(true);
function searchForWin(restart){
  const state=restart?game.history[0].state:game.state;
  const search=analysis=new SpiderAnalysis().search(state);
  $("searchHere").hidden=$("searchStart").hidden=true;
  $("analysisTitle").textContent=restart?"Searching the original deal…":"Searching this position…";
  $("analysisText").textContent="Checking alternatives. Cancel at any time.";
  $("gamesLabel").textContent=restart?"Games tried from the start":"Paths tried from here";
  $("searchStats").hidden=false;
  function report({count,games}){
    $("gamesTried").textContent=games.toLocaleString();
    $("positionsChecked").textContent=count.toLocaleString();
  }
  report({count:0,games:0});
  function advance(){
    if(analysis!==search||!panel.open||$("analysis").hidden)return;
    const deadline=performance.now()+10;
    let step;
    do{step=search.next()}while(!step.done&&performance.now()<deadline);
    report(step.value);
    if(!step.done){
      setTimeout(advance,0);
      return;
    }
    analysis=null;
    const {status,line}=step.value;
    if(status==="won"){
      $("analysisTitle").textContent="Winning sequence found";
      $("analysisText").textContent=line.length+" steps. "+(restart?
        "Starting the guide will restart this deal and reset your score and timer. ":
        "Start from your current board. ")+"Follow the highlights or watch the game play out.";
      $("teach").hidden=false;
      $("teach").onclick=()=>{
        panel.close();
        if(restart)start(game.seed,game.mode);
        guide={line,index:0};
        $("guide").hidden=false;
        render();
        explainMove();
      };
    }else{
      const exhausted=status==="exhausted";
      $("analysisTitle").textContent=exhausted?"No winning sequence":"Search limit reached";
      $("analysisText").textContent=exhausted?
        "All alternatives "+(restart?"from the original deal":"from this position")+" have been exhausted.":
        "Other moves may still lead to a win.";
      $("searchStart").hidden=restart||!game.history.length;
      $("searchHere").hidden=!restart;
    }
  }
  setTimeout(advance,0);
}
function explainMove(){
  const move=guide.line[guide.index];
  hint=null;
  highlight();
  let text="Deal another row";
  if(!move.deal){
    const c=game.state.cols[move.src].at(-move.count);
    text="Move "+label(c.r)+suits[c.s]+(move.count>1?" and "+(move.count-1)+" below it":"")+
      " from column "+(move.src+1)+" to "+(move.dst+1);
  }
  $("instruction").textContent=(guide.index+1)+" / "+guide.line.length+" · "+text;
}
function exitGuide(){
  if(!guide)return;
  guide=null;
  $("guide").hidden=true;
  clearSelection();
  render();
}
$("exitGuide").onclick=exitGuide;
$("step").onclick=()=>{
  const move=guide.line[guide.index];
  if(move.deal)change("deal");
  else change("move",move.src,move.dst,move.count);
};
$("watch").onclick=()=>runSolver(guide.line.slice(guide.index).values());

function requirePlayableBoard(){
  if(panel.open&&!$("analysis").hidden)throw Error("Close the solver dialog before changing the board.");
}
function change(action,...args){
  requirePlayableBoard();
  stopSolver();
  const result=perform(action,...args);
  if(panel.open&&!$("finish").hidden)panel.close();
  if(guide){
    const move=guide.line[guide.index];
    const matched=move.deal?action==="deal":action==="move"&&result.from===move.src&&
      result.to===move.dst&&result.moved===move.count;
    if(matched){
      guide.index++;
      explainMove();
      return result;
    }
    exitGuide();
  }
  checkFinish();
  return result;
}
function perform(action,...args){
  clearSelection();clearFlights();
  const previous={sets:game.state.sets.slice(),stock:game.state.stock.slice(),cols:game.state.cols.map(c=>c.slice())};
  const result=game[action](...args);
  if(panel.open&&action==='undo')panel.close();
  saveRecord();
  hintIndex=0;lastTap=null;message("");
  render();animate(action,previous);
  if(config.sound&&result.ok){
    sounds?.play(action==="deal"?"deal":result.completed>previous.sets.length?"set":"move");
  }
  if(result.won){
    $("result").textContent=result.score+" points in "+result.moves+" moves · "+$("time").textContent;
    show("won");
    if(result.ok)celebrate();
  }
  return result;
}
function start(seed,mode=game.mode){
  requirePlayableBoard();
  analysis=null;
  verifyJob=null;
  exitGuide();
  cancel();clearFlights();
  clearTimeout(finishTimer);
  finishOffered=false;
  game=new Spider(seed,mode);
  if(config.sound)sounds?.play("shuffle");
  saveRecord();
  panel.close();lastTap=null;hintIndex=0;message("");render();
}
// Bound the wait for random deals. Daily and numbered games keep their seed.
const maxDealAttempts=10;
const verificationBudget={1:200000,2:1000000,4:200000};
let verifyJob=null;
function newDeal(seed,mode,roll){
  if(!config.solvable)return start(seed,mode);
  const budget=verificationBudget[mode];
  const attempts=roll?maxDealAttempts:1;
  verifyJob={seed,mode,roll,budget,max:attempts,left:attempts};
  verifyStep();
}
function verifyStep(){
  const job=verifyJob;
  const search=new SpiderAnalysis().search(new Spider(job.seed,job.mode).state,job.budget);
  $("verifyTitle").textContent="Proving deal #"+job.seed;
  $("verifyText").textContent="Asking the solver to prove this deal can be won on a private copy of the board. Your game stays unchanged."+
    (job.roll&&job.max>1?" Deal "+(job.max-job.left+1)+" of "+job.max+".":"");
  $("verifyAttempt").textContent=(job.max-job.left+1)+(job.roll?" / "+job.max:"");
  $("verifyPositions").textContent="0";
  show("verify");
  // A held Enter key must not activate the dialog's only button.
  $("verifyTitle").focus();
  function advance(){
    if(verifyJob!==job||!panel.open||$("verify").hidden)return;
    const deadline=performance.now()+10;
    let step;
    do{step=search.next()}while(!step.done&&performance.now()<deadline);
    if(step.done){
      if(step.value.status==="won"){
        verifyJob=null;
        start(job.seed,job.mode);
        return message("Deal #"+job.seed+" proven solvable");
      }
      if(job.roll&&--job.left>0){
        job.seed=randomSeed();
        return verifyStep();
      }
      verifyJob=null;
      start(job.seed,job.mode);
      return message(job.roll?
        "No provably solvable deal in "+job.max+" tries — dealing #"+job.seed+" unproved":
        "Deal #"+job.seed+" could not be proved solvable — dealing it unproved");
    }
    $("verifyPositions").textContent=step.value.count.toLocaleString();
    setTimeout(advance,0);
  }
  setTimeout(advance,0);
}
function giveUpDeal(){
  if(!verifyJob)return;
  const {seed,mode}=verifyJob;
  verifyJob=null;
  start(seed,mode);
  message("Deal #"+seed+" dealt unproved");
}
$("verifyGiveUp").onclick=giveUpDeal;
let solverTimer=null,finishTimer=null,finishOffered=false;
function checkFinish(){
  clearTimeout(finishTimer);
  if(finishOffered||game.state.end||game.state.stock.length)return;
  const search=new SpiderSolver().winningLine(game.state);
  function advance(){
    if(solverTimer!==null||panel.open||drag||selection)return;
    const deadline=performance.now()+8;
    do{
      const {done,value:line}=search.next();
      if(done){
        if(!line)return;
        finishOffered=true;
        $("finishInfo").textContent="You can win in "+line.length+(line.length===1?" move.":" moves.")+
          " Finish now or cancel to keep playing yourself.";
        $("autoFinish").onclick=()=>{
          panel.close();
          runSolver(line.values());
        };
        show("finish");
        return;
      }
    }while(performance.now()<deadline);
    finishTimer=setTimeout(advance,0);
  }
  finishTimer=setTimeout(advance,350);
}
$("keepPlaying").onclick=()=>panel.close();

function stopSolver(){
  clearTimeout(solverTimer);
  solverTimer=null;
  $("solve").textContent="Solve";
  $("solve").title="Solve from here (S)";
  $("solve").setAttribute("aria-pressed","false");
}
$("solve").onclick=()=>{
  if(solverTimer!==null){cancel();checkFinish();return}
  runSolver(new SpiderSolver().play(game));
};
function runSolver(steps){
  requirePlayableBoard();
  exitGuide();
  clearTimeout(finishTimer);
  cancel();
  message("");
  $("solve").textContent="Stop";
  $("solve").title="Stop solver (S)";
  $("solve").setAttribute("aria-pressed","true");
  function next(){
    const {value:move,done}=steps.next();
    if(done){
      stopSolver();
      offerSearch();
      return;
    }
    if(!move){solverTimer=setTimeout(next,0);return}
    const before=game.state.sets.length;
    const result=move.deal?perform("deal"):move.undo?perform("undo"):perform("move",move.src,move.dst,move.count);
    if(result.won)return;
    if(move.undo)message("Undo · Trying another move");
    const flying=move.deal||result.completed>before;
    solverTimer=setTimeout(next,config.animate&&!move.undo?(flying?1150:260):55);
  }
  next();
}
function cancel(){
  stopSolver();
  clearSelection();
}
function clearSelection(){
  if(drag)drag.cards.forEach(resetPose)
  drag=selection=hint=null;
  highlight();
}
// Undo the table's perspective divide on its local z=0 plane.
function tablePoint(x,y){
  const table=$("table"),style=getComputedStyle(table);
  const m=new DOMMatrixReadOnly(style.transform);
  const [ox,oy]=style.transformOrigin.split(" ").map(parseFloat);
  const sx=x-table.offsetLeft-ox,sy=y-table.offsetTop-oy;
  const localY=sy/(m.m22-sy*m.m24);
  return {x:ox+sx*(1+localY*m.m24)/m.m11,y:oy+localY};
}
function column(x,y){
  const r=board.getBoundingClientRect();
  if(y<r.top-10||y>r.bottom)return -1;
  const localX=tablePoint(x,y).x-tablePoint(r.left,r.bottom).x;
  if(localX< -6||localX>board.clientWidth+6)return -1;
  const gap=parseFloat(getComputedStyle(board).columnGap);
  const index=Math.floor((localX+gap/2)*board.childElementCount/(board.clientWidth+gap));
  return Math.max(0,Math.min(index,board.childElementCount-1));
}
function resetPose(el){
  for(const a of el.getAnimations())if(a.id==="pose")a.cancel();
  el.classList.remove("lift","landing");
  for(const key of ["translate","--rise","--roll","--glint","--light-y"])el.style.removeProperty(key);
}
function liftCards(){
  const side=drag.src<5?-1:1;
  for(const el of drag.cards){
    resetPose(el);
    el.classList.add("lift");
    el.style.setProperty("--rise",1);
    el.style.setProperty("--roll",side);
    if(config.animate)el.animate([
      {"--rise":.45,"--roll":side*.4},{"--rise":1,"--roll":side}
    ],{id:"pose",duration:130,easing:"ease-out"});
  }
}
// Record unprojected positions before a move replaces the board elements.
function dropCards(){
  const {cards,tx,ty}=drag;
  const poses=config.animate?cards.map(el=>{
    const style=getComputedStyle(el);
    return {id:el.id,x:el.parentNode.offsetLeft+tx,y:el.offsetTop+ty,
      rise:+style.getPropertyValue("--rise"),roll:+style.getPropertyValue("--roll"),
      glint:style.getPropertyValue("--glint"),lightY:style.getPropertyValue("--light-y")};
  }):[];
  cards.forEach(resetPose);
  drag=null;
  return poses;
}
function landCards(poses){
  for(const {id,x,y,rise,roll,glint,lightY} of poses){
    const el=$(id);
    if(!el)continue; // Completed runs have their own flight to the foundation.
    const dx=x-el.parentNode.offsetLeft,dy=y-el.offsetTop;
    el.classList.add("landing");
    const a=el.animate([
      {translate:dx+"px "+dy+"px","--rise":rise,"--roll":roll,"--glint":glint,"--light-y":lightY},
      {offset:.68,"--rise":.36,"--roll":-.36*Math.sign(roll)},
      {translate:"0px 0px","--rise":0,"--roll":0}
    ],{id:"pose",duration:220,easing:"cubic-bezier(.25,.55,.42,1)"});
    a.onfinish=()=>el.classList.remove("landing");
  }
}
board.onpointerdown=e=>{
  if(e.button!==0||drag)return;
  const col=e.target.closest(".col");
  if(!col)return;
  const src=+col.dataset.col;
  if(selection&&game.legal(selection.src,src,selection.count)){
    change("move",selection.src,src,selection.count);return;
  }
  cancel();
  const el=e.target.closest(".up");
  if(!el)return;
  const cards=[...col.children].slice(+el.dataset.index);
  if(cards.length>game.run(src)){message("Move a descending run of one suit");return}
  selection={src,count:cards.length};
  drag={...selection,cards,origin:tablePoint(e.clientX,e.clientY),id:e.pointerId,x:e.clientX,y:e.clientY,dx:0,dy:0,tx:0,ty:0};
  board.setPointerCapture(e.pointerId);
  liftCards();
  highlight();
};
board.onpointermove=e=>{
  if(drag?.id!==e.pointerId)return;
  drag.dx=e.clientX-drag.x;drag.dy=e.clientY-drag.y;
  if(!drag.moving&&Math.hypot(drag.dx,drag.dy)<5)return;
  if(!drag.moving){
    drag.moving=true;
    lastTap=null;
    highlight();
  }
  const point=tablePoint(e.clientX,e.clientY);
  drag.tx=point.x-drag.origin.x;
  drag.ty=point.y-drag.origin.y;
  for(const el of drag.cards){
    el.style.translate=drag.tx+"px "+drag.ty+"px";
    if(config.lighting){
      el.style.setProperty("--glint",Math.min(96,Math.max(4,20+drag.src*60/9+60*drag.tx/innerWidth))+"%");
      el.style.setProperty("--light-y",Math.min(95,Math.max(32,50+80*drag.ty/innerHeight))+"%");
    }
  }
};
function release(){
  const {src,count,x,y,dx,dy,moving}=drag;
  const poses=dropCards();
  if(moving){
    const dst=column(x+dx,y+dy);
    if(game.legal(src,dst,count))change("move",src,dst,count);
    else cancel();
    landCards(poses);
    return;
  }
  const t=performance.now();
  if(config.auto||(lastTap&&t-lastTap.t<350&&Math.hypot(x-lastTap.x,y-lastTap.y)<=8)){
    const dst=game.destinations(src,count)[0];
    if(dst!=null)change("move",src,dst,count);
    else cancel();
    lastTap=null;
  }else lastTap={x,y,t};
  landCards(poses);
}
let blurred=false;
window.onblur=()=>blurred=true;
window.onfocus=()=>{blurred=false;if(drag)release()};
board.onpointerup=e=>{if(!blurred&&drag?.id===e.pointerId)release()};
board.onpointercancel=cancel;
document.oncontextmenu=e=>{e.preventDefault();cancel()};
window.onresize=()=>{cancel();clearFlights();render()};
// The video drives the light for the first ten seconds. Continue its clock
// on the live board, preserving the leaf position across pauses.
let inIntro=config.animate&&!reducedMotion.matches;
let breezeTime=10,breezeTimer;
function syncBreeze(){
  const moving=!inIntro&&config.lighting&&config.animate&&!reducedMotion.matches&&!document.hidden;
  if(!moving){
    clearInterval(breezeTimer);
    breezeTimer=undefined;
  }else if(breezeTimer===undefined){
    let last=performance.now();
    breezeTimer=setInterval(()=>{
      const now=performance.now();
      breezeTime+=(now-last)/1000;
      last=now;
      drawSunlight(breezeTime,1);
    },40);
  }
}
document.addEventListener("visibilitychange",syncBreeze);
reducedMotion.addEventListener("change",syncBreeze);
function apply(){
  if(config.lighting&&!document.body.style.getPropertyValue("--card-light"))bakeLighting();
  document.body.dataset.light=config.lighting;
  syncBreeze();
  document.body.dataset.felt=config.felt;
  document.body.dataset.back=config.back;
  $("sound").innerHTML=icon(config.sound?"sound":"mute");
  $("sound").setAttribute("aria-pressed",config.sound);
  try{localStorage.spiderPrefs=JSON.stringify(config)}catch{}
  $("archive").hidden=!config.record;
  saveRecord();
  render();
}
for(const key of Object.keys(config)){
  if(key==="sound")continue;
  const input=$(key),prop=input.type==="checkbox"?"checked":"value";
  input[prop]=config[key];
  input.onchange=()=>{config[key]=input[prop];apply()};
}
$("sound").onclick=()=>{
  config.sound=!config.sound;
  if(config.sound){
    enableAudio();
    sounds?.play("move");
  }else sounds?.stop();
  apply();
};
$("expand").onclick=async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen()}
  catch{message("Fullscreen unavailable")}
};
$("settings").onclick=()=>show("prefs");
$("close").onclick=closePanel;
$("help").onclick=()=>show("rules");
$("restart").onclick=()=>show("again");
$("reset").onclick=()=>start(game.seed);
// Separate archives keep single-suit exports compatible with replay_record.py.
function archiveKey(){return "spiderHistory-"+game.mode}
function saveRecord(){
  if(!config.record)return;
  try{
    const archive=JSON.parse(localStorage.getItem(archiveKey())||"[]");
    if(!game.recordId)game.recordId=crypto.randomUUID();
    let index=archive.findIndex(item=>item.id===game.recordId);
    if(index<0)index=archive.length;
    const lines=game.record().trim().split("\n").slice(index?1:0).map(line=>{
      const event=JSON.parse(line);
      if(event.episode)event.episode=index+1;
      return JSON.stringify(event);
    });
    archive[index]={id:game.recordId,text:lines.join("\n")+"\n"};
    localStorage.setItem(archiveKey(),JSON.stringify(archive));
    $("archive").textContent="Download saved games ("+game.mode+" suit"+(game.mode===1?"":"s")+")";
  }catch{
    message("Unable to save records. Check browser storage.");
  }
}
$("archive").onclick=()=>{
  const games=JSON.parse(localStorage.getItem(archiveKey())||"[]");
  download(games.map(g=>g.text).join(""),"archive-"+game.mode);
};
$("export").onclick=()=>download(game.record(),game.seed);
function download(text,name){
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([text],{type:"application/x-ndjson"}));
  a.download="spider-"+name+".jsonl";a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
$("kind").onchange=()=>{
  $("seed").hidden=$("seed").disabled=$("kind").selectedIndex!==2;
  $("seed").required=!$("seed").hidden;
};
function newDialog(){
  $("new").elements.suits.value=game.mode;
  $("kind").selectedIndex=0;
  $("kind").onchange();
  $("seed").value=game.seed;
  show("new");
}
document.querySelectorAll("[data-action=new]").forEach(b=>b.onclick=newDialog);
$("new").onsubmit=e=>{
  e.preventDefault();
  const daily=Number(new Date().toISOString().slice(0,10).replaceAll("-",""));
  const kind=$("kind").selectedIndex;
  newDeal([randomSeed(),daily,+$("seed").value][kind],+$("new").elements.suits.value,kind===0);
};
$("deal").onclick=()=>{try{change("deal")}catch(e){message(e.message)}};
$("undo").onclick=()=>change("undo");
$("redo").onclick=()=>change("undo",true);
$("hint").onclick=()=>{
  if(guide){explainMove();return}
  cancel();
  const hints=game.hints();
  if(!hints.length)return message("No moves available. Try undo.");
  hint=hints[hintIndex++%hints.length];highlight();
  message(hint.deal?"Deal another row":"Column "+(hint.src+1)+" → "+(hint.dst+1));
};
document.onkeydown=e=>{
  if(!$("skipIntro").hidden){
    if(e.key==="Escape")$("skipIntro").click();
    return;
  }
  if(panel.open||e.altKey||e.ctrlKey||e.metaKey||e.repeat)return;
  const action={d:"deal",n:"mode",u:"undo",r:"redo",h:"hint",s:"solve"}[e.key.toLowerCase()];
  if(action)$(action).click();
  if(e.key==="Escape"){exitGuide();cancel()}
};
apply();
function playIntro(){
  const film=$("film"),video=$("arrival"),skip=$("skipIntro"),table=$("table");
  const header=document.querySelector("header"),main=document.querySelector("main");
  // Camera tracks measured on beach.mp4 (30 fps, coordinates at 960 x 540).
  // Frame, top left x/y, top width/rise, left edge dx/dy, bottom width.
  const feltTrack=[
    [0,545,273,46,-1,4,8,48],[10,545,274,50,0,4,9,50],
    [20,543,276,54,0,3,8,57],[30,541,278,58,-1,4,8,60],
    [40,537,280,62,-1,4,8,64],[50,529,281,64,-1,4,9,68],
    [60,515,283,68,-1,4,9,72],[70,499,285,72,-2,5,10,75],
    [80,481,288,78,-3,4,10,84],[90,463,292,84,-4,5,10,91],
    [100,444,296,93,-4,5,10,96],[110,421,299,101,-5,5,10,109],
    [120,397,300,113,-5,5,10,121],[130,379,298,130,-5,3,11,137],
    [140,369,293,139,-5,1,12,153],[150,367,285,155,-4,-4,14,174],
    [160,369,275,173,-3,-9,16,197],[170,372,264,191,-3,-14,20,227],
    [180,370,252,215,-1,-22,27,262],[185,367,248,226,0,-27,30,280],
    [190,360,245,240,0,-30,34,300],[195,352,242,256,0,-33,40,322],
    [200,344,237,272,0,-40,51,352],[205,332,231,296,0,-48,65,392],
    [210,313,223,334,0,-54,86,442],[215,287,212,386,0,-59,111,504],
    [220,260,199,440,0,-64,144,568],[225,230,183,500,0,-65,181,630],
    [230,203,166,554,0,-68,221,690],[235,174,150,612,0,-64,258,740],
    [240,152,135,656,0,-63,292,782],[245,129,122,702,0,-57,322,816],
    [250,110,111,740,0,-50,347,840],[257,89,100,782,0,-43,373,868]
  ];
  const scenery=$("scenery"),cloth=$("introFelt");
  let videoFrame,lastFrame;
  function paintScene(n){
    if(n===lastFrame)return;
    lastFrame=n;
    if(config.lighting){
      const time=n/30;
      const {y,z}=camera(Math.min(1,time/settle));
      // Normalize the viewing cosine to the final camera position.
      const end=camera(1);
      drawSunlight(time,y/Math.hypot(y,z)*Math.hypot(end.y,end.z)/end.y,1);
    }
    const i=feltTrack.findIndex(key=>key[0]>n);
    scenery.hidden=i<1;
    if(scenery.hidden)return;
    const a=feltTrack[i-1],b=feltTrack[i],t=(n-a[0])/(b[0]-a[0]);
    const [,x,y,w,rise,dx,dy,bottom]=a.map((v,j)=>v+(b[j]-v)*t);
    // Perspective divide widens the near edge to match the filmed table.
    const k=w/bottom,W=cloth.offsetWidth,H=cloth.offsetHeight;
    cloth.style.transform=`matrix3d(${w/W},${rise/W},0,0,
      ${((x+dx)*k-x)/H},${((y+dy)*k-y)/H},0,${(k-1)/H},0,0,1,0,${x},${y},0,1)`;
  }
  function onVideoFrame(now,metadata){
    paintScene(Math.round(metadata.mediaTime*30));
    videoFrame=video.requestVideoFrameCallback(onVideoFrame);
  }
  const duration=10,settle=9.45;
  const animations=[];
  let frame;
  function playGame(){
    if(skip.hidden)return;
    cancelAnimationFrame(frame);
    for(const animation of animations)animation.cancel();
    video.pause();
    if(videoFrame!==undefined)video.cancelVideoFrameCallback(videoFrame);
    film.hidden=skip.hidden=true;
    inIntro=false;
    if(config.lighting)drawSunlight(breezeTime,1);
    syncBreeze();
    header.inert=table.inert=false;
    document.body.classList.remove("arriving");
    game.start=Date.now();
    game.log[0].ts=game.start/1000;
    saveRecord();
    tick();
    setInterval(tick,500);
  }
  skip.hidden=film.hidden=false;
  header.inert=table.inert=true;
  document.body.classList.add("arriving");
  skip.onclick=video.onerror=video.onended=playGame;

  function smooth(x){
    x=Math.max(0,Math.min(1,x));
    return x*x*(3-2*x);
  }
  function camera(q){
    return {y:1.18+2.82*smooth((q-.65)/.35),z:.85+22.15*(1-q)**1.67};
  }

  // Match the film's lens and table dimensions until the live deal takes over.
  // The last keyframe uses the normal responsive CSS transform.
  function compose(){
    const height=Math.max(innerHeight,innerWidth*9/16);
    const center=table.offsetTop+table.offsetHeight/2;
    const keys=[];
    for(let i=0;i<=30;i++){
      const time=6.5+1.25*i/30,q=time/settle;
      const {y,z}=camera(q);
      const lens=height*(.88+1.82*smooth((q-.69)/.31));
      const scale=lens/Math.hypot(y,z);
      const dy=innerHeight/2-center+height*(-.02+.048*smooth((q-.75)/.25));
      keys.push({offset:time/duration,transform:`translateY(${dy}px) perspective(${lens}px)
        rotateX(${Math.atan2(z,y)}rad) scale(${2.6*scale/table.offsetWidth},${1.29*scale/table.offsetHeight})`});
    }
    keys.at(-1).easing="ease-out";
    const view="translateY(0px) "+getComputedStyle(table).getPropertyValue("--view");
    keys.push({offset:(innerWidth<innerHeight?8.75:settle)/duration,transform:view},{offset:1,transform:view});
    return keys;
  }
  function track(element,keys){
    const animation=element.animate(keys,{duration:duration*1000,fill:"both"});
    animation.pause();
    animations.push(animation);
  }
  function fade(element,start,end,from=0){
    track(element,[{offset:0,opacity:from},{offset:start/duration,opacity:from},
      {offset:end/duration,opacity:1-from},{offset:1,opacity:1-from}]);
  }
  function layout(){
    for(const animation of animations)animation.cancel();
    animations.length=0;
    scenery.style.transform=`translate(-50%,-50%) scale(${Math.max(innerWidth/960,innerHeight/540)})`;
    track(table,compose());
    fade(table,6.5,7.19);
    fade(main,innerWidth<innerHeight?8.58:7.63,9.31);
    fade(film,7.56,8.56,1);
    fade(header,8.31,9.44);
    fade(skip,8,8.75,1);
  }
  let width=0,height=0;
  function sync(){
    if(width!==innerWidth||height!==innerHeight){
      width=innerWidth;height=innerHeight;
      layout();
    }
    if(!video.requestVideoFrameCallback&&video.readyState>=2)paintScene(Math.floor(video.currentTime*30));
    for(const animation of animations)animation.currentTime=video.currentTime*1000;
    frame=requestAnimationFrame(sync);
  }
  sync();
  video.src="beach.mp4";
  if(video.requestVideoFrameCallback)videoFrame=video.requestVideoFrameCallback(onVideoFrame);
  video.play().catch(playGame);
}
if(inIntro)playIntro();
else setInterval(tick,500);
