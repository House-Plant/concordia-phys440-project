(()=>{
  const {geoOrthographic,geoPath,geoGraticule10}=d3;
  const {feature}=topojson;
  const root=document.getElementById('orbital-observatory-mainline');
  const data=JSON.parse(root.querySelector('#ob-data').textContent);
  const topology=JSON.parse(root.querySelector('#ob-land').textContent);
  const land=feature(topology,topology.objects.land);
  const canvas=root.querySelector('#ob-globe'), ctx=canvas.getContext('2d');
  const time=root.querySelector('#ob-time'), population=root.querySelector('#ob-pop'), size=root.querySelector('#ob-size'), speed=root.querySelector('#ob-speed'), play=root.querySelector('#ob-play');
  const nextEvent=root.querySelector('#ob-next-event');
  const impactScope=root.querySelector('#ob-impact-scope');
  const frames=data.frames, edges=data.shellEdgesKm, last=frames.at(-1).y, first=frames[0].y;
  const fmt=new Intl.NumberFormat('en',{maximumFractionDigits:0});
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let year=first, playing=false, yaw=-22, previous=0, lastLabel=0, width=0, height=0, palette={}, animationId;
  const probe=document.createElement('span'); probe.style.display='none'; root.append(probe);
  const sampler=document.createElement('canvas');sampler.width=sampler.height=1;
  const sample=sampler.getContext('2d',{willReadFrequently:true});
  function rgb(color){sample.clearRect(0,0,1,1);sample.fillStyle=color;sample.fillRect(0,0,1,1);return [...sample.getImageData(0,0,1,1).data];}
  function resolve(token,fallback){
    if(!getComputedStyle(root).getPropertyValue(token).trim())return fallback;
    probe.style.color=`var(${token})`;return getComputedStyle(probe).color;
  }
  const tintCache=new Map();
  function tint(color,opacity){const key=color+opacity;if(tintCache.has(key))return tintCache.get(key);const c=rgb(color),value=`rgba(${c[0]},${c[1]},${c[2]},${opacity})`;tintCache.set(key,value);return value;}
  function colors(){
    const fg=resolve('--foreground',getComputedStyle(root).color),c=rgb(fg);
    const dark=(c[0]*.2126+c[1]*.7152+c[2]*.0722)>145;
    const lightness=dark?69:40;
    // Keep essential category identity chromatic even in monochrome host themes.
    // Lightness follows the host theme; scene hues carry physical/category meaning.
    function tone(token,hue,saturation=78){
      const existing=resolve(token,''),v=existing?rgb(existing):[0,0,0];
      return existing&&Math.max(...v.slice(0,3))-Math.min(...v.slice(0,3))>35?existing:`hsl(${hue} ${saturation}% ${lightness}%)`;
    }
    palette={fg,muted:resolve('--muted-foreground',fg),surface:resolve('--background',`hsl(215 10% ${dark?8:97}%)`),line:resolve('--border',tint(fg,.2)),blue:tone('--blue',210),land:tone('--green',148,45),debris:tone('--viz-series-1',197),active:tone('--viz-series-2',151),derelict:tone('--viz-series-3',36),catastrophic:tone('--red',7,88)};
    palette.ocean=`hsl(213 74% ${dark?33:41}%)`;palette.oceanDeep=`hsl(222 65% ${dark?9:15}%)`;
    root.querySelector('#ob-key-active').style.backgroundColor=palette.active;
    root.querySelector('#ob-key-derelict').style.backgroundColor=palette.derelict;
    root.querySelector('#ob-key-debris').style.backgroundColor=palette.debris;
    root.querySelector('#ob-key-catastrophic').style.backgroundColor=palette.catastrophic;
  }
  colors();
  // Deterministic tracers are visual samples, never simulated object trajectories.
  let seed=84721;
  function random(){seed=(Math.imul(seed,1664525)+1013904223)>>>0; return seed/4294967296;}
  const tracers=Array.from({length:edges.length-1},(_,s)=>Array.from({length:3},(_,p)=>Array.from({length:56},()=>({phase:random()*Math.PI*2,node:random()*Math.PI*2,inc:Math.acos(2*random()-1),jitter:random()}))));
  const maxCount=Math.max(...frames.flatMap(f=>f.v.flatMap(v=>[v[0],v[1],v[2]+v[3]+v[4]])));
  const volumes=edges.slice(0,-1).map((e,s)=>4*Math.PI/3*((data.earthRadiusKm+edges[s+1])**3-(data.earthRadiusKm+e)**3));
  let maxDensity=1;
  function amounts(v){
    const debris=size.value==='small'?v[2]:size.value==='medium'?v[3]:size.value==='large'?v[4]:v[2]+v[3]+v[4];
    return [population.value==='all'||population.value==='active'?v[0]:0,population.value==='all'||population.value==='derelict'?v[1]:0,population.value==='all'||population.value==='debris'?debris:0];
  }
  function densityScale(){maxDensity=0;for(const f of frames) f.v.forEach((v,s)=>{maxDensity=Math.max(maxDensity,amounts(v).reduce((a,b)=>a+b,0)/volumes[s]);});maxDensity=Math.max(maxDensity,1e-20);}
  function frameIndex(){
    let lo=0,hi=frames.length-1;
    while(lo<hi){const mid=Math.ceil((lo+hi)/2);if(frames[mid].y<=year)lo=mid;else hi=mid-1;}
    // Histograms are discrete snapshots. Playback holds each sampled endpoint.
    return lo;
  }
  function current(){return frames[frameIndex()];}
  const scopeData={};
  for(const [name,column] of [['all',1],['active',5]]){
    let total=0;const cumulative=[],counts=[],next=[];
    for(const e of data.events){const n=e.s.reduce((sum,row)=>sum+row[column],0);counts.push(n);total+=n;cumulative.push(total);}
    let following=-1;for(let i=counts.length-1;i>=0;i--){next[i]=following;if(counts[i]>0)following=i;}
    scopeData[name]={column,cumulative,counts,next};
  }
  function scopedCount(row){return row[scopeData[impactScope.value].column];}
  // Independent deterministic spatial samples. Never attach impact flashes to
  // the long-lived population tracers or reuse a shell's single angular point.
  function hash32(n){n=Math.imul(n^(n>>>16),0x7feb352d);n=Math.imul(n^(n>>>15),0x846ca68b);return (n^(n>>>16))>>>0;}
  let burstCacheKey='',cachedBursts=[];
  function burstSamples(idx,lifetime){
    const cacheKey=`${idx}:${impactScope.value}:${lifetime}`;
    if(cacheKey===burstCacheKey){for(const b of cachedBursts)b.progress=Math.max(0,year-b.birth)/lifetime;return cachedBursts;}
    const bins=[];
    for(let i=idx;i>=0&&year-data.events[i].b<lifetime;i--){
      const e=data.events[i],progress=Math.max(0,year-e.b)/lifetime;
      for(const row of e.s){const n=scopedCount(row);if(!n)continue;
        const count=Math.min(n,3,1+Math.floor(Math.log10(n+1)));
        for(let k=0;k<count;k++){
          const key=hash32(Math.imul(i+1,73856093)^Math.imul(row[0]+1,19349663)^Math.imul(k+1,83492791));
          const z=2*hash32(key+1)/4294967296-1,angle=2*Math.PI*hash32(key+2)/4294967296,radial=Math.sqrt(1-z*z);
          bins.push({s:row[0],n,progress,birth:e.b,key,x:radial*Math.cos(angle),y:radial*Math.sin(angle),z,jitter:hash32(key+3)/4294967296});
        }
      }
    }
    bins.sort((a,b)=>a.key-b.key);
    const perShell=new Map(),selected=[];
    for(const b of bins){const n=perShell.get(b.s)||0;if(n>=8)continue;selected.push(b);perShell.set(b.s,n+1);if(selected.length===48)break;}
    burstCacheKey=cacheKey;cachedBursts=selected;return selected;
  }
  function save(){
    const api=window.openai;
    if(api?.setWidgetState)api.setWidgetState({modelContent:{source:data.originalSource,year:Number(year.toFixed(2)),population:population.value,debrisSize:size.value,impactScope:impactScope.value},privateContent:{speed:speed.value,yaw}}).catch(()=>{});
  }
  function apply(state){
    const m=state?.modelContent,p=state?.privateContent;
    if(m&&m.source!==data.originalSource)return;
    if(m){if(Number.isFinite(m.year))year=Math.max(first,Math.min(last,m.year));if(['all','active','derelict','debris'].includes(m.population))population.value=m.population;if(['all','small','medium','large'].includes(m.debrisSize))size.value=m.debrisSize;}
    if(m&&['all','active'].includes(m.impactScope))impactScope.value=m.impactScope;
    if(p){if(['1','5','10'].includes(p.speed))speed.value=p.speed;if(Number.isFinite(p.yaw))yaw=p.yaw;}
  }
  apply(window.openai?.widgetState);
  function labels(announce=false){
    const f=current(), sums=[0,0,0];for(const v of f.v)amounts(v).forEach((n,p)=>sums[p]+=n);
    root.querySelector('#ob-year').textContent=`Year ${year.toFixed(2)}`;
    root.querySelector('#ob-time-value').textContent=year.toFixed(2);time.value=year;
    size.disabled=population.value==='active'||population.value==='derelict';
    root.querySelector('#ob-counts').innerHTML=['Active','Derelict','Debris'].map((name,p)=>`<span${population.value!=='all'&&population.value!==name.toLowerCase()?' hidden':''}>${name} <strong style="font-weight:500">${fmt.format(sums[p])}</strong></span>`).join('')+`<span class="text-muted">Snapshot: year ${f.y.toFixed(2)}</span>`;
    const idx=frameIndex(),e=data.events[idx],scope=scopeData[impactScope.value],cats=scope.counts[idx],noncats=e.s.reduce((n,row)=>n+row[2],0),fragments=e.s.reduce((n,row)=>n+row[3],0);
    const qualifier=impactScope.value==='active'?' involving active satellites':'';
    root.querySelector('#ob-events').textContent=`${fmt.format(cats)} catastrophic${qualifier} · ${fmt.format(noncats)} non-catastrophic (all types) · ${fmt.format(fragments)} total fragments created`;
    root.querySelector('#ob-interval').textContent=`Recorded interval: years ${e.a.toFixed(2)}–${e.b.toFixed(2)}`;
    root.querySelector('#ob-total-catastrophic').textContent=`${fmt.format(scope.cumulative[idx])} catastrophic impacts so far${qualifier}`;
    if(impactScope.value==='active'&&!f.v.some(v=>v[0]>0))root.querySelector('#ob-total-catastrophic').textContent+=' · no active satellites remain';
    const duration=e.b-e.a,all=e.s.reduce((n,row)=>n+row[4],0);
    root.querySelector('#ob-rate').textContent=`All collision activity: ${fmt.format(duration>0?all/duration:0)} events / year · ${year<data.growthYears?'launches continue':'launches stopped at year '+data.growthYears}`;
    nextEvent.disabled=scope.next[idx]<0;
    play.textContent=playing?'Pause':year>=last?'Replay':'Play';
    canvas.setAttribute('aria-label',`Earth at simulation year ${year.toFixed(2)}; ${fmt.format(sums[0])} active satellites, ${fmt.format(sums[1])} derelicts and ${fmt.format(sums[2])} selected debris objects. Locations are illustrative.`);
    if(announce)root.querySelector('#ob-status').textContent=`Year ${year.toFixed(2)}. ${fmt.format(sums.reduce((a,b)=>a+b,0))} selected objects.`;
  }
  const projection=geoOrthographic(), graticule=geoGraticule10();
  function globe(cx,cy,r){
    projection.translate([cx,cy]).scale(r).rotate([yaw,-19]).clipAngle(90);
    const path=geoPath(projection,ctx);
    ctx.save();ctx.beginPath();ctx.arc(cx,cy,r+2,0,Math.PI*2);ctx.fillStyle=palette.blue;ctx.globalAlpha=.13;ctx.shadowColor=palette.blue;ctx.shadowBlur=20;ctx.fill();ctx.restore();
    ctx.save();ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);ctx.clip();
    const ocean=ctx.createRadialGradient(cx-r*.38,cy-r*.4,r*.08,cx,cy,r*1.15);
    ocean.addColorStop(0,palette.ocean);ocean.addColorStop(1,palette.oceanDeep);ctx.fillStyle=ocean;ctx.fillRect(cx-r,cy-r,r*2,r*2);
    ctx.beginPath();path(land);ctx.fillStyle=palette.land;ctx.globalAlpha=.9;ctx.fill();ctx.globalAlpha=1;
    const night=ctx.createLinearGradient(cx-r*.55,cy-r*.8,cx+r,cy+r*.5);
    night.addColorStop(0,tint(palette.oceanDeep,0));night.addColorStop(.5,tint(palette.oceanDeep,.1));night.addColorStop(1,tint(palette.oceanDeep,.87));ctx.fillStyle=night;ctx.fillRect(cx-r,cy-r,r*2,r*2);
    ctx.beginPath();path(graticule);ctx.strokeStyle=palette.fg;ctx.globalAlpha=.13;ctx.lineWidth=.6;ctx.stroke();
    ctx.restore();
    ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);ctx.strokeStyle=palette.blue;ctx.globalAlpha=.5;ctx.lineWidth=1;ctx.stroke();ctx.globalAlpha=1;
  }
  function render(){
    if(!width||!height)return;
    ctx.clearRect(0,0,width,height);
    const cx=width/2,cy=height/2,r=Math.min(width*.23,height*.235), unit=(h)=>r*(1+2.5*h/data.earthRadiusKm);
    const f=current(), points=[], yawRad=yaw*Math.PI/180, tilt=-19*Math.PI/180;
    function project(x,y,z){
      const a=x*Math.cos(yawRad)+z*Math.sin(yawRad),b=-x*Math.sin(yawRad)+z*Math.cos(yawRad);
      return [cx+a,cy+y*Math.cos(tilt)-b*Math.sin(tilt),y*Math.sin(tilt)+b*Math.cos(tilt)];
    }
    const selectedColor=population.value==='active'?palette.active:population.value==='derelict'?palette.derelict:palette.debris;
    // Fixed-through-time log density scale. Glow is a shell indicator, not a volume rendering.
    for(let s=0;s<edges.length-1;s++){
      const values=amounts(f.v[s]),total=values.reduce((a,b)=>a+b,0),rr=unit((edges[s]+edges[s+1])/2);
      const density=total/volumes[s],weight=Math.log1p(99*density/maxDensity)/Math.log(100);
      ctx.beginPath();ctx.arc(cx,cy,rr,0,Math.PI*2);ctx.strokeStyle=selectedColor;ctx.globalAlpha=.012+weight*.10;ctx.lineWidth=Math.max(1,unit(edges[s+1])-unit(edges[s]));ctx.stroke();ctx.globalAlpha=1;
      values.forEach((n,p)=>{
        const amount=n?Math.min(56,Math.ceil(56*Math.log1p(n)/Math.log1p(maxCount))):0;
        for(let k=0;k<amount;k++){
          const q=tracers[s][p][k],phase=q.phase+year*.9*(1+s*.009),radius=unit(edges[s]+(edges[s+1]-edges[s])*q.jitter);
          const x=radius*Math.cos(phase),y=radius*Math.sin(phase)*Math.cos(q.inc),z=radius*Math.sin(phase)*Math.sin(q.inc);
          const X=x*Math.cos(q.node)-y*Math.sin(q.node),Y=x*Math.sin(q.node)+y*Math.cos(q.node);
          const out=project(X,Y,z);points.push({x:out[0],y:out[1],z:out[2],p});
        }
      });
    }
    function marker(q,back){
      ctx.fillStyle=[palette.active,palette.derelict,palette.debris][q.p];ctx.strokeStyle=ctx.fillStyle;ctx.globalAlpha=back?.26:.94;
      const a=q.p===2?1.2:1.9;
      ctx.beginPath();
      if(q.p===0)ctx.rect(q.x-a,q.y-a,a*2,a*2);
      else if(q.p===1){ctx.moveTo(q.x,q.y-a*1.5);ctx.lineTo(q.x+a*1.2,q.y);ctx.lineTo(q.x,q.y+a*1.5);ctx.lineTo(q.x-a*1.2,q.y);ctx.closePath();}
      else ctx.arc(q.x,q.y,a,0,Math.PI*2);
      ctx.fill();ctx.globalAlpha=1;
    }
    points.sort((a,b)=>a.z-b.z);
    for(const q of points)if(q.z<0)marker(q,true);
    // Rear particles are occluded by the opaque globe.
    globe(cx,cy,r);
    for(const q of points)if(q.z>=0)marker(q,false);
    // Burst positions are schematic within the recorded shell. Counts are exact
    // interval aggregates, not invented instantaneous collision events.
    const idx=frameIndex(),lifetime=Math.max(.8,Number(speed.value)*.8);
    for(const b of burstSamples(idx,lifetime)){
      if(b.progress>=1)continue;
      const rr=unit(edges[b.s]+b.jitter*(edges[b.s+1]-edges[b.s])),out=project(b.x*rr,b.y*rr,b.z*rr),x=out[0],y=out[1];
      if(out[2]<0&&(x-cx)**2+(y-cy)**2<r*r)continue;
      const alpha=Math.max(0,1-b.progress),radius=4+b.progress*23;
      ctx.save();ctx.strokeStyle=palette.catastrophic;ctx.fillStyle=palette.catastrophic;ctx.lineWidth=1.5;ctx.globalAlpha=alpha*.9;
      ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.stroke();
      ctx.beginPath();ctx.arc(x,y,2.4,0,Math.PI*2);ctx.fill();
      for(let k=0;k<7;k++){const a=k*Math.PI*2/7+b.s;const len=6+Math.log1p(b.n)*1.3;ctx.beginPath();ctx.moveTo(x+Math.cos(a)*(radius+3),y+Math.sin(a)*(radius+3));ctx.lineTo(x+Math.cos(a)*(radius+len),y+Math.sin(a)*(radius+len));ctx.stroke();}
      ctx.restore();
    }
    ctx.strokeStyle=palette.line;ctx.lineWidth=1;ctx.fillStyle=palette.muted;ctx.font=`${Math.max(11,parseFloat(getComputedStyle(root).fontSize)-2)}px system-ui`;
    const outer=unit(2000),labelY=cy+outer+23;
    if(labelY<height-6){ctx.textAlign='center';ctx.fillText('2,000 km',cx,labelY);ctx.beginPath();ctx.moveTo(cx,cy+outer+3);ctx.lineTo(cx,cy+outer+10);ctx.stroke();}
    ctx.textAlign='left';
  }
  function resize(){
    const box=canvas.getBoundingClientRect(),ratio=Math.min(2,devicePixelRatio||1);
    width=box.width;height=box.height;canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);ctx.setTransform(ratio,0,0,ratio,0,0);render();
  }
  function tick(now){
    const elapsed=previous?Math.min((now-previous)/1000,.1):0;previous=now;
    if(playing){year=Math.min(last,year+elapsed*Number(speed.value));if(!reduced.matches)yaw+=elapsed*3;
      if(now-lastLabel>100||year>=last){labels();lastLabel=now;}
      render();if(year>=last){playing=false;labels(true);save();}
    }
    animationId=requestAnimationFrame(tick);
  }
  play.addEventListener('click',()=>{if(year>=last)year=first;playing=!playing;previous=0;labels(true);render();if(!playing)save();});
  nextEvent.addEventListener('click',()=>{const next=scopeData[impactScope.value].next[frameIndex()];if(next>=0){playing=false;year=data.events[next].b;labels(true);render();save();}});
  time.min=first;time.max=last;
  time.addEventListener('input',()=>{playing=false;year=Number(time.value);labels();render();});
  time.addEventListener('change',()=>{labels(true);save();});
  for(const input of [population,size])input.addEventListener('change',()=>{densityScale();labels(true);render();save();});
  speed.addEventListener('change',()=>{render();save();});
  impactScope.addEventListener('change',()=>{labels(true);render();save();});
  window.addEventListener('openai:set_globals',event=>{if(event.detail?.globals?.widgetState){apply(event.detail.globals.widgetState);densityScale();labels();render();}});
  new ResizeObserver(resize).observe(canvas);
  const observer=new MutationObserver(()=>{colors();render();});
  observer.observe(document.documentElement,{attributes:true,attributeFilter:['class','style','data-theme']});
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&playing){playing=false;labels();save();}});
  root.querySelector('#ob-source').textContent=`Linear launches ${data.growthYears} years · PMD ${Math.round(data.pmd*100)}% · seed ${data.seed} · ${Math.round(last)} years total`;
  root.querySelector('#ob-ticks').innerHTML=Array.from({length:6},(_,i)=>`<span>${Math.round(first+(last-first)*i/5)}${i===5?' years':''}</span>`).join('');
  densityScale();labels();resize();animationId=requestAnimationFrame(tick);
  })();
