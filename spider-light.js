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
      const blur=felt?1.85:.68;
      const key=panel(a+1.65,b+.42,.36,1.35,blur);
      const rim=panel(a-1.92,b-.28,.12,1.65,blur*.72);
      const windowLight=felt?panel(a+1.6,b+.25,.82,1.18,.38)*Math.min(1,Math.abs(a+1.6)*6,Math.abs(b+.25)*6):0;
      // Narrow strips beside the diffuse panels catch the laminate as it tilts.
      const strip=felt?0:panel(a+.96,b+.42,.045,1.3,.16);
      const edge=felt?0:panel(a-1.42,b-.28,.025,1.55,.12);
      const warm=key+windowLight*.72+strip*.85,cool=rim*.72+edge*.9;
      const light=warm+cool;
      const mix=cool/(light||1);
      const p=4*(j*W+i);
      pixels.data[p]=255-81*mix;
      pixels.data[p+1]=238-19*mix;
      pixels.data[p+2]=197+58*mix;
      pixels.data[p+3]=light*(felt?49:118);
    }
    ctx.putImageData(pixels,0,0);
    document.body.style.setProperty(felt?"--felt-light":"--card-light",'url("'+canvas.toDataURL()+'")');
  }
}
