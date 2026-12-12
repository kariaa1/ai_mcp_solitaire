"use strict";

// Bake two transparent lighting layers once. Dragging only moves the crop
// of the card reflection, so there's no render loop or GPU requirement.
function bakeLighting(){
  const canvas=document.createElement("canvas");
  const ctx=canvas.getContext("2d");
  if(!ctx)return;

  // Rectangular ceiling lights with softer edges on the rougher felt.
  function panel(x,y,w,h,blur){
    const d=Math.hypot(Math.max(0,Math.abs(x)-w),Math.max(0,Math.abs(y)-h));
    const t=Math.min(1,d/blur);
    return 1-t*t*(3-2*t);
  }
  for(const felt of [true,false]){
    const W=canvas.width=448,H=canvas.height=256;
    const pixels=ctx.createImageData(W,H);
    for(let j=0;j<H;j++)for(let i=0;i<W;i++){
      const x=(i/W-.5)*3.5,y=(j/H-.5)*2;
      // Trace a ray from the eye at (0,0,4) to the plane or gently
      // curved laminate, then reflect it about the local normal.
      const bend=felt?0:.085;
      const z=-bend*(x*x+y*y)/2;
      const nx=bend*x,ny=bend*y;
      const k=2*(nx*x+ny*y+z-4)/(1+nx*nx+ny*ny);
      const distance=(3-z)/(z-4-k);
      const u=x+distance*(x-k*nx),v=y+distance*(y-k*ny);
      const a=.83*u+.558*v,b=.83*v-.558*u;
      const blur=felt?1.85:.56;
      const key=panel(a+1.65,b+.42,.36,1.35,blur);
      const rim=panel(a-1.92,b-.28,.12,1.65,blur*.72);
      const windowLight=felt?panel(a+1.6,b+.25,.82,1.18,.38)*Math.min(1,Math.abs(a+1.6)*6,Math.abs(b+.25)*6):0;
      const light=key+rim*.72+windowLight*.72;
      const p=4*(j*W+i);
      pixels.data[p]=key>rim?255:174;
      pixels.data[p+1]=key>rim?238:219;
      pixels.data[p+2]=key>rim?197:255;
      pixels.data[p+3]=light*(felt?49:94);
    }
    ctx.putImageData(pixels,0,0);
    document.body.style.setProperty(felt?"--felt-light":"--card-light",'url("'+canvas.toDataURL()+'")');
  }
}
