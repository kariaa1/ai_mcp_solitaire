"use strict";

// The two occluders come from beach.mp4. The alpha mask isolates the palm
// shadow on the sand at 2.80s (1920x1080 crop 322x272 at 1256,808).
const palmShadow=new Image();
palmShadow.onload=()=>{
  // The static board may have rendered before the local asset decoded.
  if(document.body.dataset.light==="true"&&!document.body.classList.contains("arriving"))
    drawSunlight(10,1);
};
palmShadow.src="palm-shadow.png";

// Rear-left bamboo support above table height, traced at 5.85s in the
// 96x440 crop at 582,144. Keep the taper and the bindings near the beam.
const rearPost=new Path2D(`M0 26 L42 26 45 60 48 61 48 80 46 81 50 131
  54 196 56 198 55 201 59 262 61 264 60 267 62 286 64 288 64 303
  24 303 23 288 25 286 23 266 21 264 22 262 18 201 16 198 17 196
  13 131 1 98 0 81 Z`);

// Project sunlight onto the table and cards. Only the direct light is blocked,
// leaving the ambient felt color visible even in the deepest shade.
function drawSunlight(time,view,sway=.25){
  const table=document.querySelector(".inset .sunlight");
  const ctx=table.getContext("2d");
  if(!ctx)return;
  ctx.save();
  ctx.clearRect(0,0,table.width,table.height);
  ctx.scale(.5,.5);
  // A low viewing angle puts the broad reflection near the far rail.
  const sun=ctx.createRadialGradient(225-95*view,170*view-75,0,130,95,850);
  sun.addColorStop(0,"rgba(255,235,184,"+(.23-.08*view)+")");
  sun.addColorStop(.55,"#ffdf9419");
  sun.addColorStop(1,"#ffdf9400");

  // Project the post from the rear-left deck corner along the sunlight.
  // Rectify the camera lean using the post center at the beam and rail.
  // Draw off-canvas so only the soft shadows contribute to the mask.
  ctx.save();
  ctx.translate(-1200,0);
  ctx.shadowOffsetX=600;
  ctx.shadowBlur=10;
  ctx.shadowColor="rgba(0,0,0,.54)";
  ctx.fillStyle="black";
  ctx.save();
  ctx.translate(-325,-555);
  ctx.transform(1.15,-1.96,-4.55,-3.45,0,0);
  ctx.transform(1,0,-23/277,1,0,0);
  ctx.translate(-44,-303);
  ctx.fill(rearPost);
  ctx.restore();

  // Project the photographed fronds as one canopy. Their shared stem stays
  // outside the upper-left edge while the tips move with the breeze.
  if(palmShadow.naturalWidth){
    ctx.translate(-35,-180);
    ctx.rotate(sway*(.045*Math.sin(time*2.35)+.015*Math.sin(time*.67)));
    ctx.transform(1.55,.05,sway*.12*Math.sin(time*1.6),2.65,0,0);
    ctx.shadowBlur=6;
    ctx.shadowColor="rgba(0,0,0,.68)";
    ctx.drawImage(palmShadow,0,0);
  }
  ctx.restore();
  ctx.globalCompositeOperation="source-out";
  ctx.fillStyle=sun;
  ctx.fillRect(0,0,960,540);
  ctx.restore();

  // Copy the same light field to the filmed plane during the crossfade.
  if(time<8.56){
    const film=document.querySelector("#introFelt .sunlight").getContext("2d");
    film.globalCompositeOperation="copy";
    film.drawImage(table,0,0);
  }
}

// Card reflections can be reused as the cards move.
function bakeLighting(){
  const canvas=document.createElement("canvas");
  const ctx=canvas.getContext("2d");
  if(!ctx)return;
  drawSunlight(10,1);
  const W=canvas.width=448,H=canvas.height=256;
  const pixels=ctx.createImageData(W,H);
  for(let j=0;j<H;j++)for(let i=0;i<W;i++){
    const x=(i/W-.5)*3.5,y=(j/H-.5)*2;
    // Reflect the view ray about the curved card normal toward the sun.
    const bend=.085,z=-bend*(x*x+y*y)/2;
    const nx=bend*x,ny=bend*y;
    const k=2*(nx*x+ny*y+z-4)/(1+nx*nx+ny*ny);
    const distance=(3-z)/(z-4-k);
    const u=x+distance*(x-k*nx),v=y+distance*(y-k*ny);
    const d=(u+1.65)**2+(v+1.1)**2;
    const p=4*(j*W+i);
    pixels.data[p]=255;
    pixels.data[p+1]=238;
    pixels.data[p+2]=197;
    pixels.data[p+3]=100*Math.exp(-d/3)+90*Math.exp(-d/.13);
  }
  ctx.putImageData(pixels,0,0);
  document.body.style.setProperty("--card-light",'url("'+canvas.toDataURL()+'")');
}
