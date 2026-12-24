// Orthographic camera in the TEME frame. Earth turns beneath the simulated objects.
const TAU = 2 * Math.PI;
const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

const maps = Promise.all(TEXTURES.map(async url => {
  const img = new Image();
  img.src = url;
  await img.decode();
  const c = document.createElement("canvas");
  c.width = 2048;
  c.height = 1024;
  const g = c.getContext("2d");
  g.drawImage(img, 0, 0, c.width, c.height);
  return g.getImageData(0, 0, c.width, c.height).data;
}));

// Rotate a cached spherical projection by shifting the map longitude.
function planet() {
  const c = document.createElement("canvas"), g = c.getContext("2d");
  let coords, pixels, last, mapsData;
  function project(n, lat) {
    c.width = c.height = n;
    const cs = Math.cos(lat), sn = Math.sin(lat);
    coords = new Float32Array(n*n*5);
    pixels = g.createImageData(n,n);
    for (let y=0, k=0; y<n; y++) {
      const v = 1 - (y+0.5)*2/n;
      for (let x=0; x<n; x++, k+=5) {
        const u = (x+0.5)*2/n - 1;
        if (u*u+v*v>=1) continue;
        const z = Math.sqrt(1-u*u-v*v);
        coords[k] = 1024 + Math.atan2(u,z*cs-v*sn)*1024/Math.PI;
        coords[k+1] = clamp(Math.floor(512 - Math.asin(v*cs+z*sn)*1024/Math.PI),0,1023)*2048;
        // Fixed studio lighting emphasizes the day/night texture and atmosphere.
        coords[k+2] = clamp(0.23 - u*0.74 + v*0.78,0,1);
        coords[k+3] = Math.pow(1-z,3.4);
        coords[k+4] = 1;
      }
    }
  }
  return (tex, width, lat, lon) => {
    const n = Math.min(960,Math.ceil(width/2)*2);
    const shift = Math.round(lon*2048/TAU);
    if (last?.n !== n || last?.lat !== lat) project(n,lat);
    else if (last.shift === shift && mapsData === tex) return c;
    last = {n,lat,shift};
    mapsData = tex;
    const [night,day,clouds] = tex, a = pixels.data;
    for (let i=0,k=0; i<a.length; i+=4,k+=5) {
      if (!coords[k+4]) continue;
      const p = (coords[k+1] + ((coords[k]+shift)&2047))*4;
      const sun = coords[k+2], rim = coords[k+3];
      const cloud = clouds[p]*(0.06+0.57*sun);
      const lights = (1-0.88*sun)*1.55;
      const glow = rim*(0.3+sun);
      a[i]   = 1 + day[p]*(0.06+0.57*sun) + night[p]*lights + cloud*0.74 + 80*glow;
      a[i+1] = 6 + day[p+1]*(0.13+0.86*sun) + night[p+1]*lights + cloud + 175*glow;
      a[i+2] = 16 + day[p+2]*(0.29+1.22*sun) + night[p+2]*lights*0.74 + cloud*1.22 + 270*glow;
      a[i+3] = 255;
    }
    g.putImageData(pixels,0,0);
    return c;
  };
}

function position(obj, seconds) {
  const arr = obj.xyz, t = seconds/DATA.tracks.step;
  const j = Math.min(Math.floor(t),arr.length/3-4), u = t-j;
  return [0,1,2].map(axis => {
    const i = 3*j+axis, a = arr[i], b = arr[i+3], c = arr[i+6], d = arr[i+9];
    return b + u*0.5*((c-a) + u*((2*a-5*b+4*c-d) + u*(3*(b-c)+d-a)));
  });
}

function createGlobe(root, focus) {
  const canvas = root.querySelector("canvas"), ctx = canvas.getContext("2d");
  const slider = root.querySelector("input"), play = root.querySelector(".play");
  const tracks = DATA.tracks, radius = DATA.config.radius_km, end = DATA.config.catalog.duration_s;
  const earth = planet(), colors = ["#35d9ff","#ffa144"];
  const objects = tracks.objects;
  // Keep the same highlighted paths while scrubbing and rotating.
  const paths = new Set();
  for (const debris of [false,true]) {
    const group = objects.filter(o=>o.debris===debris);
    const n = Math.min(group.length,debris?3:6);
    for (let i=0; i<n; i++) paths.add(group[Math.floor((i+0.5)*group.length/n)].id);
  }
  const featured = focus ? [focus.active_id,focus.debris_id] : [];
  let seconds = focus?.elapsed_s ?? 0, zoom = 1, yaw, pitch, texture;
  let w,h,dpr,stars,drag,frame,prev,visible,hover;
  const enabled = [true,true];
  const spin = () => tracks.sidereal + seconds*TAU/86164;
  function reset() {
    zoom = 1;
    yaw = tracks.sidereal + 0.50;
    pitch = 0.59;
    if (focus) {
      const [x,y,z] = position(objects.find(o => o.id === focus.active_id),focus.elapsed_s);
      yaw = Math.atan2(y,x);
      pitch = Math.atan2(z,Math.hypot(x,y));
      zoom = 1.2;
    }
  }
  reset();

  function resize() {
    dpr = Math.min(window.devicePixelRatio||1,2);
    w = canvas.clientWidth;
    h = canvas.clientHeight;
    canvas.width = w*dpr;
    canvas.height = h*dpr;
    ctx.setTransform(dpr,0,0,dpr,0,0);
    stars = document.createElement("canvas");
    stars.width = canvas.width;
    stars.height = canvas.height;
    const s = stars.getContext("2d");
    s.scale(dpr,dpr);
    let seed = 57;
    const rand = () => ((seed = seed*16807%2147483647)/2147483647);
    for (let i=0; i<w*h/260; i++) {
      s.fillStyle = 'rgba(180,209,255,'+(rand()**3*0.8+0.09)+')';
      s.beginPath();
      s.arc(rand()*w,rand()*h,0.25+rand()**3*0.85,0,TAU);
      s.fill();
    }
    draw();
  }

  function draw() {
    if (!w || !h) return;
    slider.value = seconds;
    slider.style.setProperty("--fill",seconds/end*100+"%");
    root.querySelector("time").textContent = clock(new Date(+start+seconds*1000))+" UTC";
    const r = Math.min(h*0.395,w*0.319)*zoom;
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    function screen([x,y,z]) {
      const dist = Math.hypot(x,y,z);
      const scale = r*(1+3.8*(dist/radius-1))/dist;
      const east = y*cy-x*sy, front = x*cy+y*sy;
      const X = east*scale, Y = (front*sp-z*cp)*scale, Z = front*cp+z*sp;
      return {x:X,y:Y,hidden: Z<0 && X*X+Y*Y<r*r};
    }
    ctx.clearRect(0,0,w,h);
    ctx.drawImage(stars,0,0,w,h);
    ctx.save();
    ctx.translate(w/2,h*0.525);
    const halo = ctx.createRadialGradient(0,0,r*0.985,0,0,r*1.55);
    ["#58baffcc","#188bff66","#0a61e334","#0242bb00"].forEach((v,i)=>halo.addColorStop([0,0.05,0.22,1][i],v));
    ctx.fillStyle = halo;
    ctx.fillRect(-2*r,-2*r,4*r,4*r);
    if (texture) {
      const globe = earth(texture,r*(drag||frame ? 1.15 : 2*dpr),pitch,yaw-spin());
      ctx.drawImage(globe,-r,-r,2*r,2*r);
    }
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(0,0,r,0,TAU);
    ctx.strokeStyle="#7bcfff99";
    ctx.stroke();

    visible = [];
    for (const o of objects) {
      const group = +o.debris;
      if (!enabled[group]) continue;
      const here = screen(position(o,seconds));
      const selected = featured.includes(o.id), lit = hover === o.id || selected;
      const color = colors[group];
      if (!here.hidden) visible.push({...here,o,color,lit});
      if (!lit && (focus || !paths.has(o.id))) continue;
      ctx.beginPath();
      let pen = false;
      // Trace approximately one orbit around the displayed time.
      const p = position(o,seconds);
      const period = TAU*Math.sqrt(Math.hypot(...p)**3/398600.44);
      const lo = clamp(seconds-period/2,0,Math.max(0,end-period));
      for (let t=lo;t<=Math.min(end,lo+period);t+=24) {
        const q = screen(position(o,t));
        if (!q.hidden) {
          if (pen) ctx.lineTo(q.x,q.y);
          else ctx.moveTo(q.x,q.y);
        }
        pen = !q.hidden;
      }
      ctx.strokeStyle = color+(lit?"ff":group?"80":"73");
      ctx.lineWidth = lit?1.7:0.9;
      ctx.stroke();
    }
    for (const {x,y,color,lit,o} of visible) {
      const size = lit ? 4.8 : 1.4 + (o.id%5)*0.32;
      ctx.shadowColor = color;
      ctx.shadowBlur = lit ? 15 : 6;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x,y,size,0,TAU);
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.beginPath();
      ctx.arc(x,y,size*0.44,0,TAU);
      ctx.fillStyle = "#ecffff";
      ctx.fill();
      if (lit) {
        ctx.beginPath();
        ctx.arc(x,y,10,0,TAU);
        ctx.strokeStyle = color;
        ctx.stroke();
      }
    }
    ctx.restore();
  }
  function stop() {
    cancelAnimationFrame(frame);
    frame = null;
    play.innerHTML = icon("play");
    play.setAttribute("aria-label","Play simulation");
    draw();
  }
  function tick(now) {
    seconds = Math.min(end,seconds+(now-prev)*Number(root.querySelector("select").value)/1000);
    prev = now;
    if (seconds>=end) return stop();
    draw();
    frame = requestAnimationFrame(tick);
  }
  play.onclick = () => {
    if (frame) return stop();
    if (seconds>=end) seconds = 0;
    prev = performance.now();
    play.innerHTML = icon("pause");
    play.setAttribute("aria-label","Pause simulation");
    frame = requestAnimationFrame(tick);
  };
  slider.max = end;
  slider.oninput = () => {seconds = +slider.value; stop()};
  for (const btn of root.querySelectorAll("[data-layer]")) btn.onclick = () => {
    const i = +btn.dataset.layer;
    enabled[i] = !enabled[i];
    btn.setAttribute("aria-pressed",enabled[i]);
    draw();
  };
  const expand = root.querySelector(".expand");
  function toggleSize() {
    const big = root.classList.toggle("expanded");
    document.body.classList.toggle("locked",big);
    expand.innerHTML = icon(big?"close":"expand");
    expand.setAttribute("aria-label",big?"Exit expanded view":"Expand globe");
  }
  expand.onclick = toggleSize;
  function escape(e) {if (e.key==="Escape" && root.classList.contains("expanded")) toggleSize()}
  document.addEventListener("keydown",escape);
  root.querySelector(".reset").onclick = () => {reset();draw()};
  root.querySelector(".plus").onclick = () => {zoom = Math.min(3,zoom*1.2);draw()};
  root.querySelector(".minus").onclick = () => {zoom = Math.max(0.5,zoom/1.2);draw()};
  canvas.onpointerdown = e => {
    hideTip();
    canvas.setPointerCapture(e.pointerId);
    drag = [e.clientX,e.clientY,yaw,pitch];
  };
  canvas.onpointermove = e => {
    if (drag) {
      yaw = drag[2]-(e.clientX-drag[0])/160/zoom;
      pitch = clamp(drag[3]+(e.clientY-drag[1])/160/zoom,-1.56,1.56);
      draw();
    } else {
      const hit = visible.find(p=>Math.hypot(e.offsetX-w/2-p.x,e.offsetY-h*0.525-p.y)<8);
      if (hit) showTip(e,hit.o.name+" · "+hit.o.id);
      else hideTip();
      if (hover !== hit?.o.id) {hover = hit?.o.id; draw()}
    }
  };
  canvas.onlostpointercapture = () => {drag = null; draw()};
  canvas.onpointerleave = () => {hover = null;hideTip();draw()};
  canvas.onkeydown = e => {
    if (!e.key.startsWith("Arrow")) return;
    e.preventDefault();
    yaw += ({ArrowLeft:-0.1,ArrowRight:0.1}[e.key]||0);
    pitch = clamp(pitch+({ArrowUp:0.1,ArrowDown:-0.1}[e.key]||0),-1.56,1.56);
    draw();
  };
  const observer = new ResizeObserver(resize);
  resize();
  observer.observe(canvas);
  maps.then(tex=>{texture=tex; if(root.isConnected) draw()});
  return () => {
    observer.disconnect();
    cancelAnimationFrame(frame);
    document.removeEventListener("keydown",escape);
    document.body.classList.remove("locked");
  };
}
